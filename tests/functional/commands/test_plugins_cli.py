"""Hermetic CLI smoke-tests for `agent-notes plugins` and related `config` surfaces.

Isolation strategy
------------------
Every test sets XDG_CONFIG_HOME to pytest's per-test `tmp_path`, so the real
user config at ~/.config/agent-notes/config.yaml is never read or written.

No `agent-notes build` or `agent-notes install` calls are made — these tests
cover CONFIG and CLI OUTPUT only.
"""

from __future__ import annotations

import os
import stat
import sys
import yaml
from pathlib import Path


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _run(tmp_path: Path, *args: str):
    """Invoke the real agent-notes entry point via subprocess with XDG isolation.

    Returns a CompletedProcess with stdout and stderr as strings.
    """
    import subprocess

    env = {
        **os.environ,
        "XDG_CONFIG_HOME": str(tmp_path),
    }
    return subprocess.run(
        [sys.executable, "-m", "agent_notes", *args],
        env=env,
        capture_output=True,
        text=True,
    )


def _isolated_config_path(tmp_path: Path) -> Path:
    """Return the config.yaml path that the CLI will use under tmp_path."""
    return tmp_path / "agent-notes" / "config.yaml"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def _cost_report_line(result) -> str:
    return next((line for line in result.stdout.splitlines() if "cost-report" in line), "")


class TestPluginsReadOnly:
    """`plugins list` and `plugins info` on an empty config."""

    def test_list_shows_cost_report_off_with_no_default_annotation(self, tmp_path):
        result = _run(tmp_path, "plugins", "list")
        assert result.returncode == 0, f"stderr: {result.stderr}"
        line = _cost_report_line(result)
        assert line, "cost-report is not listed"
        assert "[off]" in line
        assert "(default:" not in line, "a plugin at its default state carries no annotation"

    def test_info_shows_the_manifest_fields(self, tmp_path):
        result = _run(tmp_path, "plugins", "info", "cost-report")
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "off" in result.stdout
        assert "cost_reporting" in result.stdout
        assert "Stop" in result.stdout
        assert "Bash(agent-notes cost-report)" in result.stdout


class TestPluginsEnableDisableRoundTrip:
    """`plugins enable` and `plugins disable` write enabled_plugins.cost-report in config.yaml
    and `plugins list` reads it back."""

    def test_enable_then_disable(self, tmp_path):
        cfg_path = _isolated_config_path(tmp_path)

        enabled = _run(tmp_path, "plugins", "enable", "cost-report")
        assert enabled.returncode == 0, f"stderr: {enabled.stderr}"
        assert cfg_path.exists(), "Config file was not created by enable"
        assert yaml.safe_load(cfg_path.read_text()).get("enabled_plugins", {}).get("cost-report") is True
        line = _cost_report_line(_run(tmp_path, "plugins", "list"))
        assert "[on]" in line
        assert "(default:" in line and "off" in line, "enabling flips away from the default (off)"

        disabled = _run(tmp_path, "plugins", "disable", "cost-report")
        assert disabled.returncode == 0, f"stderr: {disabled.stderr}"
        assert yaml.safe_load(cfg_path.read_text()).get("enabled_plugins", {}).get("cost-report") is False
        assert "[off]" in _cost_report_line(_run(tmp_path, "plugins", "list"))


class TestConfigSurfaceCoherence:
    """`config cost-report on/off` and `plugins list` agree on the same key."""

    def test_config_on_and_off_are_reflected_in_plugins_list(self, tmp_path):
        on = _run(tmp_path, "config", "cost-report", "on")
        assert on.returncode == 0, f"stderr: {on.stderr}"
        data = yaml.safe_load(_isolated_config_path(tmp_path).read_text())
        assert data.get("enabled_plugins", {}).get("cost-report") is True, \
            "config and plugins must write the same yaml key"
        assert "[on]" in _cost_report_line(_run(tmp_path, "plugins", "list"))

        off = _run(tmp_path, "config", "cost-report", "off")
        assert off.returncode == 0, f"stderr: {off.stderr}"
        assert "[off]" in _cost_report_line(_run(tmp_path, "plugins", "list"))


class TestPluginsEnableUnknown:
    """`plugins enable nonesuch` prints a friendly error naming the plugin, and changes nothing."""

    def test_unknown_plugin_is_named_and_the_config_is_not_written(self, tmp_path):
        result = _run(tmp_path, "plugins", "enable", "nonesuch")
        # The command prints a message and returns 0 (no sys.exit call in _set_enabled)
        assert result.returncode == 0
        assert "nonesuch" in result.stdout
        assert "cost-report" in result.stdout, "the known plugins are listed"
        out_lower = result.stdout.lower()
        assert "unknown" in out_lower or "not found" in out_lower or "known" in out_lower
        assert not _isolated_config_path(tmp_path).exists()


class TestPluginsHelp:
    """`plugins --help` shows the four subcommands as the metavar."""

    def test_help_shows_subcommand_choices(self, tmp_path):
        result = _run(tmp_path, "plugins", "--help")
        assert result.returncode == 0, f"stderr: {result.stderr}"
        # The subaction positional must show the choices, not just a blank positional
        assert "{list,enable,disable,info}" in result.stdout
