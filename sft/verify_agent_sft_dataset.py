#!/usr/bin/env python3
"""Verify mixed agent SFT JSONL format consistency."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sft.sharegpt_export import messages_to_sharegpt, normalize_train_view_messages  # noqa: E402

ODD = {"human", "observation"}
EVEN = {"gpt", "function_call"}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def validate_row(row: dict[str, Any], index: int) -> list[str]:
    problems: list[str] = []
    required = {"system", "tools", "conversations", "_meta"}
    missing = required - set(row.keys())
    if missing:
        problems.append(f"missing_keys:{sorted(missing)}")
        return problems

    if not isinstance(row["tools"], str):
        problems.append("tools_not_string")
    else:
        try:
            parsed_tools = json.loads(row["tools"])
        except json.JSONDecodeError:
            problems.append("tools_invalid_json")
        else:
            if not isinstance(parsed_tools, list):
                problems.append("tools_not_list")

    conversations = row["conversations"]
    if not conversations:
        problems.append("empty_conversations")
        return problems

    if conversations[0]["from"] != "human":
        problems.append("does_not_start_with_human")
    if len(conversations) % 2 != 0:
        problems.append("odd_conversation_count")

    for idx, turn in enumerate(conversations):
        bucket = ODD if idx % 2 == 0 else EVEN
        role = turn.get("from")
        if role not in bucket:
            problems.append(f"bad_alternation_at_{idx}:{role}")
        if not str(turn.get("value") or "").strip():
            problems.append(f"empty_turn_at_{idx}")

    if "###STOP###" in json.dumps(conversations, ensure_ascii=False):
        problems.append("agent_or_observation_stop_token_present")

    system = row["system"]
    if "<instructions>" not in system or "<policy>" not in system:
        problems.append("system_missing_sections")
    if "fategym_agent_stability" not in system.lower() and "before any irreversible" not in system:
        # stability instruction first line check
        if "Use only facts visible in user messages" not in system:
            problems.append("stability_instruction_missing")

    meta = row.get("_meta") or {}
    if not meta.get("task_id"):
        problems.append("missing_task_id")
    if not meta.get("source"):
        problems.append("missing_source")

    return [f"row_{index}:{problem}" for problem in problems]


def compare_schema(rows: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    keys = {tuple(sorted(row.keys())) for row in rows}
    if len(keys) != 1:
        problems.append(f"inconsistent_top_level_keys:{keys}")
    tool_types = {type(row["tools"]).__name__ for row in rows}
    if tool_types != {"str"}:
        problems.append(f"inconsistent_tools_type:{tool_types}")
    conv_keys = {tuple(sorted(row["conversations"][0].keys())) for row in rows if row.get("conversations")}
    if len(conv_keys) != 1:
        problems.append(f"inconsistent_conversation_item_keys:{conv_keys}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jsonl", type=Path, required=True)
    parser.add_argument("--expected-rows", type=int, default=None)
    parser.add_argument("--expected-fategym", type=int, default=720)
    parser.add_argument("--expected-evo0", type=int, default=100)
    args = parser.parse_args()

    rows = read_jsonl(args.jsonl)
    all_problems: list[str] = []
    all_problems.extend(compare_schema(rows))

    if args.expected_rows is not None and len(rows) != args.expected_rows:
        all_problems.append(f"row_count_mismatch:expected={args.expected_rows},actual={len(rows)}")

    by_source = Counter((row.get("_meta") or {}).get("source") for row in rows)
    if by_source.get("fategym_v06_llm720", 0) != args.expected_fategym:
        all_problems.append(
            f"fategym_count_mismatch:expected={args.expected_fategym},actual={by_source.get('fategym_v06_llm720', 0)}"
        )
    if by_source.get("official_tau2_evo0", 0) != args.expected_evo0:
        all_problems.append(
            f"evo0_count_mismatch:expected={args.expected_evo0},actual={by_source.get('official_tau2_evo0', 0)}"
        )

    for index, row in enumerate(rows):
        all_problems.extend(validate_row(row, index))

    report = {
        "jsonl": str(args.jsonl),
        "rows": len(rows),
        "by_source": dict(by_source),
        "by_domain": dict(Counter((row.get("_meta") or {}).get("domain") for row in rows)),
        "problems_count": len(all_problems),
        "problems": all_problems[:50],
        "ok": not all_problems,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if all_problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
