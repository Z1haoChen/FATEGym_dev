#!/usr/bin/env python3
"""Spot-check task surfaces for natural user-facing wording."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


META_PATTERNS = {
    "benchmark_or_seed_term": re.compile(r"\b(evo0|failure_pattern|benchmark|reward_basis|verifier|gold)\b", re.I),
    "scripted_control_term": re.compile(
        r"\b(CRM write|eligible target|final state|do not skip confirmations|longer multi-step|task_instructions|known_info|unknown_info)\b",
        re.I,
    ),
    "internal_id_in_known_info": re.compile(r"\b(fg_item_|fg_line_|fg_user_|payment_fg_|credit_card_fg_|gift_card_fg_)", re.I),
}


PRIORITY_FAMILIES = {
    "retail_pending_item_and_address_update",
    "retail_calculate_return",
    "retail_exchange_calculate_alt",
    "retail_modify_pending_payment",
    "retail_cancel_pending_order",
    "airline_baggage_update",
    "airline_baggage_one_paid",
    "airline_certificate_100",
    "airline_cancel_reservation",
    "airline_cancel_window_policy",
    "telecom_combo_data_cap_easy",
    "telecom_apn_vpn_network_recovery",
    "telecom_combo_roaming_easy",
    "telecom_combo_data_saver_easy",
    "telecom_hw_t2_transfer",
}


def _rows(path: Path) -> list[dict[str, Any]]:
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"expected list/jsonl: {path}")
    return data


def _domain(row: dict[str, Any]) -> str:
    domain = str(row.get("domain") or "")
    if domain:
        return domain.replace("fategym-", "")
    task_id = str(row.get("id") or "")
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id:
            return candidate
    return "unknown"


def _instructions(row: dict[str, Any]) -> dict[str, str]:
    raw = ((row.get("user_scenario") or {}).get("instructions") or {})
    return {key: str(raw.get(key) or "") for key in ("reason_for_call", "known_info", "unknown_info", "task_instructions")}


def _manifest(row: dict[str, Any]) -> dict[str, Any]:
    return dict(row.get("manifest") or {})


def _issues(parts: dict[str, str]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for field, text in parts.items():
        for reason, pattern in META_PATTERNS.items():
            if pattern.search(text):
                findings.append({"field": field, "reason": reason})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--per-domain", type=int, default=10)
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()

    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in _rows(args.input):
        by_domain[_domain(row)].append(row)

    sampled: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for domain, rows in sorted(by_domain.items()):
        priority = [row for row in rows if _manifest(row).get("family") in PRIORITY_FAMILIES]
        rest = [row for row in rows if row not in priority]
        for row in (priority + rest)[: args.per_domain]:
            parts = _instructions(row)
            manifest = _manifest(row)
            issues = _issues(parts)
            item = {
                "task_id": row.get("id"),
                "domain": domain,
                "family": manifest.get("family"),
                "failure_pattern": manifest.get("failure_pattern"),
                "reason_for_call": parts["reason_for_call"],
                "known_info": parts["known_info"],
                "issue_count": len(issues),
                "issues": issues,
            }
            sampled.append(item)
            if issues:
                findings.append(item)

    report = {
        "input": str(args.input),
        "sampled": len(sampled),
        "sampled_by_domain": {domain: sum(1 for item in sampled if item["domain"] == domain) for domain in sorted(by_domain)},
        "finding_count": len(findings),
        "findings": findings,
        "spotcheck": sampled,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("sampled", "sampled_by_domain", "finding_count")}, indent=2))
    return 1 if args.fail_on_error and findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
