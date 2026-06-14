"""Conversion tests. The pandoc round-trip test is skipped if pandoc is absent."""

import shutil
from pathlib import Path

import pytest

from writer_assistant.conversion import DocumentConverter, Pandoc
from writer_assistant.domain.errors import PandocNotInstalledError

pandoc_available = shutil.which("pandoc") is not None
requires_pandoc = pytest.mark.skipif(not pandoc_available, reason="pandoc not installed")


def test_missing_pandoc_is_typed():
    pandoc = Pandoc(executable="definitely-not-pandoc-xyz")
    with pytest.raises(PandocNotInstalledError):
        pandoc.ensure_available()


@requires_pandoc
def test_version_detection():
    info = Pandoc().ensure_available()
    assert info.version >= (2, 0)


@requires_pandoc
def test_markdown_roundtrip(tmp_path):
    converter = DocumentConverter()

    md = tmp_path / "in.md"
    md.write_text("# Title\n\nHello **world**.\n", encoding="utf-8")

    # md -> docx
    docx = tmp_path / "out.docx"
    converter.from_markdown(md, docx)
    assert docx.is_file() and docx.stat().st_size > 0

    # docx -> md again
    back = tmp_path / "back.md"
    converter.to_markdown(docx, back)
    text = back.read_text(encoding="utf-8")
    assert "Title" in text and "world" in text


@requires_pandoc
def test_images_survive_roundtrip(tmp_path):
    """Image links must stay relative to the document so pictures survive."""
    import base64

    converter = DocumentConverter()
    session = tmp_path / "session"
    session.mkdir()

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    (tmp_path / "logo.png").write_bytes(png)
    md = tmp_path / "src.md"
    md.write_text("# T\n\n![logo](logo.png)\n", encoding="utf-8")
    src_docx = tmp_path / "src.docx"
    converter.from_markdown(md, src_docx)

    # import-style: docx -> markdown inside the session dir
    content = session / "content.md"
    converter.to_markdown(src_docx, content)
    text = content.read_text(encoding="utf-8")
    assert "media/" in text  # portable, relative path
    assert (session / "media").is_dir() and any((session / "media").iterdir())

    # export to an unrelated output dir: the picture must still embed, because
    # from_markdown resolves media/ relative to content.md (not the caller cwd).
    out = tmp_path / "out" / "result.docx"
    converter.from_markdown(content, out)

    import zipfile

    with zipfile.ZipFile(out) as z:
        assert any("media" in n for n in z.namelist()), "image lost on export"
