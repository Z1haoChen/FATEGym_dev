#!/usr/bin/env python3
"""Audit whether FATEGym gold actions have user-disclosable facts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.disclosure_audit import audit_tasks, loads_json_or_jsonl


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=TASK_GEN_ROOT / "data/output/v04_one_per_seed_150.jsonl")
    parser.add_argument("--report", type=Path, default=TASK_GEN_ROOT / "data/output/user_disclosure_150.json")
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()

    rows = loads_json_or_jsonl(args.input.read_text(encoding="utf-8"))
    report = audit_tasks(rows)
    report["input"] = str(args.input)
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(text + "\n", encoding="utf-8")
    return 1 if args.fail_on_error and report["error_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
