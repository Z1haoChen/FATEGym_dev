#!/usr/bin/env python3
"""Compile one task per seed (150) and validate Task schema."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    sys.path.insert(0, str(path))

from tau2.data_model.tasks import Task

from fategym_taskgen.blueprint_generator import deterministic_surface_blueprint
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.seeds.catalog import build_expanded_catalog


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=TASK_GEN_ROOT / "data/output/v04_one_per_seed_150.jsonl",
    )
    args = parser.parse_args()

    catalog = build_expanded_catalog(0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for i, seed in enumerate(catalog):
            task_id = f"fg_{seed.domain}_{seed.failure_pattern}"
            blueprint = deterministic_surface_blueprint(seed, i)
            task_dict, manifest = compile_task_from_seed(
                task_id, seed, blueprint, apply_anti_hackbench=False
            )
            Task.model_validate(task_dict)
            row = {**task_dict, "domain": seed.domain, "manifest": manifest}
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(catalog)} tasks to {args.output}")


if __name__ == "__main__":
    main()
