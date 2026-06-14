"""Error hierarchy for Writer Assistant.

Every failure mode raised by the tool is a subclass of `WriterAssistantError`,
so the CLI can catch one type at the boundary and render a friendly message
while still distinguishing causes (missing pandoc, conversion failure, etc.).
"""

from __future__ import annotations


class WriterAssistantError(Exception):
    """Base class for all errors raised by this package."""


# --- Pandoc availability ----------------------------------------------------


class PandocNotInstalledError(WriterAssistantError):
    """The `pandoc` executable could not be found on the system PATH."""

    def __init__(self, executable: str = "pandoc") -> None:
        self.executable = executable
        super().__init__(
            f"'{executable}' is not installed or not on PATH. "
            "Install it from https://pandoc.org/installing.html"
        )


class PandocVersionError(WriterAssistantError):
    """The installed pandoc is older than the minimum supported version."""

    def __init__(self, found: tuple[int, ...], required: tuple[int, ...]) -> None:
        self.found = found
        self.required = required
        found_s = ".".join(map(str, found))
        required_s = ".".join(map(str, required))
        super().__init__(
            f"pandoc {found_s} is too old; version {required_s} or newer is required."
        )


# --- Conversion -------------------------------------------------------------


class ConversionError(WriterAssistantError):
    """A pandoc conversion step failed.

    Carries the logical `stage` (e.g. "docx -> markdown"), the process exit
    code, and pandoc's stderr so the CLI can show exactly what broke.
    """

    def __init__(self, stage: str, returncode: int, stderr: str) -> None:
        self.stage = stage
        self.returncode = returncode
        self.stderr = stderr.strip()
        detail = f": {self.stderr}" if self.stderr else ""
        super().__init__(f"Conversion failed during [{stage}] (exit {returncode}){detail}")


class UnsupportedFormatError(WriterAssistantError):
    """A file extension does not map to a known pandoc input/output format."""

    def __init__(self, extension: str, direction: str, supported: list[str]) -> None:
        self.extension = extension
        self.direction = direction
        ext = extension or "<none>"
        super().__init__(
            f"Unsupported {direction} format '{ext}'. "
            f"Supported: {', '.join(sorted(supported))}"
        )


class SourceNotFoundError(WriterAssistantError):
    """A source file given to a conversion does not exist."""

    def __init__(self, path: str) -> None:
        self.path = path
        super().__init__(f"Source file not found: {path}")


# --- Sessions ---------------------------------------------------------------


class SessionError(WriterAssistantError):
    """Base class for workspace/session problems."""


class SessionNotFoundError(SessionError):
    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"No session named '{name}'. Run `wa list` to see sessions.")


class SessionExistsError(SessionError):
    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(
            f"A session named '{name}' already exists. "
            "Use --name to choose another, or `wa export` it first."
        )
