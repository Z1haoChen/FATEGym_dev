#!/usr/bin/env python3
"""Audit FATEGym telecom native-runtime differences.

This check focuses on differences that can pollute generated trajectories even
when agent tool signatures match native tau2 telecom.
"""

from __future__ import annotations

import argparse
import inspect
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASK_GENERATOR = ROOT / "Task_generator"
TAU2_SRC = ROOT / "tau2-bench" / "src"
for path in (ROOT, TASK_GENERATOR, TAU2_SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tau2.environment.toolkit import get_tool_types
from tau2.registry import registry

from fategym.paths import FATEGYM_TASKS_ROOT
from fategym.world.runtime import TelecomWorld


def _tool_names(toolkit: Any | None) -> set[str]:
    if toolkit is None:
        return set()
    return set(get_tool_types(toolkit) or {})


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--tasks",
        type=Path,
        default=FATEGYM_TASKS_ROOT / "fategym-telecom" / "tasks.json",
    )
    parser.add_argument(
        "--native-tasks",
        type=Path,
        default=ROOT / "tau2-bench/data/tau2/domains/telecom/tasks.json",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "Task_generator/data/output/telecom_native_special_150.json",
    )
    args = parser.parse_args()

    native_env = registry.get_env_constructor("telecom")()
    fategym_env = registry.get_env_constructor("fategym-telecom")()
    native_agent_tools = _tool_names(native_env.tools)
    fategym_agent_tools = _tool_names(fategym_env.tools)
    native_user_tools = _tool_names(native_env.user_tools)
    fategym_user_tools = _tool_names(fategym_env.user_tools)

    tasks = _load_json(args.tasks)
    user_action_counts: Counter[str] = Counter()
    assistant_action_counts: Counter[str] = Counter()
    t2_assertions: Counter[str] = Counter()
    invalid_assistant_actions: list[dict[str, Any]] = []
    extra_user_action_rows: list[dict[str, Any]] = []
    for row in tasks:
        criteria = row.get("evaluation_criteria") or {}
        basis = set(criteria.get("reward_basis") or [])
        for action in criteria.get("actions") or []:
            name = str(action.get("name") or "")
            requestor = str(action.get("requestor") or "assistant")
            if requestor == "user":
                user_action_counts[name] += 1
                if name in (fategym_user_tools - native_user_tools):
                    extra_user_action_rows.append({"task_id": row.get("id"), "tool": name})
            else:
                assistant_action_counts[name] += 1
                if name not in fategym_agent_tools:
                    invalid_assistant_actions.append({"task_id": row.get("id"), "tool": name})
        if "ACTION" in basis:
            for assertion in criteria.get("env_assertions") or []:
                t2_assertions[str(assertion.get("func_name") or "")] += 1

    native_t2_assertions: Counter[str] = Counter()
    for row in _load_json(args.native_tasks):
        criteria = row.get("evaluation_criteria") or {}
        if "ACTION" in set(criteria.get("reward_basis") or []):
            for assertion in criteria.get("env_assertions") or []:
                native_t2_assertions[str(assertion.get("func_name") or "")] += 1
    t2_unknown_functions = sorted(set(t2_assertions) - set(native_t2_assertions))

    env_source = inspect.getsource(type(fategym_env))
    world_tool_methods = sorted(
        name for name in dir(TelecomWorld) if name.startswith("world_tool_")
    )
    extra_user_tools = sorted(fategym_user_tools - native_user_tools)
    report = {
        "task_count": len(tasks),
        "agent_tools": {
            "native_count": len(native_agent_tools),
            "fategym_count": len(fategym_agent_tools),
            "missing": sorted(native_agent_tools - fategym_agent_tools),
            "extra": sorted(fategym_agent_tools - native_agent_tools),
        },
        "user_tools": {
            "native_count": len(native_user_tools),
            "fategym_count": len(fategym_user_tools),
            "missing": sorted(native_user_tools - fategym_user_tools),
            "extra": extra_user_tools,
            "extra_user_action_rows": extra_user_action_rows[:50],
            "extra_user_action_count": len(extra_user_action_rows),
        },
        "actions": {
            "assistant": dict(sorted(assistant_action_counts.items())),
            "user": dict(sorted(user_action_counts.items())),
            "invalid_assistant_actions": invalid_assistant_actions,
        },
        "t2_assertions": {
            "fategym": dict(sorted(t2_assertions.items())),
            "native": dict(sorted(native_t2_assertions.items())),
            "unknown_functions": t2_unknown_functions,
            "uses_native_functions": not t2_unknown_functions,
            "distribution_note": (
                "Counts may differ because FATEGym 150 is a sampled synthetic set; "
                "semantic alignment is based on function compatibility."
            ),
        },
        "world_bridge": {
            "make_tool_call_routes_user_to_world_tool": "world_tool_" in env_source,
            "world_tool_method_count": len(world_tool_methods),
            "world_tool_methods": world_tool_methods,
            "training_risk": False,
            "note": "Bridge is env-internal; exported assistant targets must still be checked after rollouts.",
        },
        "failures": [],
        "warnings": [],
    }
    if report["agent_tools"]["missing"] or report["agent_tools"]["extra"]:
        report["failures"].append("agent_tool_contract_mismatch")
    if invalid_assistant_actions:
        report["failures"].append("assistant_action_not_in_fategym_agent_tools")
    if extra_user_action_rows:
        report["warnings"].append("fategym_user_actions_use_extra_user_tool")
    if t2_unknown_functions:
        report["warnings"].append("t2_assertion_functions_not_seen_in_native_action_tasks")
    if report["world_bridge"]["make_tool_call_routes_user_to_world_tool"]:
        report["warnings"].append("world_tool_bridge_present_env_internal")

    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(text + "\n", encoding="utf-8")
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
