"""Runtime configuration defaults.

Values here are plain defaults; the CLI may override `workspace` per invocation
(via --workspace). Keeping them in one place avoids magic constants scattered
across the conversion and editing layers.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Minimum pandoc we rely on. 2.0 introduced the stable JSON/format behavior and
# --extract-media we depend on; anything older is rejected by `wa doctor`.
MIN_PANDOC_VERSION: tuple[int, int] = (2, 0)

# Where sessions live, relative to the current working directory by default.
DEFAULT_WORKSPACE = Path(".wa")

# Markdown flavor used for the in-session editable file.
DEFAULT_MARKDOWN_FLAVOR = "gfm"


@dataclass(frozen=True)
class Config:
    workspace: Path = DEFAULT_WORKSPACE
    min_pandoc_version: tuple[int, int] = MIN_PANDOC_VERSION
    markdown_flavor: str = DEFAULT_MARKDOWN_FLAVOR

    @property
    def sessions_dir(self) -> Path:
        return self.workspace / "sessions"
