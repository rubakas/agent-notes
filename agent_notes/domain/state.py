"""State dataclasses — pure data models for installation state."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class MemoryConfig:
    backend: str = "local"        # "obsidian" | "local" | "brain"
    path: str = ""                # vault root (obsidian), memory dir (local) or brain folder (brain). empty = use default
    strategy: str = "single-brain"  # obsidian-only: "single-brain" | "per-project"
    prompt_recall: bool = True    # brain-only: inject matching notes on every prompt


@dataclass
class InstalledItem:
    sha: str
    target: str
    mode: str


@dataclass
class BackendState:
    """Installation manifest for one CLI within one scope."""
    role_models: dict[str, str] = field(default_factory=dict)   # role_name -> model_id
    role_efforts: dict[str, str] = field(default_factory=dict)  # role_name -> effort
    installed: dict[str, dict[str, InstalledItem]] = field(default_factory=dict)
    # installed is a dict of component_type -> {filename/key -> InstalledItem}
    # e.g. installed["agents"]["lead.md"] = InstalledItem(...)
    local_dir_override: str = ""     # e.g. ".claude-work", empty = use backend default
    global_home_override: str = ""   # e.g. "~/.claude-work", empty = use backend default
    settings_env: dict[str, str] = field(default_factory=dict)
    # settings_env: settings.json env keys agent-notes added -> the value it wrote


@dataclass
class ScopeState:
    """One install scope: either the single global install or one local-project install."""
    installed_at: str = ""
    updated_at: str = ""
    mode: str = "symlink"
    installed_version: str = ""
    clis: dict[str, BackendState] = field(default_factory=dict)
    profile_label: str = ""          # e.g. "work", "personal", "" = default


@dataclass
class State:
    """Full agent-notes state."""
    source_path: str = ""
    source_commit: str = ""
    global_install: Optional[ScopeState] = None         # JSON key is "global"
    local_installs: dict[str, ScopeState] = field(default_factory=dict)  # JSON key is "local"
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    global_installs: dict[str, ScopeState] = field(default_factory=dict)  # keyed by profile label
