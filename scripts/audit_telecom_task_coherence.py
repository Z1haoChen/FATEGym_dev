#!/usr/bin/env python3
"""Audit telecom golden actions vs env_assertions (coherence before synthesis at scale)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from fategym.paths import FATEGYM_TASKS_ROOT
from fategym.telecom_init import expand_initialization_actions


def _domain_actions(task: dict) -> list[dict]:
    return list((task.get("evaluation_criteria") or {}).get("actions") or [])


def _initial_data_enabled(task: dict) -> bool | None:
    init = (task.get("initial_state") or {}).get("initialization_data") or {}
    agent_data = init.get("agent_data") or {}
    device = agent_data.get("device") or {}
    value = device.get("data_enabled")
    return value if isinstance(value, bool) else None


def audit_task(task: dict) -> list[str]:
    issues: list[str] = []
    tid = task.get("id", "")
    actions = _domain_actions(task)
    assertions = (task.get("evaluation_criteria") or {}).get("env_assertions") or []
    user_names = [a["name"] for a in actions if a.get("requestor") == "user"]
    official, legacy = expand_initialization_actions(task)

    if legacy:
        issues.append(f"legacy_init:{[a.get('func_name') for a in legacy]}")
    if not any(a.get("func_name") == "set_user_info" for a in official):
        issues.append("missing_set_user_info")

    for assertion in assertions:
        func = assertion.get("func_name")
        if func == "assert_internet_speed" and "toggle_data" in user_names:
            if user_names.count("toggle_data") % 2 == 1 and _initial_data_enabled(task) is not False:
                issues.append("odd_toggle_data_with_excellent_speed_assert")
        if func == "assert_mobile_data_status" and assertion.get("arguments", {}).get(
            "expected_status"
        ):
            if "refuel_data" not in [a.get("name") for a in actions if a.get("requestor") == "assistant"]:
                if "refuel" in tid:
                    issues.append("refuel_family_missing_refuel_action")

    init_funcs = [
        a.get("func_name") for a in (task.get("initial_state") or {}).get("initialization_actions") or []
    ]
    if "exceed_mobile_data_usage" in init_funcs:
        issues.append("deprecated_init:exceed_mobile_data_usage")
    if "turn_mobile_data_off" in init_funcs:
        issues.append("deprecated_init:turn_mobile_data_off")

    return issues


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--tasks",
        type=Path,
        default=FATEGYM_TASKS_ROOT / "fategym-telecom" / "tasks.json",
    )
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    rows = json.loads(args.tasks.read_text(encoding="utf-8"))
    if args.limit:
        rows = rows[: args.limit]
    bad = []
    for row in rows:
        issues = audit_task(row)
        if issues:
            bad.append({"task_id": row.get("id"), "issues": issues})
    report = {"total": len(rows), "issues": len(bad), "samples": bad[:50]}
    print(json.dumps(report, indent=2))
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
