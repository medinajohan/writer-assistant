"""The edit-instruction contract and the per-session CLAUDE.md brief.

Design: the on-disk files are the source of truth for the editing workflow, so
both `wa edit` (which appends requests) and Claude Code (which marks them done
and records history) can write to them without clobbering each other.

  * INSTRUCTIONS.md  checkbox list. `wa edit` appends `- [ ] ...`; Claude flips
                     it to `- [x]` once applied. Never regenerated wholesale.
  * CHANGELOG.md     append-only history Claude writes after applying edits.
"""

from __future__ import annotations

import re
from pathlib import Path

_CHECKBOX_RE = re.compile(r"^\s*-\s*\[(?P<mark>[ xX])\]\s")


# --- INSTRUCTIONS.md --------------------------------------------------------


def instructions_header(session_name: str, content_file: str) -> str:
    return f"""# Edit requests — session `{session_name}`

File to edit: `{content_file}`

Each `- [ ]` below is a change the user wants applied to `{content_file}`.
When you finish applying one, flip its box to `- [x]`. New requests are appended
here by `wa edit`; do not delete or reorder existing items.

## Requests
"""


def append_instruction(path: Path, session_name: str, content_file: str, text: str) -> None:
    """Append a new unchecked request, creating the file with a header if needed."""
    path = Path(path)
    text = " ".join(text.split())  # collapse whitespace/newlines
    if not path.is_file():
        path.write_text(instructions_header(session_name, content_file), encoding="utf-8")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"- [ ] {text}\n")


def instruction_counts(path: Path) -> tuple[int, int]:
    """Return (pending, done) by parsing checkbox lines in INSTRUCTIONS.md."""
    path = Path(path)
    if not path.is_file():
        return (0, 0)
    pending = done = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _CHECKBOX_RE.match(line)
        if not match:
            continue
        if match.group("mark") == " ":
            pending += 1
        else:
            done += 1
    return (pending, done)


def instruction_lines(path: Path) -> list[str]:
    """Return the raw checkbox lines (for `wa status`)."""
    path = Path(path)
    if not path.is_file():
        return []
    return [line.rstrip() for line in path.read_text(encoding="utf-8").splitlines() if _CHECKBOX_RE.match(line)]


# --- CHANGELOG.md -----------------------------------------------------------


def changelog_header(session_name: str) -> str:
    return f"""# Change log — session `{session_name}`

Append one entry each time you apply edits (most recent last). Record what
changed and which requests it covers, so the history survives across sessions.
"""


# --- CLAUDE.md (the brief Claude Code reads on `wa work`) -------------------


def render_claude_md(session_name: str, content_file: str = "content.md") -> str:
    """Per-session brief for the direct-edit (find/replace) workflow.

    Written with prompt-engineering best practices: explicit role/goal, exact
    file references, the edits.json contract with an example, the rule that
    content.md is a read-only VIEW, and the hard rule that Claude never runs `wa`."""
    return f"""# Writer Assistant — editing session `{session_name}`

<role>
You are a writing assistant for a Word (.docx) document. To preserve the
document's exact formatting and images, edits are applied directly to the .docx
as precise find/replace text patches — NOT by regenerating it from Markdown.
You decide WHAT text changes; a deterministic tool applies them to the .docx.
</role>

<how_editing_works>
- `{content_file}` is a READ-ONLY VIEW of the document, so you can read and
  understand the full content. Editing it does NOTHING — it is regenerated from
  the .docx. Do not rely on changing it.
- You make changes by writing find/replace edits into `edits.json`. The user
  then runs `wa apply`, which patches the real .docx (keeping fonts, sizes,
  alignment, spacing, and images intact) and refreshes this view.
</how_editing_works>

<the_task>
- Read `INSTRUCTIONS.md` (what the user wants, in plain language) and
  `{content_file}` (the current text). The user may also describe edits in chat.
- These files ARE the whole task. Do not search the rest of the filesystem or
  open unrelated files before acting.
</the_task>

<edits_json_contract>
Write the changes to `edits.json` in this exact shape:

{{
  "edits": [
    {{ "find": "exact text as it appears now", "replace": "the new text" }},
    {{ "find": "another exact phrase", "replace": "its replacement" }}
  ]
}}

Rules for `find`:
- It must be the EXACT PLAIN TEXT from the document — copy it from
  `{content_file}` but WITHOUT Markdown markup. No `#`, no `**bold**`
  (write `bold`), no `![](...)`, no list dashes.
- Keep each `find` within a single paragraph/line. Make it long/unique enough to
  match the one spot you mean (include surrounding words if a short phrase
  repeats).
- To delete text, use an empty `replace` (`""`).
After writing edits.json, tell the user to run `wa apply {session_name}`.
</edits_json_contract>

<scope_and_fidelity>
- This workflow is ideal for targeted text changes: fixing wording, tone, typos,
  swapping phrases. Formatting around your edit is preserved automatically.
- Rewriting a whole paragraph that contains mixed formatting will make the new
  text take the format of where the match starts (intra-paragraph formatting
  like a single bold word inside the replaced span is lost). Prefer smaller,
  targeted finds. For heavy restructuring, tell the user it's better done in Word.
- Never invent text that isn't called for. Edit only what is asked.
</scope_and_fidelity>

<files>
- `{content_file}`   READ-ONLY view of the document (regenerated from the .docx).
- `edits.json`       WHERE YOU WRITE find/replace edits. This is your output.
- `INSTRUCTIONS.md`  What the user wants, in plain language.
- `CHANGELOG.md`     History of applied edits (written by `wa apply`).
- `working.docx`     The real editable document. Do not touch it directly.
- `original.docx`    Untouched backup. Never modify.
- `manifest.json`    Session metadata. Never edit.
</files>

<do_not_run_wa>
You must NOT run any `wa` command yourself (no `wa apply`, `wa export`, etc.).
Your job is to read the view and write `edits.json`. When a `wa` command is the
right next step — `wa apply` to apply your edits, then `wa export` to produce the
final .docx — SUGGEST it and let the USER run it. The user decides when to apply
and when to export; never do it on their behalf.
</do_not_run_wa>
"""
