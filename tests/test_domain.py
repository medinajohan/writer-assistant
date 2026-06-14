"""Domain-layer tests: format mapping and session persistence (no pandoc)."""

from pathlib import Path

import pytest

from writer_assistant.domain.document import detect_input_format, detect_output_format
from writer_assistant.domain.errors import (
    SessionError,
    SessionExistsError,
    SessionNotFoundError,
    UnsupportedFormatError,
)
from writer_assistant.editing import SessionStore
from writer_assistant.editing.session import slugify


def test_detect_formats():
    assert detect_input_format(Path("a.docx")) == "docx"
    assert detect_output_format(Path("a.docx")) == "docx"
    assert detect_output_format(Path("a.md")) == "gfm"


def test_unsupported_format_raises():
    with pytest.raises(UnsupportedFormatError):
        detect_input_format(Path("a.xyz"))


def test_slugify():
    assert slugify("My Report (final).docx".replace(".docx", "")) == "my-report-final"
    assert slugify("   ") == "document"


def test_session_lifecycle(tmp_path):
    src = tmp_path / "My Report.docx"
    src.write_bytes(b"fake")
    store = SessionStore(tmp_path / ".wa")

    session = store.create(src)
    assert session.name == "my-report"
    assert session.original_path.is_file()
    assert session.manifest_path.is_file()
    assert session.instructions_path.is_file()
    assert session.changelog_path.is_file()
    assert session.guide_path.is_file()

    with pytest.raises(SessionExistsError):
        store.create(src)

    session.add_instruction("Make it formal")
    session.add_instruction("Add a summary")
    assert session.counts() == (2, 0)  # two pending, none done

    # Reload from disk: instruction state lives in INSTRUCTIONS.md, not manifest.
    assert store.get("my-report").counts() == (2, 0)

    # Simulate Claude marking the first request done.
    text = session.instructions_path.read_text(encoding="utf-8").replace(
        "- [ ] Make it formal", "- [x] Make it formal", 1
    )
    session.instructions_path.write_text(text, encoding="utf-8")
    assert store.get("my-report").counts() == (1, 1)

    # save() must NOT clobber the checkbox state.
    store.get("my-report").save()
    assert store.get("my-report").counts() == (1, 1)

    assert [s.name for s in store.list()] == ["my-report"]
    with pytest.raises(SessionNotFoundError):
        store.get("does-not-exist")


def test_archive_and_restore(tmp_path):
    src = tmp_path / "Report.docx"
    src.write_bytes(b"fake")
    store = SessionStore(tmp_path / ".wa")
    session = store.create(src)
    session.add_instruction("a change")

    # archive: leaves the active list, appears under archived, files preserved
    store.archive("report")
    assert [s.name for s in store.list()] == []
    assert [s.name for s in store.list(archived=True)] == ["report"]
    assert store.is_archived("report")
    with pytest.raises(SessionNotFoundError):
        store.get("report")

    # cannot archive twice / unknown
    with pytest.raises(SessionNotFoundError):
        store.archive("report")

    # restore: back to active, instruction state intact
    store.restore("report")
    assert [s.name for s in store.list()] == ["report"]
    assert store.list(archived=True) == []
    assert store.get("report").counts() == (1, 0)


def test_delete_only_when_archived(tmp_path):
    src = tmp_path / "Report.docx"
    src.write_bytes(b"fake")
    store = SessionStore(tmp_path / ".wa")
    store.create(src)

    # active sessions cannot be deleted
    with pytest.raises(SessionError):
        store.delete("report")
    assert store.exists("report")

    # archive, then delete permanently
    store.archive("report")
    store.delete("report")
    assert not store.is_archived("report")
    assert store.list(archived=True) == []

    # deleting something unknown errors
    with pytest.raises(SessionError):
        store.delete("report")
