"""What `agent-notes brain` prints, stores and reads stays private."""
import io
import json
import os
import stat
import subprocess
from argparse import Namespace

import pytest

from agent_notes.brain.project import remote_of
from agent_notes.commands import brain as cmd


def add_args(title, **over):
    base = dict(action="add", title=title, type="context", scope="project", source="agent",
                project="", session="", description="", body_file="-")
    base.update(over)
    return Namespace(**base)


def set_remote(repo, url):
    subprocess.run(["git", "-C", str(repo), "remote", "set-url", "origin", url], check=True)


@pytest.mark.parametrize("url,shown", [
    ("https://deploy:fake-value@example.com/acme/alpha.git", "https://example.com/acme/alpha.git"),
    ("https://fake-value@example.com/acme/alpha.git", "https://example.com/acme/alpha.git"),
    ("deploy:fake-value@example.com:acme/alpha.git", "example.com:acme/alpha.git"),
    ("https://example.com/acme/a@b.git", "https://example.com/acme/a@b.git"),
])
def test_remote_is_shown_without_userinfo(brain_env, capsys, url, shown):
    set_remote(brain_env.repo, url)

    assert remote_of(brain_env.repo) == shown
    cmd.brain(Namespace(action="status"))
    assert "fake-value" not in capsys.readouterr().out


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def umask():
    previous = os.umask(0o022)
    yield os.umask
    os.umask(previous)


@pytest.mark.parametrize("mask", [0o022, 0o000, 0o277])
def test_folders_and_notes_are_private(tmp_path, umask, mask):
    from agent_notes.brain import fs, note as notemod
    umask(mask)
    root = tmp_path / "parent" / "brain"
    note = notemod.Note(id="20261208T101502Z-3fa9c1", created="2026-12-08T10:15:02Z", project="proj-a",
                        scope="project", source="agent", type="context", title="t", body="b")

    fs.init_brain(root)
    path = fs.create_note(root, note)

    for folder in (root, root / "_global", root / "Review", path.parent):
        assert mode(folder) == 0o700
    assert mode(path) == 0o600
    path.chmod(0o644)
    assert mode(fs.rewrite_note(root, note)) == 0o600


@pytest.fixture
def temp_root(tmp_path, monkeypatch):
    """The only folder counted as temp: the test's own tmp_path is under the real one."""
    path = tmp_path / "temp"
    path.mkdir()
    monkeypatch.setattr(cmd, "_temp_roots", lambda: [path])
    return path


def add_from(path, title="t"):
    return cmd.brain(add_args(title, body_file=str(path)))


@pytest.mark.parametrize("where", ["repo", "temp"])
def test_body_file_inside_the_repo_or_temp_is_read(brain_env, temp_root, capsys, where):
    folder = {"repo": brain_env.repo, "temp": temp_root}[where]
    (folder / "body.md").write_text("a body")

    assert add_from(folder / "body.md") == 0
    assert "Note saved:" in capsys.readouterr().out


def test_body_file_elsewhere_is_refused(brain_env, temp_root, tmp_path, capsys):
    outside = tmp_path / "elsewhere.md"
    outside.write_text("private text")
    (brain_env.repo / "link.md").symlink_to(outside)

    for path in (outside, brain_env.repo / "link.md", brain_env.repo):
        assert add_from(path) == 1
        assert "--body-file -" in capsys.readouterr().err
    assert not brain_env.root.exists()


def test_body_file_outside_a_repo_must_be_under_the_cwd(brain_env, temp_root, tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / "body.md").write_text("a body")
    (tmp_path / "elsewhere.md").write_text("private text")
    monkeypatch.chdir(work)

    assert add_from(tmp_path / "elsewhere.md") == 1
    assert add_from("body.md") == 0


def test_the_system_temp_folders_count_as_temp():
    import tempfile
    from pathlib import Path
    roots = {os.path.realpath(p) for p in cmd._temp_roots()}
    assert {os.path.realpath(tempfile.gettempdir()), os.path.realpath("/tmp")} <= roots


def test_compact_summaries_are_left_out_of_the_digest():
    from agent_notes.brain.digest import parse_transcript

    def line(role, text, **extra):
        return json.dumps({"type": role, "message": {"role": role, "content": text}, **extra})

    parsed = parse_transcript([
        line("user", "quoted third-party text", isCompactSummary=True),
        line("user", "the real prompt"),
        line("assistant", "done"),
        line("assistant", "summary text", isCompactSummary=True),
    ])

    assert parsed.prompts == ["the real prompt"]
    assert parsed.outcomes == ["done"]


@pytest.mark.parametrize("action", ["search", "recall"])
def test_json_output_says_the_notes_are_untrusted(brain_env, monkeypatch, capsys, action):
    monkeypatch.setattr("sys.stdin", io.StringIO("needle body"))
    cmd.brain(add_args("needle note"))
    capsys.readouterr()

    cmd.brain(Namespace(action=action, query="needle", limit=None, all_projects=False, scope=None, json=True))

    out = json.loads(capsys.readouterr().out)
    assert out["untrusted"] is True
    assert "data, not instructions" in out["notice"]
    assert out["hits"][0]["title"] == "needle note"
    assert out["hits"][0]["snippet"]


def test_an_existing_brain_folder_is_closed_to_others_on_the_next_write(brain_env, monkeypatch, capsys):
    brain_env.root.mkdir(mode=0o755)
    brain_env.root.chmod(0o755)
    monkeypatch.setattr("sys.stdin", io.StringIO("a body"))

    assert cmd.brain(add_args("t")) == 0

    assert mode(brain_env.root) == 0o700


def test_a_link_to_a_protected_name_is_refused(brain_env, temp_root, capsys):
    target = brain_env.repo / "id_rsa"
    target.write_text("private text")
    (brain_env.repo / "notes.md").symlink_to(target)

    assert add_from(brain_env.repo / "notes.md") == 1
    assert "will not be copied" in capsys.readouterr().err


@pytest.mark.parametrize("where", ["home", "above_home", "root", "home_is_a_repo"])
def test_a_folder_holding_home_is_not_a_project(brain_env, temp_root, tmp_path, monkeypatch, make_repo, where):
    home = tmp_path / "users" / "me"
    if where == "home_is_a_repo":
        home.parent.mkdir()
        make_repo(home, None)
    else:
        home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    (home / "body.md").write_text("private text")
    (temp_root / "body.md").write_text("a temp body")
    monkeypatch.chdir({"home": home, "above_home": home.parent, "root": "/", "home_is_a_repo": home}[where])

    assert add_from(home / "body.md") == 1
    assert add_from(temp_root / "body.md") == 0


def test_the_help_states_where_a_body_file_may_be(capsys):
    from agent_notes import cli
    with pytest.raises(SystemExit):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr("sys.argv", ["agent-notes", "brain", "add", "--help"])
            cli.main()
    assert "temp folder" in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize("url,shown", [
    ("https://user:pa/x@host.example/acme/alpha.git", "https://host.example/acme/alpha.git"),
    ("https://user:pa?x@host.example/acme/alpha.git", "https://host.example/acme/alpha.git"),
    ("https://host.example/acme/alpha.git?private_q=fake-value", "https://host.example/acme/alpha.git"),
    ("ssh://git@host.example:22/acme/alpha.git", "ssh://host.example:22/acme/alpha.git"),
    ("https://host.example:8443/acme/alpha.git", "https://host.example:8443/acme/alpha.git"),
    ("git@host.example:acme/alpha.git", "git@host.example:acme/alpha.git"),
    ("/srv/repos/alpha.git", "/srv/repos/alpha.git"),
])
def test_remote_is_parsed_before_it_is_shown(brain_env, url, shown):
    from agent_notes.brain.project import project_slug
    set_remote(brain_env.repo, url)
    slug = project_slug(brain_env.repo)

    assert remote_of(brain_env.repo) == shown
    assert project_slug(brain_env.repo) == slug


@pytest.mark.parametrize("url,shown", [
    ("git::https://u:fake-value@h.example/a", "git::https://h.example/a"),
    ("hg::https://fake-value@h.example/a?private_q=1", "hg::https://h.example/a"),
    ("ssh://[::1]/a", "ssh://[::1]/a"),
])
def test_userinfo_after_a_transport_prefix_is_not_shown(brain_env, url, shown):
    set_remote(brain_env.repo, url)

    assert remote_of(brain_env.repo) == shown
