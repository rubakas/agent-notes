#!/usr/bin/env python3
"""Compare two model-catalog seed files for the update-models workflow.

Usage: catalog-gate.py OLD_SEED NEW_SEED

Each model is projected to (id, deprecated, price_in, price_out). Everything
else is ignored: schema, fetched_at, entry order, display_name, context_length.
A seed of an older shape (missing keys) is read as far as it goes.

Exit codes: 0 = no difference, 10 = differences (one line each on stdout),
2 = error (message on stderr).
"""
import json
import sys

FIELDS = ("deprecated", "price_in", "price_out")
EXIT_SAME, EXIT_DIFFERENT, EXIT_ERROR = 0, 10, 2


def project(seed: dict) -> dict:
    return {
        entry["id"]: {field: entry.get(field) for field in FIELDS}
        for entries in seed.get("providers", {}).values()
        for entry in entries
    }


def differences(old: dict, new: dict) -> list:
    old_models, new_models = project(old), project(new)
    lines = [f"+ {model_id}" for model_id in sorted(new_models.keys() - old_models.keys())]
    lines += [f"- {model_id}" for model_id in sorted(old_models.keys() - new_models.keys())]
    for model_id in sorted(old_models.keys() & new_models.keys()):
        for field in FIELDS:
            before, after = old_models[model_id][field], new_models[model_id][field]
            if before != after:
                lines.append(f"~ {model_id}: {field} {before!r} -> {after!r}")
    return lines


def main(argv: list) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return EXIT_ERROR
    try:
        seeds = []
        for path in argv[1:]:
            with open(path) as f:
                seeds.append(json.load(f))
        lines = differences(*seeds)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"catalog-gate: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print("\n".join(lines))
    return EXIT_DIFFERENT if lines else EXIT_SAME


if __name__ == "__main__":
    sys.exit(main(sys.argv))
