import json

TOKEN_A = "zorblax-alpha-7731"
TOKEN_B = "quindle-beta-4096"


def seed(brain_env, repo, token):
    result = brain_env.cli("brain", "add", f"Decision {token}", "--type", "decision", "--body-file", "-",
                           stdin=f"shared widget rollout plan {token}", cwd=repo)
    assert result.returncode == 0, result.stderr


def hook_outputs(brain_env, repo, prompt):
    payload = json.dumps({"cwd": str(repo), "prompt": prompt, "source": "startup"})
    outputs = [brain_env.cli("hook", name, stdin=payload, cwd=repo) for name in ("brain-session-start", "brain-prompt")]
    assert [o.returncode for o in outputs] == [0, 0]
    return outputs


def test_no_note_crosses_projects_through_either_hook(brain_env, make_repo, tmp_path):
    repo_a = brain_env.repo
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    seed(brain_env, repo_a, TOKEN_A)
    seed(brain_env, repo_b, TOKEN_B)

    for repo, mine, theirs in ((repo_a, TOKEN_A, TOKEN_B), (repo_b, TOKEN_B, TOKEN_A)):
        start, prompt = hook_outputs(brain_env, repo, "widget rollout plan")
        assert mine in start.stdout and mine in prompt.stdout
        for out in (start, prompt):
            assert theirs not in out.stdout + out.stderr
        asking_for_theirs = hook_outputs(brain_env, repo, f"what is {theirs}")
        assert all(theirs not in o.stdout + o.stderr for o in asking_for_theirs)


def test_search_stays_in_project_unless_asked(brain_env, make_repo, tmp_path):
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    seed(brain_env, brain_env.repo, TOKEN_A)
    seed(brain_env, repo_b, TOKEN_B)
    here = brain_env.cli("brain", "search", "widget rollout")
    assert TOKEN_A in here.stdout and TOKEN_B not in here.stdout
    everywhere = brain_env.cli("brain", "search", "widget rollout", "--all-projects")
    assert TOKEN_A in everywhere.stdout and TOKEN_B in everywhere.stdout


def test_private_notes_are_never_injected_or_crossed(brain_env, make_repo, tmp_path):
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    brain_env.cli("brain", "add", "Private thing", "--scope", "private", "--body-file", "-", stdin=f"widget rollout {TOKEN_A}")
    start, prompt = hook_outputs(brain_env, brain_env.repo, "widget rollout")
    assert TOKEN_A not in start.stdout + prompt.stdout
    assert TOKEN_A in brain_env.cli("brain", "search", "widget", "--scope", "private").stdout
    other = brain_env.cli("brain", "search", "widget", "--scope", "private", "--all-projects", cwd=repo_b)
    assert TOKEN_A not in other.stdout


def test_global_notes_reach_every_project(brain_env, make_repo, tmp_path):
    repo_b = make_repo(tmp_path / "repo-b", "git@github.com:other/beta.git")
    brain_env.cli("brain", "add", "Shared convention", "--scope", "global", "--body-file", "-", stdin="always write the changelog first")
    start, _ = hook_outputs(brain_env, repo_b, "changelog")
    assert "Shared convention" not in start.stdout  # an agent's global note waits in Review/
    held = next((brain_env.root / "Review").glob("*.md"))
    held.rename(brain_env.root / "_global" / held.name)  # what a person does to approve it
    brain_env.cli("brain", "reindex")
    start, _ = hook_outputs(brain_env, repo_b, "changelog")
    assert "Shared convention" in start.stdout
