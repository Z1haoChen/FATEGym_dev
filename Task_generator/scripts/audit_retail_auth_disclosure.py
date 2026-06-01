#!/usr/bin/env python3
"""Audit retail tasks for tau2-native authentication prerequisites."""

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


AUTH_TOOLS = {"find_user_id_by_email", "find_user_id_by_name_zip"}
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


def _visible_auth_text(row: dict[str, Any]) -> str:
    instructions = ((row.get("user_scenario") or {}).get("instructions") or {})
    return " ".join(
        str(instructions.get(key) or "")
        for key in ("known_info", "unknown_info", "reason_for_call", "task_instructions")
    ).lower()


def _has_visible_auth_fact(row: dict[str, Any]) -> bool:
    text = _visible_auth_text(row)
    has_email = "email " in text or "@" in text
    has_name_zip = "name " in text and "zip " in text
    return has_email or has_name_zip


def _findings(row: dict[str, Any]) -> list[str]:
    criteria = row.get("evaluation_criteria") or {}
    actions = list(criteria.get("actions") or [])
    names = [str(action.get("name") or "") for action in actions]
    issues: list[str] = []
    if any(name in RETAIL_WRITE_TOOLS for name in names):
        if not any(name in AUTH_TOOLS for name in names):
            issues.append("missing_auth_action_for_retail_write")
        else:
            first_auth = min(i for i, name in enumerate(names) if name in AUTH_TOOLS)
            first_write = min(i for i, name in enumerate(names) if name in RETAIL_WRITE_TOOLS)
            if first_auth > first_write:
                issues.append("auth_action_after_write")
        if not _has_visible_auth_fact(row):
            issues.append("missing_visible_auth_fact")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()

    bad: list[dict[str, Any]] = []
    total = 0
    for row in _read_rows(args.input):
        if _domain(row) != "retail":
            continue
        total += 1
        issues = _findings(row)
        if issues:
            bad.append({"task_id": row.get("id"), "issues": issues})
    report = {
        "input": str(args.input),
        "total_retail_tasks": total,
        "error_count": len(bad),
        "findings": bad,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total_retail_tasks": total, "error_count": len(bad)}, indent=2))
    return 1 if args.fail_on_error and bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
