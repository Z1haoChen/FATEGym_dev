#!/usr/bin/env python3
"""Golden-reference evaluate_simulation audit for all Fategym v04 tasks."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK_GEN_ROOT = ROOT / "Task_generator"
TAU2_SRC = ROOT / "tau2-bench" / "src"
for path in (ROOT, TASK_GEN_ROOT, TAU2_SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tau2.data_model.tasks import RewardType, Task
from tau2.evaluator.evaluator import EvaluationType, evaluate_simulation
from tau2.evaluator.evaluator_action import ActionEvaluator
from tau2.evaluator.evaluator_communicate import CommunicateEvaluator
from tau2.evaluator.evaluator_env import EnvironmentEvaluator
from tau2.environment.toolkit import get_tool_types
from tau2.orchestrator.modes import CommunicationMode
from tau2.registry import registry

from fategym.golden import build_golden_simulation
from fategym.paths import FATEGYM_TASKS_ROOT, V04_TASKS_JSONL

DOMAIN_TO_REGISTRY = {
    "retail": "fategym-retail",
    "airline": "fategym-airline",
    "telecom": "fategym-telecom",
}


def _domain_from_task(row: dict) -> str:
    domain = row.get("domain")
    if domain:
        return str(domain)
    task_id = str(row.get("id") or "")
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id:
            return candidate
    raise ValueError(f"cannot_infer_domain:{task_id}")


def _evaluate_without_nl(sim, task: Task, domain: str) -> tuple[float, dict]:
    basis = set(task.evaluation_criteria.reward_basis or [])
    reward = 1.0
    breakdown: dict = {}
    tool_types = None
    env_ctor = registry.get_env_constructor(domain)
    env = env_ctor()
    if env.tools is not None:
        tool_types = get_tool_types(env.tools)
    if env.user_tools is not None:
        user_tool_types = get_tool_types(env.user_tools)
        tool_types = {**(tool_types or {}), **user_tool_types}

    if basis & {RewardType.DB, RewardType.ENV_ASSERTION}:
        env_info = EnvironmentEvaluator.calculate_reward(
            environment_constructor=env_ctor,
            task=task,
            full_trajectory=sim.messages,
            solo_mode=False,
        )
        breakdown.update(env_info.reward_breakdown or {})
        reward *= float(env_info.reward)
    if RewardType.ACTION in basis:
        action_info = ActionEvaluator.calculate_reward(
            task=task, full_trajectory=sim.messages, tool_types=tool_types
        )
        reward *= float(action_info.reward)
    if RewardType.COMMUNICATE in basis:
        comm_info = CommunicateEvaluator.calculate_reward(task=task, full_trajectory=sim.messages)
        reward *= float(comm_info.reward)
    if RewardType.NL_ASSERTION in basis:
        breakdown["NL_ASSERTION"] = "skipped_no_llm_for_golden_audit"
    return reward, breakdown


def _jsonable(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


def _evaluate_native(sim, task: Task, domain: str) -> tuple[float, dict]:
    reward_info = evaluate_simulation(
        simulation=sim,
        task=task,
        evaluation_type=EvaluationType.ALL,
        solo_mode=False,
        domain=domain,
        mode=CommunicationMode.HALF_DUPLEX,
    )
    return float(reward_info.reward), _jsonable(reward_info)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks-jsonl", type=Path, default=V04_TASKS_JSONL)
    parser.add_argument("--tasks-dir", type=Path, default=FATEGYM_TASKS_ROOT)
    parser.add_argument("--use-converted", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument(
        "--mode",
        choices=["native", "sanity-no-nl"],
        default="native",
        help=(
            "native calls tau2.evaluate_simulation(EvaluationType.ALL); "
            "sanity-no-nl is a fast task self-consistency check and skips NL_ASSERTION."
        ),
    )
    args = parser.parse_args()

    rows: list[Task] = []
    if args.use_converted:
        for domain in ("retail", "airline", "telecom"):
            path = args.tasks_dir / f"fategym-{domain}" / "tasks.json"
            for row in json.loads(path.read_text(encoding="utf-8")):
                rows.append(Task.model_validate(row))
    else:
        for line in args.tasks_jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(Task.model_validate(json.loads(line)))

    if args.limit:
        rows = rows[: args.limit]

    failures: list[dict] = []
    summary = Counter()
    for task in rows:
        domain = _domain_from_task(task.model_dump())
        reg_domain = DOMAIN_TO_REGISTRY[domain]
        env = registry.get_env_constructor(reg_domain)()
        sim = build_golden_simulation(env, task)
        if args.mode == "native":
            reward, breakdown = _evaluate_native(sim, task, reg_domain)
        else:
            reward, breakdown = _evaluate_without_nl(sim, task, reg_domain)
        ok = reward >= 0.999999
        summary["total"] += 1
        summary["pass" if ok else "fail"] += 1
        if not ok:
            failures.append(
                {
                    "task_id": task.id,
                    "domain": domain,
                    "reward": reward,
                    "breakdown": breakdown,
                }
            )

    report = {
        "total": summary["total"],
        "pass": summary["pass"],
        "fail": summary["fail"],
        "failures": failures[:50],
    }
    print(json.dumps(report, indent=2))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    sys.exit(1 if summary["fail"] else 0)


if __name__ == "__main__":
    main()
