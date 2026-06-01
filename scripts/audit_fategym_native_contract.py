#!/usr/bin/env python3
"""Audit converted FATEGym task files against the tau2-native runtime contract."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK_GEN_ROOT = ROOT / "Task_generator"
TAU2_SRC = ROOT / "tau2-bench" / "src"
for path in (ROOT, TASK_GEN_ROOT, TAU2_SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym.paths import FATEGYM_TASKS_ROOT
from fategym_taskgen.native_task_contract import (
    FATEGYM_REGISTRY_DOMAINS,
    NATIVE_TASK_TOP_LEVEL_KEYS,
    assert_native_runtime_contract,
    infer_domain_from_task,
)
from tau2.registry import registry

FORBIDDEN_HOLDOUT_SPLITS = {"train", "val", "test", "small", "full"}


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks-dir", type=Path, default=FATEGYM_TASKS_ROOT)
    args = parser.parse_args()

    failures: list[dict] = []
    summary: dict[str, int] = {}
    for domain, registry_name in FATEGYM_REGISTRY_DOMAINS.items():
        task_path = args.tasks_dir / registry_name / "tasks.json"
        split_path = args.tasks_dir / registry_name / "split_tasks.json"
        rows = _load_json(task_path)
        splits = _load_json(split_path)
        ids = {row["id"] for row in rows}
        summary[registry_name] = len(rows)
        try:
            env = registry.get_env_constructor(registry_name)()
            policy = env.get_policy()
            if not policy or "FATEGYM_GENERALIZED_STABILITY_INSTRUCTION" in policy:
                raise ValueError("invalid_or_augmented_policy")
        except Exception as exc:  # noqa: BLE001 - audit reports all contract failures.
            failures.append({"domain": registry_name, "reason": f"env_policy:{exc}"})
        for row in rows:
            try:
                if set(row) != set(NATIVE_TASK_TOP_LEVEL_KEYS):
                    raise ValueError(f"non_native_top_level_keys:{sorted(set(row) - set(NATIVE_TASK_TOP_LEVEL_KEYS))}")
                if infer_domain_from_task(row) != domain:
                    raise ValueError("domain_inference_mismatch")
                assert_native_runtime_contract(row)
            except Exception as exc:  # noqa: BLE001
                failures.append({"domain": registry_name, "task_id": row.get("id"), "reason": str(exc)})
        for split_name, split_ids in splits.items():
            if split_name in FORBIDDEN_HOLDOUT_SPLITS:
                failures.append({"domain": registry_name, "split": split_name, "reason": "holdout_split_not_allowed_for_sft_generation"})
            missing = sorted(set(split_ids) - ids)
            if missing:
                failures.append({"domain": registry_name, "split": split_name, "reason": f"missing_ids:{missing[:5]}"})
            if set(split_ids) != ids:
                failures.append({"domain": registry_name, "split": split_name, "reason": "split_does_not_include_all_tasks"})
        for left, right in (("train", "val"), ("train", "test"), ("val", "test")):
            if left in splits and right in splits:
                overlap = sorted(set(splits[left]) & set(splits[right]))
                if overlap:
                    failures.append({"domain": registry_name, "reason": f"split_overlap:{left}:{right}:{overlap[:5]}"})

    report = {"summary": summary, "failures": failures}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
