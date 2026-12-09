"""The review quality gate: the scorer, the comparison and the synthetic cases."""

import importlib.machinery
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "dev" / "review-eval"
CASES = REPO / "tests" / "eval" / "review" / "cases"
SYNTHETIC = ["todo-auth-bypass", "todo-injection", "todo-hollow-test"]


def _load():
    loader = importlib.machinery.SourceFileLoader("review_eval", str(SCRIPT))
    spec = importlib.util.spec_from_loader("review_eval", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ev = _load()


def expected(case):
    return yaml.safe_load((CASES / case / "expected.yaml").read_text())


def finding_for(defect, **over):
    """A finding that matches `defect`: right file, a keyword in the claim."""
    base = {
        "claim": f"A problem about {defect['keywords'][0]} here",
        "file": defect["paths"][0],
        "line": 10,
        "verdict": "CONFIRMED",
        "evidenceBasis": "file-content",
        "severity": "major",
        "scope": "introduced",
        "kind": "defect",
        "probes": {"guard": "none", "reachability": "reachable", "remedy": "fix", "callers": "one", "scope": "diff"},
    }
    base.update(over)
    return base


def write(tmp_path, findings, name="findings.json"):
    path = tmp_path / name
    path.write_text(json.dumps({"codeReviewFindings": findings}))
    return str(path)


# ---------------------------------------------------------------------------------------------
# score


@pytest.mark.parametrize("case", ["brain-pre-fix", *SYNTHETIC])
def test_every_expected_defect_scores_full_recall(tmp_path, case):
    findings = [finding_for(d) for d in expected(case)["defects"]]
    result = ev.score(case, write(tmp_path, findings))
    assert result["missed"] == []
    assert result["totals"]["recall"] == 1.0
    assert result["found"] == [d["id"] for d in expected(case)["defects"]]


def test_removing_one_finding_puts_that_defect_in_missed(tmp_path):
    defects = expected("brain-pre-fix")["defects"]
    findings = [finding_for(d) for d in defects if d["id"] != "B4"]
    result = ev.score("brain-pre-fix", write(tmp_path, findings))
    assert result["missed"] == ["B4"]
    assert "B4" not in result["found"]
    assert result["totals"]["found"] == len(defects) - 1


def test_right_file_without_a_keyword_does_not_match(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    finding = finding_for(defect, claim="Handler could use a clearer name for its helper")
    result = ev.score("todo-auth-bypass", write(tmp_path, [finding]))
    assert result["missed"] == ["A1"]
    assert result["unmatched_findings"]["count"] == 1


def test_keyword_on_the_wrong_file_does_not_match(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    finding = finding_for(defect, file="todoapp/db.py")
    assert ev.score("todo-auth-bypass", write(tmp_path, [finding]))["missed"] == ["A1"]


def test_a_declined_finding_does_not_count(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    result = ev.score("todo-auth-bypass", write(tmp_path, [finding_for(defect, verdict="DECLINED")]))
    assert result["missed"] == ["A1"]


def test_reporting_a_decoy_counts_it(tmp_path):
    case = expected("todo-injection")
    clean = [finding_for(case["defects"][0])]
    assert ev.score("todo-injection", write(tmp_path, clean))["decoys_reported"] == []
    decoy = {
        "claim": "count_open_todos may be vulnerable to injection",
        "file": "todoapp/search.py",
        "verdict": "CONFIRMED",
        "severity": "major",
    }
    # The decoy claim mentions "injection", so it also matches the real defect: not a decoy then.
    both = ev.score("todo-injection", write(tmp_path, clean + [decoy]))
    assert both["decoys_reported"] == []
    decoy["claim"] = "count_open_todos builds its query unsafely"
    result = ev.score("todo-injection", write(tmp_path, clean + [decoy]))
    assert result["decoys_reported"] == ["X1"]
    assert result["totals"]["decoys_reported"] == 1


def test_run_and_read_evidence_are_told_apart(tmp_path):
    defects = expected("todo-hollow-test")["defects"]
    ran = finding_for(defects[0], probes={"guard": "none", "reachability": "I ran the test and it passed on the bug", "remedy": "x", "callers": "x", "scope": "x"})
    read = finding_for(defects[1])
    result = ev.score("todo-hollow-test", write(tmp_path, [ran, read]))
    assert result["found_with_run_evidence"] == ["P1"]
    assert result["found_with_read_evidence"] == ["P2"]


def test_accepts_the_engine_result_wrapper_and_a_bare_list(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    findings = [finding_for(defect)]
    wrapped = tmp_path / "result.json"
    wrapped.write_text(json.dumps({"synthesis": "x", "verify": {"codeReviewFindings": findings}}))
    bare = tmp_path / "bare.json"
    bare.write_text(json.dumps(findings))
    assert ev.score("todo-auth-bypass", str(wrapped))["found"] == ["A1"]
    assert ev.score("todo-auth-bypass", str(bare))["found"] == ["A1"]


def test_verdict_comes_from_the_report_when_given_else_is_derived(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    path = write(tmp_path, [finding_for(defect, severity="blocking")])
    assert ev.score("todo-auth-bypass", path)["verdict"] == "DO NOT MERGE"
    report = tmp_path / "report.md"
    report.write_text("# Review: x\n\n| **Verdict** | **FIX THEN MERGE** · why |\n")
    scored = ev.score("todo-auth-bypass", path, str(report))
    assert (scored["verdict"], scored["verdict_source"]) == ("FIX THEN MERGE", "report")


def test_the_cli_prints_json(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    path = write(tmp_path, [finding_for(defect)])
    out = subprocess.run([str(SCRIPT), "score", "todo-auth-bypass", path], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout)["found"] == ["A1"]


# ---------------------------------------------------------------------------------------------
# compare


def put_run(results, case, engine, n, findings):
    run = results / case / engine / str(n)
    run.mkdir(parents=True)
    (run / "findings.json").write_text(json.dumps({"codeReviewFindings": findings}))


def all_but(case, skip=()):
    return [finding_for(d) for d in expected(case)["defects"] if d["id"] not in skip]


def test_compare_fails_when_new_is_below_old_on_one_case(tmp_path):
    put_run(tmp_path, "todo-hollow-test", "old", 1, all_but("todo-hollow-test"))
    put_run(tmp_path, "todo-hollow-test", "new", 1, all_but("todo-hollow-test", skip={"P1", "P2"}))
    put_run(tmp_path, "todo-auth-bypass", "old", 1, all_but("todo-auth-bypass"))
    put_run(tmp_path, "todo-auth-bypass", "new", 1, all_but("todo-auth-bypass"))
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert "RESULT: FAIL" in text
    assert "todo-hollow-test: new recall 0/2 below old 2/2" in text


def test_compare_passes_when_equal_and_states_the_noise_rule(tmp_path):
    for case in SYNTHETIC:
        put_run(tmp_path, case, "old", 1, all_but(case))
        put_run(tmp_path, case, "new", 1, all_but(case))
    passed, text = ev.compare(str(tmp_path))
    assert passed
    assert "RESULT: PASS (3 case(s) compared)" in text
    assert "within noise" in text


def test_compare_uses_the_union_over_runs(tmp_path):
    case = "todo-hollow-test"
    put_run(tmp_path, case, "old", 1, all_but(case))
    put_run(tmp_path, case, "new", 1, all_but(case, skip={"P1"}))
    put_run(tmp_path, case, "new", 2, all_but(case, skip={"P2"}))
    passed, text = ev.compare(str(tmp_path))
    assert passed, text


def test_compare_fails_when_new_reports_more_decoys(tmp_path):
    case = "todo-injection"
    decoy = {"claim": "count_open_todos builds its query unsafely", "file": "todoapp/search.py", "verdict": "CONFIRMED"}
    put_run(tmp_path, case, "old", 1, all_but(case))
    put_run(tmp_path, case, "new", 1, all_but(case) + [decoy])
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert "new reports 1 decoy(s), old 0" in text


def test_compare_fails_with_nothing_to_compare(tmp_path):
    put_run(tmp_path, "todo-auth-bypass", "new", 1, all_but("todo-auth-bypass"))
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert "no case has runs of both engines" in text


# ---------------------------------------------------------------------------------------------
# materialise and the case files


def git(path, *args):
    return subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, check=True).stdout


@pytest.mark.parametrize("case", SYNTHETIC)
def test_synthetic_case_has_two_commits_and_the_planted_lines(tmp_path, case):
    dest = tmp_path / case
    info = ev.materialise(case, str(dest))
    assert git(dest, "rev-list", "--count", "HEAD").strip() == "2"
    assert info["base"] == git(dest, "rev-parse", "base").strip()
    assert info["head"] == git(dest, "rev-parse", "head").strip()
    plants = [d["planted"] for d in expected(case)["defects"]]
    plants += [d["planted"] for d in expected(case)["must_not_report"]]
    for plant in plants:
        assert plant["text"] in git(dest, "show", f"head:{plant['path']}"), plant
    for plant in [d["planted"] for d in expected(case)["defects"]]:
        shown = subprocess.run(["git", "show", f"base:{plant['path']}"], cwd=dest, capture_output=True, text=True)
        assert plant["text"] not in shown.stdout, plant


@pytest.mark.parametrize("case", SYNTHETIC)
def test_synthetic_head_compiles_and_the_diff_is_small(tmp_path, case):
    dest = tmp_path / case
    ev.materialise(case, str(dest))
    for source in dest.rglob("*.py"):
        compile(source.read_text(), str(source), "exec")
    total = sum(len(p.read_text().splitlines()) for p in dest.rglob("*.py"))
    assert 150 <= total <= 400


def test_synthetic_cases_are_invented(tmp_path):
    dest = tmp_path / "t"
    ev.materialise("todo-injection", str(dest))
    names = " ".join(p.name for p in dest.rglob("*"))
    assert "todoapp" in names


def test_brain_case_prints_its_refs_without_checking_out():
    if subprocess.run(["git", "cat-file", "-t", "ff625c1"], cwd=REPO, capture_output=True).returncode != 0:
        pytest.skip("ff625c1 is not in this clone")
    info = ev.materialise("brain-pre-fix", "/nonexistent/never-created", checkout=False)
    assert info["head"].startswith("ff625c1")
    assert info["base"] == git(REPO, "merge-base", "develop", "ff625c1").strip()


def test_every_case_has_both_files_and_unique_ids():
    for case in ["brain-pre-fix", *SYNTHETIC]:
        case_yaml = yaml.safe_load((CASES / case / "case.yaml").read_text())
        assert case_yaml["id"] == case
        exp = expected(case)
        ids = [d["id"] for d in exp["defects"]]
        assert ids and len(ids) == len(set(ids))
        for item in exp["defects"] + exp["must_not_report"]:
            assert item["paths"] and item["keywords"]
    for case in SYNTHETIC:
        assert expected(case)["must_not_report"], f"{case} lists no decoys"
