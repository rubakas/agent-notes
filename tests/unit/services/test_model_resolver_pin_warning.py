"""A role pinned to a model the catalog does not have falls through, and says so."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from agent_notes.services import model_resolver
from agent_notes.domain.role import Role
from agent_notes.registries.model_registry import ModelRegistry
from agent_notes.registries.role_registry import RoleRegistry

from .test_model_resolver_characterization import (
    _make_backend,
    _make_model,
    _make_scope_state,
    _resolve,
)

@pytest.fixture(autouse=True)
def _fresh_warning_memory():
    model_resolver._WARNED_UNKNOWN_PINS.clear()
    yield
    model_resolver._WARNED_UNKNOWN_PINS.clear()


_WORKER = Role(name="worker", label="Worker", description="", budget=2.0)


def _resolve_worker(registry, scope_state, user_config=None):
    with patch(
        "agent_notes.registries.role_registry.load_role_registry",
        return_value=RoleRegistry([_WORKER]),
    ):
        return _resolve(
            agent_config={"role": "worker"},
            scope_state=scope_state,
            model_registry=registry,
            user_config=user_config,
        )[0]


def _registry():
    return ModelRegistry([
        _make_model("claude-test-2-0", model_class="sonnet", tier=3,
                    aliases={"anthropic": "fallback-alias"}, price_in=2.0),
    ])


def test_unknown_pin_warns_naming_role_pin_and_fallback(capsys):
    scope_state = _make_scope_state("claude", {"worker": "gpt-5-5"})

    assert _resolve_worker(_registry(), scope_state) == "fallback-alias"

    err = capsys.readouterr().err
    assert "role 'worker'" in err
    assert "'gpt-5-5'" in err
    assert "'fallback-alias'" in err


def test_unknown_pin_warns_when_a_user_config_override_is_the_fallback(capsys):
    scope_state = _make_scope_state("claude", {"worker": "gpt-5-5"})
    user_config = {"role_models": {"claude": {"worker": "override-alias"}}}

    assert _resolve_worker(_registry(), scope_state, user_config) == "override-alias"

    err = capsys.readouterr().err
    assert "'gpt-5-5'" in err and "'override-alias'" in err


def test_valid_pin_is_silent(capsys):
    scope_state = _make_scope_state("claude", {"worker": "claude-test-2-0"})

    assert _resolve_worker(_registry(), scope_state) == "fallback-alias"

    assert capsys.readouterr().err == ""


def test_no_pin_is_silent(capsys):
    assert _resolve_worker(_registry(), None) == "fallback-alias"

    assert capsys.readouterr().err == ""


def test_pin_to_a_model_the_backend_cannot_serve_is_not_reported_unknown(capsys):
    """The model exists in the catalog, so the unknown-pin warning does not apply."""
    registry = ModelRegistry([
        _make_model("gpt-test-1", family="gpt", tier=2, aliases={"openai": "gpt-alias"}),
        _make_model("claude-test-2-0", model_class="sonnet", tier=3,
                    aliases={"anthropic": "fallback-alias"}, price_in=2.0),
    ])
    scope_state = _make_scope_state("claude", {"worker": "gpt-test-1"})

    _resolve_worker(registry, scope_state)

    assert capsys.readouterr().err == ""


def test_unknown_pin_warns_once_per_role_and_pinned_id(capsys):
    scope_state = _make_scope_state("claude", {"worker": "gpt-5-5"})
    for _ in range(3):
        _resolve_worker(_registry(), scope_state)
    assert capsys.readouterr().err.count("is pinned to 'gpt-5-5'") == 1

    _resolve_worker(_registry(), _make_scope_state("claude", {"worker": "gpt-5-6"}))
    assert "is pinned to 'gpt-5-6'" in capsys.readouterr().err
