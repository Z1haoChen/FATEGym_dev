#!/usr/bin/env python3
"""Audit whether quota-expanded tasks generalize beyond a single surface form."""

from __future__ import annotations

import argparse
import hashlib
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

from fategym_taskgen.native_task_contract import infer_domain_from_task


INTERNAL_ID_RE = re.compile(
    r"\b(fg_item_[a-z0-9_]+|credit_card_fg_\d+|gift_card_fg_\d+|payment_fg_\d+|payment_method_id)\b",
    re.IGNORECASE,
)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _failure_pattern(row: dict[str, Any]) -> str:
    manifest = row.get("manifest") or {}
    if manifest.get("failure_pattern"):
        return str(manifest["failure_pattern"])
    task_id = str(row.get("id") or "")
    for domain in ("retail", "airline", "telecom"):
        marker = f"_{domain}_"
        if marker in task_id:
            return task_id.split(marker, 1)[1]
    return task_id


def _instructions(row: dict[str, Any]) -> dict[str, str]:
    instructions = ((row.get("user_scenario") or {}).get("instructions") or {})
    return {
        "reason_for_call": str(instructions.get("reason_for_call") or ""),
        "known_info": str(instructions.get("known_info") or ""),
        "task_instructions": str(instructions.get("task_instructions") or ""),
    }


def _action_signature(row: dict[str, Any]) -> str:
    actions = ((row.get("evaluation_criteria") or {}).get("actions") or [])
    names = [str(action.get("name")) for action in actions]
    return "->".join(names)


def _argument_aware_signature(row: dict[str, Any]) -> str:
    actions = ((row.get("evaluation_criteria") or {}).get("actions") or [])
    parts: list[str] = []
    for action in actions:
        args = action.get("arguments") or {}
        compare_args = action.get("compare_args") or []
        if compare_args:
            keys = sorted(str(key) for key in compare_args)
        else:
            keys = sorted(str(key) for key in args)
        parts.append(f"{action.get('name')}({','.join(keys)})")
    return "->".join(parts)


def _state_signature(row: dict[str, Any]) -> str:
    data = (((row.get("initial_state") or {}).get("initialization_data") or {}).get("agent_data") or {})
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--min-surface-ratio", type=float, default=0.35)
    parser.add_argument("--min-state-ratio", type=float, default=0.35)
    parser.add_argument("--max-per-slug", type=int, default=2)
    parser.add_argument("--max-identical-action-ratio", type=float, default=0.7)
    parser.add_argument(
        "--enforce-action-template-diversity",
        action="store_true",
        help=(
            "Treat repeated action templates as failures. Disabled by default for weighted full1200 "
            "quotas, where state/surface/argument variation is the primary generalization signal."
        ),
    )
    parser.add_argument(
        "--min-count-for-action-check",
        type=int,
        default=3,
        help="Only flag repeated action signatures when a slug has at least this many quota-expanded tasks.",
    )
    parser.add_argument("--warn-only", action="store_true")
    args = parser.parse_args()

    rows = _read_jsonl(args.input)
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        buckets[_failure_pattern(row)].append(row)

    findings: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    summary_by_domain: dict[str, int] = defaultdict(int)
    action_clusters: dict[str, set[str]] = defaultdict(set)
    leak_count = 0
    for slug, bucket in sorted(buckets.items()):
        domain = infer_domain_from_task(bucket[0])
        summary_by_domain[domain] += len(bucket)
        for row in bucket:
            action_clusters[_action_signature(row)].add(slug)
            if INTERNAL_ID_RE.search(_instructions(row)["known_info"]):
                leak_count += 1
        if len(bucket) <= 1:
            continue
        surface_keys = {
            (
                str((row.get("user_scenario") or {}).get("persona") or ""),
                _instructions(row)["reason_for_call"],
                _instructions(row)["known_info"],
                _instructions(row)["task_instructions"],
            )
            for row in bucket
        }
        action_keys = {_action_signature(row) for row in bucket}
        argument_action_keys = {_argument_aware_signature(row) for row in bucket}
        state_keys = {_state_signature(row) for row in bucket}
        surface_ratio = len(surface_keys) / len(bucket)
        state_ratio = len(state_keys) / len(bucket)
        identical_action_ratio = max(
            [sum(1 for row in bucket if _action_signature(row) == action_key) for action_key in action_keys]
        ) / len(bucket)
        reasons: list[str] = []
        soft_reasons: list[str] = []
        if len(bucket) > args.max_per_slug:
            soft_reasons.append("slug_count_exceeds_cap")
        if surface_ratio < args.min_surface_ratio:
            reasons.append("surface_diversity_low")
        if state_ratio < args.min_state_ratio:
            reasons.append("state_diversity_low")
        if len(bucket) >= args.min_count_for_action_check and identical_action_ratio > args.max_identical_action_ratio:
            if args.enforce_action_template_diversity:
                reasons.append("action_chain_repetition_high")
            else:
                soft_reasons.append("action_chain_repetition_high")
        if reasons:
            findings.append(
                {
                    "failure_pattern": slug,
                    "domain": domain,
                    "count": len(bucket),
                    "unique_surfaces": len(surface_keys),
                    "unique_action_chains": len(action_keys),
                    "unique_argument_action_chains": len(argument_action_keys),
                    "unique_initial_states": len(state_keys),
                    "surface_ratio": round(surface_ratio, 3),
                    "state_ratio": round(state_ratio, 3),
                    "identical_action_ratio": round(identical_action_ratio, 3),
                    "reasons": reasons,
                }
            )
        if soft_reasons:
            warnings.append(
                {
                    "failure_pattern": slug,
                    "domain": domain,
                    "count": len(bucket),
                    "unique_surfaces": len(surface_keys),
                    "unique_argument_action_chains": len(argument_action_keys),
                    "unique_initial_states": len(state_keys),
                    "surface_ratio": round(surface_ratio, 3),
                    "state_ratio": round(state_ratio, 3),
                    "identical_action_ratio": round(identical_action_ratio, 3),
                    "reasons": soft_reasons,
                }
            )

    for signature, slugs in sorted(action_clusters.items(), key=lambda item: (-len(item[1]), item[0]))[:25]:
        if len(slugs) >= 12:
            warnings.append(
                {
                    "reason": "cross_slug_action_signature_cluster",
                    "unique_slugs": len(slugs),
                    "signature": signature,
                    "sample_slugs": sorted(slugs)[:20],
                }
            )

    report = {
        "input": str(args.input),
        "total_tasks": len(rows),
        "by_domain": dict(sorted(summary_by_domain.items())),
        "checked_failure_patterns": len(buckets),
        "known_info_internal_leak_count": leak_count,
        "findings": findings,
        "warnings": warnings,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    return 0 if args.warn_only or not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
