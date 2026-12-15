import json
from pathlib import Path

import pytest

from agent_notes.brain import index
from agent_notes.commands import doctor
from agent_notes.constants import Hooks
from agent_notes.memory.install import init_brain
from agent_notes.registries.cli_registry import load_registry
from agent_notes.services import installer, settings_writer

BRAIN_TYPES = {"missing_brain", "brain_index"}


def brain_issues(issues):
    return [i for i in issues if i.type in BRAIN_TYPES or "brain hooks" in i.message]


def run_check():
    issues = []
    doctor._check_session_hook("global", issues)
    return issues


@pytest.fixture
def healthy(brain_env):
    backend = load_registry().get("claude")
    settings = installer._session_hook_paths(backend, "global")[0]
    assert Path.home() in settings.parents
    init_brain(str(brain_env.root))
    installer._install_session_hook(backend, "global", memory_backend="brain",
                                    memory_path=str(brain_env.root))
    brain_env.settings = settings
    return brain_env


def test_healthy_brain_has_no_brain_issues(healthy):
    assert brain_issues(run_check()) == []


@pytest.mark.parametrize("event,command", [
    ("SessionStart", Hooks.BRAIN_SESSION_START),
    ("UserPromptSubmit", Hooks.BRAIN_PROMPT),
    ("SessionEnd", Hooks.BRAIN_SESSION_END),
])
def test_a_missing_hook_is_one_issue_naming_it(healthy, event, command):
    settings_writer.remove_hook(healthy.settings, event, Hooks.fail_open(command))
    found = brain_issues(run_check())
    assert len(found) == 1 and event in found[0].message


def test_all_hooks_missing_is_still_one_issue(healthy):
    for event, command in (("SessionStart", Hooks.BRAIN_SESSION_START),
                           ("UserPromptSubmit", Hooks.BRAIN_PROMPT),
                           ("SessionEnd", Hooks.BRAIN_SESSION_END)):
        settings_writer.remove_hook(healthy.settings, event, Hooks.fail_open(command))
    assert len(brain_issues(run_check())) == 1


def test_a_missing_folder_is_one_issue(healthy):
    import shutil
    shutil.rmtree(healthy.root)
    found = brain_issues(run_check())
    assert [i.type for i in found] == ["missing_brain"]


def test_a_missing_index_is_one_issue(healthy):
    index.index_path().unlink()
    found = brain_issues(run_check())
    assert [i.type for i in found] == ["brain_index"] and "reindex" in found[0].message


def test_drift_between_files_and_index_is_one_issue(healthy):
    from agent_notes.brain import fs, note as notemod
    fs.create_note(healthy.root, notemod.Note(
        id="20261208T101502Z-abcdef", created="2026-12-08T10:15:02Z", project=healthy.slug,
        scope="project", source="agent", type="context", title="by hand", body="x"))
    found = brain_issues(run_check())
    assert [i.type for i in found] == ["brain_index"] and "differs" in found[0].message


def test_unavailable_fts5_is_one_issue(healthy, monkeypatch):
    monkeypatch.setattr(index, "fts5_available", lambda: False)
    assert [i.type for i in brain_issues(run_check())] == ["brain_index"]


def test_other_backends_get_no_brain_checks(healthy):
    state_file = Path(healthy.env["XDG_CONFIG_HOME"]) / "agent-notes" / "state.json"
    state_file.write_text(json.dumps({"memory": {"backend": "builtin", "path": ""}}))
    healthy.root.rename(healthy.root.parent / "moved")
    assert brain_issues(run_check()) == []


def test_a_stray_markdown_file_is_not_an_issue(healthy):
    (healthy.root / healthy.slug).mkdir(exist_ok=True)
    (healthy.root / healthy.slug / "Welcome.md").write_text("an Obsidian welcome note")
    assert brain_issues(run_check()) == []


def test_a_relative_stored_path_is_one_brain_path_issue(healthy):
    from agent_notes.services.state_store import load_state
    state = load_state()
    state.memory.path = "relative/brain"
    issues = []
    doctor._check_brain(state, healthy.settings, issues, [])
    assert [i.type for i in issues] == ["brain_path"]


def test_a_wrong_hook_timeout_is_an_issue_and_reinstall_fixes_it(healthy):
    command = Hooks.fail_open(Hooks.BRAIN_SESSION_START)
    settings_writer.install_hook(healthy.settings, "SessionStart", command, timeout=99)
    assert settings_writer.hook_timeout(healthy.settings, "SessionStart", command) == 99
    assert any("timeout" in i.message for i in run_check())
    backend = load_registry().get("claude")
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(healthy.root))
    assert brain_issues(run_check()) == []


def test_old_write_and_edit_allow_entries_are_reported_and_removed(healthy):
    for tool in ("Write", "Edit"):
        settings_writer.install_allow_entry(healthy.settings, f"{tool}({healthy.root}/**)")
    assert any("no longer uses" in i.message for i in run_check())
    backend = load_registry().get("claude")
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(healthy.root))
    assert not settings_writer.has_allow_entry(healthy.settings, f"Write({healthy.root}/**)")
    assert not settings_writer.has_allow_entry(healthy.settings, f"Edit({healthy.root}/**)")


def test_a_single_slash_brain_read_entry_is_an_issue_and_reinstall_fixes_it(healthy):
    legacy = f"Read({healthy.root}/**)"
    settings_writer.install_allow_entry(healthy.settings, legacy)
    from agent_notes.services.state_store import load_state
    state = load_state()
    issues, fixes = [], []
    doctor._check_brain(state, healthy.settings, issues, fixes)
    found = [i for i in issues if "does not read as absolute" in i.message]
    assert len(found) == 1 and legacy in found[0].message
    assert [f.action for f in fixes] == ["_TRIGGER_INSTALL"]
    backend = load_registry().get("claude")
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(healthy.root))
    assert not settings_writer.has_allow_entry(healthy.settings, legacy)
    assert settings_writer.has_allow_entry(healthy.settings, f"Read(/{healthy.root}/**)")


def test_a_legacy_bare_brain_hook_is_an_issue_and_reinstall_rewrites_it(healthy):
    command = Hooks.fail_open(Hooks.BRAIN_PROMPT)
    settings_writer.remove_hook(healthy.settings, "UserPromptSubmit", command)
    settings_writer.install_hook(healthy.settings, "UserPromptSubmit", Hooks.BRAIN_PROMPT,
                                 timeout=Hooks.BRAIN_FAST_TIMEOUT)
    found = brain_issues(run_check())
    assert len(found) == 1 and "UserPromptSubmit" in found[0].message and "fail-open" in found[0].message
    backend = load_registry().get("claude")
    installer._install_session_hook(backend, "global", memory_backend="brain", memory_path=str(healthy.root))
    assert brain_issues(run_check()) == []
    assert not settings_writer.has_hook(healthy.settings, "UserPromptSubmit", Hooks.BRAIN_PROMPT)
