"""Command-line interface (presentation layer).

Commands map onto the documented workflow:

    wa doctor                 validate the pandoc installation
    wa import  <file.docx>    (1)(2) ingest + convert to editable Markdown
    wa edit    <name> "..."   (3)    record an edit instruction for Claude
    wa status  <name>                inspect a session
    wa list                          list sessions
    wa export  <name> --to docx (4)(5) apply done, reconvert to output format
    wa convert <src> <dst>           one-shot raw pandoc conversion (power use)

This module only parses arguments and renders output; all real work lives in
the conversion and editing layers.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, ui
from .config import Config
from .conversion import DocumentConverter, Pandoc
from .domain.document import detect_output_format, supported_output_extensions
from .domain.errors import ConversionError, WriterAssistantError
from .editing import SessionStore
from .settings import KEY_SPECS, Settings


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


# Public subcommands, in display order. Also feeds shell tab-completion.
PUBLIC_COMMANDS = ["doctor", "import", "edit", "work", "apply", "status", "list", "export", "archive", "restore", "delete", "convert", "config"]


def _build(config: Config) -> tuple[Pandoc, DocumentConverter, SessionStore]:
    pandoc = Pandoc(min_version=config.min_pandoc_version)
    converter = DocumentConverter(pandoc, markdown_flavor=config.markdown_flavor)
    store = SessionStore(config.workspace)
    return pandoc, converter, store


def _output_path_for(name: str, fmt_ext: str, explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    return Path(f"{name}-edited.{fmt_ext}")


# --------------------------------------------------------------------------
# command handlers
# --------------------------------------------------------------------------


def cmd_doctor(args: argparse.Namespace, config: Config) -> int:
    pandoc, _, _ = _build(config)
    info = pandoc.ensure_available()
    ui.success(f"pandoc {info.version_string} found at {ui.path(info.path)}")
    ui.info(f"Workspace: {ui.path(config.workspace.resolve())}")
    return 0


def cmd_import(args: argparse.Namespace, config: Config) -> int:
    pandoc, converter, store = _build(config)
    pandoc.ensure_available()  # fail early with a clear message

    source = Path(args.source)
    session = store.create(source, name=args.name)
    try:
        # working.docx is the editable copy that patches/exports use; original.docx
        # stays as an untouched backup. content.md is only a readable VIEW.
        shutil.copy2(session.original_path, session.working_path)
        converter.to_markdown(
            session.working_path,
            session.content_path,
            source_format=args.source_format,
        )
    except (ConversionError, WriterAssistantError):
        # Roll back the half-created session so the user can retry cleanly.
        shutil.rmtree(session.directory, ignore_errors=True)
        raise

    session.save()
    ui.success(f"Imported '{session.name}' -> {ui.path(session.content_path)}")
    ui.info("Next steps:")
    ui.hint(f"  1. (optional) note what you want changed:  wa edit {session.name} \"...\"")
    ui.hint(f"  2. Open Claude Code to edit:               wa work {session.name}")
    ui.hint(f"  3. Apply Claude's edits to the .docx:      wa apply {session.name}")
    ui.hint(f"  4. Export the result:                      wa export {session.name}")
    return 0


def cmd_work(args: argparse.Namespace, config: Config) -> int:
    """Launch Claude Code inside the session directory, then return.

    The child runs with cwd=session dir (where content.md, INSTRUCTIONS.md and
    CLAUDE.md live), so Claude has full context immediately. Our own working
    directory is untouched, so the user lands back where they started on exit.
    """
    _, _, store = _build(config)
    session = store.get(args.name)

    claude_bin = os.environ.get("WA_CLAUDE_BIN", "claude")
    ui.info(f"Opening Claude Code in {ui.path(session.directory)} — exit Claude to return.")
    try:
        result = subprocess.run([claude_bin], cwd=str(session.directory))
    except FileNotFoundError:
        raise WriterAssistantError(
            f"'{claude_bin}' not found on PATH. Install Claude Code, or set "
            "WA_CLAUDE_BIN to your Claude executable."
        ) from None
    return result.returncode


def cmd_edit(args: argparse.Namespace, config: Config) -> int:
    _, _, store = _build(config)
    session = store.get(args.name)
    session.add_instruction(args.instruction)
    session.save()

    pending, _ = session.counts()
    ui.success(f"Recorded request for '{session.name}' ({pending} pending).")
    ui.info("Apply it with Claude Code:")
    ui.hint(f"  wa work {session.name}")
    return 0


def cmd_apply(args: argparse.Namespace, config: Config) -> int:
    """Apply the find/replace edits Claude wrote to edits.json onto working.docx,
    preserving formatting and images, then refresh the content.md view."""
    pandoc, converter, store = _build(config)
    pandoc.ensure_available()
    session = store.get(args.name)

    if not session.working_path.is_file():
        raise WriterAssistantError(
            f"Session '{session.name}' has no {session.working_path.name}; re-import the source."
        )

    edits = session.load_edits()
    if not edits:
        ui.info(f"No edits in {session.edits_path.name} to apply. "
                "Have Claude write find/replace edits there first (wa work).")
        return 0

    from .editing.docx_patch import apply_edits

    report = apply_edits(session.working_path, edits)

    # Refresh the readable view from the freshly patched .docx.
    converter.to_markdown(session.working_path, session.content_path)

    # Record history; only log edits that actually changed something.
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    log_lines = [
        f"'{r.find}' -> '{r.replace}' ({r.occurrences}x)"
        for r in report.results if r.applied
    ]
    if log_lines:
        session.append_changelog(stamp, log_lines)
    session.clear_edits()

    ui.success(f"Applied {report.total_changes} change(s) to {ui.path(session.working_path)}")
    for r in report.results:
        if r.applied:
            ui.info(f"  ✓ '{r.find}' -> '{r.replace}' ({r.occurrences}x)")
    if report.not_found:
        ui.warn("Not found (left unchanged — check exact text in content.md):")
        for r in report.not_found:
            ui.hint(f"  ✗ '{r.find}'")
    ui.info(f"View refreshed. Export when ready: wa export {session.name}")
    return 0


def cmd_status(args: argparse.Namespace, config: Config) -> int:
    _, _, store = _build(config)
    session = store.get(args.name)

    pending, done = session.counts()
    ui.heading(f"Session: {session.name}")
    ui.info(f"Source:   {session.source_filename} ({session.source_format})")
    ui.info(f"Content:  {ui.path(session.content_path)}")
    ui.info(f"Updated:  {session.updated_at}")

    ui.heading(f"\nRequests ({pending} pending / {done} done)")
    lines = session.instruction_lines()
    if not lines:
        ui.hint("  none recorded yet — add one with: wa edit " + session.name + ' "..."')
    for line in lines:
        print(f"  {line}")
    return 0


def cmd_list(args: argparse.Namespace, config: Config) -> int:
    _, _, store = _build(config)
    sessions = store.list(archived=args.archived)
    if not sessions:
        if args.archived:
            ui.info("No archived sessions.")
        else:
            ui.info("No sessions yet. Start with: wa import <file.docx>")
        return 0
    if args.archived:
        ui.heading("Archived sessions (restore with: wa restore <name>)")
    ui.heading(f"{'NAME':<24} {'SOURCE':<14} {'PENDING':>7}  UPDATED")
    for session in sessions:
        print(
            f"{session.name:<24} {session.source_format:<14} "
            f"{session.pending_count:>7}  {session.updated_at}"
        )
    return 0


def cmd_archive(args: argparse.Namespace, config: Config) -> int:
    _, _, store = _build(config)
    store.archive(args.name)
    ui.success(f"Archived '{args.name}'. It's out of `wa list`; restore with: wa restore {args.name}")
    return 0


def cmd_restore(args: argparse.Namespace, config: Config) -> int:
    _, _, store = _build(config)
    store.restore(args.name)
    ui.success(f"Restored '{args.name}' to the active list.")
    return 0


def cmd_delete(args: argparse.Namespace, config: Config) -> int:
    _, _, store = _build(config)

    # Guard: only archived sessions are deletable (raises with guidance otherwise).
    if not store.is_archived(args.name):
        if store.exists(args.name):
            raise WriterAssistantError(
                f"'{args.name}' is active; archive it first (`wa archive {args.name}`). "
                "Only archived sessions can be deleted."
            )
        raise WriterAssistantError(f"No archived session named '{args.name}'. Run `wa list --archived`.")

    if not args.yes:
        ui.warn(f"This PERMANENTLY deletes the archived session '{args.name}' and all its files.")
        try:
            answer = input(f"Type '{args.name}' to confirm: ").strip()
        except EOFError:
            answer = ""
        if answer != args.name:
            ui.info("Cancelled — nothing deleted.")
            return 1

    store.delete(args.name)
    ui.success(f"Deleted archived session '{args.name}'.")
    return 0


def cmd_export(args: argparse.Namespace, config: Config) -> int:
    pandoc, converter, store = _build(config)
    session = store.get(args.name)

    if not session.working_path.is_file():
        raise WriterAssistantError(
            f"Session '{session.name}' has no {session.working_path.name}; re-import the source."
        )

    # Resolve target format: --to wins, else default docx.
    if args.to:
        fmt_ext = args.to.lstrip(".")
        target_format = detect_output_format(Path(f"x.{fmt_ext}"))
    else:
        fmt_ext = "docx"
        target_format = "docx"

    output = _output_path_for(session.name, fmt_ext, args.output)

    if target_format == "docx":
        # Full fidelity: the working .docx IS the edited document. Just copy it.
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(session.working_path, output)
    else:
        # Other formats (pdf/html/...): convert from the edited .docx via pandoc.
        pandoc.ensure_available()
        converter.convert(session.working_path, output, target_format=target_format)

    ui.success(f"Exported '{session.name}' -> {ui.path(output)} ({target_format})")

    if session.load_edits():
        ui.warn("edits.json still has unapplied edits — run `wa apply` first if you meant to include them.")
    return 0


def cmd_config(args: argparse.Namespace, config: Config) -> int:
    settings = Settings.load()

    if args.list:
        ui.heading("Effective configuration")
        for key, (value, source) in settings.effective().items():
            print(f"  {key:<22} = {value}  ({source})")
        ui.hint(f"\n  global: {settings.global_path}")
        ui.hint(f"  local:  {settings.local_path}")
        return 0

    if not args.key:
        raise WriterAssistantError(
            "Usage: wa config <key> [value] | --list | --unset <key>"
        )

    if args.unset:
        path = settings.unset(args.key, local=args.local)
        ui.success(f"Unset '{args.key}' in {ui.path(path)}")
        return 0

    if args.value is None:
        value, source = settings.value_with_source(args.key)
        print(value)
        ui.hint(f"({source})")
        return 0

    path = settings.set(args.key, args.value, local=args.local)
    scope = "local" if args.local else "global"
    ui.success(f"Set {args.key} = {args.value} ({scope}) in {ui.path(path)}")
    return 0


def cmd_complete(args: argparse.Namespace, config: Config) -> int:
    """Hidden helper that feeds shell tab-completion.

    Prints one candidate per line. Must stay silent on any error so a broken
    workspace never spams the user's prompt while they press TAB.
    """
    if args.kind == "commands":
        print("\n".join(PUBLIC_COMMANDS))
    elif args.kind == "config-keys":
        print("\n".join(KEY_SPECS))
    elif args.kind in ("sessions", "archived"):
        try:
            for session in SessionStore(config.workspace).list(archived=args.kind == "archived"):
                print(session.name)
        except Exception:  # noqa: BLE001 - completion must never raise
            pass
    return 0


def cmd_convert(args: argparse.Namespace, config: Config) -> int:
    pandoc, converter, _ = _build(config)
    pandoc.ensure_available()
    converter.convert(
        Path(args.source),
        Path(args.dest),
        source_format=args.source_format,
        target_format=args.target_format,
        reference_doc=Path(args.reference_doc) if args.reference_doc else None,
    )
    ui.success(f"Converted {ui.path(args.source)} -> {ui.path(args.dest)}")
    return 0


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wa",
        description="Edit Word documents with Claude via a pandoc round-trip.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--workspace",
        default=None,
        help="Override the sessions directory for this run "
        "(otherwise resolved from `wa config`, default: ./.wa)",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    p = sub.add_parser("doctor", help="Validate the pandoc installation")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("import", help="Ingest a document and convert it to editable Markdown")
    p.add_argument("source", help="Path to the input file (e.g. report.docx)")
    p.add_argument("--name", help="Session name (default: derived from filename)")
    p.add_argument("--from", dest="source_format", help="Override the pandoc input format")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("edit", help="Record an edit instruction for a session")
    p.add_argument("name", help="Session name")
    p.add_argument("instruction", help="What you want changed, in plain language")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("work", help="Open Claude Code in the session directory to plan edits")
    p.add_argument("name", help="Session name")
    p.set_defaults(func=cmd_work)

    p = sub.add_parser("apply", help="Apply edits.json to working.docx (preserves formatting/images)")
    p.add_argument("name", help="Session name")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("status", help="Show a session's details and instructions")
    p.add_argument("name", help="Session name")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("list", help="List sessions (use --archived for archived ones)")
    p.add_argument("--archived", action="store_true", help="List archived sessions instead")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("archive", help="Archive a session (hide it from `wa list`, keep its files)")
    p.add_argument("name", help="Session name")
    p.set_defaults(func=cmd_archive)

    p = sub.add_parser("restore", help="Restore an archived session to the active list")
    p.add_argument("name", help="Archived session name")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("delete", help="Permanently delete an archived session")
    p.add_argument("name", help="Archived session name")
    p.add_argument("-y", "--yes", action="store_true", help="Skip the confirmation prompt")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("export", help="Export the edited document (docx = full-fidelity copy)")
    p.add_argument("name", help="Session name")
    p.add_argument(
        "--to",
        help=f"Output format/extension (default: docx). Supported: {', '.join(supported_output_extensions())}",
    )
    p.add_argument("-o", "--output", help="Explicit output path")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("convert", help="One-shot raw pandoc conversion (no session)")
    p.add_argument("source", help="Source file")
    p.add_argument("dest", help="Destination file")
    p.add_argument("--from", dest="source_format", help="Override input format")
    p.add_argument("--to", dest="target_format", help="Override output format")
    p.add_argument("--reference-doc", help="docx style template (--reference-doc)")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("config", help="Get/set persisted configuration (workspace, ...)")
    p.add_argument("key", nargs="?", help="Config key, e.g. workspace.mode")
    p.add_argument("value", nargs="?", help="Value to set (omit to read the key)")
    p.add_argument("--local", action="store_true", help="Write to ./wa.cfg instead of the global config")
    p.add_argument("--list", action="store_true", help="List the effective configuration")
    p.add_argument("--unset", action="store_true", help="Remove a key")
    p.set_defaults(func=cmd_config)

    # Hidden: powers shell tab-completion (see completions/wa.bash). Omitting
    # `help` keeps it out of `wa --help` (a subparser is only listed if it has one).
    p = sub.add_parser("__complete")
    p.add_argument("kind", choices=["commands", "sessions", "archived", "config-keys"])
    p.set_defaults(func=cmd_complete)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        # Resolve the workspace: --workspace flag > config file > default (./.wa).
        workspace = Settings.load().resolve_workspace(Path.cwd(), cli_override=args.workspace)
        config = Config(workspace=workspace)
        return args.func(args, config)
    except WriterAssistantError as exc:
        ui.error(str(exc))
        return 1
    except KeyboardInterrupt:  # pragma: no cover
        ui.error("Interrupted.")
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
