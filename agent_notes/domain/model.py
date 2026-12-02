"""Model dataclass — pure data model for model descriptors."""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class Model:
    id: str                          # "claude-opus-4-7"
    label: str                       # "Claude Opus 4.7"
    family: str                      # "claude", "kimi", "gpt"
    model_class: str                 # "opus" | "sonnet" | "haiku" | "flash" | "pro" | "fable"
    aliases: dict[str, str]          # {"anthropic": "claude-opus-4-7", ...}
    capabilities: dict[str, bool] = field(default_factory=dict)
    deprecated: bool = False
    tier: Optional[int] = None       # 1 = best; None when no rules.yaml `tiers` rule matches
    price_in: Optional[float] = None   # USD per 1M input tokens
    price_out: Optional[float] = None  # USD per 1M output tokens
    context_length: Optional[int] = None

    @property
    def version(self) -> tuple[int, ...]:
        """The integers in the id, in order: ``claude-opus-5-5`` -> ``(5, 5)``.

        Tuple comparison makes ``(5,) < (5, 1)``, so a longer tuple with the
        same prefix is newer.
        """
        return tuple(int(n) for n in re.findall(r"\d+", self.id))

    def has_alias_for(self, provider: str) -> bool:
        return provider in self.aliases

    def resolve_for_providers(self, providers: list[str]) -> Optional[tuple[str, str]]:
        """Given a CLI's ordered accepted_providers list, return (provider, resolved_id)
        for the first provider that has an alias for this model. None if no compat."""
        for provider in providers:
            if provider in self.aliases:
                return (provider, self.aliases[provider])
        return None