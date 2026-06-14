"""Workspace sessions: persistence around one document being edited.

Layout on disk (under <workspace>/sessions/<name>/):

    original<ext>      copy of the source document (e.g. original.docx)
    content.md         the editable Markdown (Claude edits THIS file)
    INSTRUCTIONS.md    rendered brief of pending edits
    media/             images extracted from the source
    manifest.json      machine-readable session state

The store has no pandoc knowledge; conversion is wired by the CLI. That keeps
this layer testable without the binary.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..domain.errors import SessionError, SessionExistsError, SessionNotFoundError
from .instructions import (
    append_instruction,
    changelog_header,
    instruction_counts,
    instruction_lines,
    instructions_header,
    render_claude_md,
)

CONTENT_FILE = "content.md"
WORKING_FILE = "working.docx"
EDITS_FILE = "edits.json"
INSTRUCTIONS_FILE = "INSTRUCTIONS.md"
CHANGELOG_FILE = "CHANGELOG.md"
GUIDE_FILE = "CLAUDE.md"
MEDIA_DIR = "media"
MANIFEST_FILE = "manifest.json"

_SLUG_RE = re.compile(r"[^a-z0-9._-]+")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slugify(name: str) -> str:
    """Turn an arbitrary filename stem into a safe session name."""
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-._")
    return slug or "document"


@dataclass
class Session:
    """A single editing session, backed by a directory on disk."""

    name: str
    directory: Path
    source_filename: str
    source_format: str
    created_at: str
    updated_at: str

    # -- path helpers --------------------------------------------------------

    @property
    def content_path(self) -> Path:
        return self.directory / CONTENT_FILE

    @property
    def working_path(self) -> Path:
        """The editable .docx — patched by `wa apply`, copied out by `wa export`."""
        return self.directory / WORKING_FILE

    @property
    def edits_path(self) -> Path:
        return self.directory / EDITS_FILE

    @property
    def media_path(self) -> Path:
        return self.directory / MEDIA_DIR

    @property
    def instructions_path(self) -> Path:
        return self.directory / INSTRUCTIONS_FILE

    @property
    def changelog_path(self) -> Path:
        return self.directory / CHANGELOG_FILE

    @property
    def guide_path(self) -> Path:
        return self.directory / GUIDE_FILE

    @property
    def manifest_path(self) -> Path:
        return self.directory / MANIFEST_FILE

    @property
    def original_path(self) -> Path:
        return self.directory / self.source_filename

    # -- instruction state (source of truth: INSTRUCTIONS.md) ----------------

    def add_instruction(self, text: str) -> None:
        """Append a new pending request to INSTRUCTIONS.md (does not regenerate)."""
        append_instruction(self.instructions_path, self.name, CONTENT_FILE, text)

    def counts(self) -> tuple[int, int]:
        """Return (pending, done) parsed from INSTRUCTIONS.md checkboxes."""
        return instruction_counts(self.instructions_path)

    @property
    def pending_count(self) -> int:
        return self.counts()[0]

    def instruction_lines(self) -> list[str]:
        return instruction_lines(self.instructions_path)

    # -- direct-edit state (edits.json + CHANGELOG.md) -----------------------

    def load_edits(self) -> list[dict]:
        """Read the pending {find, replace} edits Claude wrote to edits.json."""
        if not self.edits_path.is_file():
            return []
        try:
            data = json.loads(self.edits_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SessionError(f"edits.json is not valid JSON: {exc}") from exc
        edits = data.get("edits", []) if isinstance(data, dict) else data
        if not isinstance(edits, list):
            raise SessionError("edits.json must contain a list under the 'edits' key.")
        return edits

    def clear_edits(self) -> None:
        """Reset edits.json after applying, so edits don't get re-applied."""
        self.edits_path.write_text('{\n  "edits": []\n}\n', encoding="utf-8")

    def append_changelog(self, stamp: str, lines: list[str]) -> None:
        """Append a dated entry to CHANGELOG.md (history of applied edits)."""
        if not self.changelog_path.is_file():
            self.changelog_path.write_text(changelog_header(self.name), encoding="utf-8")
        block = [f"\n## {stamp}"] + [f"- {line}" for line in lines]
        with self.changelog_path.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(block) + "\n")

    # -- persistence ---------------------------------------------------------

    def to_manifest(self) -> dict:
        return {
            "name": self.name,
            "source_filename": self.source_filename,
            "source_format": self.source_format,
            "content_file": CONTENT_FILE,
            "media_dir": MEDIA_DIR,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def initialize_files(self) -> None:
        """Create the workflow files (idempotent headers) for a new session."""
        if not self.instructions_path.is_file():
            self.instructions_path.write_text(
                instructions_header(self.name, CONTENT_FILE), encoding="utf-8"
            )
        if not self.changelog_path.is_file():
            self.changelog_path.write_text(changelog_header(self.name), encoding="utf-8")
        if not self.edits_path.is_file():
            self.clear_edits()

    def save(self) -> None:
        """Persist metadata + the CLAUDE.md brief.

        Intentionally does NOT rewrite INSTRUCTIONS.md or CHANGELOG.md: those are
        the source of truth that `wa edit` appends to and Claude marks/records in,
        so regenerating them would clobber that state.
        """
        self.updated_at = _now()
        manifest = self.to_manifest()
        self.manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        # Drop a CLAUDE.md so `wa work` gives Claude Code full context up front.
        self.guide_path.write_text(render_claude_md(self.name, CONTENT_FILE), encoding="utf-8")


class SessionStore:
    """Create, load and list sessions under a workspace directory."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = Path(workspace)
        self.sessions_dir = self.workspace / "sessions"
        self.archived_dir = self.workspace / "archived"

    def _dir_for(self, name: str) -> Path:
        return self.sessions_dir / name

    def exists(self, name: str) -> bool:
        return (self._dir_for(name) / MANIFEST_FILE).is_file()

    def is_archived(self, name: str) -> bool:
        return (self.archived_dir / name / MANIFEST_FILE).is_file()

    def create(self, source: Path, name: str | None = None) -> Session:
        """Allocate a new session directory and copy the source document in.

        Does NOT convert anything; the CLI runs the converter and writes
        `content.md` into the returned session's directory.
        """
        source = Path(source)
        chosen = slugify(name) if name else slugify(source.stem)
        if self.exists(chosen):
            raise SessionExistsError(chosen)

        directory = self._dir_for(chosen)
        directory.mkdir(parents=True, exist_ok=False)

        source_filename = f"original{source.suffix.lower()}"
        try:
            shutil.copy2(source, directory / source_filename)
        except OSError as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise SessionError(f"Could not copy source into session: {exc}") from exc

        now = _now()
        session = Session(
            name=chosen,
            directory=directory,
            source_filename=source_filename,
            source_format=source.suffix.lower().lstrip("."),
            created_at=now,
            updated_at=now,
        )
        session.save()
        session.initialize_files()
        return session

    def _load(self, directory: Path) -> Session:
        manifest_path = directory / MANIFEST_FILE
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SessionError(f"Corrupt session manifest at {directory}: {exc}") from exc
        return Session(
            name=data["name"],
            directory=directory,
            source_filename=data["source_filename"],
            source_format=data.get("source_format", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
        )

    def get(self, name: str) -> Session:
        directory = self._dir_for(name)
        if not (directory / MANIFEST_FILE).is_file():
            raise SessionNotFoundError(name)
        return self._load(directory)

    def list(self, *, archived: bool = False) -> list[Session]:
        base = self.archived_dir if archived else self.sessions_dir
        if not base.is_dir():
            return []
        sessions: list[Session] = []
        for entry in sorted(base.iterdir()):
            if (entry / MANIFEST_FILE).is_file():
                try:
                    sessions.append(self._load(entry))
                except SessionError:
                    continue  # skip corrupt sessions in listings
        return sessions

    def archive(self, name: str) -> Path:
        """Move an active session into the archive (out of `wa list`)."""
        src = self._dir_for(name)
        if not (src / MANIFEST_FILE).is_file():
            raise SessionNotFoundError(name)
        dest = self.archived_dir / name
        if dest.exists():
            raise SessionError(f"'{name}' is already archived.")
        self.archived_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        return dest

    def restore(self, name: str) -> Path:
        """Move an archived session back to the active list."""
        src = self.archived_dir / name
        if not (src / MANIFEST_FILE).is_file():
            raise SessionError(f"No archived session named '{name}'. Run `wa list --archived`.")
        dest = self._dir_for(name)
        if dest.exists():
            raise SessionExistsError(name)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        return dest

    def delete(self, name: str) -> None:
        """Permanently delete an ARCHIVED session. Active sessions are refused
        (archive first) so a working document can never be deleted by accident.
        """
        if self.exists(name):
            raise SessionError(
                f"'{name}' is active; archive it first (`wa archive {name}`). "
                "Only archived sessions can be deleted."
            )
        directory = self.archived_dir / name
        if not (directory / MANIFEST_FILE).is_file():
            raise SessionError(f"No archived session named '{name}'. Run `wa list --archived`.")
        shutil.rmtree(directory)
