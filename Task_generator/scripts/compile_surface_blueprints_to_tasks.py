#!/usr/bin/env python
"""Compile surface-only blueprints into FATEGym-owned tau2-isomorphic tasks."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.blueprint_schema import SurfaceBlueprint
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.synthesize import SeedFamily, seed_families, write_jsonl
from fategym_taskgen.spec import CRM_AUXILIARY_TAG


def _seed_for_row(row: dict[str, Any]) -> SeedFamily:
    index = int(row["index"])
    domain = row["domain"]
    family = row["family"]
    failure_pattern = row.get("failure_pattern")
    for seed in seed_families(index):
        if seed.domain == domain and seed.family == family and seed.failure_pattern == failure_pattern:
            return seed
    raise ValueError(f"seed_not_found:index={index}:domain={domain}:family={family}:failure={failure_pattern}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blueprints", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--task-prefix", default="fgiso_v03_llm_smoke")
    args = parser.parse_args()

    payload = json.loads(args.blueprints.read_text(encoding="utf-8"))
    rows = payload.get("rows") or []
    tasks: list[dict[str, Any]] = []
    manifests: list[dict[str, Any]] = []
    for ordinal, row in enumerate(rows, start=1):
        seed = _seed_for_row(row)
        if seed.mode == CRM_AUXILIARY_TAG:
            continue
        blueprint = SurfaceBlueprint.model_validate(row["surface_blueprint"])
        task_id = f"{args.task_prefix}_{ordinal:06d}_{seed.domain}_{seed.family}"
        task, manifest = compile_task_from_seed(
            task_id, seed, blueprint, apply_anti_hackbench=False
        )
        if manifest.get("anti_hackbench", {}).get("ok") is False:
            continue
        manifest["surface_blueprint_source"] = payload.get("config", {})
        tasks.append(task)
        manifests.append(manifest)
    write_jsonl(args.output, tasks)
    write_jsonl(args.manifest, manifests)
    by_domain: dict[str, int] = {}
    for row in manifests:
        by_domain[row["domain"]] = by_domain.get(row["domain"], 0) + 1
    print({"tasks": str(args.output), "manifest": str(args.manifest), "count": len(tasks), "by_domain": by_domain})


if __name__ == "__main__":
    main()

