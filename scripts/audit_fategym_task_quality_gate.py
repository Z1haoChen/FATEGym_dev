#!/usr/bin/env python3
"""Audit selected FATEGym tasks for tau2bench-level task quality."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASK_GENERATOR = ROOT / "Task_generator"
for path in (ROOT, TASK_GENERATOR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym.paths import FATEGYM_TASKS_ROOT, FATEGYM_V1_ROOT

ALLOWED_REWARD_COMPONENTS = {"DB", "ACTION", "COMMUNICATE", "ENV_ASSERTION", "NL_ASSERTION"}
NON_BLOCKING_REVIEW_REASONS = {"visible_text_much_longer", "action_length_far_from_nearest"}


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _load_tasks() -> dict[str, dict[str, Any]]:
    tasks: dict[str, dict[str, Any]] = {}
    for domain in ("fategym-retail", "fategym-airline", "fategym-telecom"):
        path = FATEGYM_TASKS_ROOT / domain / "tasks.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            row["_registry_domain"] = domain
            tasks[str(row["id"])] = row
    return tasks


def _load_manifest(path: Path) -> dict[str, dict[str, Any]]:
    return {str(row["id"]): row for row in _read_jsonl(path) if row.get("id")}


def _selected_ids(selection_path: Path | None, tasks: dict[str, dict[str, Any]]) -> list[str]:
    if selection_path is None:
        return sorted(tasks)
    selection = _read_json(selection_path, {})
    ids: list[str] = []
    for task_id_file in (selection.get("task_id_files") or {}).values():
        path = Path(task_id_file)
        if not path.is_absolute():
            path = FATEGYM_V1_ROOT / path
        ids.extend(line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return ids


def _visible_text(task: dict[str, Any]) -> str:
    instructions = ((task.get("user_scenario") or {}).get("instructions") or {})
    return "\n".join(
        str(instructions.get(key) or "")
        for key in ("reason_for_call", "known_info", "unknown_info", "task_instructions")
    )


def _known_info_len(task: dict[str, Any]) -> int:
    instructions = ((task.get("user_scenario") or {}).get("instructions") or {})
    return len(str(instructions.get("known_info") or ""))


def _alignment_by_id(path: Path) -> dict[str, dict[str, Any]]:
    rows = (_read_json(path, {}).get("rows") or [])
    return {str(row.get("task_id")): row for row in rows if row.get("task_id")}


def _tool_contract_ok(path: Path) -> bool:
    report = _read_json(path, {})
    return not report.get("failures")


def _quality_decision(row: dict[str, Any]) -> tuple[str, list[str], list[str], bool]:
    reasons: list[str] = []
    if not row["anti_leakage_ok"]:
        reasons.append("anti_leakage_failed")
    if not row["native_db_compatible"]:
        reasons.append("native_db_incompatible")
    if not row["tool_schema_ok"]:
        reasons.append("tool_schema_mismatch")
    if not row["trajectory_protocol_ok"]:
        reasons.append("trajectory_protocol_mismatch")
    if not row["verify_basis_ok"]:
        reasons.append("invalid_reward_basis")
    if not row["policy_invariant_ok"]:
        reasons.append("policy_verifier_invariant_mismatch")
    if row["visible_len"] < 250:
        reasons.append("visible_text_too_short")
    if row["visible_len"] > 4500:
        reasons.append("visible_text_too_long")
    if row["known_info_len"] > 320:
        reasons.append("known_info_too_long")
    if any(risk in {"visible_text_much_longer", "action_length_far_from_nearest"} for risk in row["risks"]):
        reasons.extend(row["risks"])
    reasons = sorted(set(reasons))
    blocker_reasons = [reason for reason in reasons if reason not in NON_BLOCKING_REVIEW_REASONS]
    non_blocker_reasons = [reason for reason in reasons if reason in NON_BLOCKING_REVIEW_REASONS]
    if reasons:
        return "review_or_patch_before_rollout", reasons, blocker_reasons, bool(blocker_reasons)
    return "pass", [], [], False


def _find_user_for_order(agent_data: dict[str, Any], order_id: str) -> dict[str, Any] | None:
    order = (agent_data.get("orders") or {}).get(order_id) or {}
    user_id = order.get("user_id")
    if user_id:
        return (agent_data.get("users") or {}).get(user_id)
    for user in (agent_data.get("users") or {}).values():
        if order_id in (user.get("orders") or []):
            return user
    return None


def _product_variants(agent_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    variants: dict[str, dict[str, Any]] = {}
    for product in (agent_data.get("products") or {}).values():
        for item_id, variant in (product.get("variants") or {}).items():
            variants[str(item_id)] = variant
    return variants


def _airline_free_baggage_allowance(membership: str, cabin: str) -> int:
    table = {
        "regular": {"basic_economy": 0, "economy": 1, "business": 2},
        "silver": {"basic_economy": 1, "economy": 2, "business": 3},
        "gold": {"basic_economy": 2, "economy": 3, "business": 4},
    }
    return table.get(str(membership), {}).get(str(cabin), 0)


def _audit_airline_policy_invariants(task: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    agent_data = (((task.get("initial_state") or {}).get("initialization_data") or {}).get("agent_data") or {})
    users = agent_data.get("users") or {}
    reservations = agent_data.get("reservations") or {}
    for action in (task.get("evaluation_criteria") or {}).get("actions") or []:
        if action.get("name") != "update_reservation_baggages":
            continue
        args = action.get("arguments") or {}
        reservation = reservations.get(args.get("reservation_id")) or {}
        user = users.get(reservation.get("user_id")) or {}
        if not reservation:
            findings.append("airline_baggage_reservation_missing")
            continue
        if not user:
            findings.append("airline_baggage_user_missing")
            continue
        total = int(args.get("total_baggages") or 0)
        expected_nonfree = max(0, total - _airline_free_baggage_allowance(user.get("membership"), reservation.get("cabin")))
        actual_nonfree = int(args.get("nonfree_baggages") or 0)
        if expected_nonfree != actual_nonfree:
            findings.append(
                f"airline_baggage_nonfree_mismatch:membership={user.get('membership')}:cabin={reservation.get('cabin')}:expected={expected_nonfree}:actual={actual_nonfree}"
            )
        communicate_info = [str(item) for item in ((task.get("evaluation_criteria") or {}).get("communicate_info") or [])]
        if actual_nonfree > 0 and not any("50" in item for item in communicate_info):
            findings.append("airline_paid_baggage_missing_fee_communication")
        if actual_nonfree == 0 and any("50" in item for item in communicate_info):
            findings.append("airline_free_baggage_has_paid_fee_communication")
    return findings


def _audit_retail_policy_invariants(task: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    agent_data = (((task.get("initial_state") or {}).get("initialization_data") or {}).get("agent_data") or {})
    users = agent_data.get("users") or {}
    orders = agent_data.get("orders") or {}
    products = agent_data.get("products") or {}
    variants = _product_variants(agent_data)
    for action in (task.get("evaluation_criteria") or {}).get("actions") or []:
        name = str(action.get("name") or "")
        args = action.get("arguments") or {}
        if name == "find_user_id_by_email" and not any(user.get("email") == args.get("email") for user in users.values()):
            findings.append("retail_email_lookup_no_matching_user")
        elif name == "find_user_id_by_name_zip" and not any(
            user.get("first_name") == args.get("first_name")
            and user.get("last_name") == args.get("last_name")
            and str(user.get("zip")) == str(args.get("zip"))
            for user in users.values()
        ):
            findings.append("retail_name_zip_lookup_no_matching_user")
        elif name == "get_user_details" and args.get("user_id") not in users:
            findings.append("retail_get_user_missing")
        elif name == "get_order_details" and args.get("order_id") not in orders:
            findings.append("retail_get_order_missing")
        elif name == "get_product_details" and args.get("product_id") not in products:
            findings.append("retail_get_product_missing")
        elif name in {"cancel_pending_order", "modify_pending_order_items", "modify_pending_order_address", "modify_pending_order_payment"}:
            order = orders.get(args.get("order_id")) or {}
            if not order:
                findings.append(f"{name}_order_missing")
                continue
            if order.get("status") != "pending":
                findings.append(f"{name}_order_not_pending")
            user = _find_user_for_order(agent_data, str(args.get("order_id")))
            payment_id = args.get("payment_method_id")
            if payment_id and (not user or payment_id not in (user.get("payment_methods") or {})):
                findings.append(f"{name}_payment_method_not_on_user")
            for item_id in args.get("item_ids") or []:
                if item_id not in (order.get("item_ids") or []):
                    findings.append(f"{name}_item_not_in_order")
            for item_id in args.get("new_item_ids") or []:
                if item_id not in variants:
                    findings.append(f"{name}_new_item_missing")
        elif name in {"return_delivered_order_items", "exchange_delivered_order_items"}:
            order = orders.get(args.get("order_id")) or {}
            if not order:
                findings.append(f"{name}_order_missing")
                continue
            if order.get("status") != "delivered":
                findings.append(f"{name}_order_not_delivered")
            user = _find_user_for_order(agent_data, str(args.get("order_id")))
            payment_id = args.get("payment_method_id")
            if payment_id and (not user or payment_id not in (user.get("payment_methods") or {})):
                findings.append(f"{name}_payment_method_not_on_user")
            for item_id in args.get("item_ids") or []:
                if item_id not in (order.get("item_ids") or []):
                    findings.append(f"{name}_item_not_in_order")
            for item_id in args.get("new_item_ids") or []:
                if item_id not in variants:
                    findings.append(f"{name}_new_item_missing")
        elif name == "modify_user_address" and args.get("user_id") not in users:
            findings.append("retail_modify_user_address_missing_user")
    return findings


def _audit_telecom_policy_invariants(task: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    agent_data = (((task.get("initial_state") or {}).get("initialization_data") or {}).get("agent_data") or {})
    customers = agent_data.get("customers") or {}
    customer_phones = {str(customer.get("phone_number")) for customer in customers.values()}
    known_ids: set[str] = set()
    for key in ("customers", "lines", "devices", "bills", "plans"):
        known_ids.update(str(item_id) for item_id in (agent_data.get(key) or {}))
    for action in (task.get("evaluation_criteria") or {}).get("actions") or []:
        name = str(action.get("name") or "")
        args = action.get("arguments") or {}
        if name == "get_customer_by_phone" and str(args.get("phone_number")) not in customer_phones:
            findings.append("telecom_customer_phone_missing")
        elif name == "get_customer_by_id" and str(args.get("customer_id")) not in customers:
            findings.append("telecom_customer_id_missing")
        elif name == "get_details_by_id" and str(args.get("id")) not in known_ids:
            findings.append("telecom_details_id_missing")
        elif name == "get_bills_for_customer" and str(args.get("customer_id")) not in customers:
            findings.append("telecom_bills_customer_missing")
        elif name == "send_payment_request" and str(args.get("bill_id")) not in (agent_data.get("bills") or {}):
            findings.append("telecom_payment_bill_missing")
    return findings


def _policy_invariant_findings(task: dict[str, Any], domain: str) -> list[str]:
    if domain == "fategym-airline":
        return _audit_airline_policy_invariants(task)
    if domain == "fategym-retail":
        return _audit_retail_policy_invariants(task)
    if domain == "fategym-telecom":
        return _audit_telecom_policy_invariants(task)
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, default=None)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=FATEGYM_V1_ROOT / "Task_generator/data/output/v06_internal_manifest_1200_evo0.jsonl",
    )
    parser.add_argument(
        "--official-alignment",
        type=Path,
        default=FATEGYM_V1_ROOT / "Task_generator/data/output/official_alignment_full1200_v3.json",
    )
    parser.add_argument(
        "--tool-contracts",
        type=Path,
        default=FATEGYM_V1_ROOT / "Task_generator/data/output/tool_contracts_full1200_v3.json",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fail-on-review", action="store_true")
    args = parser.parse_args()

    tasks = _load_tasks()
    manifest = _load_manifest(args.manifest)
    alignment = _alignment_by_id(args.official_alignment)
    tool_schema_ok = _tool_contract_ok(args.tool_contracts)

    rows: list[dict[str, Any]] = []
    for task_id in _selected_ids(args.selection, tasks):
        task = tasks.get(task_id)
        if task is None:
            rows.append(
                {
                    "task_id": task_id,
                    "decision": "review_or_patch_before_rollout",
                    "reasons": ["selected_task_missing_from_converted_assets"],
                }
            )
            continue
        meta = manifest.get(task_id, {})
        eval_criteria = task.get("evaluation_criteria") or {}
        reward_basis = eval_criteria.get("reward_basis") or []
        align = alignment.get(task_id, {})
        visible = _visible_text(task)
        action_len = len(eval_criteria.get("actions") or [])
        policy_findings = _policy_invariant_findings(task, task.get("_registry_domain"))
        row = {
            "task_id": task_id,
            "domain": task.get("_registry_domain"),
            "family": meta.get("family"),
            "failure_pattern": meta.get("failure_pattern"),
            "difficulty": meta.get("difficulty"),
            "eval_variant": meta.get("eval_variant"),
            "action_len": action_len,
            "known_info_len": _known_info_len(task),
            "visible_len": len(visible),
            "visible_length_ratio": align.get("visible_length_ratio"),
            "nearest_official_id": align.get("nearest_official_id"),
            "similarity_or_risk": align.get("similarity"),
            "risks": align.get("risks") or [],
            "tool_schema_ok": tool_schema_ok,
            "trajectory_protocol_ok": meta.get("shape_owner") == "tau2bench",
            "verify_basis_ok": bool(reward_basis) and set(reward_basis).issubset(ALLOWED_REWARD_COMPONENTS),
            "reward_basis": reward_basis,
            "anti_leakage_ok": bool((meta.get("anti_leakage") or {}).get("passed", True)),
            "native_db_compatible": bool(meta.get("native_db_compatible", True)),
            "policy_invariant_ok": not policy_findings,
            "policy_invariant_findings": policy_findings,
            "content_owner": meta.get("content_owner"),
            "runtime_owner": meta.get("runtime_owner"),
            "verifier_owner": meta.get("verifier_owner"),
        }
        decision, reasons, blocker_reasons, patch_required = _quality_decision(row)
        row["decision"] = decision
        row["reasons"] = reasons
        row["blocker_reasons"] = blocker_reasons
        row["non_blocker_reasons"] = [reason for reason in reasons if reason in NON_BLOCKING_REVIEW_REASONS]
        row["patch_required"] = patch_required
        rows.append(row)

    decisions = Counter(str(row.get("decision")) for row in rows)
    by_domain = Counter(str(row.get("domain")) for row in rows)
    review_by_reason = Counter(reason for row in rows for reason in row.get("reasons", []))
    patch_required = sum(1 for row in rows if row.get("patch_required"))
    report = {
        "selection": str(args.selection) if args.selection else None,
        "total": len(rows),
        "by_domain": dict(sorted(by_domain.items())),
        "decisions": dict(sorted(decisions.items())),
        "review_by_reason": dict(sorted(review_by_reason.items())),
        "patch_required": patch_required,
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("total", "by_domain", "decisions", "review_by_reason", "patch_required")}, indent=2, sort_keys=True))
    return 1 if args.fail_on_review and patch_required else 0


if __name__ == "__main__":
    raise SystemExit(main())
