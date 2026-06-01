#!/usr/bin/env python3
"""Convert v04 Fategym jsonl tasks into per-domain tau2 task files."""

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

from tau2.data_model.tasks import Task

from fategym.paths import FATEGYM_TASKS_ROOT, V04_TASKS_JSONL
from fategym_taskgen.native_task_contract import (
    assert_native_runtime_contract,
    extra_top_level_keys,
    infer_domain_from_task,
    to_native_task_row,
)


def _domain_from_task(row: dict) -> str:
    return infer_domain_from_task(row)


def _all_task_mapping(rows: list[dict], *, split_name: str = "base") -> dict[str, list[str]]:
    """Return one compatibility mapping containing every task id.

    FATEGym generated tasks are SFT fuel, not held-out eval data. The runner
    should normally omit --task-split and load all rows from tasks.json.
    """
    ids = [row["id"] for row in rows]
    return {split_name: ids}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=V04_TASKS_JSONL)
    parser.add_argument("--output-root", type=Path, default=FATEGYM_TASKS_ROOT)
    parser.add_argument(
        "--split-name",
        default="base",
        help="Compatibility split name containing every task id. Rollout should omit --task-split.",
    )
    args = parser.parse_args()

    buckets: dict[str, list[dict]] = {"retail": [], "airline": [], "telecom": []}
    stripped_extra: dict[str, int] = {}
    for line in args.input.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        domain = _domain_from_task(row)
        assert_native_runtime_contract(row)
        native_row = to_native_task_row(row)
        Task.model_validate(native_row)
        extras = extra_top_level_keys(row)
        if extras:
            stripped_extra[domain] = stripped_extra.get(domain, 0) + 1
        buckets[domain].append(native_row)

    for domain, rows in buckets.items():
        out_dir = args.output_root / f"fategym-{domain}"
        out_dir.mkdir(parents=True, exist_ok=True)
        tasks_path = out_dir / "tasks.json"
        tasks_path.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        split_path = out_dir / "split_tasks.json"
        splits = _all_task_mapping(rows, split_name=args.split_name)
        split_path.write_text(
            json.dumps(splits, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"{domain}: {len(rows)} tasks -> {tasks_path} "
            f"({args.split_name}={len(splits[args.split_name])} "
            f"stripped_extra_rows={stripped_extra.get(domain, 0)})"
        )


if __name__ == "__main__":
    main()
