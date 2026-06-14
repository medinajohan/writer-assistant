"""Settings tests: precedence, set/unset, and workspace resolution."""

from pathlib import Path

import pytest

from writer_assistant.settings import (
    ConfigKeyError,
    ConfigValueError,
    Settings,
)


def _settings(tmp_path) -> Settings:
    return Settings(global_path=tmp_path / "global.ini", local_path=tmp_path / "wa.cfg")


def test_defaults(tmp_path):
    s = _settings(tmp_path)
    value, source = s.value_with_source("workspace.mode")
    assert value == "global"
    assert source == "default"


def test_set_global_then_local_overrides(tmp_path):
    s = _settings(tmp_path)
    s.set("workspace.mode", "global", local=False)
    assert s.value_with_source("workspace.mode") == ("global", "global")

    s.set("workspace.mode", "in-project", local=True)
    assert s.value_with_source("workspace.mode") == ("in-project", "local")

    s.unset("workspace.mode", local=True)
    assert s.value_with_source("workspace.mode") == ("global", "global")


def test_invalid_key_and_value(tmp_path):
    s = _settings(tmp_path)
    with pytest.raises(ConfigKeyError):
        s.get("workspace.nope")
    with pytest.raises(ConfigValueError):
        s.set("workspace.mode", "banana", local=False)


def test_resolve_workspace(tmp_path):
    s = _settings(tmp_path)
    cwd = tmp_path / "project"

    # CLI override always wins
    assert s.resolve_workspace(cwd, cli_override="/tmp/x") == Path("/tmp/x")

    # in-project mode uses ./.wa relative to cwd
    s.set("workspace.mode", "in-project", local=False)
    assert s.resolve_workspace(cwd) == cwd / ".wa"

    # global mode uses the configured global path
    s.set("workspace.mode", "global", local=False)
    s.set("workspace.global-path", str(tmp_path / "shared"), local=False)
    assert s.resolve_workspace(cwd) == tmp_path / "shared"


def test_persistence_across_loads(tmp_path):
    s1 = _settings(tmp_path)
    s1.set("workspace.global-path", "/data/wa", local=False)

    s2 = _settings(tmp_path)  # fresh read from disk
    assert s2.get("workspace.global-path") == "/data/wa"
