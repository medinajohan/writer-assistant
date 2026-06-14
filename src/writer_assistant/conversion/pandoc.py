"""Low-level pandoc adapter.

Responsibilities:
  * locate the pandoc executable and validate its version (`ensure_available`)
  * run pandoc with a given argument list, translating process failures into
    typed domain errors (`run`)

This is intentionally the only module that knows pandoc is an external process.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass

from ..config import MIN_PANDOC_VERSION
from ..domain.errors import (
    ConversionError,
    PandocNotInstalledError,
    PandocVersionError,
)

_VERSION_RE = re.compile(r"pandoc(?:\.exe)?\s+(\d+)\.(\d+)(?:\.(\d+))?")


@dataclass(frozen=True)
class PandocInfo:
    """Result of a successful availability check."""

    path: str
    version: tuple[int, ...]

    @property
    def version_string(self) -> str:
        return ".".join(map(str, self.version))


class Pandoc:
    """Thin wrapper around the pandoc CLI."""

    def __init__(
        self,
        executable: str = "pandoc",
        min_version: tuple[int, ...] = MIN_PANDOC_VERSION,
    ) -> None:
        self.executable = executable
        self.min_version = min_version

    # -- availability --------------------------------------------------------

    def locate(self) -> str:
        """Return the resolved path to pandoc or raise PandocNotInstalledError."""
        path = shutil.which(self.executable)
        if not path:
            raise PandocNotInstalledError(self.executable)
        return path

    def detect_version(self) -> tuple[int, ...]:
        """Parse `pandoc --version` and return a numeric version tuple."""
        path = self.locate()
        try:
            completed = subprocess.run(
                [path, "--version"],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:  # pragma: no cover - defensive
            raise PandocNotInstalledError(self.executable) from exc

        match = _VERSION_RE.search(completed.stdout or "")
        if not match:
            # Unparseable version output: treat as "present but unknown" -> (0,)
            return (0,)
        major, minor, patch = match.groups()
        parts = [int(major), int(minor)]
        if patch is not None:
            parts.append(int(patch))
        return tuple(parts)

    def ensure_available(self) -> PandocInfo:
        """Validate pandoc is installed AND new enough. Raises on failure."""
        path = self.locate()
        version = self.detect_version()
        if version < self.min_version:
            raise PandocVersionError(version, self.min_version)
        return PandocInfo(path=path, version=version)

    # -- execution -----------------------------------------------------------

    def run(self, args: list[str], *, stage: str, cwd: object = None) -> subprocess.CompletedProcess:
        """Run pandoc with `args`. Raise ConversionError on non-zero exit.

        `stage` is a human label (e.g. "docx -> markdown") surfaced in errors.
        `cwd` runs pandoc from that directory, so relative media paths in a
        document resolve against it (keeps image links portable).
        """
        path = self.locate()
        try:
            completed = subprocess.run(
                [path, *args],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(cwd) if cwd is not None else None,
            )
        except OSError as exc:
            # Lost the binary between locate() and run(), or a permission issue.
            raise ConversionError(stage, returncode=-1, stderr=str(exc)) from exc

        if completed.returncode != 0:
            raise ConversionError(stage, completed.returncode, completed.stderr or "")
        return completed
