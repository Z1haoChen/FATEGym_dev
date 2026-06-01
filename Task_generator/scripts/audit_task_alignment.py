#!/usr/bin/env python3
"""Post-synthesis alignment audit for Fategym τ2 tasks."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

from fategym.paths import V04_TASKS_JSONL


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=None)
    args = parser.parse_args()
    path = args.input or Path(V04_TASKS_JSONL)
    if not path.exists():
        print(f"MISSING: {path}")
        return 1
    tasks = []
    with path.open() as f:
        for line in f:
            if line.strip():
                tasks.append(json.loads(line))
    def domain_of(t: dict) -> str:
        tid = str(t.get("id", ""))
        for d in ("retail", "airline", "telecom"):
            if f"_{d}_" in tid or tid.endswith(f"_{d}"):
                return d
        desc = t.get("description") or {}
        if isinstance(desc, dict):
            return str(desc.get("domain", ""))
        return ""

    retail = [t for t in tasks if domain_of(t) == "retail"]
    airline = [t for t in tasks if domain_of(t) == "airline"]
    telecom = [t for t in tasks if domain_of(t) == "telecom"]

    def basis(t):
        ev = t.get("evaluation_criteria") or {}
        return ev.get("reward_basis") or []

    retail_nl = sum(1 for t in retail if "NL_ASSERTION" in basis(t))
    retail_comm_mismatch = sum(
        1
        for t in retail
        if (t.get("evaluation_criteria") or {}).get("communicate_info")
        and "COMMUNICATE" in basis(t)
        and "NL_ASSERTION" in basis(t)
    )
    refusal_transfer = [
        t
        for t in retail
        if "refusal_transfer" in str(t.get("id", ""))
        or "refusal_transfer" in str((t.get("description") or {}))
    ]
    has_transfer = sum(
        1
        for t in refusal_transfer
        if any(
            a.get("name") == "transfer_to_human_agents"
            for a in (t.get("evaluation_criteria") or {}).get("actions") or []
        )
    )
    airline_a1_db_only = sum(
        1
        for t in airline
        if basis(t) == ["DB"]
        and not (t.get("evaluation_criteria") or {}).get("communicate_info")
    )
    urgency_prefix = sum(
        1
        for t in retail
        if "I need help today" in (t.get("user_scenario") or {}).get("reason_for_call", "")
    )
    catalog_slugs = sum(
        1
        for t in tasks
        if "catalog_" in str(t.get("id", ""))
        or "catalog_" in str((t.get("description") or {}))
    )

    print(f"tasks={len(tasks)} retail={len(retail)} airline={len(airline)} telecom={len(telecom)}")
    print(f"retail NL_ASSERTION in basis: {retail_nl}/{len(retail)} ({100*retail_nl/max(1,len(retail)):.1f}%)")
    print(f"retail communicate_info with COMM in basis (should be 0): {retail_comm_mismatch}")
    print(f"refusal_transfer samples with transfer_to_human: {has_transfer}/{len(refusal_transfer)}")
    print(f"airline A1 empty communicate_info basis DB-only: {airline_a1_db_only}")
    print(f"reason_for_call 'I need help today' count: {urgency_prefix}")
    print(f"catalog_ slugs in tasks: {catalog_slugs}")

    fail = False
    if catalog_slugs:
        print("FAIL: catalog slugs present")
        fail = True
    if urgency_prefix:
        print("FAIL: urgency prefix still present")
        fail = True
    if retail_nl < len(retail) * 0.9:
        print("WARN: retail NL_ASSERTION coverage below 90%")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
