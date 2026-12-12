"""Render the Claude Code plugin agents: the catalog's recommended pins, the plugin's effort overrides."""

from __future__ import annotations

import yaml

from ..config import PKG_DIR

PLUGIN_YAML = PKG_DIR / "data" / "plugin" / "claude.yaml"


def plugin_pins() -> tuple[dict, dict]:
    """({"claude": {role: model id}}, {"claude": {role: effort}}): what `agent-notes install --yes`
    picks for claude, with the efforts that data/plugin/claude.yaml `role_efforts` overrides."""
    from ..registries.cli_registry import load_registry
    from .wizard.role_models import Catalog, effort_options, recommended_choices

    backend = load_registry().get("claude")
    catalog = Catalog()
    models, efforts = recommended_choices(catalog, backend)
    overrides = (yaml.safe_load(PLUGIN_YAML.read_text()) or {}).get("role_efforts") or {}
    for role, effort in overrides.items():
        if role not in models:
            raise ValueError(f"{PLUGIN_YAML.name}: role_efforts names unknown role {role!r}")
        if effort not in effort_options(backend, catalog.get(models[role])):
            raise ValueError(f"{PLUGIN_YAML.name}: {models[role]} has no effort {effort!r} for role {role!r}")
        efforts[role] = effort
    return {"claude": models}, {"claude": efforts}


def main() -> None:
    from .build import build

    role_models, role_efforts = plugin_pins()
    build(role_models=role_models, role_efforts=role_efforts, fresh=True)


if __name__ == "__main__":
    main()
