import json
from pathlib import Path

from agent_notes.constants import Hooks
from agent_notes.registries.cli_registry import load_registry
from agent_notes.services import installer


def claude_settings(backend):
    path = installer._session_hook_paths(backend, "global")[0]
    assert Path.home() in path.parents, f"refusing to touch {path}"
    return path


def test_session_hook_install_and_uninstall_for_brain(tmp_path):
    backend = load_registry().get("claude")
    settings = claude_settings(backend)
    brain = tmp_path / "brain"
    brain.mkdir()

    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(brain))
    data = json.loads(settings.read_text())
    assert Hooks.BRAIN_ALLOW in data["permissions"]["allow"]
    assert [h["command"] for e in data["hooks"]["UserPromptSubmit"] for h in e["hooks"]] == [Hooks.fail_open(Hooks.BRAIN_PROMPT)]
    assert [h["timeout"] for e in data["hooks"]["SessionEnd"] for h in e["hooks"]] == [30]
    assert "PreCompact" not in data["hooks"]

    installer._uninstall_session_hook(backend, "global", memory_backend="brain", memory_path=str(brain))
    after = json.loads(settings.read_text()) if settings.exists() else {}
    assert not after.get("hooks", {}).get("UserPromptSubmit")
    assert not after.get("hooks", {}).get("SessionEnd")
    assert Hooks.BRAIN_ALLOW not in after.get("permissions", {}).get("allow", [])
    assert f"Read(/{brain}/**)" in after["permissions"]["allow"]
    assert brain.is_dir()


def test_reinstall_with_another_backend_drops_the_brain_hooks(tmp_path):
    backend = load_registry().get("claude")
    settings = claude_settings(backend)
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(tmp_path))
    installer._install_session_hook(backend, "global", memory_backend="builtin", memory_path="")
    data = json.loads(settings.read_text())
    assert not data["hooks"].get("UserPromptSubmit")
    assert not data["hooks"].get("SessionEnd")
    assert Hooks.BRAIN_ALLOW not in data["permissions"]["allow"]
