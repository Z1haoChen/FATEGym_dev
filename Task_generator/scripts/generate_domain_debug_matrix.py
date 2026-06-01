#!/usr/bin/env python3
"""Generate per-domain debug matrices for FATEGym task sets."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.native_task_contract import infer_domain_from_task


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _action_signature(row: dict[str, Any]) -> str:
    actions = ((row.get("evaluation_criteria") or {}).get("actions") or [])
    return "->".join(str(action.get("name") or "") for action in actions)


def _basis(row: dict[str, Any]) -> str:
    return "|".join(str(item) for item in ((row.get("evaluation_criteria") or {}).get("reward_basis") or []))


def _capability(domain: str, row: dict[str, Any], manifest: dict[str, Any] | None) -> str:
    slug = str((manifest or {}).get("failure_pattern") or row.get("id") or "").lower()
    text = json.dumps(row.get("user_scenario") or {}, ensure_ascii=False).lower()
    haystack = f"{slug} {text}"
    if domain == "retail":
        for cap in ("multi", "gift", "payment", "exchange", "return", "cancel", "address", "transfer"):
            if cap in haystack:
                return cap
        return "order_general"
    if domain == "airline":
        for cap in ("cabin", "split_payment", "cancel", "baggage", "certificate", "book", "passenger", "refusal", "origin_destination"):
            if cap in haystack:
                return cap
        return "reservation_general"
    if domain == "telecom":
        for cap in ("mms", "data_cap", "data_toggle", "airplane", "roaming", "vpn", "apn", "sim", "billing", "transfer"):
            if cap in haystack:
                return cap
        return "mobile_data"
    return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    tasks = _read_jsonl(args.tasks)
    manifests_by_id: dict[str, dict[str, Any]] = {}
    if args.manifest and args.manifest.exists():
        for row in _read_jsonl(args.manifest):
            manifests_by_id[str(row.get("id"))] = row

    domains: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for task in tasks:
        domain = infer_domain_from_task(task)
        manifest = manifests_by_id.get(str(task.get("id")))
        domains[domain].append(
            {
                "task_id": task.get("id"),
                "family": (manifest or {}).get("family"),
                "failure_pattern": (manifest or {}).get("failure_pattern"),
                "difficulty": (manifest or {}).get("difficulty"),
                "capability": _capability(domain, task, manifest),
                "gold_action_signature": _action_signature(task),
                "action_len": len(((task.get("evaluation_criteria") or {}).get("actions") or [])),
                "reward_basis": _basis(task),
                "official_nearest_capability": _capability(domain, task, manifest),
                "risk_tags": [],
                "rollout_fail_count": 0,
            }
        )

    report = {"tasks": str(args.tasks), "domains": {}}
    for domain, rows in sorted(domains.items()):
        report["domains"][domain] = {
            "count": len(rows),
            "capabilities": dict(sorted(Counter(row["capability"] for row in rows).items())),
            "reward_basis": dict(sorted(Counter(row["reward_basis"] for row in rows).items())),
            "representative_rows": rows[:20],
        }

    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
