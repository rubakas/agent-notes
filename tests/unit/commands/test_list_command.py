"""Output-order coverage for `agent-notes list`.

`list models` prints one section per provider, each in registry order: tier, then
newest version. Nothing asserted this before, so a change of ordering was silent.
"""

import re

from agent_notes.commands.list import list_models, list_roles
from agent_notes.registries.model_registry import load_model_registry
from agent_notes.registries.role_registry import load_role_registry


def _provider_of(model):
    return next(iter(model.aliases))


def _sections(out: str) -> dict:
    """{provider: [model ids, in printed order]} parsed from the printed table."""
    sections: dict = {}
    current = None
    for line in out.splitlines():
        header = re.match(r"\s{2}(\S+) \(\d+\):", line)
        if header:
            current = header.group(1)
            sections[current] = []
            continue
        row = re.match(r"\s+(\S+)", line)
        if row and current is not None and row.group(1) != "model":
            sections[current].append(row.group(1))
    return sections


class TestListModels:
    def test_models_are_grouped_by_provider(self, capsys):
        list_models()
        sections = _sections(capsys.readouterr().out)

        expected = {}
        for model in load_model_registry().all():
            expected.setdefault(_provider_of(model), set()).add(model.id)

        assert set(sections) == set(expected)
        for provider, ids in expected.items():
            assert set(sections[provider]) == ids, f"{provider} section lists foreign models"

    def test_each_provider_prints_in_registry_order(self, capsys):
        list_models()
        sections = _sections(capsys.readouterr().out)

        for provider, printed in sections.items():
            registry_order = [m.id for m in load_model_registry().all()
                              if _provider_of(m) == provider]
            assert printed == registry_order, f"{provider} is not in registry order"

    def test_tier_then_newest_version_order(self, capsys, monkeypatch):
        from agent_notes.domain.model import Model
        from agent_notes.registries import model_registry as mr

        def model(model_id, tier):
            return Model(id=model_id, label=model_id, family="claude", model_class="opus",
                         aliases={"anthropic": model_id}, tier=tier, price_in=1.0)

        patched = mr.ModelRegistry([
            model("claude-test-1-0", 3), model("claude-test-2-0", 2), model("claude-test-2-1", 2),
            model("claude-test-9-0", None), model("claude-test-1-5", 3),
        ])
        monkeypatch.setattr(mr, "load_model_registry", lambda: patched)

        list_models()
        sections = _sections(capsys.readouterr().out)

        assert sections["anthropic"] == [
            "claude-test-2-1", "claude-test-2-0", "claude-test-1-5", "claude-test-1-0",
            "claude-test-9-0",
        ]

    def test_providers_print_in_name_order(self, capsys):
        list_models()
        sections = _sections(capsys.readouterr().out)

        assert list(sections) == sorted(sections)

    def test_every_catalog_model_is_listed_once(self, capsys):
        list_models()
        printed = [mid for ids in _sections(capsys.readouterr().out).values() for mid in ids]

        assert sorted(printed) == sorted(m.id for m in load_model_registry().all())

    def test_columns_are_id_tier_version_price(self, capsys):
        list_models()
        out = capsys.readouterr().out

        header = next(line for line in out.splitlines() if "tier" in line)
        columns = [c.strip() for c in re.split(r"\s{2,}", header.strip())]
        assert columns == ["model", "tier", "version", "$/M in"]
        assert "coding" not in out and "int " not in out

    def test_missing_metrics_render_an_em_dash(self, capsys, monkeypatch):
        from agent_notes.domain.model import Model
        from agent_notes.registries import model_registry as mr

        bare = Model(id="synthetic-bare", label="bare", family="claude", model_class="opus",
                     aliases={"anthropic": "synthetic-bare"})
        patched = mr.ModelRegistry([bare])
        monkeypatch.setattr(mr, "load_model_registry", lambda: patched)

        list_models()
        out = capsys.readouterr().out

        row = next(line for line in out.splitlines() if "synthetic-bare" in line)
        assert row.split() == ["synthetic-bare", "—", "—", "—"]

    def test_version_and_tier_print_as_dotted_numbers(self, capsys, monkeypatch):
        from agent_notes.domain.model import Model
        from agent_notes.registries import model_registry as mr

        model = Model(id="claude-test-5-2", label="t", family="claude", model_class="opus",
                      aliases={"anthropic": "claude-test-5-2"}, tier=2, price_in=8.0)
        patched = mr.ModelRegistry([model])
        monkeypatch.setattr(mr, "load_model_registry", lambda: patched)

        list_models()
        out = capsys.readouterr().out

        row = next(line for line in out.splitlines() if "claude-test-5-2" in line)
        assert row.split() == ["claude-test-5-2", "2", "5.2", "8.00"]

    def test_header_counts_the_catalog(self, capsys):
        list_models()
        out = capsys.readouterr().out

        assert f"Models ({len(load_model_registry().all())}):" in out


class TestListRoles:
    def test_each_role_shows_the_budget_that_drives_selection(self, capsys):
        list_roles()
        out = capsys.readouterr().out

        for role in load_role_registry().all():
            expected = "unbounded" if role.budget is None else f"${role.budget:g}/M in"
            assert f"(budget: {expected})" in out, f"role {role.name} missing its budget"
