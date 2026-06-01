#!/usr/bin/env python3
"""Summarize FATEGym rollout exports by domain, task family, and failure type."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fategym.paths import FATEGYM_TASKS_ROOT, FATEGYM_V1_ROOT


TASK_FILE_RE = re.compile(r"(?P<prefix>.+)_(?P<domain>fategym-[^_]+)_task\d+_(?P<kind>reward1_sft|failure_ledger)\.jsonl$")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _load_task_metadata(manifest_paths: list[Path]) -> dict[str, dict[str, Any]]:
    metadata: dict[str, dict[str, Any]] = {}
    for manifest_path in manifest_paths:
        if not manifest_path.exists():
            continue
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            task_id = str(row.get("id") or "")
            if not task_id:
                continue
            manifest = row.get("manifest") or row
            metadata[task_id] = {
                "domain": f"fategym-{row.get('domain') or manifest.get('domain')}",
                "family": manifest.get("family"),
                "failure_pattern": manifest.get("failure_pattern"),
                "difficulty": manifest.get("difficulty"),
                "eval_variant": manifest.get("eval_variant"),
                "reward_basis": ((row.get("evaluation_criteria") or {}).get("reward_basis") or []),
            }
    for domain in ("retail", "airline", "telecom"):
        path = FATEGYM_TASKS_ROOT / f"fategym-{domain}" / "tasks.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            manifest = row.get("manifest") or {}
            task_id = str(row.get("id"))
            current = metadata.get(task_id, {})
            metadata[task_id] = {
                **current,
                "domain": f"fategym-{domain}",
                "family": manifest.get("family") or current.get("family"),
                "failure_pattern": manifest.get("failure_pattern") or current.get("failure_pattern"),
                "difficulty": manifest.get("difficulty") or current.get("difficulty"),
                "eval_variant": manifest.get("eval_variant") or current.get("eval_variant"),
                "reward_basis": ((row.get("evaluation_criteria") or {}).get("reward_basis") or []),
            }
    return metadata


def _task_id_from_row(row: dict[str, Any]) -> str | None:
    task_id = row.get("task_id")
    if task_id:
        return str(task_id)
    return str(row.get("task_id") or row.get("id") or "") or None


def _domain_from_path(path: Path) -> str:
    match = TASK_FILE_RE.match(path.name)
    if match:
        return match.group("domain")
    for domain in ("fategym-retail", "fategym-airline", "fategym-telecom"):
        if domain in path.name:
            return domain
    return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sft-dir", type=Path, default=Path("data/sft"))
    parser.add_argument("--prefix", type=str, required=True)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=FATEGYM_V1_ROOT / "Task_generator/data/output/v06_internal_manifest_1200_evo0.jsonl",
    )
    parser.add_argument(
        "--predefined-manifest",
        type=Path,
        default=FATEGYM_V1_ROOT / "Task_generator/data/output/v04_one_per_seed_150.jsonl",
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--asset-source", type=str, default=None)
    args = parser.parse_args()

    metadata = _load_task_metadata([args.predefined_manifest, args.manifest])
    reward_files = sorted(args.sft_dir.glob(f"{args.prefix}_*_task*_reward1_sft.jsonl"))
    failure_files = sorted(args.sft_dir.glob(f"{args.prefix}_*_task*_failure_ledger.jsonl"))

    passed_rows: list[dict[str, Any]] = []
    failed_rows: list[dict[str, Any]] = []
    for path in reward_files:
        for row in _read_jsonl(path):
            task_id = _task_id_from_row(row)
            meta = metadata.get(task_id or "", {})
            passed_rows.append({"task_id": task_id, "domain": row.get("domain") or meta.get("domain") or _domain_from_path(path), **meta})
    for path in failure_files:
        for row in _read_jsonl(path):
            task_id = _task_id_from_row(row)
            meta = metadata.get(task_id or "", {})
            failed_rows.append(
                {
                    "task_id": task_id,
                    "domain": row.get("domain") or meta.get("domain") or _domain_from_path(path),
                    "failure_type": row.get("failure_type") or "unclassified",
                    "reason": row.get("reason"),
                    "triage_notes": row.get("triage_notes") or [],
                    **meta,
                }
            )

    total = len(passed_rows) + len(failed_rows)
    by_domain_total = Counter(row["domain"] for row in passed_rows + failed_rows)
    by_domain_pass = Counter(row["domain"] for row in passed_rows)
    by_domain_fail = Counter(row["domain"] for row in failed_rows)
    family_failures: dict[str, Counter[str]] = defaultdict(Counter)
    for row in failed_rows:
        family = str(row.get("family") or "unknown")
        family_failures[family][str(row.get("failure_type") or "unclassified")] += 1

    summary = {
        "prefix": args.prefix,
        "asset_source": args.asset_source
        or ("pre_disclosure_fix" if "pre_disclosure" in args.prefix or "main3_ui" in args.prefix else "v06_full1200_sample150"),
        "manifest": str(args.manifest),
        "predefined_manifest": str(args.predefined_manifest),
        "total_rows": total,
        "passed_reward1": len(passed_rows),
        "failed": len(failed_rows),
        "reward1_rate": round(len(passed_rows) / max(1, total), 3),
        "by_domain": {
            domain: {
                "total": by_domain_total[domain],
                "passed_reward1": by_domain_pass[domain],
                "failed": by_domain_fail[domain],
                "reward1_rate": round(by_domain_pass[domain] / max(1, by_domain_total[domain]), 3),
            }
            for domain in sorted(by_domain_total)
        },
        "failure_types": dict(sorted(Counter(row["failure_type"] for row in failed_rows).items())),
        "failure_reasons": dict(sorted(Counter(str(row.get("reason")) for row in failed_rows).items())),
        "failure_by_family": {
            family: dict(sorted(counter.items()))
            for family, counter in sorted(family_failures.items())
        },
        "failed_rows": failed_rows,
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
