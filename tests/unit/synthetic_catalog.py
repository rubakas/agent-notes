"""An invented model catalog for tests that need a registry but must not depend on
the live seed. Ids are made up (`claude-test-opus-2-0`); the tiers and prices
mirror the shape of the real catalog, so every role resolves on every backend.

Picks by role budget (reasoner 5.0, worker 2.0, scout 0.5, orchestrator unbounded):

- claude and opencode: orchestrator fable-2-0, reasoner opus-2-0, worker sonnet-2-0,
  scout haiku-2-0
- codex: orchestrator gpt-test-2-0-astra, reasoner and worker gpt-test-2-0-sol,
  scout gpt-test-1-0-luna
"""
from __future__ import annotations

from agent_notes.domain.model import Model
from agent_notes.registries.model_registry import ModelRegistry

_CAPS = {"vision": True, "long_context": True, "tool_use": True, "effort_support": True}


def _claude(model_id, model_class, tier, price_in, *, deprecated=False, effort_support=True):
    return Model(
        id=model_id, label=model_id, family="claude", model_class=model_class,
        aliases={"anthropic": model_id}, capabilities={**_CAPS, "effort_support": effort_support},
        deprecated=deprecated, tier=tier, price_in=price_in, price_out=price_in * 5,
    )


def _gpt(model_id, alias, tier, price_in):
    return Model(
        id=model_id, label=model_id, family="gpt", model_class="opus",
        aliases={"openai": alias}, capabilities=dict(_CAPS),
        tier=tier, price_in=price_in, price_out=price_in * 5,
    )


FABLE = "claude-test-fable-2-0"
OPUS = "claude-test-opus-2-0"
OPUS_OLD = "claude-test-opus-1-0"
SONNET = "claude-test-sonnet-2-0"
SONNET_DEPRECATED = "claude-test-sonnet-1-0"
HAIKU = "claude-test-haiku-2-0"
HAIKU_NO_EFFORT = "claude-test-haiku-1-0"
GPT_ASTRA = "gpt-test-2-0-astra"
GPT_SOL = "gpt-test-2-0-sol"
GPT_LUNA = "gpt-test-1-0-luna"


def models() -> list[Model]:
    return [
        _claude(FABLE, "fable", 1, 10.0),
        _claude(OPUS, "opus", 2, 4.0),
        _claude(OPUS_OLD, "opus", 2, 5.0),
        _claude(SONNET, "sonnet", 3, 2.0),
        _claude(SONNET_DEPRECATED, "sonnet", 3, 3.0, deprecated=True),
        _claude(HAIKU, "haiku", 4, 0.1),
        _claude(HAIKU_NO_EFFORT, "haiku", 4, 0.4, effort_support=False),
        _gpt(GPT_ASTRA, "gpt-test-2.0-astra", 1, 8.0),
        _gpt(GPT_SOL, "gpt-test-2.0-sol", 2, 2.0),
        _gpt(GPT_LUNA, "gpt-test-1.0-luna", 4, 0.1),
    ]


def registry() -> ModelRegistry:
    return ModelRegistry(models())
