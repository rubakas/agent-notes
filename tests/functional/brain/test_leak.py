import json
import subprocess
import sys

TOKEN_A = "zorblax-alpha-7731"
TOKEN_B = "quindle-beta-4096"


def run(env, cwd, *args, stdin=""):
    return subprocess.run([sys.executable, "-m", "agent_notes", *args], input=stdin,
                          capture_output=True, text=True, env=env, cwd=cwd)


def seed(env, repo, token):
    result = run(env, repo, "brain", "add", f"Decision {token}", "--type", "decision",
                 "--body-file", "-", stdin=f"shared widget rollout plan {token}")
    assert result.returncode == 0, result.stderr


def hook_outputs(env, repo, prompt):
    payload = json.dumps({"cwd": str(repo), "prompt": prompt, "source": "startup"})
    outputs = [run(env, repo, "hook", name, stdin=payload) for name in ("brain-session-start", "brain-prompt")]
    assert [o.returncode for o in outputs] == [0, 0]
    return outputs


def test_no_note_crosses_projects_through_either_hook(brain_env, make_repo, tmp_path):
    repo_a = brain_env.repo
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    seed(brain_env.env, repo_a, TOKEN_A)
    seed(brain_env.env, repo_b, TOKEN_B)

    for repo, mine, theirs in ((repo_a, TOKEN_A, TOKEN_B), (repo_b, TOKEN_B, TOKEN_A)):
        start, prompt = hook_outputs(brain_env.env, repo, "widget rollout plan")
        assert mine in start.stdout and mine in prompt.stdout
        for out in (start, prompt):
            assert theirs not in out.stdout + out.stderr
        asking_for_theirs = hook_outputs(brain_env.env, repo, f"what is {theirs}")
        assert all(theirs not in o.stdout + o.stderr for o in asking_for_theirs)


def test_search_stays_in_project_unless_asked(brain_env, make_repo, tmp_path):
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    seed(brain_env.env, brain_env.repo, TOKEN_A)
    seed(brain_env.env, repo_b, TOKEN_B)
    here = run(brain_env.env, brain_env.repo, "brain", "search", "widget rollout")
    assert TOKEN_A in here.stdout and TOKEN_B not in here.stdout
    everywhere = run(brain_env.env, brain_env.repo, "brain", "search", "widget rollout", "--all-projects")
    assert TOKEN_A in everywhere.stdout and TOKEN_B in everywhere.stdout


def test_private_notes_are_never_injected_or_crossed(brain_env, make_repo, tmp_path):
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    run(brain_env.env, brain_env.repo, "brain", "add", "Private thing", "--scope", "private",
        "--body-file", "-", stdin=f"widget rollout {TOKEN_A}")
    start, prompt = hook_outputs(brain_env.env, brain_env.repo, "widget rollout")
    assert TOKEN_A not in start.stdout + prompt.stdout
    assert TOKEN_A in run(brain_env.env, brain_env.repo, "brain", "search", "widget", "--scope", "private").stdout
    other = run(brain_env.env, repo_b, "brain", "search", "widget", "--scope", "private", "--all-projects")
    assert TOKEN_A not in other.stdout


def test_global_notes_reach_every_project(brain_env, make_repo, tmp_path):
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    run(brain_env.env, brain_env.repo, "brain", "add", "Shared convention", "--scope", "global",
        "--body-file", "-", stdin="always write the changelog first")
    start, _ = hook_outputs(brain_env.env, repo_b, "changelog")
    assert "Shared convention" not in start.stdout  # an agent's global note waits in Review/
    held = next((brain_env.root / "Review").glob("*.md"))
    held.rename(brain_env.root / "_global" / held.name)  # what a person does to approve it
    run(brain_env.env, brain_env.repo, "brain", "reindex")
    start, _ = hook_outputs(brain_env.env, repo_b, "changelog")
    assert "Shared convention" in start.stdout
