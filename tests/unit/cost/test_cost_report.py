"""Pure-unit tests for cost_report and pricing helpers (no built_dist fixture)."""
import pytest
from pathlib import Path


def test_cost_report_not_standalone_script():
    """cost-report is now a subcommand of agent-notes, not a separate console_script."""
    import tomllib
    from pathlib import Path
    pyproject = Path(__file__).parents[3] / "pyproject.toml"
    with pyproject.open("rb") as f:
        data = tomllib.load(f)
    scripts = data["project"]["scripts"]
    assert "cost-report" not in scripts, "cost-report should not be a standalone console_script"
    assert "agent-notes" in scripts
