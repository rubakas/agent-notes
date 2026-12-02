"""Single-responsibility model resolution.

ModelResolver is the ONE place that answers "what model string does this
agent get for this backend?".  All other call sites delegate here.

Resolution precedence (in order):
  1. State-driven pin   — scope_state.clis[backend].role_models[role]
                            (a pin the catalog does not know falls through
                            and warns on stderr once a fallback is chosen)
                          → look up model in registry → provider alias.
                            ALWAYS the exact alias string, never model_class:
                            a pin is an explicit user choice of a specific
                            model version, so it must survive into frontmatter
                            verbatim even on use_model_class backends.
  2. User-config override — user_config["role_models"][backend_name][role]
                            → returned verbatim (no registry lookup)
  3. Role budget + rank  — walk the catalog frontier first (globally, across
                            providers) and take the first model that has a tier,
                            a known price,
                            priced within role.budget, and servable by the
                            backend. When backend.preferred_family is set it
                            wins outright unless no model of that family is
                            eligible at all.
                            Returns alias (or model_class if use_model_class).
  4. Error — raises ValueError with a diagnostic message.

Role resolution:
  Before any of the above, the effective agent role is determined by
  user_config["agent_roles"][agent_name] (override) falling back to
  agent_config["role"] (declared). This mirrors resolve_agent_role().

Note: select_model_for_role() below is the single implementation of "which
model does this role get" — Branch 3 and the install wizard both call it, so
the wizard's pre-selection and a live build can never disagree.
"""
from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Any, Dict, Optional

# (role, pinned id) pairs already warned about in this process: a build resolves
# every agent, and one line per agent would repeat the same news.
_WARNED_UNKNOWN_PINS: set = set()

if TYPE_CHECKING:
    from ..domain.cli_backend import CLIBackend
    from ..domain.state import ScopeState
    from ..registries.model_registry import ModelRegistry


def select_model_for_role(models, role, backend):
    """The one implementation of "which model does this role get?".

    Walks *models* in the registry's global frontier-first order and returns the first
    ``(model, (provider, alias))`` that the backend can serve, has a tier (a
    rules.yaml ``tiers`` match), has a known ``price_in``, and costs no more than
    ``role.budget`` per 1M input tokens. A model without a tier or without a
    price is never auto-selected; a ``None`` budget is unbounded. Returns
    ``(None, None)`` when nothing fits.

    Family and deprecation are applied as a widening ladder:
    ``(preferred_family, non-deprecated)`` → ``(any family, non-deprecated)`` →
    ``(preferred_family, any)`` → ``(any family, any)``. Because rung 1 is tried
    first over the whole catalog, backend.preferred_family behaves as a hard
    filter whenever *any* eligible model of that family exists — another family
    is only ever reachable when the preferred one has no eligible model at all.

    Widening past the non-deprecated rungs is legal but never silent: landing on
    a deprecated model emits a warning on stderr naming the model and the role.
    """
    providers = list(backend.accepted_providers)

    def _eligible(model) -> bool:
        if model.tier is None or model.price_in is None:
            return False
        return role.budget is None or model.price_in <= role.budget

    def _first(family_filter=None, skip_deprecated=False):
        for model in models:
            if not _eligible(model):
                continue
            if family_filter is not None and model.family != family_filter:
                continue
            if skip_deprecated and model.deprecated:
                continue
            resolved = model.resolve_for_providers(providers)
            if resolved is not None:
                return model, resolved
        return None, None

    preferred = backend.preferred_family
    if preferred is not None:
        ladder = [(preferred, True), (None, True), (preferred, False), (None, False)]
    else:
        ladder = [(None, True), (None, False)]

    for family_filter, skip_deprecated in ladder:
        matched, resolved = _first(family_filter, skip_deprecated)
        if matched is not None:
            if matched.deprecated:
                _warn_deprecated_selection(matched, role, backend)
            return matched, resolved
    return None, None


def _warn_deprecated_selection(model, role, backend) -> None:
    """Announce that the ladder widened past its non-deprecated rungs."""
    budget = "unbounded" if role.budget is None else f"${role.budget}/M in"
    sys.stderr.write(
        f"Warning: role '{role.name}' on backend '{backend.name}' resolved to "
        f"DEPRECATED model '{model.id}' — no non-deprecated model had a tier "
        f"and fit the role's budget ({budget}), so the deprecation guard was "
        f"dropped to find a match\n"
    )


def configured_providers(backend) -> list[str]:
    """Backend's accepted_providers that actually have a descriptor in data/providers/.

    claude.yaml accepts bedrock and vertex, but no provider config exists for
    either, so a user can never activate them. Resolution already ignores them;
    this keeps user-facing output from advertising them.
    """
    from ..registries.provider_registry import default_provider_registry

    known = set(default_provider_registry().names())
    return [p for p in backend.accepted_providers if p in known]


class ModelResolver:
    """Resolve the model string for an agent+backend pair.

    Constructed once per build invocation with all the inputs it needs;
    the public API is a single method: ``resolve()``.
    """

    def __init__(
        self,
        scope_state: Optional["ScopeState"],
        user_config: Dict[str, Any],
        model_registry: Optional["ModelRegistry"] = None,
    ) -> None:
        self._scope_state = scope_state
        self._user_config = user_config
        self._model_registry = model_registry  # may be None; loaded lazily on first need

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def resolve(
        self,
        agent_name: str,
        agent_config: Dict[str, Any],
        backend: "CLIBackend",
    ) -> str:
        """Return the model string for *agent_name* on *backend*.

        Mutates internal cached model_registry if it is loaded lazily.
        Raises ValueError if resolution fails at all branches.
        """
        agent_role = self._effective_role(agent_name, agent_config)

        # Branch 1: state-driven pin
        pin = self._state_pin(agent_role, backend)
        pinned = self._pinned_model(pin)
        model_str = self._from_state(pinned, backend)
        if model_str is not None:
            return model_str
        unknown_pin = pin if pin is not None and pinned is None else None

        # Branch 2: user config override
        model_str = self._from_user_config(agent_role, backend.name)
        if model_str is not None:
            return self._warn_unknown_pin(unknown_pin, agent_role, model_str)

        # Branch 3: role budget + catalog rank
        if agent_role is not None:
            model_str = self._from_budget_rank(agent_role, backend)
            if model_str is not None:
                return self._warn_unknown_pin(unknown_pin, agent_role, model_str)

        # Branch 4: error — no resolution succeeded
        return self._unresolvable(agent_name, agent_config, backend)

    # ------------------------------------------------------------------
    # Internal helpers — one per branch
    # ------------------------------------------------------------------

    def _effective_role(self, agent_name: str, agent_config: Dict[str, Any]) -> Optional[str]:
        """Return the effective role for agent_name (user override > declared)."""
        default_role = agent_config.get("role")
        return self._user_config.get("agent_roles", {}).get(agent_name, default_role)

    def _state_pin(self, agent_role: Optional[str], backend: "CLIBackend") -> Optional[str]:
        """The model id pinned in state for *agent_role* on *backend*, if any."""
        if self._scope_state is None or agent_role is None:
            return None
        if backend.name not in self._scope_state.clis:
            return None
        return self._scope_state.clis[backend.name].role_models.get(agent_role)

    def _pinned_model(self, pin: Optional[str]):
        """The catalog model for a pinned id, or None when there is no pin or the catalog lacks it."""
        if pin is None:
            return None
        try:
            return self._ensure_registry().get(pin)
        except KeyError:
            return None

    @staticmethod
    def _from_state(model, backend: "CLIBackend") -> Optional[str]:
        """Branch 1: state-driven model pin (None falls through)."""
        if model is None:
            return None
        resolved = model.resolve_for_providers(list(backend.accepted_providers))
        if resolved is None:
            return None  # no alias for this backend's providers — fall through
        _provider, alias_str = resolved
        # DECISION: state pins always render the exact alias string, even on
        # use_model_class backends (claude). Class-based rendering remains only
        # for the UNPINNED budget+rank fallback (Branch 3) — a pin is an
        # explicit version choice and flattening it to "sonnet" would let the
        # harness silently substitute its own default version.
        return alias_str

    @staticmethod
    def _warn_unknown_pin(unknown_pin: Optional[str], agent_role: Optional[str], model_str: str) -> str:
        """Announce, once per role and pinned id, that the pin names a model the catalog lacks."""
        if unknown_pin is not None and (agent_role, unknown_pin) not in _WARNED_UNKNOWN_PINS:
            _WARNED_UNKNOWN_PINS.add((agent_role, unknown_pin))
            sys.stderr.write(
                f"Warning: role '{agent_role}' is pinned to '{unknown_pin}', which is not in the "
                f"model catalog; using '{model_str}' instead\n"
            )
        return model_str

    def _from_user_config(self, agent_role: Optional[str], backend_name: str) -> Optional[str]:
        """Branch 2: user-config explicit role→model override."""
        if agent_role is None:
            return None
        return (
            self._user_config
            .get("role_models", {})
            .get(backend_name, {})
            .get(agent_role)
        )

    def _from_budget_rank(self, agent_role: str, backend: "CLIBackend") -> Optional[str]:
        """Branch 3: best-ranked tiered model within the role's budget."""
        from ..registries.role_registry import load_role_registry

        try:
            role_registry = load_role_registry()
            role = role_registry.get(agent_role)
        except (KeyError, FileNotFoundError, ValueError):
            return None

        registry = self._ensure_registry()
        matched_model, resolved = select_model_for_role(registry.all(), role, backend)
        if matched_model is None or resolved is None:
            return None

        _provider, alias_str = resolved
        return matched_model.model_class if backend.use_model_class else alias_str

    def _unresolvable(
        self,
        agent_name: str,
        agent_config: Dict[str, Any],
        backend: "CLIBackend",
    ) -> str:
        """Branch 4: no model could be resolved. Raises ValueError."""
        agent_role = self._effective_role(agent_name, agent_config)
        role_budget = "?"
        if agent_role is not None:
            try:
                from ..registries.role_registry import load_role_registry
                role_registry = load_role_registry()
                role = role_registry.get(agent_role)
                role_budget = "unbounded" if role.budget is None else f"${role.budget}/M in"
            except (KeyError, FileNotFoundError, ValueError):
                pass
        raise ValueError(
            f"Agent '{agent_name}' has role='{agent_role}' but no model could be "
            f"resolved for backend '{backend.name}'. Tried: state.role_models, "
            f"user config, and budget+rank selection. "
            f"Check that data/roles/{agent_role}.yaml exists and that at least one "
            f"tiered, priced model within the role's budget ({role_budget}) "
            f"has an alias for one of {configured_providers(backend)}."
        )

    # ------------------------------------------------------------------
    # Registry lazy-load
    # ------------------------------------------------------------------

    def _ensure_registry(self) -> "ModelRegistry":
        """Load and cache the model registry on first access."""
        if self._model_registry is None:
            from ..registries.model_registry import load_model_registry
            self._model_registry = load_model_registry()
        return self._model_registry
