"""The update-models workflow's gate: which seed changes open a PR (SC-008)."""
import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "ci" / "catalog-gate.py"

spec = importlib.util.spec_from_file_location("catalog_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

BASE = {
    "fetched_at": "2026-01-01T00:00:00Z",
    "providers": {
        "anthropic": [
            {"id": "claude-test-1", "display_name": "Claude Test 1", "price_in": 4.0,
             "price_out": 20.0, "context_length": 1000000, "deprecated": False},
            {"id": "claude-test-2", "display_name": "Claude Test 2", "price_in": 2.0,
             "price_out": 10.0, "context_length": 1000000, "deprecated": False},
        ],
        "openai": [
            {"id": "gpt-test-1", "display_name": "gpt-test-1", "price_in": 1.0,
             "price_out": 5.0, "context_length": None, "deprecated": False},
        ],
    },
}


def _changed(mutate):
    new = copy.deepcopy(BASE)
    mutate(new)
    return gate.differences(BASE, new)


def test_identical_seeds_do_not_differ():
    assert gate.differences(BASE, copy.deepcopy(BASE)) == []


def test_fetched_at_display_name_context_and_order_are_ignored():
    def mutate(new):
        new["fetched_at"] = "2027-01-01T00:00:00Z"
        new["providers"]["anthropic"].reverse()
        new["providers"]["anthropic"][0]["display_name"] = "Renamed"
        new["providers"]["anthropic"][1]["context_length"] = 200000
    assert _changed(mutate) == []


@pytest.mark.parametrize("field,value", [
    ("price_in", 4.5), ("price_out", 21.0), ("deprecated", True), ("price_in", None),
])
def test_price_and_deprecation_changes_are_reported(field, value):
    lines = _changed(lambda new: new["providers"]["anthropic"][0].update({field: value}))
    assert len(lines) == 1 and lines[0].startswith(f"~ claude-test-1: {field}")


def test_added_and_removed_ids_are_reported():
    def mutate(new):
        new["providers"]["openai"].append({"id": "gpt-test-2", "price_in": 1.0})
        del new["providers"]["anthropic"][1]
    assert _changed(mutate) == ["+ gpt-test-2", "- claude-test-2"]


def test_cli_exit_code_and_output(tmp_path):
    old, same, changed = (tmp_path / n for n in ("old.json", "same.json", "changed.json"))
    old.write_text(json.dumps(BASE))
    same.write_text(json.dumps({**BASE, "fetched_at": "2030-01-01T00:00:00Z"}))
    moved = copy.deepcopy(BASE)
    moved["providers"]["openai"][0]["price_out"] = 6.0
    changed.write_text(json.dumps(moved))

    quiet = subprocess.run([sys.executable, str(SCRIPT), str(old), str(same)],
                           capture_output=True, text=True)
    loud = subprocess.run([sys.executable, str(SCRIPT), str(old), str(changed)],
                          capture_output=True, text=True)

    assert quiet.returncode == 0 and quiet.stdout.strip() == ""
    assert loud.returncode == 1 and "gpt-test-1: price_out 5.0 -> 6.0" in loud.stdout


WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "update-models.yml"


def test_workflow_parses_and_keeps_its_contract():
    import yaml

    text = WORKFLOW.read_text()
    workflow = yaml.safe_load(text)
    triggers = workflow[True]  # YAML 1.1 reads the bare key `on` as True
    assert set(triggers) == {"push", "schedule", "workflow_dispatch"}
    assert workflow["permissions"] == {"contents": "write", "pull-requests": "write"}
    steps = workflow["jobs"]["update-models"]["steps"]
    assert steps[0]["uses"] == "actions/checkout@v5"
    assert steps[1]["uses"] == "astral-sh/setup-uv@v7"
    assert "scripts/ci/catalog-gate.py" in text
    assert "openrouter" not in text.lower()
    assert "${{" not in "".join(s.get("run", "") for s in steps), (
        "workflow expressions must reach shell through env, never inline in `run`"
    )
