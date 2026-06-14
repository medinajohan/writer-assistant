"""Format rules: map file extensions to pandoc format names.

Pandoc speaks "format names" (docx, gfm, latex, ...), not file extensions.
This module is the single source of truth for that mapping, kept in the domain
so both the converter and the CLI agree on what is supported.
"""

from __future__ import annotations

from pathlib import Path

from .errors import UnsupportedFormatError

# Extension -> pandoc reader name (what we can read FROM).
INPUT_FORMATS: dict[str, str] = {
    ".docx": "docx",
    ".odt": "odt",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".rtf": "rtf",
    ".tex": "latex",
    ".epub": "epub",
    ".rst": "rst",
}

# Extension -> pandoc writer name (what we can write TO).
# Markdown defaults to GitHub-Flavored Markdown: the most predictable flavor
# for an LLM to read and edit (tables, task lists, fenced code).
OUTPUT_FORMATS: dict[str, str] = {
    ".docx": "docx",
    ".odt": "odt",
    ".md": "gfm",
    ".markdown": "gfm",
    ".html": "html",
    ".htm": "html",
    ".pdf": "pdf",
    ".rtf": "rtf",
    ".tex": "latex",
    ".epub": "epub",
    ".rst": "rst",
    ".txt": "plain",
}


def detect_input_format(path: Path) -> str:
    """Return the pandoc reader name for `path`, by extension."""
    ext = path.suffix.lower()
    try:
        return INPUT_FORMATS[ext]
    except KeyError:
        raise UnsupportedFormatError(ext, "input", list(INPUT_FORMATS)) from None


def detect_output_format(path: Path) -> str:
    """Return the pandoc writer name for `path`, by extension."""
    ext = path.suffix.lower()
    try:
        return OUTPUT_FORMATS[ext]
    except KeyError:
        raise UnsupportedFormatError(ext, "output", list(OUTPUT_FORMATS)) from None


def supported_output_extensions() -> list[str]:
    """Extensions usable as `wa export --to <ext>` targets (without the dot)."""
    return sorted(ext.lstrip(".") for ext in OUTPUT_FORMATS)
