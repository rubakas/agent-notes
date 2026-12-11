"""Shape rules for the review skill that the generic skill validation does not carry."""
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / "agent_notes" / "data" / "skills" / "review"
MAX_SKILL_LINES = 250


def test_skill_md_stays_a_router():
    lines = (SKILL / "SKILL.md").read_text().splitlines()
    assert len(lines) <= MAX_SKILL_LINES, f"SKILL.md has {len(lines)} lines; move rules into references/"


def test_no_per_repository_config_ships_with_the_skill():
    assert not (SKILL / "repos").exists()
