"""Surgical text patching of a .docx, preserving formatting and images.

The whole point of editing the .docx directly (instead of regenerating it from
Markdown) is fidelity: fonts, sizes, alignment, spacing, and embedded images are
left untouched. We only swap *text* inside the existing runs.

A run is the smallest formatted text span in a paragraph. Word splits text into
several runs whenever formatting changes (e.g. a bold word), so a search string
often crosses runs. `_replace_in_paragraph` handles that: it locates the match
across the concatenated run text and rewrites only the runs the match touches,
leaving every other run — and therefore its formatting — exactly as it was.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..domain.errors import WriterAssistantError

try:  # python-docx is an optional-at-import dependency; fail with a clear message
    from docx import Document
except ImportError:  # pragma: no cover
    Document = None


@dataclass
class EditResult:
    find: str
    replace: str
    occurrences: int  # how many spots were changed (0 == not found)

    @property
    def applied(self) -> bool:
        return self.occurrences > 0


@dataclass
class PatchReport:
    results: list[EditResult] = field(default_factory=list)

    @property
    def total_changes(self) -> int:
        return sum(r.occurrences for r in self.results)

    @property
    def not_found(self) -> list[EditResult]:
        return [r for r in self.results if not r.applied]


def _require_docx():
    if Document is None:  # pragma: no cover
        raise WriterAssistantError(
            "python-docx is required for direct .docx editing. "
            "Install it with: pip install python-docx"
        )


def _iter_paragraphs(doc):
    """Yield every paragraph in the document body and inside tables."""
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def _replace_in_paragraph(paragraph, find: str, replace: str) -> int:
    """Replace all occurrences of `find` in one paragraph, across runs.

    Returns the number of occurrences replaced. Formatting of runs outside each
    match is preserved; the replacement text inherits the format of the run
    where the match starts.
    """
    runs = paragraph.runs
    if not runs or not find:
        return 0

    occurrences = "".join(r.text for r in runs).count(find)
    if occurrences == 0:
        return 0

    # Loop a fixed number of times (the original count) so a `replace` that
    # itself contains `find` can never cause an infinite loop.
    for _ in range(occurrences):
        # Recompute run spans each pass, since text shifts after a replacement.
        spans = []
        pos = 0
        for run in runs:
            spans.append((pos, pos + len(run.text)))
            pos += len(run.text)
        total = "".join(r.text for r in runs)

        idx = total.find(find)
        if idx == -1:
            break
        end = idx + len(find)

        first = next(k for k, (s, e) in enumerate(spans) if s <= idx < e)
        last = next(k for k, (s, e) in enumerate(spans) if s < end <= e)
        fs, _fe = spans[first]
        ls, _le = spans[last]

        prefix = runs[first].text[: idx - fs]
        suffix = runs[last].text[end - ls :]
        if first == last:
            runs[first].text = prefix + replace + suffix
        else:
            runs[first].text = prefix + replace
            for k in range(first + 1, last):
                runs[k].text = ""
            runs[last].text = suffix
    return occurrences


def apply_edits(docx_path: Path, edits: list[dict]) -> PatchReport:
    """Apply a list of {find, replace} text edits to `docx_path` in place.

    Each edit's `find` must be the exact plain text as it appears in the
    document (no Markdown markup). Edits are applied document-wide, including
    inside tables.
    """
    _require_docx()
    docx_path = Path(docx_path)
    document = Document(str(docx_path))

    report = PatchReport()
    for edit in edits:
        find = edit.get("find", "")
        replace = edit.get("replace", "")
        if not find:
            continue
        changed = 0
        for paragraph in _iter_paragraphs(document):
            changed += _replace_in_paragraph(paragraph, find, replace)
        report.results.append(EditResult(find=find, replace=replace, occurrences=changed))

    if report.total_changes:
        document.save(str(docx_path))
    return report
