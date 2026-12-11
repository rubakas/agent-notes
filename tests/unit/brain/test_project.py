import re
import subprocess

from agent_notes.brain.project import MAX_SLUG, normalise_remote, project_slug, valid_slug


def make_repo(path, remote=None):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    if remote:
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
    return path


def test_remote_forms_normalise_to_same_slug():
    expected = "github.com--acme--widgets"
    assert normalise_remote("git@github.com:acme/widgets.git") == expected
    assert normalise_remote("https://github.com/acme/widgets.git") == expected
    assert normalise_remote("https://user:pw@GitHub.com/Acme/Widgets") == expected


def test_same_basename_different_remotes_differ(tmp_path):
    a = make_repo(tmp_path / "a" / "app", "git@github.com:acme/app.git")
    b = make_repo(tmp_path / "b" / "app", "git@github.com:other/app.git")
    assert project_slug(a) != project_slug(b)


def test_two_clones_of_one_remote_share_slug(tmp_path):
    remote = "git@github.com:acme/widgets.git"
    a = make_repo(tmp_path / "one" / "widgets", remote)
    b = make_repo(tmp_path / "two" / "renamed", remote)
    assert project_slug(a) == project_slug(b) == "github.com--acme--widgets"


def test_subdirectory_resolves_to_repo_root(tmp_path):
    repo = make_repo(tmp_path / "repo", "git@github.com:acme/widgets.git")
    sub = repo / "src" / "deep"
    sub.mkdir(parents=True)
    assert project_slug(sub) == project_slug(repo)


def test_no_git_gives_basename_and_hash(tmp_path):
    plain = tmp_path / "Scratch Tool"
    plain.mkdir()
    assert re.fullmatch(r"scratch-tool-[0-9a-f]{8}", project_slug(plain))


def test_repo_without_remote_uses_path_hash(tmp_path):
    a = make_repo(tmp_path / "a" / "tool")
    b = make_repo(tmp_path / "b" / "tool")
    slug_a, slug_b = project_slug(a), project_slug(b)
    assert re.fullmatch(r"tool-[0-9a-f]{8}", slug_a)
    assert slug_a != slug_b


def test_long_names_are_capped_and_stay_distinct(tmp_path):
    base = "git@example.com:" + "x" * 120
    a = make_repo(tmp_path / "a", base + "/one.git")
    b = make_repo(tmp_path / "b", base + "/two.git")
    assert len(project_slug(a)) <= MAX_SLUG
    assert len(project_slug(b)) <= MAX_SLUG
    assert project_slug(a) != project_slug(b)


def test_long_directory_name_without_remote_is_capped(tmp_path):
    plain = tmp_path / ("d" * 200)
    plain.mkdir()
    assert len(project_slug(plain)) <= MAX_SLUG


def test_remotes_that_differ_only_by_separator_do_not_collide():
    names = {normalise_remote(u) for u in (
        "git@h.com:a-b/c.git", "git@h.com:a/b-c.git", "git@h.com:a_b/c.git",
        "git@h.com:a--b/c.git", "git@h.com:a/b/c.git")}
    assert len(names) == 5


def test_dotdot_remote_falls_back_to_a_valid_slug(tmp_path, make_repo):
    repo = make_repo(tmp_path / "evil", "https://..")
    slug = project_slug(repo)
    assert valid_slug(slug) and slug.startswith("evil-")


def test_derived_slug_is_always_valid(tmp_path, make_repo):
    repo = make_repo(tmp_path / ".hidden", "git@github.com:acme/widgets.git")
    assert valid_slug(project_slug(repo))
    assert valid_slug(project_slug(make_repo(tmp_path / ".dot", None)))


def test_valid_slug_rejects_paths_and_reserved_names():
    for bad in ("", ".", "..", ".x", "../x", "a/b", "/abs", "_global", "Review", "review", "A", "x" * 81):
        assert not valid_slug(bad), bad
    for good in ("a", "github.com--acme--widgets", "x" * 80, "tool-3fa9c1d2"):
        assert valid_slug(good), good
