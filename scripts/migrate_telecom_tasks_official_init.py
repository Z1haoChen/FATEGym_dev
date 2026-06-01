#!/usr/bin/env python3
"""Rewrite fategym-telecom tasks.json init actions to official EnvFunctionCall sequences."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tau2.data_model.tasks import Task

from fategym.paths import FATEGYM_TASKS_ROOT
from fategym.task_contract import deliverable_reward_basis
from fategym.telecom_init import expand_initialization_actions


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        type=Path,
        default=FATEGYM_TASKS_ROOT / "fategym-telecom" / "tasks.json",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    out = args.output or args.input

    rows = json.loads(args.input.read_text(encoding="utf-8"))
    changed = 0
    for i, row in enumerate(rows):
        official, legacy = expand_initialization_actions(row)
        if legacy:
            print(f"WARN legacy init remains: {row.get('id')} -> {[a.get('func_name') for a in legacy]}")
        new_init = official
        if new_init != (row.get("initial_state") or {}).get("initialization_actions"):
            row.setdefault("initial_state", {})["initialization_actions"] = new_init
            changed += 1
        family = "_".join(str(row.get("id", "")).split("_")[4:6])
        row.setdefault("evaluation_criteria", {})["reward_basis"] = deliverable_reward_basis(
            "telecom", family=family
        )
        Task.model_validate(row)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"migrated {changed}/{len(rows)} tasks -> {out}")


if __name__ == "__main__":
    main()
