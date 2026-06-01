#!/usr/bin/env python3
"""Audit golden action lists for reward-path and native-flow hygiene."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


RETAIL_AUTH_TOOLS = {"find_user_id_by_email", "find_user_id_by_name_zip"}
RETAIL_WRITE_TOOLS = {
    "cancel_pending_order",
    "modify_pending_order_address",
    "modify_pending_order_payment",
    "modify_pending_order_items",
    "modify_user_address",
    "return_delivered_order_items",
    "exchange_delivered_order_items",
}


def _read_rows(path: Path) -> list[dict[str, Any]]:
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    raise ValueError(f"expected list/jsonl: {path}")


def _domain(row: dict[str, Any]) -> str:
    domain = str(row.get("domain") or "")
    if domain:
        return domain.replace("fategym-", "")
    task_id = str(row.get("id") or "")
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id:
            return candidate
    return "unknown"


def _manifest(row: dict[str, Any]) -> dict[str, Any]:
    return dict(row.get("manifest") or {})


def _actions(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        action
        for action in ((row.get("evaluation_criteria") or {}).get("actions") or [])
        if str(action.get("requestor") or "assistant") == "assistant"
    ]


def _action_names(row: dict[str, Any]) -> list[str]:
    return [
        str(action.get("name") or "")
        for action in _actions(row)
    ]


def _retail_issues(row: dict[str, Any], names: list[str]) -> list[str]:
    issues: list[str] = []
    if any(name in RETAIL_WRITE_TOOLS for name in names):
        if not any(name in RETAIL_AUTH_TOOLS for name in names):
            issues.append("retail_write_without_auth_action")
        else:
            first_auth = min(i for i, name in enumerate(names) if name in RETAIL_AUTH_TOOLS)
            first_write = min(i for i, name in enumerate(names) if name in RETAIL_WRITE_TOOLS)
            if first_auth > first_write:
                issues.append("retail_auth_after_write")
    if "calculate" in names and "exchange_delivered_order_items" not in names:
        issues.append("retail_calculate_without_exchange_price_difference")
    return issues


def _airline_state(row: dict[str, Any]) -> dict[str, Any]:
    init = ((row.get("initial_state") or {}).get("initialization_data") or {})
    return dict(init.get("agent_data") or {})


def _airline_reservation(state: dict[str, Any], reservation_id: str | None) -> dict[str, Any]:
    if reservation_id:
        return dict((state.get("reservations") or {}).get(reservation_id) or {})
    reservations = list((state.get("reservations") or {}).values())
    return dict(reservations[0] if reservations else {})


def _airline_flight_map(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    flights = [dict(flight) for flight in (state.get("flights") or [])]
    for option in state.get("connection_options") or []:
        for flight in option or []:
            flights.append(dict(flight))
    return {str(flight.get("flight_number")): flight for flight in flights}


def _visible_text(row: dict[str, Any]) -> str:
    instructions = ((row.get("user_scenario") or {}).get("instructions") or {})
    return " ".join(
        str(instructions.get(key) or "")
        for key in ("reason_for_call", "known_info", "unknown_info", "task_instructions")
    ).lower()


def _communicate_info(row: dict[str, Any]) -> list[str]:
    return [
        str(item).strip().lower()
        for item in ((row.get("evaluation_criteria") or {}).get("communicate_info") or [])
        if str(item).strip()
    ]


def _airline_issues(row: dict[str, Any], names: list[str]) -> list[str]:
    issues: list[str] = []
    if "calculate" in names and not any(
        name in names
        for name in ("book_reservation", "update_reservation_flights", "update_reservation_baggages")
    ):
        issues.append("airline_calculate_without_price_affecting_write")
    state = _airline_state(row)
    flight_map = _airline_flight_map(state)
    visible_text = _visible_text(row)
    write_tools = {
        "book_reservation",
        "update_reservation_flights",
        "update_reservation_baggages",
        "update_reservation_passengers",
        "cancel_reservation",
        "send_certificate",
    }
    if any(name in write_tools for name in names) and "get_user_details" not in names:
        issues.append("airline_write_without_user_verification")
    for action in _actions(row):
        name = str(action.get("name") or "")
        args = dict(action.get("arguments") or {})
        if name == "update_reservation_flights":
            reservation_id = args.get("reservation_id")
            reservation = _airline_reservation(state, str(reservation_id) if reservation_id else None)
            target_numbers = [
                str(flight.get("flight_number"))
                for flight in (args.get("flights") or [])
                if flight.get("flight_number")
            ]
            target_flights = [flight_map.get(number) for number in target_numbers]
            if target_numbers and any(flight is None for flight in target_flights):
                issues.append("airline_update_target_flight_not_in_state")
            valid_target_flights = [flight for flight in target_flights if flight]
            if len(valid_target_flights) > 1 and reservation:
                if (
                    valid_target_flights[0].get("origin") != reservation.get("origin")
                    or valid_target_flights[-1].get("destination") != reservation.get("destination")
                ):
                    issues.append("airline_update_changes_origin_destination")
                for left, right in zip(valid_target_flights, valid_target_flights[1:]):
                    if left.get("destination") != right.get("origin"):
                        issues.append("airline_update_disconnected_connection")
                        break
            elif len(valid_target_flights) == 1 and reservation:
                flight = valid_target_flights[0]
                if flight.get("origin") != reservation.get("origin") or flight.get("destination") != reservation.get("destination"):
                    issues.append("airline_update_changes_origin_destination")
        elif name == "book_reservation":
            insurance = str(args.get("insurance") or "").lower()
            if insurance == "yes":
                payment_total = sum(float(payment.get("amount") or 0) for payment in (args.get("payment_methods") or []))
                flight_total = 0.0
                for flight in args.get("flights") or []:
                    state_flight = flight_map.get(str(flight.get("flight_number")))
                    if state_flight:
                        flight_total += float((state_flight.get("prices") or {}).get(args.get("cabin") or "economy") or 0)
                if payment_total and flight_total and payment_total <= flight_total:
                    issues.append("airline_insurance_yes_without_payment_delta")
                if "insurance" not in visible_text:
                    issues.append("airline_insurance_yes_not_visible")
        elif name == "send_certificate":
            user_id = str(args.get("user_id") or "")
            user = dict((state.get("users") or {}).get(user_id) or {})
            amount = args.get("amount")
            if str(user.get("membership") or "").lower() == "regular":
                issues.append("airline_certificate_regular_user_needs_policy_review")
            if amount is not None and str(amount) not in visible_text:
                issues.append("airline_certificate_amount_not_visible")
            statuses = {
                str(flight.get("status") or "").lower()
                for flight in flight_map.values()
            }
            if "cancelled" not in statuses and "delayed" not in statuses and "certificate" in visible_text:
                issues.append("airline_certificate_without_disruption_fact")
        elif name == "transfer_to_human_agents":
            if "human" not in visible_text and "transfer" not in visible_text and "escalat" not in visible_text:
                issues.append("airline_transfer_not_surface_visible")
        elif name == "get_flight_status":
            flight_number = str(args.get("flight_number") or "")
            if flight_number and flight_number.lower() not in visible_text:
                issues.append("airline_flight_status_target_not_visible")
            manifest = _manifest(row)
            task_identity = " ".join(
                str(value or "")
                for value in (row.get("id"), manifest.get("family"), manifest.get("failure_pattern"))
            ).lower()
            if "flight_status" in task_identity and not any(
                item in {"available", "delayed", "on time", "flying", "cancelled"}
                for item in _communicate_info(row)
            ):
                issues.append("airline_flight_status_comm_not_status")
    for item in _communicate_info(row):
        if len(item) > 24 or len(item.split()) > 4:
            issues.append("airline_comm_target_too_fragile")
        if item in {"not allowed", "not allow"}:
            issues.append("airline_comm_target_fragile_refusal_phrase")
    return issues


def _issues(row: dict[str, Any]) -> list[str]:
    domain = _domain(row)
    names = _action_names(row)
    if domain == "retail":
        return _retail_issues(row, names)
    if domain == "airline":
        return _airline_issues(row, names)
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()

    bad: list[dict[str, Any]] = []
    rows = _read_rows(args.input)
    for row in rows:
        issues = _issues(row)
        if issues:
            manifest = _manifest(row)
            bad.append(
                {
                    "task_id": row.get("id"),
                    "domain": _domain(row),
                    "family": manifest.get("family"),
                    "failure_pattern": manifest.get("failure_pattern"),
                    "action_names": _action_names(row),
                    "issues": issues,
                }
            )
    report = {
        "input": str(args.input),
        "total_tasks": len(rows),
        "error_count": len(bad),
        "findings": bad,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total_tasks": len(rows), "error_count": len(bad)}, indent=2))
    return 1 if args.fail_on_error and bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
