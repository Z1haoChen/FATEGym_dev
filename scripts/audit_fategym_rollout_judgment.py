#!/usr/bin/env python3
"""Create a tau2-style judgment ledger for FATEGym rollout rows."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
NORMAL_TERMINATIONS = {"user_stop", "agent_stop", "TerminationReason.USER_STOP", "TerminationReason.AGENT_STOP"}
EXPECTED_AGENT_LLM = "openai/qwen3_5_9b_agent"
EXPECTED_USER_LLM = "dashscope/qwen3.6-plus"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _load_manifest(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in _read_jsonl(path):
        task_id = str(row.get("id") or "")
        if task_id:
            out[task_id] = row
    return out


def _result_path(prefix: str, domain: str, task_idx: int) -> Path:
    run_name = f"{prefix}_{domain}_task{task_idx:03d}"
    return ROOT / "tau2-bench/data/simulations" / run_name / "results.json"


def _result_data(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _simulation(data: dict[str, Any]) -> dict[str, Any]:
    sims = data.get("simulations") or []
    if not sims:
        return {}
    return sims[0] or {}


def _messages_from_results(data: dict[str, Any]) -> list[dict[str, Any]]:
    return _simulation(data).get("messages") or []


def _reward_info_from_results(data: dict[str, Any]) -> dict[str, Any]:
    return _simulation(data).get("reward_info") or {}


def _call_name(call: dict[str, Any]) -> str | None:
    function = call.get("function") or {}
    return function.get("name") or call.get("name")


def _assistant_tool_names(messages: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for message in messages:
        if str(message.get("role")) != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            name = _call_name(call)
            if name:
                names.append(str(name))
    return names


def _assistant_tool_calls(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for message in messages:
        if str(message.get("role")) != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            name = _call_name(call)
            if not name:
                continue
            function = call.get("function") or {}
            args = function.get("arguments") if "arguments" in function else call.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append({"name": str(name), "arguments": args or {}})
    return calls


def _canonical(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _canonical(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    return str(value) if value is not None else None


def _matching_expected_actions(reward_info: dict[str, Any], messages: list[dict[str, Any]]) -> list[str]:
    """Return missed action names whose compare_args exactly match an observed assistant call."""
    observed = _assistant_tool_calls(messages)
    matches: list[str] = []
    for check in reward_info.get("action_checks") or []:
        if check.get("action_match") is not False:
            continue
        action = check.get("action") or {}
        name = str(action.get("name") or "")
        expected_args = action.get("arguments") or {}
        compare_args = action.get("compare_args") or []
        for call in observed:
            if call["name"] != name:
                continue
            actual_args = call.get("arguments") or {}
            if all(_canonical(actual_args.get(key)) == _canonical(expected_args.get(key)) for key in compare_args):
                matches.append(name)
                break
    return sorted(set(matches))


def _assistant_tool_content_rows(messages: list[dict[str, Any]]) -> int:
    return sum(
        1
        for message in messages
        if str(message.get("role")) == "assistant"
        and str(message.get("content") or "").strip()
        and message.get("tool_calls")
    )


def _multi_tool_rows(messages: list[dict[str, Any]]) -> int:
    return sum(1 for message in messages if len(message.get("tool_calls") or []) > 1)


def _has_stop(messages: list[dict[str, Any]]) -> bool:
    return any(
        str(message.get("role")) == "user" and "###STOP###" in str(message.get("content") or "")
        for message in messages
    )


def _has_transfer(messages: list[dict[str, Any]]) -> bool:
    return any(
        str(message.get("role")) == "user" and "###TRANSFER###" in str(message.get("content") or "")
        for message in messages
    )


def _hidden_marker_rows(messages: list[dict[str, Any]]) -> int:
    markers = ("hidden truth", "hidden answer", "evaluation_criteria", "reward_basis", "failure_pattern")
    count = 0
    for message in messages:
        if str(message.get("role")) not in {"assistant", "user"}:
            continue
        text = str(message.get("content") or "").lower()
        if any(marker in text for marker in markers):
            count += 1
    return count


def _reward_breakdown(row: dict[str, Any]) -> dict[str, Any]:
    return row.get("reward_breakdown") or {}


def _missed_actions(reward_info: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for check in reward_info.get("action_checks") or []:
        if check.get("action_match") is False:
            action = check.get("action") or {}
            name = action.get("name")
            if name:
                out.append(str(name))
    return out


def _route_ok(result_data: dict[str, Any]) -> bool:
    info = result_data.get("info") or {}
    agent = (info.get("agent_info") or {}).get("llm")
    user = (info.get("user_info") or {}).get("llm")
    return agent == EXPECTED_AGENT_LLM and user == EXPECTED_USER_LLM


def _failed_reward_components(reward_info: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    breakdown = reward_info.get("reward_breakdown") or {}
    reward_basis = set(reward_info.get("reward_basis") or breakdown.keys())
    for component, value in breakdown.items():
        if value != 1 and value != 1.0:
            failures.append(str(component))
    if "DB" in reward_basis and (reward_info.get("db_check") or {}).get("db_match") is False:
        failures.append("DB")
    for assertion in reward_info.get("env_assertions") or []:
        if "ENV_ASSERTION" in reward_basis and assertion.get("met") is False:
            failures.append("ENV_ASSERTION")
    for assertion in reward_info.get("nl_assertions") or []:
        if "NL_ASSERTION" in reward_basis and assertion.get("met") is False:
            failures.append("NL_ASSERTION")
    for check in reward_info.get("communicate_checks") or []:
        if "COMMUNICATE" in reward_basis and check.get("met") is False:
            failures.append("COMMUNICATE")
    for check in reward_info.get("action_checks") or []:
        if "ACTION" in reward_basis and check.get("action_match") is False:
            failures.append(f"ACTION:{((check.get('action') or {}).get('name') or 'unknown')}")
    return sorted(set(failures))


def _diagnostic_action_mismatches(reward_info: dict[str, Any]) -> list[str]:
    mismatches: list[str] = []
    for check in reward_info.get("action_checks") or []:
        if check.get("action_match") is False:
            mismatches.append(str(((check.get("action") or {}).get("name") or "unknown")))
    return sorted(set(mismatches))


def _normal_protocol_errors(messages: list[dict[str, Any]], termination: str, result_data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not messages:
        errors.append("missing_messages")
    if not _route_ok(result_data):
        errors.append("llm_route_mismatch")
    if _assistant_tool_content_rows(messages):
        errors.append("assistant_content_with_tool_call")
    if _multi_tool_rows(messages):
        errors.append("multiple_tool_calls_in_turn")
    if _hidden_marker_rows(messages):
        errors.append("hidden_marker_visible")
    if termination and termination not in NORMAL_TERMINATIONS:
        errors.append(f"abnormal_termination:{termination}")
    if termination in {"user_stop", "TerminationReason.USER_STOP"} and not (_has_stop(messages) or _has_transfer(messages)):
        errors.append("missing_user_terminal_token")
    return errors


def _classify_failed(row: dict[str, Any], messages: list[dict[str, Any]], reward_info: dict[str, Any]) -> tuple[str, str, bool, str]:
    failure_type = str(row.get("failure_type") or "")
    reason = str(row.get("reason") or "")
    termination = str(row.get("termination_reason") or "")
    breakdown = reward_info.get("reward_breakdown") or {}
    missed = _missed_actions(reward_info)
    tool_names = _assistant_tool_names(messages)

    if failure_type == "provider_runtime" or "timeout" in reason or "timeout" in termination:
        return "runtime_timeout_review", "none", False, "Infrastructure/runtime issue; rerun or lower parallelism before judging task quality."
    if termination and termination not in NORMAL_TERMINATIONS:
        return "runtime_timeout_review", "none", False, f"Abnormal runtime termination: {termination}."
    if _hidden_marker_rows(messages):
        return "false_fail", "false_fail_possible", True, "Visible trajectory contains hidden/evaluation markers."
    if reward_info and reward_info.get("reward") in {1, 1.0} and not _failed_reward_components(reward_info):
        return "false_fail", "false_fail", True, "Reward ledger row is failed but reward_info says all components are satisfied."
    if missed and any(name in tool_names for name in missed):
        exact_matches = _matching_expected_actions(reward_info, messages)
        if not exact_matches:
            return (
                "benchmark_signal",
                "none",
                False,
                "Required tool name appeared, but business-critical arguments/state target differed; tau2-style evaluator should fail.",
            )
        return (
            "false_fail_review",
            "false_fail_possible",
            True,
            "Required action appeared with matching business-critical arguments but reward still failed; inspect evaluator/DB golden.",
        )
    if missed:
        return (
            "benchmark_signal",
            "none",
            False,
            "Required tool/action/component was not completed; a tau2-style agent would also fail.",
        )
    if any(value == 0 or value == 0.0 for value in breakdown.values()):
        return (
            "benchmark_signal",
            "none",
            False,
            "One or more reward components are zero under current strict evaluator, with no clear false-fail evidence.",
        )
    return "review_needed", "unknown", True, "Failure lacks enough structured evidence; inspect manually before classifying."


def _classify_pass(
    row: dict[str, Any],
    messages: list[dict[str, Any]],
    reward_info: dict[str, Any],
    result_data: dict[str, Any],
) -> tuple[str, str, bool, str]:
    termination = str(row.get("termination_reason") or "")
    protocol_errors = _normal_protocol_errors(messages, termination, result_data)
    if protocol_errors:
        return "false_pass", "false_pass_possible", True, "Reward=1 protocol/routing violation: " + ",".join(protocol_errors)
    if not reward_info:
        return "false_pass_review", "false_pass_possible", True, "Reward=1 row has no reward_info in raw results."
    component_failures = _failed_reward_components(reward_info)
    if reward_info.get("reward") != 1 and reward_info.get("reward") != 1.0:
        component_failures.append(f"reward:{reward_info.get('reward')}")
    if component_failures:
        return (
            "false_pass",
            "false_pass",
            True,
            "Reward=1 export conflicts with strict reward_info components: " + ",".join(sorted(set(component_failures))),
        )
    return "aligned_pass", "none", False, "Reward=1 and DB/ACTION/COMM/ENV/NL plus trajectory protocol match tau2-style semantics."


def _rows_for_prefix(prefix: str, sft_dir: Path, manifest: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for kind in ("reward1_sft", "failure_ledger"):
        for path in sorted(sft_dir.glob(f"{prefix}_*_task*_{kind}.jsonl")):
            parts = path.name.removesuffix(f"_{kind}.jsonl").split("_")
            domain = next((part for part in parts if part.startswith("fategym-")), "unknown")
            task_token = next((part for part in parts if part.startswith("task") and part[4:].isdigit()), "task000")
            task_idx = int(task_token[4:])
            raw_path = _result_path(prefix, domain, task_idx)
            result_data = _result_data(raw_path)
            for row in _read_jsonl(path):
                task_id = str(row.get("task_id") or "")
                meta = manifest.get(task_id, {})
                messages = row.get("messages") or _messages_from_results(result_data)
                reward_info = row.get("reward_info") or _reward_info_from_results(result_data)
                breakdown = reward_info.get("reward_breakdown") or {}
                if kind == "reward1_sft":
                    verdict, mismatch, patch_required, rationale = _classify_pass(row, messages, reward_info, result_data)
                    reward = row.get("reward", 1.0)
                else:
                    verdict, mismatch, patch_required, rationale = _classify_failed(row, messages, reward_info)
                    reward = row.get("reward")
                rows.append(
                    {
                        "task_id": task_id,
                        "domain": row.get("domain") or domain,
                        "family": meta.get("family"),
                        "failure_pattern": meta.get("failure_pattern"),
                        "reward": reward,
                        "reward_breakdown": breakdown,
                        "termination_reason": row.get("termination_reason"),
                        "failure_type": row.get("failure_type"),
                        "reason": row.get("reason"),
                        "tau2_style_verdict": verdict,
                        "false_fail_or_false_pass": mismatch,
                        "patch_required": patch_required,
                        "benchmark_signal_class": verdict if verdict == "benchmark_signal" else None,
                        "rationale": rationale,
                        "assistant_tool_content_rows": _assistant_tool_content_rows(messages),
                        "hidden_marker_rows": _hidden_marker_rows(messages),
                        "multi_tool_rows": _multi_tool_rows(messages),
                        "has_stop": _has_stop(messages),
                        "has_transfer": _has_transfer(messages),
                        "route_ok": _route_ok(result_data),
                        "failed_reward_components": _failed_reward_components(reward_info),
                        "diagnostic_action_mismatches": _diagnostic_action_mismatches(reward_info),
                        "matching_missed_actions": _matching_expected_actions(reward_info, messages),
                        "missed_actions": _missed_actions(reward_info),
                        "raw_results_path": str(raw_path),
                    }
                )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--sft-dir", type=Path, default=ROOT / "data/sft")
    parser.add_argument("--manifest", type=Path, default=ROOT / "Task_generator/data/output/v06_internal_manifest_1200_evo0.jsonl")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fail-on-patch-required", action="store_true")
    args = parser.parse_args()

    rows = _rows_for_prefix(args.prefix, args.sft_dir, _load_manifest(args.manifest))
    by_verdict = Counter(str(row["tau2_style_verdict"]) for row in rows)
    by_domain = Counter(str(row["domain"]) for row in rows)
    patch_required = sum(1 for row in rows if row.get("patch_required"))
    report = {
        "prefix": args.prefix,
        "total": len(rows),
        "patch_required": patch_required,
        "by_domain": dict(sorted(by_domain.items())),
        "by_verdict": dict(sorted(by_verdict.items())),
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("total", "patch_required", "by_domain", "by_verdict")}, indent=2, sort_keys=True))
    return 1 if args.fail_on_patch_required and patch_required else 0


if __name__ == "__main__":
    raise SystemExit(main())
