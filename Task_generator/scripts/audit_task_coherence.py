#!/usr/bin/env python3
"""Domain-specific coherence checks for generated FATEGym tau2 tasks."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym.paths import FATEGYM_TASKS_ROOT, V04_TASKS_JSONL
from fategym_taskgen.native_task_contract import infer_domain_from_task


INTERNAL_ID_RE = re.compile(
    r"\b(fg_item_[a-z0-9_]+|credit_card_fg_\d+|gift_card_fg_\d+|payment_fg_\d+|payment_method_id)\b",
    re.IGNORECASE,
)
SYNTHESIS_MARKERS = ("weakness case", "evo0_", "catalog_", "failure_pattern")
GENERIC_AIRLINE_COMM = (
    "the agent communicated the final reservation status relevant fare or fee consequence "
    "and any certificate or baggage result after checking the records"
)
RETAIL_WRITE_ACTIONS = {
    "cancel_pending_order",
    "modify_pending_order_address",
    "modify_pending_order_payment",
    "modify_pending_order_items",
    "return_delivered_order_items",
    "exchange_delivered_order_items",
    "modify_user_address",
    "transfer_to_human_agents",
}
RETAIL_WRITE_INTENT_TERMS = (
    "cancel",
    "return",
    "exchange",
    "payment",
    "address",
    "profile",
    "update",
    "change",
)
RETAIL_POSITIVE_WRITE_PATTERNS = (
    "need to cancel",
    "need help cancelling",
    "want to cancel",
    "need to return",
    "want to return",
    "want an exchange",
    "want to exchange",
    "want to change the",
    "need the right address updated",
    "need the payment method",
    "payment method on a pending order checked and updated",
    "need help separating an account-level address change",
)
NEGATED_WRITE_INTENT_MARKERS = (
    "do not",
    "don't",
    "without",
    "no ",
    "not ",
    "never",
)


def _load_rows(path: Path | None) -> list[dict[str, Any]]:
    if path is not None:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows: list[dict[str, Any]] = []
    for domain in ("retail", "airline", "telecom"):
        task_path = FATEGYM_TASKS_ROOT / f"fategym-{domain}" / "tasks.json"
        if task_path.exists():
            rows.extend(json.loads(task_path.read_text(encoding="utf-8")))
    return rows


def _instructions(row: dict[str, Any]) -> dict[str, Any]:
    return ((row.get("user_scenario") or {}).get("instructions") or {})


def _text(row: dict[str, Any]) -> str:
    instructions = _instructions(row)
    return " ".join(
        str(part or "")
        for part in (
            (row.get("description") or {}).get("purpose"),
            row.get("ticket"),
            (row.get("user_scenario") or {}).get("persona"),
            instructions.get("reason_for_call"),
            instructions.get("known_info"),
            instructions.get("task_instructions"),
        )
    ).lower()


def _actions(row: dict[str, Any]) -> list[dict[str, Any]]:
    return list(((row.get("evaluation_criteria") or {}).get("actions") or []))


def _agent_data(row: dict[str, Any]) -> dict[str, Any]:
    data = ((row.get("initial_state") or {}).get("initialization_data") or {}).get("agent_data") or {}
    return data if isinstance(data, dict) else {}


def _env_assertion_names(row: dict[str, Any]) -> set[str]:
    return {
        str(assertion.get("func_name") or "")
        for assertion in ((row.get("evaluation_criteria") or {}).get("env_assertions") or [])
    }


def _communicate_info(row: dict[str, Any]) -> list[str]:
    return [str(item) for item in ((row.get("evaluation_criteria") or {}).get("communicate_info") or [])]


def _has_positive_retail_write_intent(text: str) -> bool:
    if not any(pattern in text for pattern in RETAIL_POSITIVE_WRITE_PATTERNS):
        return False
    for term in RETAIL_WRITE_INTENT_TERMS:
        start = 0
        while True:
            idx = text.find(term, start)
            if idx == -1:
                break
            prefix = text[max(0, idx - 35) : idx]
            if not any(marker in prefix for marker in NEGATED_WRITE_INTENT_MARKERS):
                return True
            start = idx + len(term)
    return False


def _init_action_names(row: dict[str, Any]) -> set[str]:
    return {
        str(action.get("func_name") or "")
        for action in ((row.get("initial_state") or {}).get("initialization_actions") or [])
    }


def _finding(row: dict[str, Any], domain: str, reason: str, severity: str = "error") -> dict[str, str]:
    return {
        "task_id": str(row.get("id")),
        "domain": domain,
        "severity": severity,
        "reason": reason,
    }


def _audit_retail(row: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    domain = "retail"
    instructions = _instructions(row)
    known_info = str(instructions.get("known_info") or "")
    visible = _text(row)
    if INTERNAL_ID_RE.search(known_info):
        findings.append(_finding(row, domain, "retail_known_info_internal_id_leak"))
    if any(marker in visible for marker in SYNTHESIS_MARKERS):
        findings.append(_finding(row, domain, "retail_visible_synthesis_marker"))
    action_names = {str(action.get("name") or "") for action in _actions(row)}
    reason = str(instructions.get("reason_for_call") or "").lower()
    known_info = str(instructions.get("known_info") or "").lower()
    task_instructions = str(instructions.get("task_instructions") or "").lower()
    has_write = bool(action_names & RETAIL_WRITE_ACTIONS)
    if not has_write:
        goal_text = f"{reason} {known_info}"
        if _has_positive_retail_write_intent(goal_text):
            findings.append(_finding(row, domain, "retail_read_only_visible_goal_requests_write"))
        if "read-only" not in task_instructions and "do not" not in task_instructions:
            findings.append(_finding(row, domain, "retail_read_only_missing_explicit_boundary", "warn"))
    elif "read-only" in task_instructions or "do not want any" in reason:
        findings.append(_finding(row, domain, "retail_write_task_conflicts_with_read_only_wording"))
    if _has_positive_retail_write_intent(reason) and "return" in reason and "return_delivered_order_items" not in action_names:
        findings.append(_finding(row, domain, "retail_reason_return_without_return_action", "warn"))
    if _has_positive_retail_write_intent(reason) and "exchange" in reason and "exchange_delivered_order_items" not in action_names:
        findings.append(_finding(row, domain, "retail_reason_exchange_without_exchange_action", "warn"))
    if _has_positive_retail_write_intent(reason) and "cancel" in reason and "cancel_pending_order" not in action_names:
        findings.append(_finding(row, domain, "retail_reason_cancel_without_cancel_action", "warn"))
    return findings


def _audit_airline(row: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    domain = "airline"
    visible = _text(row)
    if any(marker in visible for marker in SYNTHESIS_MARKERS):
        findings.append(_finding(row, domain, "airline_visible_synthesis_marker"))
    comm = " ".join(_communicate_info(row)).lower().replace(",", "")
    if GENERIC_AIRLINE_COMM in comm:
        findings.append(_finding(row, domain, "airline_generic_communicate_info"))
    if "COMMUNICATE" in ((row.get("evaluation_criteria") or {}).get("reward_basis") or []):
        if not _communicate_info(row):
            findings.append(_finding(row, domain, "airline_communicate_basis_without_communicate_info", "warn"))
    action_names = [str(action.get("name") or "") for action in _actions(row)]
    baggage_actions = [action for action in _actions(row) if str(action.get("name") or "") == "update_reservation_baggages"]
    if baggage_actions:
        if "get_user_details" not in action_names:
            findings.append(_finding(row, domain, "airline_baggage_without_membership_lookup"))
        if "one paid baggage" in comm:
            findings.append(_finding(row, domain, "airline_baggage_generic_communicate_info"))
        for baggage_action in baggage_actions:
            args = baggage_action.get("arguments") or {}
            if int(args.get("nonfree_baggages") or 0) > 0 and "one additional paid" in visible:
                reservation_id = str(args.get("reservation_id") or "")
                reservations = _agent_data(row).get("reservations") or {}
                reservation = reservations.get(reservation_id) or {}
                total_before = int(reservation.get("total_baggages") or 0)
                nonfree_before = int(reservation.get("nonfree_baggages") or 0)
                if total_before < 1 or nonfree_before != 0:
                    findings.append(_finding(row, domain, "airline_paid_baggage_initial_state_not_second_bag"))
    return findings


def _audit_telecom(row: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    domain = "telecom"
    visible = _text(row)
    task_id = str(row.get("id") or "").lower()
    mms_intent = "mms" in task_id or "picture message" in visible or "mms picture" in visible
    env_names = _env_assertion_names(row)
    action_names = {str(action.get("name") or "") for action in _actions(row)}
    init_names = _init_action_names(row)
    if mms_intent and "assert_can_send_mms" not in env_names:
        findings.append(_finding(row, domain, "telecom_mms_without_mms_assertion"))
    if ("roaming" in visible or "slow" in visible or "speed" in visible) and "airplane" not in visible and (
        "assert_mobile_data_status" in env_names
        and "assert_internet_speed" not in env_names
        and "assert_can_send_mms" not in env_names
    ):
        findings.append(_finding(row, domain, "telecom_mobile_data_without_speed_assertion", "warn"))
    if "grant_app_permission" in action_names and "remove_app_permission" not in init_names:
        findings.append(_finding(row, domain, "telecom_permission_gold_without_permission_init", "warn"))
    if "airplane" in task_id:
        if "run_speed_test" in action_names:
            findings.append(_finding(row, domain, "telecom_airplane_resolved_state_requires_speed_test"))
        if "get_data_usage" in action_names:
            findings.append(_finding(row, domain, "telecom_airplane_resolved_state_requires_usage_lookup", "warn"))
    if "transfer_to_human_agents" in action_names:
        basis = set((row.get("evaluation_criteria") or {}).get("reward_basis") or [])
        if "ACTION" not in basis:
            findings.append(_finding(row, domain, "telecom_transfer_without_action_basis", "warn"))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=None, help="Optional generated task jsonl. Defaults to converted tasks.json files.")
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--warn-only", action="store_true")
    args = parser.parse_args()

    rows = _load_rows(args.input)
    findings: list[dict[str, str]] = []
    counts: Counter[str] = Counter()
    for row in rows:
        domain = infer_domain_from_task(row)
        counts[domain] += 1
        if domain == "retail":
            findings.extend(_audit_retail(row))
        elif domain == "airline":
            findings.extend(_audit_airline(row))
        elif domain == "telecom":
            findings.extend(_audit_telecom(row))

    by_reason = Counter(finding["reason"] for finding in findings)
    errors = [finding for finding in findings if finding["severity"] == "error"]
    report = {
        "input": str(args.input) if args.input else "converted_tasks",
        "total_tasks": len(rows),
        "by_domain": dict(sorted(counts.items())),
        "finding_count": len(findings),
        "error_count": len(errors),
        "by_reason": dict(sorted(by_reason.items())),
        "findings": findings[:200],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    return 0 if args.warn_only or not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
