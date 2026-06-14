"""Editing layer: workspace sessions and the edit-instruction contract.

In "in-session" mode the actual rewriting is done by Claude Code editing the
session's Markdown file directly. This package owns everything around that:
where the file lives, the source/media copies, and the recorded instructions
that tell Claude what to change.
"""

from .session import Session, SessionStore

__all__ = ["Session", "SessionStore"]
