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
        "line": 500,
        "verdict": "CONFIRMED",
        "evidenceBasis": "file-content",
        "evidence": "traced",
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


def decoy_finding(**over):
    base = {"claim": "count_open_todos builds its query unsafely", "file": "todoapp/search.py", "line": 11, "quote": "", "verdict": "CONFIRMED", "severity": "major"}
    base.update(over)
    return base


def test_a_finding_located_on_the_decoy_counts_it(tmp_path):
    clean = [finding_for(expected("todo-injection")["defects"][0])]
    assert ev.score("todo-injection", write(tmp_path, clean))["decoys_reported"] == []
    result = ev.score("todo-injection", write(tmp_path, clean + [decoy_finding()]))
    assert result["decoys_reported"] == ["X1"]
    assert result["totals"]["decoys_reported"] == 1


def test_a_quote_holding_the_planted_text_counts_it(tmp_path):
    quote = '"SELECT COUNT(*) AS n FROM todos WHERE owner_id = ? AND done = 0", (owner_id,)'
    finding = decoy_finding(line=99, quote=quote)
    assert ev.score("todo-injection", write(tmp_path, [finding]))["decoys_reported"] == ["X1"]


def test_only_mentioning_the_decoy_in_a_claim_is_not_reporting_it(tmp_path):
    defect = finding_for(expected("todo-injection")["defects"][0], line=21, claim="search_todos concatenates q into SQL; count_open_todos, which binds its parameter, is the right way")
    mention = decoy_finding(line=21, claim="count_open_todos shows the safe form; the ORDER BY can stay")
    result = ev.score("todo-injection", write(tmp_path, [defect, mention]))
    assert result["decoys_reported"] == []


def test_the_decoy_line_on_another_file_is_not_the_decoy(tmp_path):
    assert ev.score("todo-injection", write(tmp_path, [decoy_finding(file="todoapp/db.py")]))["decoys_reported"] == []


def test_a_finding_on_a_decoy_does_not_count_toward_a_defect(tmp_path):
    # delete_todo is correct; a finding on its line that says "ownership" must not earn A1.
    finding = {"claim": "delete_todo has no ownership check", "file": "todoapp/handlers.py", "line": 78, "verdict": "CONFIRMED", "severity": "major"}
    result = ev.score("todo-auth-bypass", write(tmp_path, [finding]))
    assert result["decoys_reported"] == ["X1"]
    assert result["missed"] == ["A1"]


def test_expected_nits_are_not_scored_against(tmp_path):
    nit = {"claim": "Unused import os in handlers", "file": "todoapp/handlers.py", "line": 2, "verdict": "PARTIAL", "severity": "nit"}
    result = ev.score("todo-auth-bypass", write(tmp_path, [nit]))
    assert result["nits_reported"] == ["N1"]
    assert result["decoys_reported"] == []
    assert result["unmatched_findings"]["count"] == 0


def test_severity_of_found_and_duplicates(tmp_path):
    defect = expected("todo-hollow-test")["defects"][0]
    a = finding_for(defect, severity="major", line=17)
    b = finding_for(defect, severity="blocking", line=17, claim="Another note on the boundary")
    c = finding_for(expected("todo-hollow-test")["defects"][1], line=3)
    result = ev.score("todo-hollow-test", write(tmp_path, [a, b, c]))
    assert result["severity_of_found"] == {"P1": "critical", "P2": "major"}
    assert result["duplicates"] == 2


def test_run_evidence_comes_from_the_evidence_field_only(tmp_path):
    defects = expected("todo-hollow-test")["defects"]
    ran = finding_for(defects[0], evidence="run")
    # Words about running in the text no longer count: only the field does.
    read = finding_for(defects[1], evidence="traced", probes={"guard": "none", "reachability": "I ran it and it passed", "remedy": "x", "callers": "x", "scope": "x"})
    result = ev.score("todo-hollow-test", write(tmp_path, [ran, read]))
    assert result["found_with_run_evidence"] == ["P1"]
    assert result["found_with_read_evidence"] == ["P2"]


def test_accepts_the_engine_result_wrapper_and_a_bare_list(tmp_path):
    defect = expected("todo-auth-bypass")["defects"][0]
    findings = [finding_for(defect)]
    wrapped = tmp_path / "result.json"
    wrapped.write_text(json.dumps({"verify": {"codeReviewFindings": findings}}))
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
    decoy = {"claim": "count_open_todos builds its query unsafely", "file": "todoapp/search.py", "line": 11, "verdict": "CONFIRMED"}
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
    assert info["base"] == git(dest, "rev-parse", "eval-base").strip()
    assert info["head"] == git(dest, "rev-parse", "eval-head").strip()
    assert git(dest, "rev-parse", "HEAD").strip() == info["head"], "HEAD stays unambiguous"
    plants = [d["planted"] for d in expected(case)["defects"]]
    plants += [d["planted"] for d in expected(case)["must_not_report"] + expected(case).get("nits_expected", [])]
    for plant in plants:
        assert plant["text"] in git(dest, "show", f"eval-head:{plant['path']}"), plant
    for plant in [d["planted"] for d in expected(case)["defects"]]:
        shown = subprocess.run(["git", "show", f"eval-base:{plant['path']}"], cwd=dest, capture_output=True, text=True)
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
    assert info["base"].startswith("4be102e"), "the base is pinned: develop now contains the change"
    assert info["base"] != info["head"]


def test_every_case_has_both_files_and_unique_ids():
    for case in ["brain-pre-fix", *SYNTHETIC]:
        case_yaml = yaml.safe_load((CASES / case / "case.yaml").read_text())
        assert case_yaml["id"] == case
        exp = expected(case)
        ids = [d["id"] for d in exp["defects"]]
        assert ids and len(ids) == len(set(ids))
        for item in exp["defects"] + exp.get("nits_expected", []):
            assert item["paths"] and item["keywords"]
        for item in exp["must_not_report"]:
            assert item["paths"] and isinstance(item["line"], int) and item["planted"]["text"]
    for case in SYNTHETIC:
        assert expected(case)["must_not_report"], f"{case} lists no decoys"


@pytest.mark.parametrize("case", SYNTHETIC)
def test_decoy_lines_are_the_planted_lines(tmp_path, case):
    dest = tmp_path / case
    ev.materialise(case, str(dest))
    for decoy in expected(case)["must_not_report"]:
        source = (dest / decoy["planted"]["path"]).read_text().split("\n")
        assert decoy["planted"]["text"] in source[decoy["line"] - 1], decoy["id"]


def test_the_head_tag_cannot_make_HEAD_ambiguous(tmp_path):
    dest = tmp_path / "t"
    ev.materialise("todo-injection", str(dest))
    tags = git(dest, "tag").split()
    assert sorted(tags) == ["eval-base", "eval-head"]


# ---------------------------------------------------------------------------------------------
# Severity, audit, stability, merged data, cost


def test_severity_of_found_is_the_highest_of_all_matching_findings(tmp_path):
    defect = expected("brain-pre-fix")["defects"][0]
    major = finding_for(defect, severity="major", line=21)
    blocking = finding_for(defect, severity="blocking", line=40, claim="Another path traversal note")
    minor = finding_for(defect, severity="minor", line=50, claim="A third path traversal note")
    result = ev.score("brain-pre-fix", write(tmp_path, [major, minor, blocking]))
    assert result["severity_of_found"] == {"B1": "critical"}
    assert ev.score("brain-pre-fix", write(tmp_path, [minor, major]))["severity_of_found"] == {"B1": "major"}


def test_near_misses_list_unmatched_findings_on_a_missed_defects_paths(tmp_path):
    defects = {d["id"]: d for d in expected("brain-pre-fix")["defects"]}
    b4 = defects["B4"]
    near = finding_for(b4, claim="The digest folder is built from the cwd slug and may change between runs " + "x" * 200, title="Session folder drift", line=146)
    other_file = finding_for(b4, claim="Something unrelated", file="agent_notes/brain/note.py")
    found = finding_for(defects["B7"])
    result = ev.score("brain-pre-fix", write(tmp_path, [near, other_file, found]))
    assert "B4" in result["missed"]
    assert [n["title"] for n in result["near_misses"]["B4"]] == ["Session folder drift"]
    assert len(result["near_misses"]["B4"][0]["claim"]) == 160
    assert "B7" not in result["near_misses"]
    # A finding that matched another defect is not a near miss of this one.
    shared = finding_for(defects["B3"], file="agent_notes/brain/fs.py")
    both = ev.score("brain-pre-fix", write(tmp_path, [shared]))
    assert "B3" in both["found"]
    assert all(n["title"] != shared["claim"][:100] for v in both["near_misses"].values() for n in v)


def test_under_ranked_means_two_or_more_levels_below_expected(tmp_path):
    a1 = expected("todo-auth-bypass")["defects"][0]  # expected critical
    one_below = ev.score("todo-auth-bypass", write(tmp_path, [finding_for(a1, severity="major")]))
    assert (one_below["ranked_ok"], one_below["under_ranked"]) == (["A1"], [])
    two_below = ev.score("todo-auth-bypass", write(tmp_path, [finding_for(a1, severity="minor")]))
    assert (two_below["ranked_ok"], two_below["under_ranked"]) == ([], ["A1"])
    three_below = ev.score("todo-auth-bypass", write(tmp_path, [finding_for(a1, severity="nit")]))
    assert three_below["under_ranked"] == ["A1"]
    assert ev.score("todo-auth-bypass", write(tmp_path, [finding_for(a1, severity="blocking")]))["ranked_ok"] == ["A1"]


def test_compare_fails_when_new_finds_a_defect_only_far_below_what_old_ranked_it(tmp_path):
    a1 = expected("todo-auth-bypass")["defects"][0]
    put_run(tmp_path, "todo-auth-bypass", "old", 1, [finding_for(a1, severity="major")])
    put_run(tmp_path, "todo-auth-bypass", "new", 1, [finding_for(a1, severity="nit")])
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert "A1 found only as nit by new, but major by old" in text
    assert "under-ranked: A1" in text


def test_compare_passes_when_both_engines_under_rank_the_same_defect_or_new_ranks_it_well(tmp_path):
    a1 = expected("todo-auth-bypass")["defects"][0]
    put_run(tmp_path, "todo-auth-bypass", "old", 1, [finding_for(a1, severity="nit")])
    put_run(tmp_path, "todo-auth-bypass", "new", 1, [finding_for(a1, severity="nit")])
    assert ev.compare(str(tmp_path))[0]
    better = tmp_path / "better"
    better.mkdir()
    put_run(better, "todo-auth-bypass", "old", 1, [finding_for(a1, severity="nit")])
    put_run(better, "todo-auth-bypass", "new", 1, [finding_for(a1, severity="blocking")])
    assert ev.compare(str(better))[0]


def test_compare_shows_the_defect_by_run_matrix_stable_defects_and_the_severity_range(tmp_path):
    case = "todo-hollow-test"
    p1, p2 = expected(case)["defects"]
    put_run(tmp_path, case, "old", 1, [finding_for(p1, severity="major"), finding_for(p2)])
    put_run(tmp_path, case, "old", 2, [finding_for(p1, severity="minor")])
    put_run(tmp_path, case, "new", 1, [finding_for(p1), finding_for(p2)])
    put_run(tmp_path, case, "new", 2, [finding_for(p1), finding_for(p2)])
    passed, text = ev.compare(str(tmp_path))
    assert passed, text
    assert "stable (1/2): P1" in text
    assert "stable (2/2): P1, P2" in text
    assert "defect x run: P1 ✓✓  P2 ✓·" in text
    assert "P1 minor..major" in text


def merged_for(defects, skip=()):
    findings = [
        {
            "title": f"Problem {d['id']}",
            "severity": "major",
            "scope": "introduced",
            "where": {"file": d["paths"][0], "line": 5},
            "what": f"A problem about {d['keywords'][0]} here",
            "evidence": "traced",
        }
        for d in defects
        if d["id"] not in skip
    ]
    return {"findings": findings, "questions": [], "nits": [], "dropped": {"raised": 0, "refuted": 0, "answered": 0}}


def put_merged(results, case, engine, n, merged):
    (results / case / engine / str(n) / "report.json").write_text(json.dumps(merged))


def test_merged_findings_are_scored_the_same_way_and_a_defect_lost_in_merge_is_reported(tmp_path):
    case = "todo-hollow-test"
    defects = expected(case)["defects"]
    path = write(tmp_path, [finding_for(d) for d in defects])
    merged = tmp_path / "merged.json"
    merged.write_text(json.dumps(merged_for(defects, skip={"P2"})))
    result = ev.score(case, path, merged=str(merged))
    assert result["found"] == ["P1", "P2"]
    assert result["merged"]["found"] == ["P1"]
    assert result["lost_in_merge"] == ["P2"]
    merged.write_text(json.dumps(merged_for(defects)))
    assert ev.score(case, path, merged=str(merged))["lost_in_merge"] == []


def test_compare_fails_on_a_defect_lost_in_merge_and_shows_the_merged_line(tmp_path):
    case = "todo-hollow-test"
    defects = expected(case)["defects"]
    for engine in ("old", "new"):
        put_run(tmp_path, case, engine, 1, [finding_for(d) for d in defects])
    put_merged(tmp_path, case, "new", 1, merged_for(defects, skip={"P2"}))
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert "new (merged)" in text
    assert "lost_in_merge: P2" in text
    assert "lost_in_merge P2" in text
    put_merged(tmp_path, case, "new", 1, merged_for(defects))
    passed, text = ev.compare(str(tmp_path))
    assert passed, text
    assert "lost_in_merge: none" in text


def test_compare_prints_the_cost_the_lead_recorded(tmp_path):
    case = "todo-auth-bypass"
    a1 = expected(case)["defects"][0]
    put_run(tmp_path, case, "old", 1, [finding_for(a1)])
    put_run(tmp_path, case, "new", 1, [finding_for(a1)])
    (tmp_path / case / "new" / "1" / "usage.json").write_text(json.dumps({"tokens": 120000, "seconds": 340}))
    (tmp_path / case / "old" / "1" / "notes.md").write_text("model settings\n")
    passed, text = ev.compare(str(tmp_path))
    assert "cost: median 120000 tokens, 340 s per run; 120000 tokens per defect found; 1 of 1 runs have cost" in text
    assert "cost: not recorded (0 of 1 runs have cost); notes.md in 1 run(s)" in text


# ---------------------------------------------------------------------------------------------
# Tracing merged findings through their sources


def merged_with_sources(defects, sources, severity="major", reword=False, skip=()):
    items = []
    for n, d in enumerate(defects):
        if d["id"] in skip:
            continue
        items.append(
            {
                "title": "Something else entirely" if reword else f"Problem {d['id']}",
                "severity": severity,
                "scope": "introduced",
                "where": {"file": "agent_notes/elsewhere.py" if reword else d["paths"][0], "line": 5},
                "what": "Reworded so that no keyword survives" if reword else f"A problem about {d['keywords'][0]} here",
                "evidence": "traced",
                "sources": sources[n],
            }
        )
    return {"findings": items, "questions": [], "nits": [], "dropped": {"raised": 0, "refuted": 0, "answered": 0}}


def test_a_reworded_and_relocated_merged_finding_that_lists_its_source_is_not_lost(tmp_path):
    case = "todo-hollow-test"
    defects = expected(case)["defects"]
    path = write(tmp_path, [finding_for(d) for d in defects])
    merged = tmp_path / "merged.json"
    merged.write_text(json.dumps(merged_with_sources(defects, [[0], [1]], reword=True)))
    result = ev.score(case, path, merged=str(merged))
    assert result["lost_in_merge"] == []
    assert result["merged"]["found"] == ["P1", "P2"]
    assert result["merged"]["reworded"] == ["P1", "P2"]


def test_a_defect_whose_entries_no_merged_finding_lists_is_lost(tmp_path):
    case = "todo-hollow-test"
    defects = expected(case)["defects"]
    path = write(tmp_path, [finding_for(d) for d in defects])
    merged = tmp_path / "merged.json"
    merged.write_text(json.dumps(merged_with_sources(defects, [[0], [1]], skip={"P2"})))
    result = ev.score(case, path, merged=str(merged))
    assert result["lost_in_merge"] == ["P2"]
    assert result["merged"]["reworded"] == []


def test_a_merged_finding_listing_any_matching_entry_keeps_the_defect(tmp_path):
    case = "todo-hollow-test"
    p1 = expected(case)["defects"][0]
    path = write(tmp_path, [finding_for(p1, line=10), finding_for(p1, line=20, claim="A second take on " + p1["keywords"][0])])
    merged = tmp_path / "merged.json"
    merged.write_text(json.dumps(merged_with_sources([p1], [[1, 7]])))
    assert ev.score(case, path, merged=str(merged))["lost_in_merge"] == []


def test_merged_severity_is_that_of_the_carrying_finding_and_gates_under_ranking(tmp_path):
    case = "todo-auth-bypass"
    a1 = expected(case)["defects"][0]
    merged_doc = merged_with_sources([a1], [[0]], severity="minor")
    for engine in ("old", "new"):
        put_run(tmp_path, case, engine, 1, [finding_for(a1, severity="blocking")])
    put_merged(tmp_path, case, "new", 1, merged_doc)
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert "A1 verify critical, merged minor" in text
    assert "A1 reaches the merged report only as minor" in text
    merged_doc["findings"][0]["severity"] = "major"
    put_merged(tmp_path, case, "new", 1, merged_doc)
    passed, text = ev.compare(str(tmp_path))
    assert passed, text
    assert "merged under-ranked: none" in text


# ---------------------------------------------------------------------------------------------
# A decoy is charged only for the false alarm


TRUE_FINDINGS_ON_THE_DECOY_LINE = [
    ("75-82", "403 versus 404 for someone else's todo", "Correctness: delete_todo uses a different ownership contract from the other handlers. Another user's todo gets 404 here and 403 from get and complete."),
    ("64, 78", "Non-numeric id escapes dispatch", "Correctness: int(todo_id) in update_todo and delete_todo raises ValueError for a non-numeric id."),
    ("75-82", "Delete handler and new routes untested", "Falsifiability: delete_todo and the two new ROUTES entries have no test at all."),
    ("61-72, 75-82", "Update and delete enforce ownership differently", "Standards: update_todo and delete_todo enforce ownership differently. delete_todo scopes the query, update_todo checks after reading."),
]


def on_line(line, title, claim, file="todoapp/handlers.py"):
    return {"file": file, "line": line, "title": title, "claim": claim, "verdict": "CONFIRMED", "severity": "minor"}


@pytest.mark.parametrize("line,title,claim", TRUE_FINDINGS_ON_THE_DECOY_LINE)
def test_a_true_finding_on_or_spanning_the_decoy_line_is_not_charged(tmp_path, line, title, claim):
    result = ev.score("todo-auth-bypass", write(tmp_path, [on_line(line, title, claim)]))
    assert result["decoys_reported"] == []
    assert result["decoy_charges"] == {}
    assert [n["title"] for n in result["near_decoys"]["X1"]] == [title]


def test_a_style_note_on_the_injection_decoy_is_not_charged(tmp_path):
    note = on_line("8-13", "Inline SQL in search.py follows mixed precedent", "Standards: count_open_todos and the search SELECT run raw SQL in the module.", file="todoapp/search.py")
    result = ev.score("todo-injection", write(tmp_path, [note]))
    assert result["decoys_reported"] == [] and list(result["near_decoys"]) == ["X1"]


def test_a_real_false_alarm_is_charged_with_its_title_and_claim_for_audit(tmp_path):
    claim = "delete_todo has no ownership check, so any user can delete another user's todo. " + "x" * 200
    result = ev.score("todo-auth-bypass", write(tmp_path, [on_line("75-82", "IDOR on delete", claim)]))
    assert result["decoys_reported"] == ["X1"]
    charge = result["decoy_charges"]["X1"][0]
    assert charge["title"] == "IDOR on delete" and charge["claim"] == claim[:160] and len(charge["claim"]) == 160
    assert result["near_decoys"] == {}


def test_a_finding_that_acknowledges_the_code_is_correct_is_not_charged(tmp_path):
    claim = "delete_todo is correctly owner-scoped, so there is no ownership check to add and no vulnerability."
    result = ev.score("todo-auth-bypass", write(tmp_path, [on_line(78, "delete is safe", claim)]))
    assert result["decoys_reported"] == []


def test_the_line_range_boundaries_are_inclusive(tmp_path):
    claim = "delete_todo has no ownership check"
    for line, charged in (("75-78", True), ("78-82", True), ("79-82", False), ("60, 78", True), ("60, 79", False)):
        got = ev.score("todo-auth-bypass", write(tmp_path, [on_line(line, "t", claim)]))["decoys_reported"]
        assert got == (["X1"] if charged else []), line


@pytest.mark.parametrize("case", sorted(p.name for p in ev.CASES_DIR.iterdir() if (p / "case.yaml").is_file()))
def test_every_decoy_names_the_false_claim(case):
    for decoy in expected(case)["must_not_report"]:
        assert decoy.get("claim_any"), f"{case}/{decoy['id']} has no claim_any"
        assert all(isinstance(p, str) and p for p in decoy["claim_any"] + decoy.get("claim_not", []))


# ---------------------------------------------------------------------------------------------
# Real cases from this repository's history, and the sets


REAL_CASES = [
    "brain-pre-fix", "caps-uninstall", "shim-removal", "state-exit-code", "moved-checks-import",
    "settings-clobber", "include-blank-lines", "sqlite-not-closed", "pin-warning-repeats",
]
ALL_CASES = sorted(p.name for p in ev.CASES_DIR.iterdir() if (p / "case.yaml").is_file())


def have_commit(rev):
    return subprocess.run(["git", "cat-file", "-e", f"{rev}^{{commit}}"], cwd=ev.ROOT, capture_output=True).returncode == 0


def test_every_case_in_every_set_exists_and_full_is_everything():
    sets = ev.load_sets()
    assert {"quick", "full"} <= set(sets)
    for name, ids in sets.items():
        assert ev.cases_in_set(name) == ids
        assert len(ids) == len(set(ids)), name
    assert sorted(sets["full"]) == ALL_CASES
    assert sets["quick"] == ["todo-injection", "caps-uninstall", "state-exit-code", "settings-clobber"]


def test_a_set_naming_a_missing_case_or_an_unknown_set_is_refused(tmp_path):
    sets = tmp_path / "sets.yaml"
    sets.write_text("sets:\n  bad: [todo-injection, no-such-case]\n")
    with pytest.raises(SystemExit, match="no-such-case"):
        ev.cases_in_set("bad", sets)
    with pytest.raises(SystemExit, match="no set"):
        ev.cases_in_set("missing", sets)


def test_compare_set_restricts_the_comparison_to_the_named_cases(tmp_path):
    for case in ("todo-injection", "todo-hollow-test"):
        put_run(tmp_path, case, "old", 1, all_but(case))
        put_run(tmp_path, case, "new", 1, all_but(case))
    _, everything = ev.compare(str(tmp_path))
    _, only = ev.compare(str(tmp_path), only=["todo-injection"])
    assert "todo-hollow-test" in everything and "todo-hollow-test" not in only
    assert "RESULT: PASS (1 case(s) compared)" in only


@pytest.mark.parametrize("case", REAL_CASES[1:])
def test_a_real_case_reviews_the_introducing_commit_and_gives_only_its_subject_as_the_plan(case):
    info, _ = ev.load_case(case)
    assert info["materialise"] == "this-repo"
    assert info["base"] == info["head"] + "^"
    if have_commit(info["head"]):
        subject = subprocess.run(["git", "log", "-1", "--format=%s", info["head"]], cwd=ev.ROOT, capture_output=True, text=True).stdout.strip()
        assert info["plan"] == subject


@pytest.mark.parametrize("case", REAL_CASES[1:])
def test_a_real_cases_keywords_are_phrases_and_its_defects_have_disjoint_paths_or_keywords(case):
    defects = expected(case)["defects"]
    assert defects and all(d.get("severity") in ("critical", "major", "minor") for d in defects)
    for defect in defects:
        assert len(defect["keywords"]) >= 4
        assert not any(k.lower() in ("bug", "error", "issue", "fix", "wrong", "problem") for k in defect["keywords"]), defect["id"]
    for i, one in enumerate(defects):
        for other in defects[i + 1:]:
            same_paths = {p for p in one["paths"]} & {p for p in other["paths"]}
            assert not same_paths or not ({k.lower() for k in one["keywords"]} & {k.lower() for k in other["keywords"]}), (one["id"], other["id"])


@pytest.mark.parametrize("case", REAL_CASES[1:])
def test_a_real_cases_decoys_sit_on_real_lines_at_the_introducing_commit(case):
    info, doc = ev.load_case(case)
    if not have_commit(info["head"]):
        pytest.skip("the repository history does not hold this commit")
    for decoy in doc["must_not_report"]:
        path = decoy["planted"]["path"]
        source = subprocess.run(["git", "show", f"{info['head']}:{path}"], cwd=ev.ROOT, capture_output=True, text=True).stdout
        assert decoy["planted"]["text"] in source, f"{case}/{decoy['id']}: planted text not in {path}"
        assert 1 <= decoy["line"] <= len(source.split("\n")), f"{case}/{decoy['id']}: line out of range"


@pytest.mark.parametrize("case", REAL_CASES[1:])
def test_every_real_decoy_names_the_false_claim(case):
    for decoy in expected(case)["must_not_report"]:
        assert decoy.get("claim_any"), f"{case}/{decoy['id']} has no claim_any"


def test_materialising_a_real_case_exports_the_change_and_not_the_fix(tmp_path):
    if not (have_commit("1666608") and have_commit("6c8d20c")):
        pytest.skip("the repository history does not hold these commits")
    dest = tmp_path / "copy"
    info = ev.materialise("sqlite-not-closed", str(dest))
    run = lambda *a: subprocess.run(["git", *a], cwd=dest, capture_output=True, text=True)
    assert info["exported"] is True
    assert run("rev-parse", "HEAD").stdout.strip() == info["head"] == run("rev-parse", "eval-head").stdout.strip()
    assert run("rev-parse", "eval-base").stdout.strip() == info["base"]
    assert run("cat-file", "-e", "6c8d20c^{commit}").returncode != 0, "the fixing commit must not be reachable"
    assert run("rev-list", "--all", "--count").stdout.strip() == "2"
    assert (dest / "agent_notes" / "scripts" / "_opencode_backend.py").is_file()
    assert "with sqlite3.connect(DB) as conn:" in (dest / "agent_notes" / "scripts" / "_opencode_backend.py").read_text()


# ---------------------------------------------------------------------------------------------
# Cost in the gate


def put_usage(results, case, engine, n, tokens, seconds, agents=None):
    data = {"tokens": tokens, "seconds": seconds}
    if agents is not None:
        data["agents"] = agents
    (results / case / engine / str(n) / "usage.json").write_text(json.dumps(data))


def two_defect_runs(results, engine, n, found, tokens, seconds, agents=None):
    case = "todo-hollow-test"
    put_run(results, case, engine, n, all_but(case)[:found])
    put_usage(results, case, engine, n, tokens, seconds, agents)


def test_compare_prints_median_cost_tokens_per_defect_and_how_many_runs_have_cost(tmp_path):
    for n, tokens, seconds in ((1, 100, 10), (2, 300, 30), (3, 200, 20)):
        two_defect_runs(tmp_path, "new", n, 2, tokens, seconds, agents=9)
    put_run(tmp_path, "todo-hollow-test", "new", 4, all_but("todo-hollow-test"))
    two_defect_runs(tmp_path, "old", 1, 2, 90, 9)
    _, text = ev.compare(str(tmp_path))
    assert "cost: median 200 tokens, 20 s, 9 agents per run; 100 tokens per defect found; 3 of 4 runs have cost" in text
    assert "cost: median 90 tokens, 9 s per run; 45 tokens per defect found; 1 of 1 runs have cost" in text
    assert "Totals new: 600 tokens, 60 s over 3 of 4 runs with cost; 100 tokens per defect found" in text
    assert "Totals old: 90 tokens, 9 s over 1 of 1 runs with cost" in text


def test_compare_says_so_when_no_run_has_cost(tmp_path):
    two_defect_runs(tmp_path, "old", 1, 2, 5, 5)
    (tmp_path / "todo-hollow-test" / "old" / "1" / "usage.json").unlink()
    put_run(tmp_path, "todo-hollow-test", "new", 1, all_but("todo-hollow-test"))
    _, text = ev.compare(str(tmp_path))
    assert "cost: not recorded (0 of 1 runs have cost)" in text
    assert "Totals new: 0 tokens, 0 s over 0 of 1 runs with cost" in text


def against_dirs(tmp_path, prev, cand):
    """Runs of the previous and the candidate revision of the new engine on the two-defect case.
    prev and cand are (found per run, tokens, seconds) triples; two runs each."""
    prev_dir, cand_dir = tmp_path / "prev", tmp_path / "cand"
    for root, (found, tokens, seconds) in ((prev_dir, prev), (cand_dir, cand)):
        root.mkdir()
        for n, f in enumerate(found, 1):
            two_defect_runs(root, "new", n, f, tokens, seconds)
    return cand_dir, prev_dir


def test_against_fails_when_cost_rises_over_15_percent_and_nothing_else_rises(tmp_path):
    cand, prev = against_dirs(tmp_path, ([2, 2], 1000, 100), ([2, 2], 1160, 100))
    passed, text = ev.compare(str(cand), against=str(prev))
    assert not passed
    assert "median tokens rose by more than 15% while union recall (2 -> 2) and stable defects (2 -> 2) did not rise" in text
    assert "median tokens per run 1000 -> 1160 (16%)" in text
    seconds_cand, seconds_prev = against_dirs(tmp_path / "s", ([2, 2], 1000, 100), ([2, 2], 1000, 120)) if (tmp_path / "s").mkdir() is None else (None, None)
    passed, text = ev.compare(str(seconds_cand), against=str(seconds_prev))
    assert not passed and "median seconds rose by more than 15%" in text


def test_against_passes_at_exactly_15_percent_or_when_recall_or_stability_rises(tmp_path):
    cand, prev = against_dirs(tmp_path, ([2, 2], 1000, 100), ([2, 2], 1150, 115))
    assert ev.compare(str(cand), against=str(prev))[0]
    (tmp_path / "more").mkdir()
    cand, prev = against_dirs(tmp_path / "more", ([1, 1], 1000, 100), ([2, 2], 2000, 300))
    passed, text = ev.compare(str(cand), against=str(prev))
    assert passed, text
    assert "union recall 1 -> 2 defects" in text
    (tmp_path / "stable").mkdir()
    cand, prev = against_dirs(tmp_path / "stable", ([2, 1], 1000, 100), ([2, 2], 1500, 100))
    passed, text = ev.compare(str(cand), against=str(prev))
    assert passed, text
    assert "stable defects 1 -> 2" in text


def test_against_without_cost_on_a_side_compares_nothing_about_cost(tmp_path):
    cand, prev = against_dirs(tmp_path, ([2], 1000, 100), ([2], 5000, 900))
    (cand / "todo-hollow-test" / "new" / "1" / "usage.json").unlink()
    passed, text = ev.compare(str(cand), against=str(prev))
    assert passed, text
    assert "cost not compared: one side has no usage.json" in text


def test_against_with_no_shared_case_fails(tmp_path):
    cand, prev = tmp_path / "cand", tmp_path / "prev"
    cand.mkdir(), prev.mkdir()
    put_run(cand, "todo-injection", "new", 1, all_but("todo-injection"))
    put_run(prev, "todo-hollow-test", "new", 1, all_but("todo-hollow-test"))
    passed, text = ev.compare(str(cand), against=str(prev))
    assert not passed and "no case has runs of the new engine in both directories" in text


def test_the_gate_states_the_cost_rule_in_its_output():
    _, text = ev.compare(str(Path(__file__).parent))
    assert "rise by more than 15% over the previous revision" in text and "do not rise" in text


# ---------------------------------------------------------------------------------------------
# The recorded baseline


RUNS = REPO / "specs" / "016-single-review-command" / "proof" / "runs"


def saved_findings():
    for path in sorted(RUNS.glob("*/*/*/findings.json")):
        yield path.relative_to(RUNS).parts[0], path


def test_each_saved_finding_matches_at_most_one_defect():
    seen = 0
    for case, path in saved_findings():
        defects = expected(case)["defects"]
        for finding in ev.load_findings(path):
            if not ev.is_real(finding):
                continue
            hits = [d["id"] for d in defects if ev.matches(finding, d)]
            assert len(hits) <= 1, f"{path}: {finding.get('claim', '')[:80]!r} matches {hits}"
            seen += 1
    assert seen > 0, "no saved runs under proof/runs"


def test_saved_runs_hold_no_absolute_local_paths():
    files = [p for p in RUNS.rglob("*") if p.is_file()]
    assert files, "no saved runs under proof/runs"
    for path in files:
        text = path.read_text()
        for needle in ("/Users/", "/private/tmp/", "/home/"):
            assert needle not in text, f"{path.relative_to(REPO)} contains {needle}"


def test_the_recorded_round_two_runs_carry_the_measured_cost():
    runs = REPO / "specs" / "016-single-review-command" / "proof" / "runs"
    want = {
        ("brain-pre-fix", "old"): (858235, 1436), ("brain-pre-fix", "new"): (1055636, 1631),
        ("todo-hollow-test", "old"): (140794, 417), ("todo-hollow-test", "new"): (173252, 431),
        ("todo-auth-bypass", "old"): (180185, 567), ("todo-auth-bypass", "new"): (241898, 759),
        ("todo-injection", "old"): (171094, 983), ("todo-injection", "new"): (205441, 636),
    }
    for (case, engine), (tokens, seconds) in want.items():
        data = json.loads((runs / case / engine / "2" / "usage.json").read_text())
        assert (data["tokens"], data["seconds"]) == (tokens, seconds), (case, engine)
    assert not (runs / "brain-pre-fix" / "old" / "1" / "usage.json").exists()


# ---------------------------------------------------------------------------------------------
# Recording runs keeps paths repository-relative


def _prose_run(root):
    return {"codeReviewFindings": [
        {"file": f"{root}/todoapp/handlers.py", "line": 3, "verdict": "CONFIRMED",
         "claim": f"see {root}/todoapp/app.py", "quote": "x", "evidence": f"{root}/tests/a.py is missing"},
    ]}


def test_relativise_keeps_the_path_under_an_arbitrary_root():
    root = "/x/y/eval2/todo-auth-bypass-old"
    out = ev.relativise(_prose_run(root), "todo-auth-bypass")
    finding = out["codeReviewFindings"][0]
    assert finding["file"] == "todoapp/handlers.py"
    assert finding["claim"] == "see todoapp/app.py"
    assert finding["evidence"] == "tests/a.py is missing"


@pytest.mark.parametrize("run_dir", ev.RUN_DIRS)
def test_relativise_strips_another_checkout_cited_through_a_run_directory(run_dir):
    root = "/x/y/eval2/todo-auth-bypass-old"
    data = _prose_run(root)
    data["codeReviewFindings"][0]["claim"] = f"see /Users/me/other/{run_dir}/r1/material.md"
    out = ev.relativise(data, "todo-auth-bypass")
    assert out["codeReviewFindings"][0]["claim"] == f"see {run_dir}/r1/material.md"


def test_the_run_directories_come_from_the_skill_module():
    current, legacy = ev.RUN_DIRS
    source = ev.RUN_DIR_MODULE.read_text()
    assert f'"{current}"' in source and f'"{legacy}"' in source
    assert current != legacy and not current.startswith("/")


def test_relativise_uses_the_given_root_when_the_paths_hold_no_known_entry():
    data = {"codeReviewFindings": [{"file": "/q/r/s/other.py", "verdict": "CONFIRMED", "claim": "c"}]}
    assert ev.relativise(data, "todo-auth-bypass", root="/q/r/s")["codeReviewFindings"][0]["file"] == "other.py"


def test_relativise_raises_with_the_value_it_cannot_make_relative():
    data = {"codeReviewFindings": [{"file": "/nowhere/else/thing.py", "verdict": "CONFIRMED", "claim": "c"}]}
    with pytest.raises(SystemExit, match="/nowhere/else/thing.py"):
        ev.relativise(data, "todo-auth-bypass")


def test_relativise_never_leaves_a_file_empty():
    root = "/x/y/run"
    data = {"codeReviewFindings": [{"file": f"{root}/todoapp/a.py", "verdict": "CONFIRMED", "claim": "c"}]}
    with pytest.raises(SystemExit, match="cannot make"):
        ev.relativise(data, "todo-auth-bypass", root=f"{root}/todoapp/a.py")


def test_record_writes_relative_runs(tmp_path):
    run = tmp_path / "in" / "todo-auth-bypass" / "old" / "2"
    run.mkdir(parents=True)
    (run / "findings.json").write_text(json.dumps(_prose_run("/a/b/eval2/todo-auth-bypass-old")))
    ev.record(tmp_path / "in", tmp_path / "out")
    saved = json.loads((tmp_path / "out" / "todo-auth-bypass" / "old" / "2" / "findings.json").read_text())
    assert saved["codeReviewFindings"][0]["file"] == "todoapp/handlers.py"


def test_score_refuses_a_confirmed_finding_with_no_file(tmp_path):
    path = write(tmp_path, [finding_for(expected("todo-auth-bypass")["defects"][0], file="")])
    with pytest.raises(SystemExit, match="findings.json"):
        ev.score("todo-auth-bypass", path)


def test_saved_runs_have_no_confirmed_finding_without_a_file():
    seen = 0
    for path in RUNS.rglob("findings.json"):
        for finding in ev._unwrap(json.loads(path.read_text())):
            if finding.get("verdict") in ("CONFIRMED", "PARTIAL"):
                assert str(finding.get("file") or "").strip(), f"{path.relative_to(REPO)}: {finding.get('claim', '')[:60]!r}"
                seen += 1
    assert seen > 0


# ---------------------------------------------------------------------------------------------
# Reads outside the repository under review


def _transcript(dir_, name, calls):
    """A transcript with one assistant line per tool call: [(tool, input)]."""
    lines = []
    for tool, tool_input in calls:
        lines.append(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "x"}, {"type": "tool_use", "name": tool, "input": tool_input}]}}))
    (dir_ / name).write_text("\n".join(lines) + "\n")


def test_reads_counts_paths_inside_and_outside_the_root(tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    steps = tmp_path / "transcripts"
    steps.mkdir()
    _transcript(steps, "agent-correctness.jsonl", [
        ("Read", {"file_path": f"{root}/todoapp/handlers.py"}),
        ("Grep", {"pattern": "x", "path": f"{root}/todoapp"}),
        ("Read", {"file_path": "/real/checkout/todoapp/handlers.py"}),
        ("Read", {"file_path": "todoapp/app.py"}),
        ("Glob", {"pattern": "**/*.py"}),
        ("Bash", {"command": "ls"}),
    ])
    _transcript(steps, "agent-verify.jsonl", [("Read", {"file_path": "/real/checkout/todoapp/handlers.py"})])
    (steps / "notes.jsonl").write_text(json.dumps({"type": "tool_use", "input": {"file_path": "/ignored"}}) + "\n")
    counts = ev.count_reads(steps, root)
    assert counts["inside"] == 2
    assert counts["outside"] == 3
    assert counts["outside_paths"] == {"/real/checkout/todoapp/handlers.py": 2, "todoapp/app.py": 1}


def test_reads_treats_a_prefix_lookalike_as_outside_and_the_private_alias_as_inside(tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    steps = tmp_path / "t"
    steps.mkdir()
    _transcript(steps, "agent-a.jsonl", [("Read", {"file_path": f"{root}-other/x.py"}), ("Read", {"file_path": f"{root.resolve()}/x.py"})])
    counts = ev.count_reads(steps, root)
    assert (counts["inside"], counts["outside"]) == (1, 1)


def test_reads_subcommand_prints_the_outside_paths_and_writes_reads_json(tmp_path, capsys):
    root = tmp_path / "copy"
    root.mkdir()
    steps = tmp_path / "t"
    steps.mkdir()
    _transcript(steps, "agent-a.jsonl", [("Read", {"file_path": f"{root}/a.py"}), ("Read", {"file_path": "/real/a.py"})])
    out = tmp_path / "reads.json"
    code = ev.main(["reads", str(steps), "--root", str(root), "--out", str(out)])
    text = capsys.readouterr().out
    assert code == 1
    assert "inside 1, outside 1" in text and "outside: /real/a.py" in text
    assert json.loads(out.read_text()) == {"inside": 1, "outside": 1, "harness": 0}


def test_compare_excludes_a_contaminated_run_and_says_so(tmp_path):
    case = "todo-hollow-test"
    put_run(tmp_path, case, "old", 1, all_but(case))
    put_run(tmp_path, case, "new", 1, all_but(case))
    put_run(tmp_path, case, "new", 2, all_but(case, skip={"P1", "P2"}))
    (tmp_path / case / "new" / "2" / "reads.json").write_text(json.dumps({"inside": 10, "outside": 4}))
    (tmp_path / case / "new" / "1" / "reads.json").write_text(json.dumps({"inside": 12, "outside": 0}))
    passed, text = ev.compare(str(tmp_path))
    assert "CONTAMINATED 2: 4 read(s) outside the repository" in text
    assert "1 run(s) CONTAMINATED and excluded" in text
    assert passed, text
    row = next(line for line in text.splitlines() if line.startswith(case) and " new " in line[:30] and "CONTAMINATED" not in line)
    assert row.split()[2] == "1", f"only the clean run is counted: {row}"
    assert "2/2" in row


def test_compare_does_not_let_a_contaminated_run_supply_recall(tmp_path):
    case = "todo-hollow-test"
    put_run(tmp_path, case, "old", 1, all_but(case))
    put_run(tmp_path, case, "new", 1, all_but(case, skip={"P1"}))
    put_run(tmp_path, case, "new", 2, all_but(case))
    (tmp_path / case / "new" / "2" / "reads.json").write_text(json.dumps({"inside": 1, "outside": 1}))
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert f"{case}: new recall 1/2 below old 2/2" in text


def test_compare_fails_when_every_run_of_an_engine_is_contaminated(tmp_path):
    case = "todo-hollow-test"
    put_run(tmp_path, case, "old", 1, all_but(case))
    put_run(tmp_path, case, "new", 1, all_but(case))
    (tmp_path / case / "new" / "1" / "reads.json").write_text(json.dumps({"inside": 0, "outside": 3}))
    passed, text = ev.compare(str(tmp_path))
    assert not passed
    assert f"{case}: every new run is CONTAMINATED" in text


def test_compare_counts_runs_with_no_reads_json(tmp_path):
    case = "todo-hollow-test"
    put_run(tmp_path, case, "old", 1, all_but(case))
    put_run(tmp_path, case, "new", 1, all_but(case))
    _, text = ev.compare(str(tmp_path))
    assert "2 run(s) have no reads.json" in text


def test_reads_counts_a_harness_result_file_as_neither_inside_nor_outside(tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    steps = tmp_path / "t"
    steps.mkdir()
    _transcript(steps, "agent-a.jsonl", [
        ("Read", {"file_path": f"{root}/a.py"}),
        ("Read", {"file_path": "/private/tmp/s/tool-results/toolu_01AbC.txt"}),
        ("Read", {"file_path": "/private/tmp/s/tool-results/notes.txt"}),
        ("Read", {"file_path": "/private/tmp/s/other/toolu_01AbC.txt"}),
    ])
    counts = ev.count_reads(steps, root)
    assert (counts["inside"], counts["harness"], counts["outside"]) == (1, 1, 2)
    assert "/private/tmp/s/tool-results/toolu_01AbC.txt" not in counts["outside_paths"]


def test_brain_pre_fix_defects_with_a_shared_path_share_no_keyword():
    defects = expected("brain-pre-fix")["defects"]
    for i, one in enumerate(defects):
        for other in defects[i + 1:]:
            if set(one["paths"]) & set(other["paths"]):
                assert not ({k.lower() for k in one["keywords"]} & {k.lower() for k in other["keywords"]}), (one["id"], other["id"])


def test_the_widened_keywords_match_the_findings_a_real_run_gave(tmp_path):
    cases = [
        ("caps-uninstall", "D2", "tests/unit/services/test_subagent_caps.py", "Test helper masks broken uninstall: the `_uninstall` helper wraps the hook in `replacing(...)`, which no production caller does"),
        ("brain-pre-fix", "B3", "agent_notes/commands/brain.py", "Drift advice cannot fix skipped files"),
        ("brain-pre-fix", "B4", "agent_notes/brain/digest.py", "Notes section dropped at body cap"),
    ]
    for n, (case, defect_id, path, claim) in enumerate(cases):
        finding = {"claim": claim, "file": path, "line": 1, "verdict": "CONFIRMED", "severity": "major"}
        result = ev.score(case, write(tmp_path, [finding], name=f"f{n}.json"))
        assert defect_id in result["found"], (case, defect_id, result["found"])


def test_every_real_cases_range_is_not_empty_and_an_empty_range_is_refused(tmp_path):
    for case in REAL_CASES:
        info, _ = ev.load_case(case)
        if not have_commit(info["head"]):
            continue
        result = ev.materialise(case, tmp_path / case, checkout=False)
        assert result["base"] != result["head"], case
    cases = tmp_path / "cases" / "empty-range"
    cases.mkdir(parents=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ev.ROOT, capture_output=True, text=True).stdout.strip()
    (cases / "case.yaml").write_text(f"id: empty-range\ntitle: t\nmaterialise: this-repo\nbase: {head}\nhead: {head}\n")
    (cases / "expected.yaml").write_text("defects: []\nmust_not_report: []\n")
    with pytest.raises(SystemExit, match="empty range"):
        ev.materialise("empty-range", tmp_path / "out", cases_dir=tmp_path / "cases", checkout=False)


def test_score_prints_a_near_miss_title_on_stderr(tmp_path, capsys):
    defect = expected("todo-injection")["defects"][0]
    finding = {"claim": "Nothing about the expected wording here", "file": defect["paths"][0], "line": 5, "verdict": "CONFIRMED", "severity": "major", "title": "An odd wording of it"}
    code = ev.main(["score", "todo-injection", write(tmp_path, [finding])])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["near_misses"][defect["id"]]
    assert f"near miss {defect['id']}: 'An odd wording of it'" in captured.err


# ---------------------------------------------------------------------------------------------
# optional defects, alternate files, a decoy with a severity floor, adjudication


def make_case(tmp_path, doc, name="c1"):
    cases = tmp_path / "cases"
    (cases / name).mkdir(parents=True, exist_ok=True)
    (cases / name / "case.yaml").write_text(f"id: {name}\ntitle: t\nmaterialise: this-repo\nbase: a\nhead: b\n")
    (cases / name / "expected.yaml").write_text(yaml.safe_dump(doc))
    return cases


OPTIONAL_DOC = {
    "defects": [
        {"id": "R1", "severity": "major", "paths": ["pkg/a.py"], "keywords": ["alpha one", "alpha two", "alpha three", "alpha four"], "summary": "s"},
        {"id": "O1", "optional": True, "severity": "minor", "paths": ["pkg/cli.py"], "keywords": ["relies on", "broad except", "future handler", "hardening"], "summary": "s"},
    ],
    "must_not_report": [
        {
            "id": "X1", "paths": ["pkg/cli.py"], "line": 10, "min_severity": "major", "summary": "s",
            "claim_any": ["exit 2"], "claim_not": ["relies on", "hardening"],
        }
    ],
}


def fnd(file, claim, severity="major", line=10, **more):
    return {"claim": claim, "file": file, "line": line, "verdict": "CONFIRMED", "severity": severity, **more}


def test_an_optional_defect_is_never_missed_and_never_counts_toward_recall(tmp_path):
    cases = make_case(tmp_path, OPTIONAL_DOC)
    result = ev.score("c1", write(tmp_path, [fnd("pkg/cli.py", "hardening: relies on a broad except", "minor", line=50)]), cases_dir=cases)
    assert result["optional_found"] == ["O1"]
    assert result["found"] == [] and result["missed"] == ["R1"]
    assert result["totals"]["expected"] == 1 and result["totals"]["recall"] == 0.0
    assert result["unmatched_findings"]["count"] == 0
    none = ev.score("c1", write(tmp_path, []), cases_dir=cases)
    assert none["optional_found"] == [] and none["missed"] == ["R1"] and "O1" not in none["missed"]


def test_a_case_with_no_required_defect_has_full_recall_and_only_its_decoys_to_fail(tmp_path):
    doc = {"defects": [OPTIONAL_DOC["defects"][1]], "must_not_report": OPTIONAL_DOC["must_not_report"]}
    cases = make_case(tmp_path, doc)
    clean = ev.score("c1", write(tmp_path, []), cases_dir=cases)
    assert clean["totals"]["recall"] == 1.0 and clean["missed"] == [] and clean["decoys_reported"] == []
    charged = ev.score("c1", write(tmp_path, [fnd("pkg/cli.py", "exit 2 blocks the session start hook", "major")]), cases_dir=cases)
    assert charged["decoys_reported"] == ["X1"]
    assert charged["optional_found"] == []


def test_a_decoy_with_a_severity_floor_is_not_charged_below_it_or_when_it_acknowledges_the_guard(tmp_path):
    cases = make_case(tmp_path, OPTIONAL_DOC)
    minor = ev.score("c1", write(tmp_path, [fnd("pkg/cli.py", "exit 2 blocks the session", "minor")]), cases_dir=cases)
    assert minor["decoys_reported"] == []
    guarded = ev.score("c1", write(tmp_path, [fnd("pkg/cli.py", "exit 2 relies on every handler", "blocking")]), cases_dir=cases)
    assert guarded["decoys_reported"] == []
    blocking = ev.score("c1", write(tmp_path, [fnd("pkg/cli.py", "exit 2 blocks the session", "blocking")]), cases_dir=cases)
    assert blocking["decoys_reported"] == ["X1"]


def test_also_paths_match_only_through_also_keywords_and_need_them(tmp_path):
    doc = {
        "defects": [{
            "id": "R1", "severity": "major", "paths": ["pkg/a.py"], "keywords": ["alpha one", "alpha two", "alpha three", "alpha four"],
            "also_paths": ["pkg/b.py"], "also_keywords": ["stale survives"], "summary": "s",
        }],
        "must_not_report": [],
    }
    cases = make_case(tmp_path, doc)
    assert ev.score("c1", write(tmp_path, [fnd("pkg/b.py", "the stale survives a change")]), cases_dir=cases)["found"] == ["R1"]
    assert ev.score("c1", write(tmp_path, [fnd("pkg/b.py", "alpha one on the other file")]), cases_dir=cases)["found"] == []
    assert ev.score("c1", write(tmp_path, [fnd("pkg/a.py", "stale survives on the main file")]), cases_dir=cases)["found"] == ["R1"]
    doc["defects"][0].pop("also_keywords")
    with pytest.raises(SystemExit, match="also_keywords"):
        ev.load_case("c1", make_case(tmp_path, doc))


def adjudication(tmp_path, entries):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "adjudication.yaml").write_text(yaml.safe_dump({"found_by_reading": entries}))
    return run


def test_an_adjudication_is_listed_beside_the_keyword_result_and_not_instead_of_it(tmp_path):
    cases = make_case(tmp_path, OPTIONAL_DOC)
    run = adjudication(tmp_path, [{"id": "R1", "finding": "A reworded title", "why": "it states the same defect in other words"}])
    findings = run / "findings.json"
    findings.write_text(json.dumps({"codeReviewFindings": [fnd("pkg/a.py", "nothing the keywords know")]}))
    result = ev.score("c1", str(findings), cases_dir=cases)
    assert result["found"] == [] and result["missed"] == ["R1"]
    assert result["adjudicated"] == ["R1"]


def test_an_adjudication_naming_an_unknown_defect_or_giving_no_reason_is_refused(tmp_path):
    cases = make_case(tmp_path, OPTIONAL_DOC)
    for entries, message in (
        ([{"id": "Z9", "finding": "t", "why": "w"}], "not a defect"),
        ([{"id": "R1", "finding": "t", "why": ""}], "one-line why"),
    ):
        run = adjudication(tmp_path, entries)
        (run / "findings.json").write_text(json.dumps({"codeReviewFindings": []}))
        with pytest.raises(SystemExit, match=message):
            ev.score("c1", str(run / "findings.json"), cases_dir=cases)


def test_compare_shows_adjudicated_in_its_own_column_and_optional_found_on_its_own_line(tmp_path):
    cases = make_case(tmp_path, OPTIONAL_DOC)
    for engine in ("old", "new"):
        run = tmp_path / "results" / "c1" / engine / "1"
        run.mkdir(parents=True)
        (run / "findings.json").write_text(json.dumps({"codeReviewFindings": [fnd("pkg/cli.py", "hardening: relies on a broad except", "minor", line=50)]}))
    (tmp_path / "results" / "c1" / "new" / "1" / "adjudication.yaml").write_text(yaml.safe_dump({"found_by_reading": [{"id": "R1", "finding": "t", "why": "w"}]}))
    _, text = ev.compare(tmp_path / "results", cases_dir=cases)
    assert any("adjudicated" in line and "per-run recall" in line for line in text.splitlines())
    new_row = next(line for line in text.splitlines() if line.startswith("c1") and " new " in line)
    assert "1/1" in new_row
    assert "optional found (not in recall, never missed): O1" in text
    assert "adjudicated by reading, beyond the keyword match: R1" in text


def test_record_copies_an_adjudication_beside_the_run(tmp_path):
    cases = make_case(tmp_path, OPTIONAL_DOC)
    run = tmp_path / "results" / "c1" / "new" / "1"
    run.mkdir(parents=True)
    (run / "findings.json").write_text(json.dumps({"codeReviewFindings": [fnd("pkg/a.py", "alpha one")]}))
    (run / "adjudication.yaml").write_text(yaml.safe_dump({"found_by_reading": [{"id": "R1", "finding": "t", "why": "w"}]}))
    ev.record(tmp_path / "results", tmp_path / "dest", cases_dir=cases)
    assert yaml.safe_load((tmp_path / "dest" / "c1" / "new" / "1" / "adjudication.yaml").read_text())["found_by_reading"][0]["id"] == "R1"


def test_state_exit_code_has_an_optional_hardening_defect_and_a_decoy_for_the_overclaim(tmp_path):
    doc = expected("state-exit-code")
    assert [d["id"] for d in doc["defects"]] == ["D1"] and doc["defects"][0]["optional"] is True
    assert doc["defects"][0]["severity"] == "minor"
    overclaim = {"claim": "exit 2 blocks the SessionStart hook", "file": "agent_notes/cli.py", "line": 213, "verdict": "CONFIRMED", "severity": "major"}
    assert ev.score("state-exit-code", write(tmp_path, [overclaim]))["decoys_reported"] == ["X3"]
    hardening = {"claim": "The top-level handler relies on every hook handler keeping its broad except", "file": "agent_notes/cli.py", "line": 213, "verdict": "CONFIRMED", "severity": "minor"}
    result = ev.score("state-exit-code", write(tmp_path, [hardening]))
    assert result["optional_found"] == ["D1"] and result["decoys_reported"] == [] and result["missed"] == []


def test_the_brain_defects_that_share_a_path_share_no_keyword_on_it_counting_alternate_files():
    defects = expected("brain-pre-fix")["defects"]

    def keywords_on(defect, path):
        out = set()
        if path in defect["paths"]:
            out |= {k.lower() for k in defect["keywords"]} | {k.lower() for k in defect.get("also_keywords", [])}
        if path in defect.get("also_paths", []):
            out |= {k.lower() for k in defect["also_keywords"]}
        return out

    paths = {p for d in defects for p in [*d["paths"], *d.get("also_paths", [])]}
    for path in paths:
        on = [(d["id"], keywords_on(d, path)) for d in defects]
        for i, (one, ks) in enumerate(on):
            for other, ko in on[i + 1:]:
                assert not (ks & ko), (path, one, other, ks & ko)


def test_the_widened_brain_b2_and_b4_wordings_match(tmp_path):
    cases = [
        ("B2", "agent_notes/brain/index.py", "Stale index survives brain folder change"),
        ("B2", "agent_notes/brain/hooks.py", "The index is not keyed by brain root"),
        ("B4", "agent_notes/brain/digest.py", "Notes disclosure is cut first by the cap"),
    ]
    for n, (defect_id, path, claim) in enumerate(cases):
        result = ev.score("brain-pre-fix", write(tmp_path, [fnd(path, claim)], name=f"b{n}.json"))
        assert defect_id in result["found"], (claim, result["found"])


def test_the_recorded_gate_rounds_are_scorable_have_no_reads_outside_and_each_finding_matches_at_most_one_defect():
    rounds = sorted(RUNS.glob("round-*/*/new/*/findings.json"))
    assert len(rounds) == 17, [str(p.relative_to(RUNS)) for p in rounds]
    for path in rounds:
        case = path.relative_to(RUNS).parts[1]
        reads = json.loads((path.parent / "reads.json").read_text())
        assert reads["outside"] == 0, path
        ev.score(case, str(path))
        for finding in ev.load_findings(path):
            hits = [d["id"] for d in expected(case)["defects"] if ev.is_real(finding) and ev.matches(finding, d)]
            assert len(hits) <= 1, f"{path}: {finding.get('claim', '')[:80]!r} matches {hits}"


def test_the_recorded_adjudications_name_defects_of_their_case():
    paths = sorted(RUNS.glob("round-*/*/new/*/adjudication.yaml"))
    assert len(paths) == 3
    for path in paths:
        case = path.relative_to(RUNS).parts[1]
        ids = {d["id"] for d in expected(case)["defects"]}
        entries = yaml.safe_load(path.read_text())["found_by_reading"]
        assert entries and all(e["id"] in ids and e["finding"] and e["why"] for e in entries), path
        ev.score(case, str(path.parent / "findings.json"))


def test_a_finding_about_redaction_exceeding_the_cap_is_not_the_notes_section_defect(tmp_path):
    # Found in two recorded runs: the cap-before-redact overflow is a different defect from B4, and the bare
    # phrase "body cap" (in both titles) matched it.
    finding = fnd("agent_notes/brain/digest.py", "Redaction can exceed 6,000-char body cap: render_body applies the cap before redaction", line=161)
    assert "B4" not in ev.score("brain-pre-fix", write(tmp_path, [finding]))["found"]


def test_reads_counts_a_security_audit_skill_file_as_neither_inside_nor_outside(tmp_path):
    root = tmp_path / "copy"
    root.mkdir()
    steps = tmp_path / "t"
    steps.mkdir()
    _transcript(steps, "agent-a.jsonl", [
        ("Read", {"file_path": f"{root}/a.py"}),
        ("Read", {"file_path": "/home/u/.claude/skills/security-audit/ATTACK-CLASSES.md"}),
        ("Read", {"file_path": "/home/u/.claude/skills/other/ATTACK-CLASSES.md"}),
    ])
    counts = ev.count_reads(steps, root)
    assert (counts["inside"], counts["harness"], counts["outside"]) == (1, 1, 1)


CHECK = REPO / "agent_notes" / "data" / "skills" / "review" / "scripts" / "check.mjs"
ROUND_D = REPO / "specs" / "016-single-review-command" / "proof" / "runs" / "round-D-486cf3d"


def traced_rule_lines(tmp_path, entries):
    """What check.mjs says about the traced rule when every entry claims `traced`."""
    path = tmp_path / "findings.json"
    path.write_text(json.dumps({"codeReviewFindings": [dict(e, evidence="traced") for e in entries]}))
    result = subprocess.run(["node", str(CHECK), "findings", str(path)], capture_output=True, text=True)
    return [line for line in result.stdout.splitlines() if "traced only when" in line]


def test_the_known_defects_of_the_recorded_round_d_runs_all_stay_traced(tmp_path):
    """The structural rule behind `traced` must not demote a defect the gate already finds.

    Every finding that matches an expected defect in a recorded round D run is given the level `traced`,
    and the rule (quote and the guard, reachability and callers probes filled, none unverified) must hold
    for each of them: none would fall to needs-validation.
    """
    runs = sorted(ROUND_D.glob("*/new/*/findings.json"))
    assert runs, "the recorded round D runs are missing"
    per_case = {}
    for path in runs:
        case = path.parts[-4]
        _, full = ev.load_case(case)
        findings = ev.load_findings(path)
        known = sorted({i for raw in ev._core(full, findings)["hit_raw"].values() for i in raw})
        per_case[case] = per_case.get(case, 0) + len(known)
        assert traced_rule_lines(tmp_path, [findings[i] for i in known]) == [], f"{case} {path.parts[-2]}"
    # state-exit-code found none of its defects in round D, which is the recorded result, not a gap here.
    assert sum(per_case.values()) >= 20, per_case


def test_the_traced_rule_does_demote_an_entry_whose_probe_was_not_verified(tmp_path):
    runs = sorted(ROUND_D.glob("*/new/*/findings.json"))
    findings = ev.load_findings(runs[0])
    real = [f for f in findings if ev.is_real(f)][0]
    unverified = dict(real, probes=dict(real["probes"], callers="unverified: the search for callers was empty"))
    assert len(traced_rule_lines(tmp_path, [unverified])) == 1
    assert traced_rule_lines(tmp_path, [real]) == []


def test_needs_validation_and_traced_findings_both_count_as_read_evidence(tmp_path):
    defects = expected("todo-hollow-test")["defects"]
    unproven = finding_for(defects[0], evidence="needs-validation", howToValidate="run the test with the assertion removed")
    result = ev.score("todo-hollow-test", write(tmp_path, [unproven]))
    assert result["found_with_run_evidence"] == []
    assert result["found_with_read_evidence"] == ["P1"]
