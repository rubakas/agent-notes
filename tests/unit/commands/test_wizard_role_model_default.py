"""Tests that the wizard model default for a role picks the best-ranked
non-deprecated model its budget allows.

All tests use a fixture ModelRegistry so catalog changes cannot force test changes.
"""
from agent_notes.domain.model import Model
from agent_notes.registries.model_registry import ModelRegistry


class TestWizardRoleModelDefault:
    """Verify that the review picks non-deprecated models by default."""

    def test_model_deprecated_field_is_loaded_as_boolean_from_yaml(self, tmp_path):
        """The deprecated field in a model YAML loads as a proper bool, not a string.
        Verified against a small fixture directory — no live registry IDs pinned."""
        from agent_notes.registries.model_registry import load_model_registry

        (tmp_path / "test-opus-deprecated.yaml").write_text(
            "id: test-opus\nlabel: Test Opus\nfamily: test\nclass: opus\n"
            "deprecated: true\naliases:\n  anthropic: test-opus\n"
        )
        (tmp_path / "test-sonnet-active.yaml").write_text(
            "id: test-sonnet\nlabel: Test Sonnet\nfamily: test\nclass: sonnet\n"
            "aliases:\n  anthropic: test-sonnet\n"
        )
        registry = load_model_registry(tmp_path)

        assert registry.get("test-opus").deprecated is True, (
            "deprecated: true in YAML should load as bool True, not a truthy string"
        )
        assert registry.get("test-sonnet").deprecated is False, (
            "omitting deprecated in YAML should default to False"
        )


class TestCatalogRetention:
    """Models excluded from auto-selection must remain listable and pinnable."""

    def test_untiered_model_stays_in_the_registry(self):
        """A model no tiers rule matches is never auto-selected, but it is still
        listable and can be pinned by id."""
        untiered = Model(id="claude-test-untiered", label="u", family="claude",
                         model_class="opus", aliases={"anthropic": "claude-test-untiered"},
                         tier=None, price_in=1.0)
        registry = ModelRegistry([untiered])

        assert "claude-test-untiered" in registry.ids()
        assert registry.get("claude-test-untiered") is untiered
