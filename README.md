# Writer Assistant

Edit Word (`.docx`) documents with **Claude** as a writing assistant, **without
losing formatting**. Claude reads the document and proposes precise text edits;
those edits are applied directly to the `.docx`, so fonts, sizes, alignment,
spacing and images stay intact.

```
.docx ──pandoc──▶ content.md (read-only view, so Claude understands the text)
Claude ─────────▶ edits.json (precise find/replace edits)
edits.json ─────▶ working.docx (patched in place, formatting preserved)
working.docx ───▶ exported .docx (a faithful copy)
```

The tool handles the plumbing (sessions, the readable view, applying edits,
validation); the writing decisions are made with Claude Code in-session — no API
key, no extra cost.

## Why this stack

- **Python ≥ 3.10.** The work is orchestrating tools and managing files/errors,
  not number crunching.
- **Direct `.docx` editing with `python-docx`.** Edits are applied as text
  patches on the real document, preserving formatting — instead of regenerating
  it from Markdown, which is lossy (it drops sizes, alignment, spacing, images).
- **Pandoc** produces the readable Markdown *view* of the document and handles
  non-docx export targets (pdf, html, odt, ...).

## Architecture

Hexagonal-lite, three concerns kept apart:

```
src/writer_assistant/
├── domain/       # entities, format rules, error types (no I/O)
│   ├── document.py
│   └── errors.py
├── conversion/   # the ONLY layer that talks to pandoc
│   ├── pandoc.py     # locate/validate binary, run process
│   └── converter.py  # to_markdown / from_markdown / convert
├── editing/      # workspace sessions + the edit contract
│   ├── session.py      # session files, edits.json/CHANGELOG state
│   ├── docx_patch.py   # format-preserving find/replace on the .docx (python-docx)
│   └── instructions.py # INSTRUCTIONS.md + the CLAUDE.md brief
├── ui.py         # console presentation (colors, TTY-aware)
└── cli.py        # argument parsing + command dispatch
```

## Requirements

- Python ≥ 3.10
- [pandoc](https://pandoc.org/installing.html) ≥ 2.0 on your `PATH`
- `python-docx` — installed automatically by the step below
- For `wa work`: the `claude` CLI (Claude Code) on your `PATH`
  (or set `WA_CLAUDE_BIN` to your Claude executable)

## Install

From the cloned repo root:

```bash
# editable installs need setuptools >= 64 (PEP 660); upgrade first to avoid errors
python3 -m pip install --upgrade pip setuptools

# installs the `wa` command and its dependency (python-docx)
python3 -m pip install -e .
```

Make sure pip's user bin directory (usually `~/.local/bin`) is on your `PATH`.
Then verify everything is wired up:

```bash
wa doctor    # checks pandoc and shows the active workspace
```

You can also run it without installing: `python3 -m writer_assistant --help`.

## Usage

Validate your environment:

```bash
wa doctor
```

The five-step flow from the spec:

```bash
# (1)(2) ingest a .docx; creates a session with an editable working.docx and a
#         readable content.md view
wa import report.docx

# (3) optionally note what you want, in plain language
wa edit report "Make the tone more formal and fix the company name"

# (4) open Claude Code in the session; it reads the document and writes
#     find/replace edits to edits.json. On exit you return to your directory.
wa work report

# (5) apply Claude's edits onto the real .docx (preserves formatting + images)
wa apply report

# (6) export — for docx this is a full-fidelity copy of the edited document
wa export report                    # -> report-edited.docx
wa export report --to pdf -o x.pdf  # other formats go through pandoc
```

### How editing works (and why it keeps formatting)

Editing does **not** regenerate the document from Markdown — that would drop
fonts, sizes, alignment, spacing and many images. Instead:

- `content.md` is a **read-only view** so Claude can read the whole document.
- Claude writes precise `{ "find": "...", "replace": "..." }` edits into
  `edits.json` (the `find` is exact plain text, no Markdown markup).
- `wa apply` patches the **real `.docx`** in place with `python-docx`, swapping
  only the matched text inside existing runs — fonts, sizes, alignment and every
  image stay byte-for-byte intact. It then refreshes the view and logs the change
  to `CHANGELOG.md`.
- `wa export` of a docx just **copies** the edited `working.docx`. Zero loss.

`wa work` launches the `claude` CLI (override with `WA_CLAUDE_BIN`); each session
ships a `CLAUDE.md` brief. **Claude never runs `wa` itself** — it writes
`edits.json` and suggests `wa apply` / `wa export`; you run them, so nothing is
applied or exported until you decide.

Best for targeted text changes (wording, tone, typos, names). Rewriting a whole
paragraph with mixed formatting collapses intra-paragraph styling; heavy
restructuring is better done in Word.

Helpers:

```bash
wa list                 # active sessions and pending instruction counts
wa status report        # session details + instruction log
wa archive report       # hide from `wa list` (keeps all files)
wa list --archived      # see archived sessions
wa restore report       # bring one back to the active list
wa delete report        # permanently delete — ONLY if archived (asks to confirm)
wa convert a.docx b.md  # one-shot raw conversion, no session
```

Archiving moves a session to `<workspace>/archived/` — nothing is deleted, so you
can always `wa restore` it. `wa delete` is the only destructive command: it works
**only on archived sessions** (archive first) and prompts for confirmation
(`-y` to skip).

## Commands

| Command | What it does |
|---------|--------------|
| `wa doctor` | Validate the pandoc install and show the active workspace |
| `wa import <file>` | Ingest a document → new session (`working.docx` + `content.md` view) |
| `wa edit <name> "..."` | Record a plain-language request in `INSTRUCTIONS.md` |
| `wa work <name>` | Open Claude Code in the session (Claude writes `edits.json`) |
| `wa apply <name>` | Apply `edits.json` to the `.docx`, preserving formatting/images |
| `wa status <name>` | Show session details and request state |
| `wa list [--archived]` | List active (or archived) sessions |
| `wa export <name> [--to fmt] [-o out]` | Export the edited document (docx = faithful copy) |
| `wa archive <name>` | Hide a session from `wa list` (keeps all files) |
| `wa restore <name>` | Bring an archived session back to the active list |
| `wa delete <name> [-y]` | Permanently delete — **only if archived**; confirms first |
| `wa convert <src> <dst>` | One-shot raw pandoc conversion (no session) |
| `wa config [...]` | Get/set configuration (workspace location, Poetry-style) |

Global: `--workspace <dir>` (per-run workspace override), `--version`.

## Error handling

Every failure is a typed error surfaced with a clear message and a non-zero
exit code:

- pandoc missing or too old → checked up-front (`wa doctor`, and before every
  conversion)
- a failed conversion reports the **stage**, exit code and pandoc's stderr
- unsupported extensions list the formats that *are* supported
- a conversion failure during `import` rolls back the half-created session

## Configuration (`wa config`)

Where sessions live is configurable, Poetry-style. Precedence, highest first:

1. `--workspace <dir>` flag (per-run override)
2. project-local config `./wa.cfg`
3. user-global config `$XDG_CONFIG_HOME/writer-assistant/config.ini`
4. default: **global** (`$XDG_DATA_HOME/writer-assistant`)

> The default is a single global workspace, so `wa import`/`wa export`/`wa work`
> reach the same sessions no matter which directory you run them from. Set
> `wa config --local workspace.mode in-project` in a project to keep its sessions
> in a local `./.wa` instead.

```bash
wa config --list                              # effective config + where each value comes from
wa config workspace.mode global               # use one shared workspace everywhere
wa config workspace.global-path ~/Documents/wa
wa config --local workspace.mode in-project   # but THIS project stays self-contained
wa config --unset workspace.mode
```

Keys:

| Key | Values | Meaning |
|-----|--------|---------|
| `workspace.mode` | `in-project` \| `global` | `.wa` next to your files, or one shared dir |
| `workspace.global-path` | a directory | where the global workspace lives |

Config is stored as INI (stdlib, no dependency); the `wa config` command gives
the Poetry-like UX without you ever editing the file by hand.

## Shell tab-completion (bash)

Completes subcommands, session names (live from your workspace) and file paths.
From the repo root, source the completion script using the repo's absolute path:

```bash
echo "source $(pwd)/completions/wa.bash" >> ~/.bashrc
source ~/.bashrc
```

Then:

```bash
wa <TAB>             # lists all subcommands
wa work <TAB>        # active session names
wa restore <TAB>     # archived session names
wa import <TAB>      # file paths
```

No extra dependency: the script asks `wa __complete` for candidates on each TAB.

## Development

```bash
pip install -e ".[dev]"
pytest                  # pandoc round-trip tests skip if pandoc is absent
```
