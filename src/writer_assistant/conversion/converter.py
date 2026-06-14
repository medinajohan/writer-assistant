"""High-level document conversion service.

`DocumentConverter` exposes the two operations the workflow needs:
  * `to_markdown`   : any input format  -> editable Markdown
  * `from_markdown` : edited Markdown   -> any output format

Both run pandoc with its working directory set to the folder that holds the
Markdown file. That keeps image links **relative to the document** (e.g.
`media/img.png`) instead of relative to wherever the user happened to run the
command, so pictures survive the round-trip no matter the workspace location.
"""

from __future__ import annotations

from pathlib import Path

from ..config import DEFAULT_MARKDOWN_FLAVOR
from ..domain.document import detect_input_format, detect_output_format
from ..domain.errors import SourceNotFoundError
from .pandoc import Pandoc

__all__ = ["DocumentConverter"]


def _arg_relative_to(path: Path, base: Path) -> str:
    """Render `path` relative to `base` when possible, else absolute.

    pandoc is invoked with cwd=`base`, so paths under it become clean relative
    arguments and anything outside falls back to an absolute path.
    """
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(Path(base).resolve()))
    except ValueError:
        return str(resolved)


class DocumentConverter:
    def __init__(self, pandoc: Pandoc | None = None, markdown_flavor: str = DEFAULT_MARKDOWN_FLAVOR) -> None:
        self.pandoc = pandoc or Pandoc()
        self.markdown_flavor = markdown_flavor

    # -- input -> markdown ---------------------------------------------------

    def to_markdown(
        self,
        source: Path,
        dest: Path,
        *,
        source_format: str | None = None,
        extract_media: bool = True,
    ) -> Path:
        """Convert `source` (docx/odt/...) into a Markdown file at `dest`.

        Images are extracted into `<dest dir>/media/` and referenced with
        portable `media/...` paths.
        """
        source = Path(source)
        dest = Path(dest)
        if not source.is_file():
            raise SourceNotFoundError(str(source))

        src_fmt = source_format or detect_input_format(source)
        base = dest.parent
        base.mkdir(parents=True, exist_ok=True)

        args = [
            "--from", src_fmt,
            "--to", self.markdown_flavor,
            "--wrap=none",  # one paragraph per line: cleaner diffs/edits
        ]
        if extract_media:
            # "." + cwd=base -> files land in base/media and the MD references
            # them as 'media/<file>' (portable, relative to the document).
            args += ["--extract-media", "."]
        args += ["--output", dest.name, _arg_relative_to(source, base)]

        self.pandoc.run(args, stage=f"{src_fmt} -> {self.markdown_flavor}", cwd=base)
        return dest

    # -- markdown -> output --------------------------------------------------

    def from_markdown(
        self,
        source: Path,
        dest: Path,
        *,
        target_format: str | None = None,
        reference_doc: Path | None = None,
    ) -> Path:
        """Convert a Markdown file `source` into `dest` (docx/pdf/html/...).

        Runs from the Markdown's own directory so its `media/...` image links
        resolve and the pictures are embedded into the output.
        """
        source = Path(source)
        dest = Path(dest)
        if not source.is_file():
            raise SourceNotFoundError(str(source))

        tgt_fmt = target_format or detect_output_format(dest)
        base = source.parent
        dest_abs = dest.resolve()
        dest_abs.parent.mkdir(parents=True, exist_ok=True)

        args = [
            "--from", self.markdown_flavor,
            "--to", tgt_fmt,
            "--standalone",  # emit a complete, openable document
        ]
        if reference_doc is not None and tgt_fmt == "docx":
            args += ["--reference-doc", _arg_relative_to(reference_doc, base)]
        args += ["--output", str(dest_abs), source.name]

        self.pandoc.run(args, stage=f"{self.markdown_flavor} -> {tgt_fmt}", cwd=base)
        return dest

    # -- generic one-shot ----------------------------------------------------

    def convert(
        self,
        source: Path,
        dest: Path,
        *,
        source_format: str | None = None,
        target_format: str | None = None,
        reference_doc: Path | None = None,
    ) -> Path:
        """Convert between any two pandoc-supported formats (no session/media)."""
        source = Path(source)
        dest = Path(dest)
        if not source.is_file():
            raise SourceNotFoundError(str(source))

        src_fmt = source_format or detect_input_format(source)
        tgt_fmt = target_format or detect_output_format(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

        args = ["--from", src_fmt, "--to", tgt_fmt, "--standalone"]
        if reference_doc is not None and tgt_fmt == "docx":
            args += ["--reference-doc", str(reference_doc)]
        args += ["--output", str(dest), str(source)]

        self.pandoc.run(args, stage=f"{src_fmt} -> {tgt_fmt}")
        return dest
