#!/usr/bin/env python3
"""Deterministically select FATEGym rollout task subsets."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASK_GENERATOR = ROOT / "Task_generator"
for path in (ROOT, TASK_GENERATOR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym.paths import FATEGYM_V1_ROOT

DOMAINS = ("retail", "airline", "telecom")

TINY_REQUIREMENTS = {
    "retail": [
        ("pending_item_address", ("pending_item_and_address", "multi_write_pending_order")),
        ("return", ("return",)),
        ("exchange", ("exchange",)),
        ("payment_change", ("payment",)),
        ("transfer_refusal", ("transfer", "refusal", "cancel_pending_order")),
    ],
    "airline": [
        ("booking_update", ("booking", "change", "update")),
        ("baggage_fee", ("baggage",)),
        ("certificate_compensation", ("certificate", "compensation")),
        ("cancel_refund", ("cancel", "refund")),
        ("refusal_comm", ("refusal", "policy")),
    ],
    "telecom": [
        ("refuel", ("refuel", "data_cap", "usage")),
        ("mms_apn", ("mms", "apn")),
        ("roaming", ("roaming",)),
        ("vpn_data_saver", ("vpn", "data_saver")),
        ("t2_transfer_action", ("transfer", "billing", "suspend")),
    ],
}


def _read_rows(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    raise ValueError(f"expected list/jsonl: {path}")


def _read_manifest(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None or not path.exists():
        return {}
    rows = _read_rows(path)
    return {str(row["id"]): row for row in rows if row.get("id")}


def _attach_manifest(rows: list[dict[str, Any]], manifest_by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    if not manifest_by_id:
        return rows
    enriched: list[dict[str, Any]] = []
    for row in rows:
        task_id = str(row.get("id") or "")
        manifest = dict(row.get("manifest") or {})
        if task_id in manifest_by_id:
            manifest.update(manifest_by_id[task_id])
        new_row = dict(row)
        new_row["manifest"] = manifest
        enriched.append(new_row)
    return enriched


def _domain(row: dict[str, Any]) -> str:
    raw = str(row.get("domain") or "")
    if raw.startswith("fategym-"):
        return raw.replace("fategym-", "")
    if raw in DOMAINS:
        return raw
    task_id = str(row.get("id") or "")
    for domain in DOMAINS:
        if f"_{domain}_" in task_id:
            return domain
    return "unknown"


def _detail_row(row: dict[str, Any], domain: str, label: str | None = None) -> dict[str, Any]:
    manifest = _manifest(row)
    detail = {
        "domain": domain,
        "task_id": row["id"],
        "family": manifest.get("family"),
        "failure_pattern": manifest.get("failure_pattern"),
        "difficulty": manifest.get("difficulty"),
        "eval_variant": manifest.get("eval_variant"),
        "reward_basis": manifest.get("reward_basis"),
        "quality_inputs": manifest.get("quality_inputs"),
        "tool_budget": manifest.get("tool_budget"),
    }
    if label is not None:
        detail["label"] = label
    return detail


def _manifest(row: dict[str, Any]) -> dict[str, Any]:
    manifest = dict(row.get("manifest") or {})
    task_id = str(row.get("id") or "")
    if "failure_pattern" not in manifest:
        match = re.match(r"fg_(retail|airline|telecom)_(.+)", task_id)
        if match:
            manifest["failure_pattern"] = match.group(2)
    manifest.setdefault("domain", _domain(row))
    manifest.setdefault("family", manifest.get("failure_pattern"))
    manifest.setdefault("difficulty", row.get("difficulty"))
    manifest["reward_basis"] = (row.get("evaluation_criteria") or {}).get("reward_basis") or []
    return manifest


def _token_text(row: dict[str, Any]) -> str:
    manifest = _manifest(row)
    return " ".join(
        str(x or "")
        for x in [
            row.get("id"),
            manifest.get("family"),
            manifest.get("failure_pattern"),
            manifest.get("difficulty"),
            " ".join(manifest.get("reward_basis") or []),
        ]
    ).lower()


def _choose_first(rows: list[dict[str, Any]], needles: tuple[str, ...], used: set[str]) -> dict[str, Any] | None:
    ranked = sorted(rows, key=lambda row: (str((_manifest(row).get("family") or "")), str(row.get("id") or "")))
    for row in ranked:
        task_id = str(row.get("id") or "")
        if task_id in used:
            continue
        text = _token_text(row)
        if any(needle.lower() in text for needle in needles):
            return row
    for row in ranked:
        task_id = str(row.get("id") or "")
        if task_id not in used:
            return row
    return None


def _select_tiny(rows_by_domain: dict[str, list[dict[str, Any]]]) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    selected: dict[str, list[str]] = {}
    detail: list[dict[str, Any]] = []
    for domain, requirements in TINY_REQUIREMENTS.items():
        used: set[str] = set()
        selected[domain] = []
        for label, needles in requirements:
            row = _choose_first(rows_by_domain[domain], needles, used)
            if row is None:
                raise ValueError(f"no task for {domain}:{label}")
            task_id = str(row["id"])
            used.add(task_id)
            selected[domain].append(task_id)
            detail.append(_detail_row(row, domain, label=label))
    return selected, detail


def _select_all(rows_by_domain: dict[str, list[dict[str, Any]]]) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    selected: dict[str, list[str]] = {}
    detail: list[dict[str, Any]] = []
    for domain in DOMAINS:
        rows = rows_by_domain[domain]
        selected[domain] = [str(row["id"]) for row in rows]
        detail.extend(_detail_row(row, domain) for row in rows)
    return selected, detail


def _select_quota(
    rows_by_domain: dict[str, list[dict[str, Any]]], quotas: dict[str, int]
) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    selected: dict[str, list[str]] = {}
    detail: list[dict[str, Any]] = []
    for domain, quota in quotas.items():
        rows = sorted(
            rows_by_domain[domain],
            key=lambda row: (
                str(_manifest(row).get("difficulty") or ""),
                str(_manifest(row).get("reward_basis") or ""),
                str(_manifest(row).get("family") or ""),
                str(row.get("id") or ""),
            ),
        )
        used_families: set[str] = set()
        selected[domain] = []
        for row in rows:
            manifest = _manifest(row)
            family = str(manifest.get("family") or "")
            if family in used_families:
                continue
            selected[domain].append(str(row["id"]))
            used_families.add(family)
            detail.append(_detail_row(row, domain))
            if len(selected[domain]) >= quota:
                break
        if len(selected[domain]) < quota:
            for row in rows:
                task_id = str(row["id"])
                if task_id not in selected[domain]:
                    selected[domain].append(task_id)
                    detail.append(_detail_row(row, domain))
                if len(selected[domain]) >= quota:
                    break
        if len(selected[domain]) != quota:
            raise ValueError(f"{domain}: expected {quota}, got {len(selected[domain])}")
    return selected, detail


def _weighted_pattern_allocations(groups: dict[str, list[dict[str, Any]]], quota: int) -> dict[str, int]:
    total = sum(len(rows) for rows in groups.values())
    if total <= 0:
        return {}
    ranked = sorted(groups, key=lambda key: (-len(groups[key]), key))
    if len(ranked) >= quota:
        return {pattern: 1 for pattern in ranked[:quota]}

    allocations = {pattern: 1 for pattern in ranked}
    remaining = quota - len(ranked)
    fractions: list[tuple[float, str]] = []
    for pattern in ranked:
        raw = (len(groups[pattern]) / total) * quota
        extra = max(0, math.floor(raw) - 1)
        if extra:
            add = min(extra, remaining)
            allocations[pattern] += add
            remaining -= add
        fractions.append((raw - math.floor(raw), pattern))
    for _, pattern in sorted(fractions, key=lambda item: (-item[0], item[1])):
        if remaining <= 0:
            break
        allocations[pattern] += 1
        remaining -= 1
    idx = 0
    while remaining > 0:
        allocations[ranked[idx % len(ranked)]] += 1
        remaining -= 1
        idx += 1
    return allocations


def _select_weighted_coverage90(
    rows_by_domain: dict[str, list[dict[str, Any]]]
) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    selected: dict[str, list[str]] = {}
    detail: list[dict[str, Any]] = []
    for domain in DOMAINS:
        rows = sorted(rows_by_domain[domain], key=lambda row: str(row.get("id") or ""))
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            manifest = _manifest(row)
            pattern = str(manifest.get("failure_pattern") or manifest.get("family") or row.get("id"))
            groups[pattern].append(row)

        allocations = _weighted_pattern_allocations(groups, 30)
        domain_selected: list[str] = []
        for pattern, count in sorted(allocations.items(), key=lambda item: (-len(groups[item[0]]), item[0])):
            group_rows = sorted(
                groups[pattern],
                key=lambda row: (
                    str(_manifest(row).get("difficulty") or ""),
                    str(_manifest(row).get("eval_variant") or ""),
                    str(row.get("id") or ""),
                ),
            )
            for row in group_rows[:count]:
                domain_selected.append(str(row["id"]))
                detail.append(_detail_row(row, domain))

        if len(domain_selected) < 30:
            used = set(domain_selected)
            for row in rows:
                task_id = str(row["id"])
                if task_id not in used:
                    domain_selected.append(task_id)
                    detail.append(_detail_row(row, domain))
                    used.add(task_id)
                if len(domain_selected) >= 30:
                    break
        selected[domain] = domain_selected[:30]
        if len(selected[domain]) != 30:
            raise ValueError(f"{domain}: expected 30, got {len(selected[domain])}")
    return selected, detail


def _write_domain_files(selected: dict[str, list[str]], out_dir: Path, prefix: str) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, str] = {}
    for domain, task_ids in selected.items():
        path = out_dir / f"{prefix}_fategym-{domain}_task_ids.txt"
        path.write_text("\n".join(task_ids) + "\n", encoding="utf-8")
        paths[f"fategym-{domain}"] = str(path)
    return paths


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=FATEGYM_V1_ROOT / "Task_generator/data/output/v04_one_per_seed_150.jsonl")
    parser.add_argument(
        "--mode",
        choices=["tiny-smoke", "sample100", "full1200-stratified", "all1200", "coverage90-weighted"],
        required=True,
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=FATEGYM_V1_ROOT / "Task_generator/data/output/v06_internal_manifest_1200_evo0.jsonl",
        help="Optional manifest jsonl used to populate family/failure_pattern metadata.",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=FATEGYM_V1_ROOT / "data/sft/selections")
    parser.add_argument("--prefix", type=str, required=True)
    args = parser.parse_args()

    rows_by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    manifest_by_id = _read_manifest(args.manifest)
    for row in _attach_manifest(_read_rows(args.input), manifest_by_id):
        domain = _domain(row)
        if domain in DOMAINS:
            rows_by_domain[domain].append(row)

    if args.mode == "tiny-smoke":
        selected, detail = _select_tiny(rows_by_domain)
    elif args.mode == "sample100":
        selected, detail = _select_quota(rows_by_domain, {"retail": 34, "airline": 33, "telecom": 33})
    elif args.mode == "full1200-stratified":
        selected, detail = _select_quota(rows_by_domain, {"retail": 40, "airline": 40, "telecom": 40})
    elif args.mode == "coverage90-weighted":
        selected, detail = _select_weighted_coverage90(rows_by_domain)
    else:
        selected, detail = _select_all(rows_by_domain)

    task_id_files = _write_domain_files(selected, args.out_dir, args.prefix)
    summary = {
        "input": str(args.input),
        "mode": args.mode,
        "total": sum(len(v) for v in selected.values()),
        "by_domain": {f"fategym-{k}": len(v) for k, v in selected.items()},
        "task_id_files": task_id_files,
        "selected": detail,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"mode": args.mode, "total": summary["total"], "by_domain": summary["by_domain"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
