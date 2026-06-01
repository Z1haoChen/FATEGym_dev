#!/usr/bin/env python3
"""Build mixed agent SFT dataset: 720 LLM-filtered FATEGym v06 + 100 official tau2 evo_0."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sft.sharegpt_export import (  # noqa: E402
    build_sharegpt_row,
    has_user_tool_calls,
    load_stability_instruction,
)

DEFAULT_LEDGER = ROOT / "quality_select/fategym_v06_all1600_train_high_quality.jsonl"
DEFAULT_BASELINE = Path(
    "/root/autodl-tmp/data_world_dream_1/extract_merge_delivery/evo_0/baseline_successful_trajectories.json"
)
DEFAULT_OUT = Path("/root/autodl-tmp/SFT/data/fategym_v06_train720_plus_tau2_100_agent.jsonl")
DEFAULT_MANIFEST = Path("/root/autodl-tmp/SFT/data/fategym_v06_train720_plus_tau2_100_agent.manifest.json")
DEFAULT_REPORT = Path("/root/autodl-tmp/SFT/data/fategym_v06_train720_plus_tau2_100_agent_report.json")
DEFAULT_SELECTION = ROOT / "sft/selections/evo0_tau2_100_selection.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_sim_messages(results_path: Path, task_id: str) -> list[dict[str, Any]] | None:
    payload = json.loads(results_path.read_text(encoding="utf-8"))
    for sim in payload.get("simulations", []):
        if str(sim.get("task_id")) == str(task_id):
            return sim.get("messages") or []
    return None


def openai_messages_from_baseline(row: dict[str, Any]) -> list[dict[str, Any]]:
    return row.get("messages") or []


def select_evo0_rows(
    baseline_rows: list[dict[str, Any]],
    *,
    target: int,
    seed: int,
) -> list[dict[str, Any]]:
    eligible = [row for row in baseline_rows if not has_user_tool_calls(openai_messages_from_baseline(row))]
    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in eligible:
        by_domain[str(row.get("domain"))].append(row)

    # Fixed domain caps that sum to 100 and stay within eligible inventory.
    caps = {"retail": 60, "airline": 32, "telecom": 8}
    rng = random.Random(seed)
    selected: list[dict[str, Any]] = []
    for domain in ("retail", "airline", "telecom"):
        pool = sorted(by_domain.get(domain, []), key=lambda row: str(row.get("task_id")))
        cap = min(caps[domain], len(pool))
        if cap <= 0:
            continue
        chosen = pool if len(pool) <= cap else rng.sample(pool, cap)
        selected.extend(chosen)

    if len(selected) < target:
        remaining = [row for row in eligible if row not in selected]
        remaining = sorted(remaining, key=lambda row: str(row.get("task_id")))
        need = target - len(selected)
        if len(remaining) < need:
            raise RuntimeError(
                f"Not enough strict-eligible evo_0 rows: need {target}, have {len(selected)} + {len(remaining)}"
            )
        selected.extend(rng.sample(remaining, need))
    elif len(selected) > target:
        selected = sorted(selected, key=lambda row: (str(row.get("domain")), str(row.get("task_id"))))
        selected = selected[:target]

    return sorted(selected, key=lambda row: (str(row.get("domain")), str(row.get("task_id"))))


def export_fategym_rows(
    ledger_rows: list[dict[str, Any]],
    stability_instruction: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    cleanup_counter: Counter[str] = Counter()

    for ledger in ledger_rows:
        task_id = str(ledger["task_id"])
        results_path = Path(str(ledger["raw_results_path"]))
        messages = load_sim_messages(results_path, task_id)
        if not messages:
            rejected.append({"task_id": task_id, "source": "fategym_v06", "reasons": ["missing_results_messages"]})
            continue
        row, cleanup = build_sharegpt_row(
            task_id=task_id,
            domain=str(ledger.get("domain")),
            messages=messages,
            stability_instruction=stability_instruction,
            source="fategym_v06_llm720",
            extra_meta={
                "raw_results_path": str(results_path),
                "quality_score": ledger.get("quality_score"),
                "llm_quality_judge": ledger.get("llm_quality_judge"),
            },
        )
        if row is None:
            rejected.append(cleanup)
            continue
        exported.append(row)
        for key, value in cleanup.items():
            if isinstance(value, int) and value:
                cleanup_counter[key] += value

    return exported, rejected, dict(cleanup_counter)


def export_evo0_rows(
    baseline_rows: list[dict[str, Any]],
    stability_instruction: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    cleanup_counter: Counter[str] = Counter()

    for baseline in baseline_rows:
        task_id = str(baseline.get("task_id"))
        messages = openai_messages_from_baseline(baseline)
        row, cleanup = build_sharegpt_row(
            task_id=task_id,
            domain=str(baseline.get("domain")),
            messages=messages,
            stability_instruction=stability_instruction,
            source="official_tau2_evo0",
            extra_meta={
                "results_json": baseline.get("results_json"),
                "run_name": baseline.get("run_name"),
                "reward": baseline.get("reward"),
            },
        )
        if row is None:
            rejected.append(cleanup)
            continue
        exported.append(row)
        for key, value in cleanup.items():
            if isinstance(value, int) and value:
                cleanup_counter[key] += value

    return exported, rejected, dict(cleanup_counter)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--selection-out", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--evo0-count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20260528)
    parser.add_argument(
        "--stability-instruction",
        type=Path,
        default=Path(
            "/root/autodl-tmp/FATEGym_v1/sft/fategym_agent_stability_instruction.txt"
        ),
    )
    args = parser.parse_args()

    stability_instruction = load_stability_instruction(args.stability_instruction)
    ledger_rows = read_jsonl(args.ledger)
    baseline_all = json.loads(args.baseline.read_text(encoding="utf-8"))
    evo0_selected = select_evo0_rows(baseline_all, target=args.evo0_count, seed=args.seed)

    args.selection_out.parent.mkdir(parents=True, exist_ok=True)
    args.selection_out.write_text(
        json.dumps(
            {
                "seed": args.seed,
                "target": args.evo0_count,
                "selected": [
                    {
                        "task_id": row.get("task_id"),
                        "domain": row.get("domain"),
                        "run_name": row.get("run_name"),
                        "results_json": row.get("results_json"),
                    }
                    for row in evo0_selected
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    fategym_rows, fategym_rejected, fategym_cleanup = export_fategym_rows(ledger_rows, stability_instruction)
    evo0_rows, evo0_rejected, evo0_cleanup = export_evo0_rows(evo0_selected, stability_instruction)

    mixed = fategym_rows + evo0_rows
    write_jsonl(args.out, mixed)

    manifest = {
        "dataset": str(args.out),
        "total_rows": len(mixed),
        "fategym_rows": len(fategym_rows),
        "evo0_rows": len(evo0_rows),
        "rows": [
            {
                "task_id": row["_meta"]["task_id"],
                "source": row["_meta"]["source"],
                "domain": row["_meta"]["domain"],
                "conversation_turns": len(row["conversations"]),
            }
            for row in mixed
        ],
    }
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = {
        "out": str(args.out),
        "ledger": str(args.ledger),
        "baseline": str(args.baseline),
        "selection_out": str(args.selection_out),
        "seed": args.seed,
        "fategym": {
            "input": len(ledger_rows),
            "exported": len(fategym_rows),
            "rejected": len(fategym_rejected),
            "cleanup": fategym_cleanup,
            "rejected_samples": fategym_rejected[:20],
        },
        "evo0": {
            "eligible_strict_total": sum(
                1 for row in baseline_all if not has_user_tool_calls(openai_messages_from_baseline(row))
            ),
            "selected": len(evo0_selected),
            "exported": len(evo0_rows),
            "rejected": len(evo0_rejected),
            "cleanup": evo0_cleanup,
            "selected_by_domain": dict(Counter(str(row.get("domain")) for row in evo0_selected)),
            "rejected_samples": evo0_rejected[:20],
        },
        "mixed_total": len(mixed),
        "mixed_by_source": dict(Counter(row["_meta"]["source"] for row in mixed)),
        "mixed_by_domain": dict(Counter(row["_meta"]["domain"] for row in mixed)),
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({"exported": len(mixed), "fategym": len(fategym_rows), "evo0": len(evo0_rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
