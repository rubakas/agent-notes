"""The review skill's Node tests and its generated engine run under pytest, so CI covers them."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.node

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "agent_notes" / "data" / "skills" / "review"
NODE_TESTS = ROOT / "tests" / "node" / "review"


def _node() -> str:
    node = shutil.which("node")
    assert node, "node is required for the review skill's tests and is not on PATH"
    return node


def _env(tmp_path) -> dict:
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    return env


def test_node_is_available():
    _node()


def test_node_tests_pass(tmp_path):
    files = sorted(str(path) for path in NODE_TESTS.glob("*.test.mjs"))
    assert files, f"no *.test.mjs files under {NODE_TESTS}"
    result = subprocess.run(
        [_node(), "--test", *files], cwd=ROOT, env=_env(tmp_path),
        capture_output=True, text=True, timeout=600,
    )
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]


def test_generated_engine_is_current(tmp_path):
    result = subprocess.run(
        [_node(), str(SKILL / "engine" / "build.mjs"), "--check"], cwd=ROOT, env=_env(tmp_path),
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
