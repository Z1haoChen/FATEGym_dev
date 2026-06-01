#!/usr/bin/env python3
"""Aggregate reward-1 SFT rows and enforce FATEGym clean-export gates."""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASK_GENERATOR = ROOT / "Task_generator"
TAU2_SRC = ROOT / "tau2-bench" / "src"
for path in (ROOT, TASK_GENERATOR, TAU2_SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tau2.environment.toolkit import get_tool_types
from tau2.registry import registry

from fategym.paths import FATEGYM_TASKS_ROOT
from fategym_taskgen.disclosure_audit import audit_task

HIDDEN_MARKERS = (
    "hidden truth",
    "hidden answer",
    "hidden verifier",
    "hidden evaluation",
    "hidden task",
    "verifier",
    "evaluation_criteria",
    "reward_basis",
    "known_info",
    "unknown_info",
    "task_instructions",
    "failure_pattern",
)
FORBIDDEN_EXPORT_KEYS = {
    "raw_data",
    "reasoning_content",
    "provider_specific_fields",
    "usage",
    "timestamp",
    "turn_idx",
    "cost",
    "generation_time_seconds",
}
NATURAL_LANGUAGE_ID_MARKERS = ("fg_item_", "fg_line_", "fg_user_", "payment_fg_", "credit_card_fg_", "gift_card_fg_")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _iter_paths(patterns: list[str]) -> list[Path]:
    out: list[Path] = []
    for pattern in patterns:
        matches = glob.glob(pattern)
        if matches:
            out.extend(Path(match) for match in matches)
        else:
            path = Path(pattern)
            if path.exists():
                out.append(path)
    return sorted(set(out))


def _load_tasks() -> dict[str, dict[str, Any]]:
    tasks: dict[str, dict[str, Any]] = {}
    for domain in ("retail", "airline", "telecom"):
        path = FATEGYM_TASKS_ROOT / f"fategym-{domain}" / "tasks.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            tasks[str(row["id"])] = row
    return tasks


def _allowed_tools(domain: str) -> set[str]:
    env = registry.get_env_constructor(domain)()
    return set(get_tool_types(env.tools) or {})


def _assistant_tool_names(messages: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for message in messages:
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            func = call.get("function") or {}
            name = func.get("name")
            if name:
                names.append(str(name))
    return names


def _assistant_tool_content_rows(messages: list[dict[str, Any]]) -> int:
    return sum(
        1
        for message in messages
        if message.get("role") == "assistant"
        and message.get("tool_calls")
        and str(message.get("content") or "").strip()
    )


def _contains_forbidden_export_keys(value: Any) -> bool:
    if isinstance(value, dict):
        if any(key in FORBIDDEN_EXPORT_KEYS for key in value):
            return True
        return any(_contains_forbidden_export_keys(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_forbidden_export_keys(item) for item in value)
    return False


def _has_hidden_leak(messages: list[dict[str, Any]]) -> bool:
    for message in messages:
        if message.get("role") not in {"assistant", "user"}:
            continue
        content = str(message.get("content") or "").lower()
        if any(marker in content for marker in HIDDEN_MARKERS):
            return True
    return False


def _natural_language_id_leaks(messages: list[dict[str, Any]]) -> list[str]:
    leaks: list[str] = []
    for message in messages:
        if message.get("role") not in {"assistant", "user"}:
            continue
        content = str(message.get("content") or "").lower()
        for marker in NATURAL_LANGUAGE_ID_MARKERS:
            if marker in content:
                leaks.append(marker)
    return sorted(set(leaks))


def _domain(row: dict[str, Any], task_id: str) -> str:
    domain = str(row.get("domain") or "")
    if domain in {"fategym-retail", "fategym-airline", "fategym-telecom"}:
        return domain
    if domain in {"retail", "airline", "telecom"}:
        return f"fategym-{domain}"
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id:
            return f"fategym-{candidate}"
    return "unknown"


def _reject(row: dict[str, Any], reason: str, notes: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "task_id": row.get("task_id"),
        "domain": row.get("domain"),
        "failure_type": "clean_export_reject",
        "reason": reason,
        "notes": notes or [],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reward-input", action="append", required=True, help="JSONL path or glob; repeatable")
    parser.add_argument("--failure-input", action="append", default=[], help="Existing failure ledger path/glob; repeatable")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--failure-ledger", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--asset-provenance", type=Path, required=True)
    parser.add_argument("--asset-source", type=str, required=True)
    parser.add_argument("--selection", type=Path, default=None)
    parser.add_argument("--fail-on-reject", action="store_true")
    args = parser.parse_args()

    reward_paths = _iter_paths(args.reward_input)
    failure_paths = _iter_paths(args.failure_input)
    tasks = _load_tasks()
    allowed_by_domain = {
        "fategym-retail": _allowed_tools("fategym-retail"),
        "fategym-airline": _allowed_tools("fategym-airline"),
        "fategym-telecom": _allowed_tools("fategym-telecom"),
    }

    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for path in reward_paths:
        for row in _read_jsonl(path):
            task_id = str(row.get("task_id") or "")
            domain = _domain(row, task_id)
            row["domain"] = domain
            if not args.asset_source:
                rejected.append(_reject(row, "missing_asset_source"))
                continue
            reward = row.get("reward")
            if reward is None or float(reward) < 0.999999:
                rejected.append(_reject(row, "reward_below_threshold", [f"reward={reward}"]))
                continue
            if str(row.get("termination_reason")) not in {"TerminationReason.AGENT_STOP", "TerminationReason.USER_STOP", "agent_stop", "user_stop"}:
                rejected.append(_reject(row, "abnormal_termination", [str(row.get("termination_reason"))]))
                continue
            messages = row.get("messages") or []
            if _contains_forbidden_export_keys(messages):
                rejected.append(_reject(row, "forbidden_export_metadata"))
                continue
            assistant_tool_content_rows = _assistant_tool_content_rows(messages)
            if assistant_tool_content_rows:
                rejected.append(
                    _reject(
                        row,
                        "assistant_tool_call_with_content",
                        [f"rows={assistant_tool_content_rows}"],
                    )
                )
                continue
            if _has_hidden_leak(messages):
                rejected.append(_reject(row, "hidden_marker_in_messages"))
                continue
            natural_id_leaks = _natural_language_id_leaks(messages)
            if natural_id_leaks:
                rejected.append(_reject(row, "natural_language_internal_ids", natural_id_leaks))
                continue
            task = tasks.get(task_id)
            if task is None:
                rejected.append(_reject(row, "task_missing_from_converted_assets"))
                continue
            disclosure_findings = [finding.model_dump() for finding in audit_task(task)]
            if disclosure_findings:
                rejected.append(_reject(row, "disclosure_findings", [str(item) for item in disclosure_findings[:5]]))
                continue
            allowed_tools = allowed_by_domain.get(domain, set())
            invalid_tools = sorted(set(_assistant_tool_names(messages)) - allowed_tools)
            if invalid_tools:
                rejected.append(_reject(row, "invalid_assistant_tools", invalid_tools))
                continue
            accepted.append(
                {
                    "id": row.get("id"),
                    "task_id": task_id,
                    "domain": domain,
                    "asset_source": args.asset_source,
                    "messages": messages,
                }
            )

    existing_failures = [row for path in failure_paths for row in _read_jsonl(path)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.failure_ledger.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for row in accepted:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with args.failure_ledger.open("w", encoding="utf-8") as handle:
        for row in existing_failures + rejected:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_domain = Counter(row.get("domain") for row in accepted)
    rejected_reasons = Counter(row.get("reason") for row in rejected)
    summary = {
        "asset_source": args.asset_source,
        "reward_input_files": [str(path) for path in reward_paths],
        "failure_input_files": [str(path) for path in failure_paths],
        "accepted": len(accepted),
        "rejected_by_clean_gate": len(rejected),
        "existing_failure_rows": len(existing_failures),
        "accepted_by_domain": dict(sorted(by_domain.items())),
        "rejected_reasons": dict(sorted(rejected_reasons.items())),
    }
    args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    provenance = {
        "asset_source": args.asset_source,
        "selection": str(args.selection) if args.selection else None,
        "reward_inputs": [str(path) for path in reward_paths],
        "task_ids": sorted({str(row.get("task_id")) for row in accepted}),
        "script": str(Path(__file__).relative_to(ROOT)),
    }
    args.asset_provenance.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if args.fail_on_reject and rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())
