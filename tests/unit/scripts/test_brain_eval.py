import importlib.machinery
import importlib.util
from pathlib import Path

import pytest

from agent_notes.brain import fs, index, note as n

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "dev" / "brain-eval"


@pytest.fixture(scope="module")
def evaluator():
    loader = importlib.machinery.SourceFileLoader("brain_eval", str(SCRIPT))
    spec = importlib.util.spec_from_loader("brain_eval", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def add(root, title, body, project):
    created = "2026-12-08T10:15:02Z"
    note = n.Note(id=n.new_id(created), created=created, project=project, scope="project",
                  source="agent", type="decision", title=title, body=body)
    fs.create_note(root, note)


@pytest.fixture
def seeded(brain_env, tmp_path):
    add(brain_env.root, "Use FTS5 for search", "sqlite full text search was chosen for the demo", "proj-a")
    add(brain_env.root, "Pick the deploy tool", "kamal deploys the app to the server", "proj-a")
    add(brain_env.root, "Other project note", "sqlite full text search elsewhere", "proj-b")
    index.reindex(brain_env.root)
    return brain_env


def write_questions(tmp_path, entries):
    import yaml
    path = tmp_path / "questions.yaml"
    path.write_text(yaml.safe_dump(entries))
    return path


def test_hit_at_5_for_brain_and_baseline(evaluator, seeded, tmp_path, capsys):
    path = write_questions(tmp_path, [
        {"question": "which sqlite search did we choose", "project": "proj-a",
         "expect": "FTS5", "keywords": ["sqlite", "search"]},
        {"question": "how do we deploy", "project": "proj-a",
         "expect": "deploy tool", "keywords": ["kamal"]},
        {"question": "something never written down", "project": "proj-a",
         "expect": "Nonexistent", "keywords": ["zzz"]},
    ])
    assert evaluator.main(["--questions", str(path), "--brain", str(seeded.root)]) == 0
    out, err = capsys.readouterr()
    assert "brain hit@5:     0.67" in out
    assert "baseline hit@5:  0.67" in out
    assert "- something never written down" in out
    assert "needs at least 20" in err


def test_brain_search_is_project_scoped(evaluator, seeded, tmp_path):
    entry = {"question": "sqlite full text search elsewhere", "project": "proj-a",
             "expect": "Other project", "keywords": ["elsewhere"]}
    conn = index.connect()
    assert evaluator.brain_hit(conn, entry, 5) is False
    assert evaluator.baseline_hit(seeded.root, entry, 5) is True


def test_baseline_ranks_by_keywords_matched(evaluator, seeded):
    files = evaluator.baseline_files(seeded.root, ["sqlite", "search", "demo"], 5)
    assert evaluator.title_of(files[0]) == "Use FTS5 for search"


def test_empty_question_set_is_an_error(evaluator, seeded, tmp_path, capsys):
    path = write_questions(tmp_path, [])
    assert evaluator.main(["--questions", str(path), "--brain", str(seeded.root)]) == 1


def test_question_missing_a_field_is_refused(evaluator, tmp_path):
    path = write_questions(tmp_path, [{"question": "q", "project": "p"}])
    with pytest.raises(SystemExit):
        evaluator.load_questions(path)


def test_shipped_question_file_parses():
    import yaml
    path = SCRIPT.parents[2] / "tests" / "eval" / "brain" / "questions.yaml"
    assert isinstance(yaml.safe_load(path.read_text()), list)


def test_brain_and_baseline_scores_can_differ(evaluator, seeded, tmp_path, capsys):
    path = write_questions(tmp_path, [
        {"question": "which sqlite search did we choose", "project": "proj-a",
         "expect": "FTS5", "keywords": ["nomatchingkeyword"]},
        {"question": "how do we deploy", "project": "proj-a",
         "expect": "deploy tool", "keywords": ["kamal"]},
        {"question": "something never written down", "project": "proj-a",
         "expect": "Nonexistent", "keywords": ["zzz"]},
    ])
    assert evaluator.main(["--questions", str(path), "--brain", str(seeded.root)]) == 0
    out = capsys.readouterr().out
    assert "brain hit@5:     0.67" in out
    assert "baseline hit@5:  0.33" in out
