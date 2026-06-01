#!/usr/bin/env python3
"""Golden replay audit: one compiled task per seed, expect reward=1.0."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT, FATEGYM_V1_ROOT / "tau2-bench" / "src"):
    sys.path.insert(0, str(path))

from tau2.data_model.tasks import RewardType, Task
from tau2.environment.toolkit import get_tool_types
from tau2.evaluator.evaluator_action import ActionEvaluator
from tau2.evaluator.evaluator_communicate import CommunicateEvaluator
from tau2.evaluator.evaluator_env import EnvironmentEvaluator
from tau2.registry import registry

from fategym.golden import build_golden_simulation
from fategym_taskgen.blueprint_generator import deterministic_surface_blueprint
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.seeds.catalog import build_expanded_catalog

DOMAIN_TO_REGISTRY = {
    "retail": "fategym-retail",
    "airline": "fategym-airline",
    "telecom": "fategym-telecom",
}


def _evaluate_without_nl(task: Task, domain: str, sim) -> tuple[float, dict]:
    basis = set(task.evaluation_criteria.reward_basis or [])
    reward = 1.0
    breakdown: dict = {}
    env_ctor = registry.get_env_constructor(domain)
    env = env_ctor()
    tool_types = None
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
        breakdown.update(action_info.reward_breakdown or {})
        reward *= float(action_info.reward)
    if RewardType.COMMUNICATE in basis:
        comm_info = CommunicateEvaluator.calculate_reward(task=task, full_trajectory=sim.messages)
        breakdown.update(comm_info.reward_breakdown or {})
        reward *= float(comm_info.reward)
    if RewardType.NL_ASSERTION in basis:
        breakdown["NL_ASSERTION"] = "skipped_no_llm_for_golden_audit"
    return reward, breakdown


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=TASK_GEN_ROOT / "data/output/golden_per_seed_report.json")
    args = parser.parse_args()

    catalog = build_expanded_catalog(0)
    failures: list[dict] = []
    for i, seed in enumerate(catalog):
        task_id = f"fg_{seed.domain}_{seed.failure_pattern}"
        blueprint = deterministic_surface_blueprint(seed, i)
        task_dict, _ = compile_task_from_seed(task_id, seed, blueprint, apply_anti_hackbench=False)
        task = Task.model_validate(task_dict)
        domain = DOMAIN_TO_REGISTRY[seed.domain]
        env_ctor = registry.get_env_constructor(domain)
        env = env_ctor()
        sim = build_golden_simulation(env, task)
        reward, breakdown = _evaluate_without_nl(task, domain, sim)
        if reward < 1.0:
            failures.append(
                {
                    "failure_pattern": seed.failure_pattern,
                    "domain": seed.domain,
                    "reward": reward,
                    "breakdown": {str(k): v for k, v in breakdown.items()},
                }
            )

    report = {
        "total": len(catalog),
        "passed": len(catalog) - len(failures),
        "failed": len(failures),
        "failures": failures,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"total": report["total"], "passed": report["passed"], "failed": report["failed"]}))
    if failures:
        for item in failures[:10]:
            print(item["failure_pattern"], item.get("breakdown"))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
