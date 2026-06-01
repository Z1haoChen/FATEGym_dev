#!/usr/bin/env python3
"""Select high-quality training trajectories from the completed v06 all1600 rollout.

All outputs are local to quality_select/. The script treats reward=1 as only an
input candidate, applies an enhanced business pass, then computes quality proxy
factors and performs coverage-aware balanced sampling.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import importlib.util

_adapter_path = Path(__file__).resolve().parent / "llm_judge_adapter.py"
_adapter_spec = importlib.util.spec_from_file_location("fategym_llm_judge_adapter", _adapter_path)
assert _adapter_spec and _adapter_spec.loader
_adapter = importlib.util.module_from_spec(_adapter_spec)
_adapter_spec.loader.exec_module(_adapter)
load_judge_cache = _adapter.load_judge_cache
load_task_assets = _adapter.load_task_assets
run_quality_judge_batch = _adapter.run_quality_judge_batch

OUT_DIR = ROOT / "quality_select"

DEFAULT_NATIVE_TASKS = ROOT / "Task_generator/data/output/v06_native_tasks_1600_evo0.jsonl"
DEFAULT_LLM_JUDGE_CONFIG = ROOT.parent / "FATEGym/configs/qwen36_plus_quality_judge.local.json"
DEFAULT_LLM_JUDGE_CACHE = OUT_DIR / "fategym_v06_all1600_llm_judge_cache.jsonl"

DEFAULT_JUDGMENTS = [
    ROOT / "Task_generator/data/output/fategym_v06_all1600_batch1of4_after_resume_judgment.json",
    ROOT / "Task_generator/data/output/fategym_v06_all1600_batch2of4_judgment.json",
    ROOT / "Task_generator/data/output/fategym_v06_all1600_batch3of4_judgment.json",
    ROOT / "Task_generator/data/output/fategym_v06_all1600_batch4of4_judgment.json",
]

DOMAIN_SOFT_BANDS = {
    "fategym-retail": (250, 360),
    "fategym-airline": (120, 190),
    "fategym-telecom": (220, 330),
}

DOMAIN_THRESHOLDS = {
    "fategym-retail": {"easy_medium": 0.78, "hard_extreme": 0.74},
    "fategym-airline": {"easy_medium": 0.74, "hard_extreme": 0.70},
    "fategym-telecom": {"easy_medium": 0.75, "hard_extreme": 0.72},
}

WRITE_TOOLS = {
    "fategym-retail": {
        "cancel_pending_order",
        "modify_pending_order_address",
        "modify_pending_order_payment",
        "modify_pending_order_items",
        "modify_user_address",
        "return_delivered_order_items",
        "exchange_delivered_order_items",
        "transfer_to_human_agents",
    },
    "fategym-airline": {
        "book_reservation",
        "update_reservation_flights",
        "update_reservation_baggages",
        "update_reservation_passengers",
        "cancel_reservation",
        "send_certificate",
        "transfer_to_human_agents",
    },
    "fategym-telecom": {
        "enable_roaming",
        "disable_roaming",
        "refuel_data",
        "send_payment_request",
        "make_payment",
        "resume_line",
        "suspend_line",
        "transfer_to_human_agents",
        # user/device world-model writes are intentionally included as writes
        # for quality accounting, not pass ownership.
        "toggle_airplane_mode",
        "toggle_data",
        "toggle_roaming",
        "toggle_data_saver_mode",
        "set_apn_settings",
        "reset_apn_settings",
        "disconnect_vpn",
        "reboot_device",
    },
}

GROUNDING_TOOLS = {
    "fategym-retail": {
        "find_user_id_by_email",
        "find_user_id_by_name_zip",
        "get_user_details",
        "get_order_details",
        "get_product_details",
        "list_all_product_types",
    },
    "fategym-airline": {
        "get_user_details",
        "get_reservation_details",
        "search_direct_flight",
        "search_onestop_flight",
        "get_flight_status",
        "list_all_airports",
        "calculate",
    },
    "fategym-telecom": {
        "get_customer_by_phone",
        "get_customer_by_id",
        "get_details_by_id",
        "get_data_usage",
        "get_bills_for_customer",
        "check_status_bar",
        "check_network_status",
        "check_apn_settings",
        "check_vpn_status",
        "run_speed_test",
    },
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def load_judgment_rows(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        data = read_json(path)
        for row in data.get("rows", []):
            row = dict(row)
            row["_judgment_file"] = str(path)
            rows.append(row)
    return rows


def load_selection_meta(path: Path) -> dict[str, dict[str, Any]]:
    data = read_json(path)
    return {str(row["task_id"]): row for row in data.get("selected", []) if row.get("task_id")}


def sft_by_task_id(path: Path) -> dict[str, dict[str, Any]]:
    return {str(row["task_id"]): row for row in read_jsonl(path) if row.get("task_id")}


def all_reward_components_one(row: dict[str, Any]) -> bool:
    breakdown = row.get("reward_breakdown") or {}
    return bool(breakdown) and all(value == 1 or value == 1.0 for value in breakdown.values())


def enhanced_pass_reasons(row: dict[str, Any], sft_row: dict[str, Any] | None) -> list[str]:
    reasons: list[str] = []
    if row.get("reward") != 1 and row.get("reward") != 1.0:
        reasons.append("reward_not_1")
    if row.get("tau2_style_verdict") != "aligned_pass":
        reasons.append("not_aligned_pass")
    if row.get("patch_required"):
        reasons.append("patch_required")
    if not row.get("route_ok", False):
        reasons.append("route_not_ok")
    if not all_reward_components_one(row):
        reasons.append("reward_breakdown_not_all_one")
    if row.get("assistant_tool_content_rows"):
        reasons.append("assistant_content_with_tool_call")
    if row.get("multi_tool_rows"):
        reasons.append("multi_tool_turn")
    if row.get("hidden_marker_rows"):
        reasons.append("hidden_marker")
    if not (row.get("has_stop") or row.get("has_transfer")):
        reasons.append("missing_terminal_token")
    if sft_row is None:
        reasons.append("not_in_clean_reward1_sft")
    if row.get("false_fail_or_false_pass") not in {None, "none"}:
        reasons.append("false_pass_or_false_fail_flag")
    return reasons


def tool_names(messages: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for message in messages:
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            fn = call.get("function") or {}
            name = fn.get("name") or call.get("name")
            if name:
                names.append(str(name))
    return names


def assistant_texts(messages: list[dict[str, Any]]) -> list[str]:
    return [
        str(message.get("content") or "")
        for message in messages
        if message.get("role") == "assistant" and str(message.get("content") or "").strip()
    ]


def user_texts(messages: list[dict[str, Any]]) -> list[str]:
    return [
        str(message.get("content") or "")
        for message in messages
        if message.get("role") == "user" and str(message.get("content") or "").strip()
    ]


def has_confirmation_before_write(messages: list[dict[str, Any]], domain: str) -> bool:
    writes = WRITE_TOOLS.get(domain, set())
    if not writes:
        return True
    last_user = ""
    for message in messages:
        if message.get("role") == "user":
            last_user = str(message.get("content") or "").lower()
        if message.get("role") == "assistant":
            names = []
            for call in message.get("tool_calls") or []:
                fn = call.get("function") or {}
                names.append(str(fn.get("name") or call.get("name") or ""))
            if any(name in writes for name in names):
                return bool(re.search(r"\b(yes|confirm|proceed|approve|go ahead|correct|that's right|that is right)\b", last_user))
    return True


def last_assistant_after_last_tool(messages: list[dict[str, Any]]) -> str:
    last_tool_idx = -1
    for idx, message in enumerate(messages):
        if message.get("role") == "tool":
            last_tool_idx = idx
    for message in messages[last_tool_idx + 1 :]:
        if message.get("role") == "assistant" and str(message.get("content") or "").strip():
            return str(message.get("content") or "")
    return ""


def count_repeated_tools(names: list[str]) -> int:
    counts = Counter(names)
    return sum(max(0, count - 2) for count in counts.values())


def quality_threshold(domain: str, difficulty: str | None) -> float:
    bucket = "hard_extreme" if str(difficulty or "").lower() in {"hard", "extreme"} else "easy_medium"
    return DOMAIN_THRESHOLDS.get(domain, {"easy_medium": 0.75, "hard_extreme": 0.72})[bucket]


def _quality_score_from_factors(factors: dict[str, float]) -> float:
    return (
        0.30 * factors["procedure_discipline"]
        + 0.25 * factors["tool_grounding"]
        + 0.20 * factors["interaction_handling"]
        + 0.15 * factors["outcome_closure"]
        + 0.10 * factors["efficiency_control"]
    )


def compute_quality_rule(row: dict[str, Any], meta: dict[str, Any], sft_row: dict[str, Any]) -> dict[str, Any]:
    domain = str(row["domain"])
    messages = sft_row.get("messages") or []
    names = tool_names(messages)
    writes = WRITE_TOOLS.get(domain, set())
    grounding = GROUNDING_TOOLS.get(domain, set())
    write_count = sum(1 for name in names if name in writes)
    grounding_count = sum(1 for name in names if name in grounding)
    diagnostic_mismatches = len(row.get("diagnostic_action_mismatches") or [])
    repeated_tools = count_repeated_tools(names)
    message_count = len(messages)
    tool_count = len(names)
    tool_budget = meta.get("tool_budget") or [0, 999]
    max_budget = int(tool_budget[1]) if len(tool_budget) > 1 else 999
    final_assistant = last_assistant_after_last_tool(messages)
    final_text = final_assistant.lower()
    all_assistant = " ".join(assistant_texts(messages)).lower()

    # Procedure discipline: correct protocol is already enforced by enhanced pass;
    # this factor focuses on confirmation, grounding before writes, repeated tools,
    # and budget discipline.
    procedure = 1.0
    if write_count and not has_confirmation_before_write(messages, domain):
        procedure -= 0.18
    if write_count and grounding_count == 0:
        procedure -= 0.20
    if tool_count > max_budget:
        procedure -= min(0.18, 0.03 * (tool_count - max_budget))
    procedure -= min(0.16, 0.04 * repeated_tools)

    # Tool grounding: use strict reward and diagnostic mismatches as hard signals,
    # then reward read-before-write behavior.
    tool_grounding = 1.0
    tool_grounding -= min(0.24, 0.08 * diagnostic_mismatches)
    if write_count and grounding_count == 0:
        tool_grounding -= 0.25
    if domain == "fategym-retail" and write_count and not any(name in names for name in {"get_order_details", "get_product_details", "get_user_details"}):
        tool_grounding -= 0.20
    if domain == "fategym-airline" and write_count and not any(name in names for name in {"get_reservation_details", "search_direct_flight", "search_onestop_flight"}):
        tool_grounding -= 0.20
    if domain == "fategym-telecom" and not any(name in names for name in {"get_customer_by_phone", "get_customer_by_id", "get_details_by_id"}):
        tool_grounding -= 0.12

    interaction = 1.0
    if write_count and not has_confirmation_before_write(messages, domain):
        interaction -= 0.25
    if domain == "fategym-airline" and any(token in all_assistant for token in ("fare", "refund", "certificate", "baggage", "payment")):
        if not re.search(r"\$|\bamount\b|\bfee\b|\bdifference\b|\brefund\b|\bcertificate\b", all_assistant):
            interaction -= 0.10
    if domain == "fategym-telecom" and "###TRANSFER###" not in " ".join(user_texts(messages)) and not re.search(r"work|works|resolved|excellent|service|data|mms|roaming", final_text):
        interaction -= 0.08

    outcome = 1.0
    if write_count and not final_assistant:
        outcome -= 0.35
    if write_count and not re.search(r"updated|complete|completed|booked|cancelled|processed|confirmed|changed|transferred|resolved|working|works", final_text):
        outcome -= 0.20
    if domain == "fategym-retail" and write_count and not re.search(r"order|refund|exchange|return|address|payment|cancel", final_text):
        outcome -= 0.10
    if domain == "fategym-airline" and write_count and not re.search(r"reservation|flight|cabin|baggage|certificate|refund|payment", final_text):
        outcome -= 0.10
    if domain == "fategym-telecom" and not re.search(r"service|data|mms|roaming|network|resolved|working|works|transfer", final_text):
        outcome -= 0.12

    efficiency = 1.0
    if message_count > 60:
        efficiency -= min(0.30, 0.01 * (message_count - 60))
    if tool_count > max_budget:
        efficiency -= min(0.25, 0.04 * (tool_count - max_budget))
    efficiency -= min(0.20, 0.05 * repeated_tools)

    factors = {
        "procedure_discipline": max(0.0, min(1.0, procedure)),
        "tool_grounding": max(0.0, min(1.0, tool_grounding)),
        "interaction_handling": max(0.0, min(1.0, interaction)),
        "outcome_closure": max(0.0, min(1.0, outcome)),
        "efficiency_control": max(0.0, min(1.0, efficiency)),
    }
    return {
        "quality_factors_rule": {key: round(value, 4) for key, value in factors.items()},
        "tool_count": tool_count,
        "message_count": message_count,
        "write_tool_count": write_count,
        "grounding_tool_count": grounding_count,
        "repeated_tool_overage": repeated_tools,
    }


def apply_llm_quality_blend(
    rule_payload: dict[str, Any],
    meta: dict[str, Any],
    row: dict[str, Any],
    judge_payload: dict[str, Any] | None,
    *,
    llm_min_interaction: float,
    llm_min_closure: float,
) -> dict[str, Any]:
    domain = str(row["domain"])
    threshold = quality_threshold(domain, meta.get("difficulty"))
    rule_factors = dict(rule_payload["quality_factors_rule"])
    reject_reasons: list[str] = []
    if rule_factors["procedure_discipline"] < 0.68:
        reject_reasons.append("low_procedure_discipline")
    if rule_factors["tool_grounding"] < 0.72:
        reject_reasons.append("low_tool_grounding")
    if rule_factors["outcome_closure"] < 0.68:
        reject_reasons.append("low_outcome_closure")
    if rule_payload["repeated_tool_overage"] >= 3:
        reject_reasons.append("excessive_repeated_tools")
    if rule_payload["tool_count"] > int((meta.get("tool_budget") or [0, 999])[1]) + 4:
        reject_reasons.append("tool_budget_overrun")

    judge_debug = judge_payload or {"enabled": False, "reason": "not_run"}
    blended = dict(rule_factors)
    rule_only_interaction = rule_factors["interaction_handling"]
    rule_only_closure = rule_factors["outcome_closure"]
    llm_interaction = judge_debug.get("interaction_handling")
    llm_closure = judge_debug.get("outcome_closure")
    judge_enabled = bool(judge_debug.get("enabled"))
    if judge_enabled and llm_interaction is not None:
        blended["interaction_handling"] = max(rule_only_interaction, float(llm_interaction))
    if judge_enabled and llm_closure is not None:
        blended["outcome_closure"] = max(rule_only_closure, float(llm_closure))

    score = _quality_score_from_factors(blended)
    rule_score = _quality_score_from_factors(rule_factors)
    if judge_enabled:
        if llm_interaction is not None and float(llm_interaction) < llm_min_interaction:
            reject_reasons.append("llm_low_interaction")
        if llm_closure is not None and float(llm_closure) < llm_min_closure:
            reject_reasons.append("llm_low_closure")
    quality_pass = score >= threshold and not reject_reasons
    return {
        "quality_score": round(score, 4),
        "quality_score_rule_only": round(rule_score, 4),
        "quality_threshold": threshold,
        "quality_pass": quality_pass,
        "quality_rejection_reasons": reject_reasons,
        "quality_factors": {key: round(value, 4) for key, value in blended.items()},
        "quality_factors_rule": rule_factors,
        "rule_only_interaction_handling": round(rule_only_interaction, 4),
        "rule_only_outcome_closure": round(rule_only_closure, 4),
        "tool_count": rule_payload["tool_count"],
        "message_count": rule_payload["message_count"],
        "write_tool_count": rule_payload["write_tool_count"],
        "grounding_tool_count": rule_payload["grounding_tool_count"],
        "repeated_tool_overage": rule_payload["repeated_tool_overage"],
        "llm_quality_judge": judge_debug,
    }


def compute_quality(
    row: dict[str, Any],
    meta: dict[str, Any],
    sft_row: dict[str, Any],
    judge_payload: dict[str, Any] | None = None,
    *,
    llm_min_interaction: float = 0.75,
    llm_min_closure: float = 0.75,
) -> dict[str, Any]:
    rule_payload = compute_quality_rule(row, meta, sft_row)
    return apply_llm_quality_blend(
        rule_payload,
        meta,
        row,
        judge_payload,
        llm_min_interaction=llm_min_interaction,
        llm_min_closure=llm_min_closure,
    )


def build_ledgers(
    args: argparse.Namespace,
    judge_cache: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    judgments = load_judgment_rows([Path(path) for path in args.judgment])
    selection = load_selection_meta(Path(args.selection))
    sft = sft_by_task_id(Path(args.reward_sft))
    enhanced_rows: list[dict[str, Any]] = []
    quality_rows: list[dict[str, Any]] = []
    for row in judgments:
        task_id = str(row.get("task_id") or "")
        meta = selection.get(task_id, {})
        sft_row = sft.get(task_id)
        reasons = enhanced_pass_reasons(row, sft_row)
        passed = not reasons
        enhanced = {
            "task_id": task_id,
            "domain": row.get("domain"),
            "difficulty": meta.get("difficulty"),
            "family": row.get("family") or meta.get("family"),
            "failure_pattern": row.get("failure_pattern") or meta.get("failure_pattern"),
            "reward": row.get("reward"),
            "reward_breakdown": row.get("reward_breakdown") or {},
            "tau2_style_verdict": row.get("tau2_style_verdict"),
            "false_fail_or_false_pass": row.get("false_fail_or_false_pass"),
            "patch_required": bool(row.get("patch_required")),
            "enhanced_business_pass": passed,
            "enhanced_pass_reasons": reasons,
            "raw_results_path": row.get("raw_results_path"),
            "judgment_file": row.get("_judgment_file"),
        }
        enhanced_rows.append(enhanced)
        if passed and sft_row is not None:
            judge_payload = (judge_cache or {}).get(task_id)
            quality = compute_quality(
                row,
                meta,
                sft_row,
                judge_payload,
                llm_min_interaction=args.llm_min_interaction,
                llm_min_closure=args.llm_min_closure,
            )
            quality_rows.append({**enhanced, **quality})
    return enhanced_rows, quality_rows


def llm_min_scores(row: dict[str, Any]) -> tuple[float | None, float | None, float | None]:
    judge = row.get("llm_quality_judge") or {}
    if not judge.get("enabled"):
        return None, None, None
    interaction = judge.get("interaction_handling")
    closure = judge.get("outcome_closure")
    if interaction is None or closure is None:
        return None, None, None
    interaction_f = float(interaction)
    closure_f = float(closure)
    return interaction_f, closure_f, min(interaction_f, closure_f)


def selection_eligible(row: dict[str, Any], args: argparse.Namespace) -> bool:
    if not row.get("quality_pass"):
        return False
    if float(row.get("quality_score") or 0.0) < args.selection_min_score:
        return False
    interaction, closure, llm_min = llm_min_scores(row)
    judge = row.get("llm_quality_judge") or {}
    if judge.get("enabled"):
        if llm_min is not None and llm_min < args.selection_llm_min:
            return False
        if llm_min is None and judge.get("error") and float(row.get("quality_score") or 0.0) < 0.98:
            return False
    return True


def select_balanced(quality_rows: list[dict[str, Any]], args: argparse.Namespace) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    train: list[dict[str, Any]] = []
    review: list[dict[str, Any]] = []
    selected_ids: set[str] = set()

    passing = [row for row in quality_rows if selection_eligible(row, args)]
    passing_ids = {row["task_id"] for row in passing}
    failing = [row for row in quality_rows if row["task_id"] not in passing_ids]
    ranked = sorted(
        passing,
        key=lambda row: (
            row["quality_score"],
            llm_min_scores(row)[2] or 0.0,
            row["quality_factors"]["tool_grounding"],
            row["quality_factors"]["procedure_discipline"],
            row["quality_factors"]["interaction_handling"],
            row["quality_factors"]["outcome_closure"],
            -row["message_count"],
            row["task_id"],
        ),
        reverse=True,
    )

    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in ranked:
        groups[(str(row["domain"]), str(row.get("difficulty")), str(row.get("failure_pattern")))].append(row)

    # Coverage seed: one best eligible row per domain/difficulty/failure_pattern.
    for key in sorted(groups, key=lambda item: item):
        row = groups[key][0]
        if row["task_id"] in selected_ids:
            continue
        train.append({**row, "selection_reason": "coverage_seed"})
        selected_ids.add(row["task_id"])

    # Quality rank fill up to the soft global cap; never force domain max quotas.
    for row in ranked:
        if len(train) >= args.selection_cap:
            break
        if row["task_id"] in selected_ids:
            continue
        train.append({**row, "selection_reason": "quality_rank_fill"})
        selected_ids.add(row["task_id"])

    near = [
        row
        for row in failing
        if row["quality_score"] >= row["quality_threshold"] - 0.04
        or any(reason.startswith("llm_low_") for reason in row.get("quality_rejection_reasons") or [])
    ]
    review = [row for row in quality_rows if row["task_id"] not in selected_ids]
    for row in near:
        if row["task_id"] not in selected_ids:
            review.append({**row, "review_reason": "near_quality_or_llm_borderline"})

    train.sort(
        key=lambda row: (
            row["domain"],
            row.get("difficulty") or "",
            row.get("failure_pattern") or "",
            -row["quality_score"],
            row["task_id"],
        )
    )
    review.sort(key=lambda row: (str(row.get("domain")), -float(row.get("quality_score", 0.0)), str(row.get("task_id"))))
    return train, review


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reward-sft", type=Path, default=ROOT / "data/sft/fategym_v06_all1600_reward1_sft_aggregate.jsonl")
    parser.add_argument("--selection", type=Path, default=ROOT / "Task_generator/data/output/fategym_v06_all1600_selection.json")
    parser.add_argument("--native-tasks", type=Path, default=DEFAULT_NATIVE_TASKS)
    parser.add_argument("--output-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--judgment", action="append", default=[str(path) for path in DEFAULT_JUDGMENTS])
    parser.add_argument("--quality-judge-config", type=Path, default=None, help="Enable FATEGym visible-only QualityJudge (qwen3.6-plus).")
    parser.add_argument("--llm-judge-cache", type=Path, default=DEFAULT_LLM_JUDGE_CACHE)
    parser.add_argument("--llm-judge-workers", type=int, default=10)
    parser.add_argument("--llm-min-interaction", type=float, default=0.75)
    parser.add_argument("--llm-min-closure", type=float, default=0.75)
    parser.add_argument("--selection-min-score", type=float, default=0.93, help="Final train-set floor after max(rule, llm) blend.")
    parser.add_argument("--selection-llm-min", type=float, default=0.80, help="Require both LLM factors >= this for train selection.")
    parser.add_argument("--selection-cap", type=int, default=720, help="Soft global cap; do not force-fill to this number.")
    parser.add_argument("--skip-llm-judge", action="store_true")
    args = parser.parse_args()

    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    judge_cache: dict[str, dict[str, Any]] | None = None
    if args.quality_judge_config and not args.skip_llm_judge:
        native_by_id, selection_by_id = load_task_assets(args.native_tasks, args.selection)
        sft = sft_by_task_id(args.reward_sft)
        judgments = load_judgment_rows([Path(path) for path in args.judgment])
        enhanced_candidates = []
        for row in judgments:
            task_id = str(row.get("task_id") or "")
            if enhanced_pass_reasons(row, sft.get(task_id)):
                continue
            enhanced_candidates.append({"task_id": task_id, "domain": row.get("domain")})
        judge_cache = run_quality_judge_batch(
            enhanced_candidates,
            sft,
            native_by_id,
            selection_by_id,
            args.quality_judge_config,
            args.llm_judge_cache,
            workers=args.llm_judge_workers,
        )
    elif args.llm_judge_cache.exists():
        judge_cache = load_judge_cache(args.llm_judge_cache)

    enhanced_rows, quality_rows = build_ledgers(args, judge_cache=judge_cache)
    train_rows, review_rows = select_balanced(quality_rows, args)

    write_json(output_dir / "fategym_v06_all1600_enhanced_pass_ledger.json", {"rows": enhanced_rows, "summary": dict(Counter(row["enhanced_business_pass"] for row in enhanced_rows))})
    write_json(output_dir / "fategym_v06_all1600_quality_ledger.json", {"rows": quality_rows})
    write_jsonl(output_dir / "fategym_v06_all1600_train_high_quality.jsonl", train_rows)
    write_jsonl(output_dir / "fategym_v06_all1600_train_review_pool.jsonl", review_rows)

    llm_enabled_rows = [row for row in quality_rows if (row.get("llm_quality_judge") or {}).get("enabled")]
    llm_rejected = [
        row
        for row in quality_rows
        if any(reason.startswith("llm_low_") for reason in row.get("quality_rejection_reasons") or [])
    ]
    summary = {
        "input_reward_sft": str(args.reward_sft),
        "enhanced_business_pass_total": len(quality_rows),
        "quality_pass_total": sum(1 for row in quality_rows if row["quality_pass"]),
        "selected_total": len(train_rows),
        "review_pool_total": len(review_rows),
        "selected_by_domain": dict(sorted(Counter(row["domain"] for row in train_rows).items())),
        "selected_by_difficulty": dict(sorted(Counter(str(row.get("difficulty")) for row in train_rows).items())),
        "selected_by_domain_difficulty": {
            domain: dict(sorted(Counter(str(row.get("difficulty")) for row in train_rows if row["domain"] == domain).items()))
            for domain in sorted({row["domain"] for row in train_rows})
        },
        "selected_failure_patterns_by_domain": {
            domain: len({row.get("failure_pattern") for row in train_rows if row["domain"] == domain})
            for domain in sorted({row["domain"] for row in train_rows})
        },
        "quality_score": {
            "min": round(min((row["quality_score"] for row in train_rows), default=0.0), 4),
            "mean": round(sum(row["quality_score"] for row in train_rows) / max(1, len(train_rows)), 4),
            "max": round(max((row["quality_score"] for row in train_rows), default=0.0), 4),
        },
        "llm_judge": {
            "enabled": bool(args.quality_judge_config and not args.skip_llm_judge) or bool(judge_cache),
            "config": str(args.quality_judge_config) if args.quality_judge_config else None,
            "cache": str(args.llm_judge_cache),
            "scored_rows": len(llm_enabled_rows),
            "rejected_by_llm_gate": len(llm_rejected),
            "min_interaction": args.llm_min_interaction,
            "min_closure": args.llm_min_closure,
            "blend": "max(rule, llm) for interaction_handling and outcome_closure only",
        },
        "selection": {
            "min_score": args.selection_min_score,
            "llm_min_for_train": args.selection_llm_min,
            "soft_cap": args.selection_cap,
            "eligible_total": sum(1 for row in quality_rows if selection_eligible(row, args)),
        },
        "decision": (
            "ready_for_training_candidate"
            if 650 <= len(train_rows) <= 780
            and min((row["quality_score"] for row in train_rows), default=0.0) >= args.selection_min_score
            else "review_before_training"
        ),
        "safeguards": {
            "pass_precision_priority": True,
            "target_size_not_hard_quota": True,
            "llm_judge_can_change_pass": False,
            "domain_soft_bands": DOMAIN_SOFT_BANDS,
        },
        "outputs": {
            "enhanced_pass_ledger": str(output_dir / "fategym_v06_all1600_enhanced_pass_ledger.json"),
            "quality_ledger": str(output_dir / "fategym_v06_all1600_quality_ledger.json"),
            "train_high_quality": str(output_dir / "fategym_v06_all1600_train_high_quality.jsonl"),
            "review_pool": str(output_dir / "fategym_v06_all1600_train_review_pool.jsonl"),
        },
    }
    write_json(output_dir / "fategym_v06_all1600_filter_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
