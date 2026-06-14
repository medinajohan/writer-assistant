"""Presentation helpers: colored, TTY-aware console output (stdlib only).

Kept separate from `cli.py` so command logic never embeds ANSI codes directly.
Colors auto-disable when stdout is not a terminal or NO_COLOR is set.
"""

from __future__ import annotations

import os
import sys

_USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None

_CODES = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "cyan": "\033[36m",
}


def _wrap(text: str, *styles: str) -> str:
    if not _USE_COLOR:
        return text
    prefix = "".join(_CODES[s] for s in styles if s in _CODES)
    return f"{prefix}{text}{_CODES['reset']}"


def success(message: str) -> None:
    print(f"{_wrap('✓', 'green', 'bold')} {message}")


def info(message: str) -> None:
    print(f"{_wrap('›', 'blue')} {message}")


def warn(message: str) -> None:
    print(f"{_wrap('!', 'yellow', 'bold')} {message}")


def error(message: str) -> None:
    print(f"{_wrap('✗', 'red', 'bold')} {message}", file=sys.stderr)


def heading(message: str) -> None:
    print(_wrap(message, "bold", "cyan"))


def hint(message: str) -> None:
    """A dimmed next-step suggestion."""
    print(_wrap(message, "dim"))


def path(value: object) -> str:
    """Style a filesystem path for inline use in a message."""
    return _wrap(str(value), "cyan")
