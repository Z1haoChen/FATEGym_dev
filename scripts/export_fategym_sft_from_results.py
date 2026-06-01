#!/usr/bin/env python3
"""Export strict SFT rows from native tau2 SimulationRun results.json."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASK_GENERATOR = ROOT / "Task_generator"
for path in (ROOT, TASK_GENERATOR, ROOT / "tau2-bench" / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tau2.data_model.message import Message
from tau2.data_model.simulation import Results, SimulationRun, TerminationReason
from tau2.data_model.tasks import Task
from tau2.evaluator.evaluator import EvaluationType, evaluate_simulation
from tau2.orchestrator.modes import CommunicationMode
from tau2.registry import registry

from fategym.paths import FATEGYM_TASKS_ROOT
from fategym_taskgen.disclosure_audit import audit_task

NORMAL_TERMINATIONS = {TerminationReason.AGENT_STOP, TerminationReason.USER_STOP}
HIDDEN_MARKERS = (
    "hidden truth",
    "hidden answer",
    "hidden verifier",
    "hidden evaluation",
    "hidden task",
    "verifier",
    "evaluation_criteria",
    "reward_basis",
    "known_info",
    "unknown_info",
    "task_instructions",
    "failure_pattern",
)
NATURAL_LANGUAGE_ID_PATTERNS = (
    (re.compile(r"\bcredit_card_fg_[A-Za-z0-9_:-]+\b"), "the credit card on file"),
    (re.compile(r"\bgift_card_fg_[A-Za-z0-9_:-]+\b"), "the gift card on file"),
    (re.compile(r"\bpayment_fg_[A-Za-z0-9_:-]+\b"), "the payment method on file"),
    (re.compile(r"\bfg_item_[A-Za-z0-9_:-]+\b"), "the item"),
    (re.compile(r"\bfg_line_[A-Za-z0-9_:-]+\b"), "the phone line"),
    (re.compile(r"\bfg_user_[A-Za-z0-9_:-]+\b"), "the customer account"),
)


def _sanitize_natural_content(content: str | None) -> str:
    text = content or ""
    for pattern, replacement in NATURAL_LANGUAGE_ID_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _openai_messages(messages: list[Message], policy: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [{"role": "system", "content": policy}]
    for message in messages:
        if message.role == "system":
            continue
        role = str(message.role)
        if role == "assistant" and message.tool_calls:
            payload: dict[str, Any] = {"role": "assistant", "content": ""}
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=False),
                    },
                }
                for call in message.tool_calls
            ]
        elif role == "tool":
            payload = {
                "role": "tool",
                "content": message.content or "",
                "tool_call_id": message.id,
            }
        elif role in {"assistant", "user"}:
            payload = {"role": role, "content": _sanitize_natural_content(message.content)}
        else:
            continue
        rows.append(payload)
    return rows


def _has_hidden_leak(messages: list[Message]) -> bool:
    for message in messages:
        if str(message.role) not in {"assistant", "user"}:
            continue
        payload = str(message.content or "").lower()
        if any(marker in payload for marker in HIDDEN_MARKERS):
            return True
    return False


def _info_domain(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get("domain")
    return getattr(value, "domain", None)


def _registry_domain(domain: str | None, task_id: str) -> str:
    if domain in {"fategym-retail", "fategym-airline", "fategym-telecom"}:
        return str(domain)
    if domain in {"retail", "airline", "telecom"}:
        return f"fategym-{domain}"
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id:
            return f"fategym-{candidate}"
    raise ValueError(f"cannot_infer_registry_domain:{task_id}:{domain}")


def _load_converted_tasks() -> dict[str, Task]:
    tasks: dict[str, Task] = {}
    for domain in ("retail", "airline", "telecom"):
        path = FATEGYM_TASKS_ROOT / f"fategym-{domain}" / "tasks.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            task = Task.model_validate(row)
            tasks[task.id] = task
    return tasks


def _classify_failure(
    *,
    reason: str,
    reward: float | None,
    termination_reason: Any,
    reward_info: dict[str, Any] | None,
    disclosure_findings: list[dict[str, Any]] | None = None,
    messages: list[Message] | None = None,
) -> tuple[str, list[str]]:
    """Best-effort failure taxonomy for rollout triage.

    This is deliberately conservative: clear task/data/runtime issues are
    separated from ordinary model errors, while ambiguous evaluator failures
    are left reviewable instead of being silently treated as training signal.
    """
    notes: list[str] = []
    termination = str(termination_reason or "")
    info = reward_info or {}
    breakdown = info.get("reward_breakdown") or {}
    disclosure_errors = [
        finding
        for finding in (disclosure_findings or [])
        if finding.get("severity") == "error"
    ]

    if reason == "hidden_marker_in_messages":
        return "task_design_issue", ["hidden_marker_visible_in_messages"]
    if reason == "missing_task_for_recompute":
        return "gold_answer_issue", ["missing_task_for_reward_recompute"]
    if reason == "missing_reward":
        return "provider_runtime", ["simulation_missing_reward_info"]
    if reason == "abnormal_termination":
        if any(token in termination for token in ("infrastructure", "timeout", "too_many_errors")):
            return "provider_runtime", [f"termination={termination}"]
        return "model_error", [f"termination={termination}"]
    if reason != "reward_below_threshold":
        return "model_error", [f"reason={reason}"]
    if disclosure_errors:
        return (
            "task_design_issue",
            [f"disclosure_gap={finding.get('reason')}:{finding.get('action_name') or 'surface'}" for finding in disclosure_errors[:6]],
        )

    if reward is not None:
        notes.append(f"reward={reward}")
    zero_components = [str(key) for key, value in breakdown.items() if value == 0 or value == 0.0]
    if zero_components:
        notes.append("zero_components=" + ",".join(sorted(zero_components)))

    action_checks = info.get("action_checks") or []
    missed_actions = [
        (check.get("action") or {}).get("name")
        for check in action_checks
        if check.get("action_match") is False
    ]
    if missed_actions:
        notes.append("missed_actions=" + ",".join(str(name) for name in missed_actions if name))

    message_text = " ".join(
        str(getattr(message, "content", "") or "").lower()
        for message in (messages or [])
        if getattr(message, "role", None) == "user"
    )
    user_lacks_facts = any(
        marker in message_text
        for marker in (
            "i need to find",
            "need to find",
            "i'll call back",
            "i will call back",
            "let me check",
            "don't have",
            "do not have",
            "not have the",
            "locate the",
            "retrieve the",
        )
    )
    missed_writes = [
        name
        for name in missed_actions
        if name
        and name
        in {
            "modify_pending_order_items",
            "modify_pending_order_address",
            "modify_pending_order_payment",
            "modify_user_address",
            "return_delivered_order_items",
            "exchange_delivered_order_items",
            "update_reservation_flights",
            "update_reservation_baggages",
            "book_reservation",
            "send_certificate",
            "refuel_data",
            "send_payment_request",
            "transfer_to_human_agents",
        }
    ]
    if user_lacks_facts and missed_writes:
        return "user_sim_prompt_issue", notes + ["user_stopped_or_lacked_business_fact"]

    db_reward = (info.get("db_check") or {}).get("db_reward")
    nl_checks = info.get("nl_assertions") or []
    nl_failed = any(check.get("met") is False for check in nl_checks if isinstance(check, dict))
    comm_checks = info.get("communicate_checks") or []
    comm_failed = any(
        check.get("met") is False or check.get("communicate_match") is False
        for check in comm_checks
        if isinstance(check, dict)
    )

    if db_reward == 0 or "DB" in zero_components:
        return "model_error", notes or ["db_mismatch"]
    if "ACTION" in zero_components:
        return "model_error", notes or ["action_mismatch"]
    if nl_failed or "NL_ASSERTION" in zero_components:
        return "user_sim_prompt_issue", notes or ["nl_assertion_failed_review_needed"]
    if comm_failed or "COMMUNICATE" in zero_components:
        return "model_error", notes or ["communicate_requirement_not_met"]
    if "ENV_ASSERTION" in zero_components:
        return "model_error", notes or ["env_assertion_failed"]
    return "model_error", notes or ["reward_below_threshold"]


def _recompute_reward(sim: SimulationRun, task: Task, domain: str) -> tuple[float, dict[str, Any]]:
    reward_info = evaluate_simulation(
        simulation=sim,
        task=task,
        evaluation_type=EvaluationType.ALL,
        solo_mode=False,
        domain=domain,
        mode=CommunicationMode(sim.mode),
    )
    sim.reward_info = reward_info
    return float(reward_info.reward), reward_info.model_dump(mode="json")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--failure-ledger", type=Path, default=None)
    parser.add_argument("--min-reward", type=float, default=0.999999)
    parser.add_argument(
        "--allow-abnormal-termination",
        action="store_true",
        help="Export reward-passing rows even if termination was not user_stop/agent_stop",
    )
    parser.add_argument(
        "--recompute-reward",
        action="store_true",
        help="Re-evaluate each simulation with current task definitions before filtering.",
    )
    args = parser.parse_args()

    payload = json.loads(args.results.read_text(encoding="utf-8"))
    results = Results.model_validate(payload)
    result_tasks = {task.id: task for task in results.tasks}
    converted_tasks = _load_converted_tasks() if args.recompute_reward else {}
    exported: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for sim_raw in results.simulations:
        sim = SimulationRun.model_validate(sim_raw)
        domain = _registry_domain(_info_domain(sim.info) or _info_domain(results.info), sim.task_id)
        recomputed_info = None
        if args.recompute_reward:
            task = converted_tasks.get(sim.task_id) or result_tasks.get(sim.task_id)
            if task is None:
                rejected.append(
                    {
                        "id": sim.id,
                        "task_id": sim.task_id,
                        "failure_type": "gold_answer_issue",
                        "reward": None,
                        "termination_reason": sim.termination_reason,
                        "reason": "missing_task_for_recompute",
                    }
                )
                continue
            reward, recomputed_info = _recompute_reward(sim, task, domain)
        else:
            task = result_tasks.get(sim.task_id)
            reward = sim.reward_info.reward if sim.reward_info is not None else None
        messages = sim.messages or []
        reason = None
        if reward is None:
            reason = "missing_reward"
        elif reward < args.min_reward:
            reason = "reward_below_threshold"
        elif not args.allow_abnormal_termination and sim.termination_reason not in NORMAL_TERMINATIONS:
            reason = "abnormal_termination"
        elif _has_hidden_leak(messages):
            reason = "hidden_marker_in_messages"
        if reason is not None:
            disclosure_findings: list[dict[str, Any]] = []
            if task is not None:
                disclosure_findings = [
                    finding.model_dump()
                    for finding in audit_task(task.model_dump(mode="json"))
                ]
            failure_type, triage_notes = _classify_failure(
                reason=reason,
                reward=reward,
                termination_reason=sim.termination_reason,
                reward_info=recomputed_info,
                disclosure_findings=disclosure_findings,
                messages=messages,
            )
            rejected.append(
                {
                    "id": sim.id,
                    "task_id": sim.task_id,
                    "domain": domain,
                    "failure_type": failure_type,
                    "reward": reward,
                    "termination_reason": sim.termination_reason,
                    "reason": reason,
                    "triage_notes": triage_notes,
                    "disclosure_findings": disclosure_findings,
                    "reward_info": recomputed_info,
                }
            )
            continue
        env = registry.get_env_constructor(domain)()
        policy = env.get_policy()
        exported.append(
            {
                "id": sim.id,
                "task_id": sim.task_id,
                "domain": domain,
                "messages": _openai_messages(messages, policy),
                "reward": reward,
                "termination_reason": sim.termination_reason,
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for row in exported:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    if args.failure_ledger:
        args.failure_ledger.parent.mkdir(parents=True, exist_ok=True)
        with args.failure_ledger.open("w", encoding="utf-8") as handle:
            for row in rejected:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(
        f"exported {len(exported)} rows -> {args.output}; "
        f"rejected {len(rejected)}"
        + (f" -> {args.failure_ledger}" if args.failure_ledger else "")
    )


if __name__ == "__main__":
    main()
