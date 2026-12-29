"""Set role to model mapping in state.json."""

import sys
from pathlib import Path
from typing import Optional, List

from ..config import Color
from ..services.model_resolver import configured_providers


def set_role(role_name: str, model_id: str, cli: Optional[str] = None, scope: Optional[str] = None, local: bool = False,
             profile_label: str = "") -> None:
    """Update role→model assignment in state.json and regenerate affected files.
    
    Args:
        role_name: Role to update (orchestrator, reasoner, worker, scout)
        model_id: New model ID (must be in model registry)
        cli: Target CLI name (auto-detect if only one CLI has this role in scope) 
        scope: 'global' or 'local' (auto: global if exists, else local)
        local: Shortcut for scope='local'
        profile_label: named profile to change (needed only when several installs qualify)
    """
    from ..services.state_store import load_state, select_install, state_file, record_install_state
    from ..registries.role_registry import load_role_registry
    from ..registries.model_registry import load_model_registry
    from ..registries.cli_registry import load_registry
    from ..services.install_plan import describe_target

    # Load state.json
    current_state = load_state()
    if current_state is None:
        print("No installation found. Run `agent-notes install` first.")
        sys.exit(1)
    
    # Determine scope and install
    if local:
        scope = 'local'
    try:
        scope, project_path, profile_label, scope_state = select_install(current_state, scope, profile_label)
    except LookupError as e:
        print(e)
        sys.exit(1)
    print(f"Acting on the {describe_target(scope, project_path, profile_label, scope_state)}.")
    
    # Validate role exists
    role_registry = load_role_registry()
    try:
        role = role_registry.get(role_name)
    except KeyError:
        print(f"Unknown role: {role_name}")
        print(f"Available roles: {', '.join(role_registry.names())}")
        sys.exit(1)
    
    # Validate model exists and get it
    model_registry = load_model_registry()
    try:
        model = model_registry.get(model_id)
    except KeyError:
        print(f"Unknown model: {model_id}")
        print(f"Available models: {', '.join(model_registry.ids())}")
        sys.exit(1)
    
    # Determine target CLI(s)
    registry = load_registry()
    
    if cli == "all":
        # Apply to all CLIs where model is compatible
        target_clis = []
        for cli_name in scope_state.clis.keys():
            try:
                backend = registry.get(cli_name)
            except KeyError:
                print(f"Warning: Skipping {cli_name} - unknown CLI")
                continue
            if backend.first_alias_for(model.aliases) is not None:
                target_clis.append(cli_name)
            else:
                print(f"Warning: Skipping {backend.label} - model {model_id} not compatible")
        
        if not target_clis:
            print(f"Model {model_id} is not compatible with any installed CLI")
            sys.exit(1)
    
    elif cli is None:
        # Auto-detect: error if ambiguous
        candidates = [name for name in scope_state.clis.keys() 
                     if role_name in scope_state.clis[name].role_models]
        if len(candidates) == 0:
            # No CLI has this role yet, check all CLIs
            all_candidates = list(scope_state.clis.keys())
            if len(all_candidates) == 1:
                target_clis = all_candidates
            else:
                print(f"Multiple CLIs found: {', '.join(all_candidates)}")
                print("Specify --cli <name> or --cli all")
                sys.exit(1)
        elif len(candidates) == 1:
            target_clis = candidates
        else:
            print(f"Multiple CLIs found with role '{role_name}': {', '.join(candidates)}")
            print("Specify --cli <name> or --cli all")
            sys.exit(1)
    else:
        # Explicit CLI specified
        if cli not in scope_state.clis:
            print(f"CLI '{cli}' not found in {scope} installation")
            print(f"Installed CLIs: {', '.join(scope_state.clis.keys())}")
            sys.exit(1)
        
        backend = registry.get(cli)
        if backend.first_alias_for(model.aliases) is None:
            print(f"Model {model_id} is not compatible with {backend.label}")
            print(f"Compatible providers: {', '.join(configured_providers(backend))}")
            print(f"Model providers: {', '.join(model.aliases.keys())}")
            sys.exit(1)
        
        target_clis = [cli]
    
    # Update state.json
    for cli_name in target_clis:
        backend_state = scope_state.clis[cli_name]
        backend_state.role_models[role_name] = model_id
        backend = registry.get(cli_name)
        print(f"Updated {backend.label}: {role_name} → {model_id}")
    
    # Write back
    record_install_state(current_state)
    print(f"Wrote {state_file()}")
    
    # Trigger regenerate
    from .regenerate import regenerate
    
    for cli_name in target_clis:
        backend = registry.get(cli_name) 
        print(f"\nRegenerating {backend.label}...")
        regenerate(scope=scope, cli=cli_name, project_path=project_path,
                   profile_label=profile_label)
    
    print(f"\n{Color.GREEN}Done.{Color.NC} Restart your AI CLI to pick up changes.")
    print(f"Tip: Run `agent-notes regenerate` if you hand-edit state.json in the future.")