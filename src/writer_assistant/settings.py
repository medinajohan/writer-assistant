"""Persisted configuration with Poetry-style layering.

Resolution precedence for any setting (highest wins):

    1. an explicit CLI flag (e.g. --workspace)        [handled in cli.py]
    2. project-local config   ./wa.cfg
    3. user-global config     $XDG_CONFIG_HOME/writer-assistant/config.ini
    4. built-in defaults

Config is stored as INI (stdlib `configparser`) so it stays dependency-free on
Python 3.10, while `wa config <key> <value>` gives the same UX as `poetry config`.

Recognised keys (dotted `section.option`):

    workspace.mode          in-project | global
    workspace.global-path   directory used when mode == global
"""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path

from .config import DEFAULT_WORKSPACE
from .domain.errors import WriterAssistantError

LOCAL_CONFIG_NAME = "wa.cfg"
APP_DIR_NAME = "writer-assistant"


@dataclass(frozen=True)
class KeySpec:
    section: str
    option: str
    choices: tuple[str, ...] | None
    default: str


# Single source of truth for valid keys, their defaults and allowed values.
def _default_global_workspace() -> str:
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return str(root / APP_DIR_NAME)


KEY_SPECS: dict[str, KeySpec] = {
    "workspace.mode": KeySpec("workspace", "mode", ("in-project", "global"), "global"),
    "workspace.global-path": KeySpec("workspace", "global-path", None, _default_global_workspace()),
}


class ConfigKeyError(WriterAssistantError):
    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(
            f"Unknown config key '{key}'. Valid keys: {', '.join(sorted(KEY_SPECS))}"
        )


class ConfigValueError(WriterAssistantError):
    def __init__(self, key: str, value: str, choices: tuple[str, ...]) -> None:
        super().__init__(
            f"Invalid value '{value}' for '{key}'. Allowed: {', '.join(choices)}"
        )


def global_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_DIR_NAME / "config.ini"


def _read_ini(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    if path.is_file():
        parser.read(path, encoding="utf-8")
    return parser


def _spec(key: str) -> KeySpec:
    try:
        return KEY_SPECS[key]
    except KeyError:
        raise ConfigKeyError(key) from None


class Settings:
    """Layered view over the global and local INI files."""

    def __init__(self, global_path: Path, local_path: Path) -> None:
        self.global_path = global_path
        self.local_path = local_path
        self._global = _read_ini(global_path)
        self._local = _read_ini(local_path)

    @classmethod
    def load(cls, cwd: Path | None = None) -> "Settings":
        cwd = cwd or Path.cwd()
        return cls(global_config_path(), cwd / LOCAL_CONFIG_NAME)

    # -- reads ---------------------------------------------------------------

    def _raw(self, parser: configparser.ConfigParser, spec: KeySpec) -> str | None:
        if parser.has_option(spec.section, spec.option):
            return parser.get(spec.section, spec.option)
        return None

    def value_with_source(self, key: str) -> tuple[str, str]:
        """Return (effective value, source) where source is local/global/default."""
        spec = _spec(key)
        local = self._raw(self._local, spec)
        if local is not None:
            return local, "local"
        glob = self._raw(self._global, spec)
        if glob is not None:
            return glob, "global"
        return spec.default, "default"

    def get(self, key: str) -> str:
        return self.value_with_source(key)[0]

    def effective(self) -> dict[str, tuple[str, str]]:
        return {key: self.value_with_source(key) for key in KEY_SPECS}

    # -- writes --------------------------------------------------------------

    def set(self, key: str, value: str, *, local: bool) -> Path:
        spec = _spec(key)
        if spec.choices is not None and value not in spec.choices:
            raise ConfigValueError(key, value, spec.choices)

        parser = self._local if local else self._global
        path = self.local_path if local else self.global_path
        if not parser.has_section(spec.section):
            parser.add_section(spec.section)
        parser.set(spec.section, spec.option, value)
        self._write(parser, path)
        return path

    def unset(self, key: str, *, local: bool) -> Path:
        spec = _spec(key)
        parser = self._local if local else self._global
        path = self.local_path if local else self.global_path
        if parser.has_option(spec.section, spec.option):
            parser.remove_option(spec.section, spec.option)
            # Drop now-empty sections to keep the file tidy.
            if not parser.items(spec.section):
                parser.remove_section(spec.section)
        self._write(parser, path)
        return path

    @staticmethod
    def _write(parser: configparser.ConfigParser, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            parser.write(handle)

    # -- resolution ----------------------------------------------------------

    def resolve_workspace(self, cwd: Path, cli_override: str | None = None) -> Path:
        """Resolve the workspace directory following the precedence rules."""
        if cli_override is not None:
            return Path(cli_override).expanduser()

        mode = self.get("workspace.mode")
        if mode == "global":
            return Path(self.get("workspace.global-path")).expanduser()
        # in-project (default)
        return cwd / DEFAULT_WORKSPACE
