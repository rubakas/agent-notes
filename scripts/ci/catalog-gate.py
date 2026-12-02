#!/usr/bin/env python3
"""Compare two model-catalog seed files for the update-models workflow.

Usage: catalog-gate.py OLD_SEED NEW_SEED

Each model is projected to (id, deprecated, price_in, price_out). Everything
else is ignored: fetched_at, entry order, display_name, context_length.
Prints one line per difference and exits 1 when there is any, 0 when none.
"""
import json
import sys

FIELDS = ("deprecated", "price_in", "price_out")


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
        return 2
    seeds = []
    for path in argv[1:]:
        with open(path) as f:
            seeds.append(json.load(f))
    lines = differences(*seeds)
    print("\n".join(lines))
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
