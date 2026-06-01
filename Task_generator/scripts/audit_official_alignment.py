#!/usr/bin/env python3
"""Review FATEGym tasks against official tau2 tasks without copying them."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
TAU2_DOMAIN_ROOT = FATEGYM_V1_ROOT / "tau2-bench" / "data" / "tau2" / "domains"
FATEGYM_DOMAIN_ROOT = FATEGYM_V1_ROOT / "data" / "tau2" / "domains"
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.native_task_contract import infer_domain_from_task


STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "agent",
    "customer",
    "task",
    "please",
    "need",
    "help",
    "under",
    "policy",
}


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _load_fategym_rows(path: Path | None) -> list[dict[str, Any]]:
    if path is not None:
        return _load_jsonl(path)
    rows: list[dict[str, Any]] = []
    for domain in ("retail", "airline", "telecom"):
        task_path = FATEGYM_DOMAIN_ROOT / f"fategym-{domain}" / "tasks.json"
        if task_path.exists():
            rows.extend(_load_json(task_path))
    return rows


def _official_rows(domain: str) -> list[dict[str, Any]]:
    return list(_load_json(TAU2_DOMAIN_ROOT / domain / "tasks.json"))


def _instructions(row: dict[str, Any]) -> dict[str, Any]:
    return ((row.get("user_scenario") or {}).get("instructions") or {})


def _visible_text(row: dict[str, Any]) -> str:
    instructions = _instructions(row)
    return " ".join(
        str(part or "")
        for part in (
            row.get("ticket"),
            (row.get("description") or {}).get("purpose"),
            (row.get("user_scenario") or {}).get("persona"),
            instructions.get("reason_for_call"),
            instructions.get("known_info"),
            instructions.get("task_instructions"),
        )
    )


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-zA-Z][a-zA-Z0-9_'-]{2,}", text.lower())
        if token not in STOPWORDS
    }


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / max(1, len(a | b))


def _action_names(row: dict[str, Any]) -> list[str]:
    return [str(action.get("name") or "") for action in ((row.get("evaluation_criteria") or {}).get("actions") or [])]


def _basis(row: dict[str, Any]) -> str:
    return "|".join(str(item) for item in ((row.get("evaluation_criteria") or {}).get("reward_basis") or []))


CAPABILITY_KEYWORDS = {
    "retail": {
        "auth": ("zip", "email", "name"),
        "exchange": ("exchange", "replacement", "swap"),
        "return": ("return", "refund"),
        "cancel": ("cancel",),
        "payment": ("payment", "gift", "card", "balance"),
        "multi_order": ("multiple", "more than one", "order"),
        "transfer": ("transfer", "exception", "human"),
    },
    "airline": {
        "booking": ("book", "reservation"),
        "change": ("change", "update", "flight"),
        "cancel": ("cancel", "refund"),
        "baggage": ("baggage", "bag"),
        "certificate": ("certificate", "credit", "compensation"),
        "fare_policy": ("fare", "basic", "non-refundable", "policy"),
        "passenger": ("passenger", "traveler"),
        "transfer": ("transfer", "human"),
    },
    "telecom": {
        "mms": ("mms", "picture", "messaging"),
        "mobile_data": ("mobile", "data", "internet", "speed"),
        "roaming": ("roaming", "abroad"),
        "apn": ("apn",),
        "vpn": ("vpn",),
        "sim": ("sim",),
        "billing": ("bill", "billing", "payment"),
        "service": ("line", "service", "suspend"),
    },
}


def _capabilities(domain: str, text: str, actions: list[str]) -> list[str]:
    haystack = f"{text.lower()} {' '.join(actions).lower()}"
    found: list[str] = []
    for cap, needles in CAPABILITY_KEYWORDS[domain].items():
        if any(needle in haystack for needle in needles):
            found.append(cap)
    return found


def _nearest(row: dict[str, Any], official: list[dict[str, Any]]) -> tuple[dict[str, Any], float]:
    row_tokens = _tokens(_visible_text(row))
    best = official[0]
    best_score = -1.0
    row_actions = set(_action_names(row))
    for candidate in official:
        text_score = _jaccard(row_tokens, _tokens(_visible_text(candidate)))
        action_score = _jaccard(row_actions, set(_action_names(candidate)))
        score = 0.75 * text_score + 0.25 * action_score
        if score > best_score:
            best = candidate
            best_score = score
    return best, round(best_score, 3)


def _review_row(row: dict[str, Any], official: list[dict[str, Any]]) -> dict[str, Any]:
    domain = infer_domain_from_task(row)
    match, similarity = _nearest(row, official)
    text = _visible_text(row)
    match_text = _visible_text(match)
    actions = _action_names(row)
    match_actions = _action_names(match)
    caps = _capabilities(domain, text, actions)
    match_caps = _capabilities(domain, match_text, match_actions)
    visible_len = len(text)
    match_len = len(match_text)
    length_ratio = round(visible_len / max(1, match_len), 3)
    action_delta = len(actions) - len(match_actions)
    risk: list[str] = []
    if similarity > 0.82:
        risk.append("hackbench_similarity_high")
    if similarity < 0.04:
        risk.append("official_similarity_low")
    if length_ratio < 0.45:
        risk.append("visible_text_much_shorter")
    if length_ratio > 2.5:
        risk.append("visible_text_much_longer")
    if not set(caps) & set(match_caps):
        risk.append("business_capability_mismatch")
    if abs(action_delta) >= 8:
        risk.append("action_length_far_from_nearest")
    return {
        "task_id": row.get("id"),
        "domain": domain,
        "nearest_official_id": match.get("id"),
        "similarity": similarity,
        "visible_len": visible_len,
        "nearest_visible_len": match_len,
        "visible_length_ratio": length_ratio,
        "action_len": len(actions),
        "nearest_action_len": len(match_actions),
        "action_delta": action_delta,
        "reward_basis": _basis(row),
        "capabilities": caps,
        "nearest_capabilities": match_caps,
        "risks": risk,
    }


def _write_markdown(path: Path, rows: list[dict[str, Any]]) -> None:
    lines = [
        "# Official Alignment Review",
        "",
        "This reviewer artifact compares FATEGym tasks to nearest official tau2 tasks by visible wording, action length, reward basis, and business capability. It is a review gate, not a synthesis source.",
        "",
        "| domain | task_id | nearest_official_id | similarity | visible_len | nearest_len | action_len | nearest_action_len | capabilities | risks |",
        "|--------|---------|---------------------|------------|-------------|-------------|------------|--------------------|--------------|-------|",
    ]
    for row in rows:
        lines.append(
            "| {domain} | {task_id} | {nearest_official_id} | {similarity} | {visible_len} | {nearest_visible_len} | {action_len} | {nearest_action_len} | {capabilities} | {risks} |".format(
                **{
                    **row,
                    "capabilities": ",".join(row["capabilities"]),
                    "risks": ",".join(row["risks"]) or "ok",
                }
            )
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    parser.add_argument("--fail-on-risk", action="store_true")
    parser.add_argument("--max-risk-rate", type=float, default=0.35)
    args = parser.parse_args()

    official_by_domain = {domain: _official_rows(domain) for domain in ("retail", "airline", "telecom")}
    rows = _load_fategym_rows(args.input)
    reviews = [_review_row(row, official_by_domain[infer_domain_from_task(row)]) for row in rows]
    risk_rows = [row for row in reviews if row["risks"]]
    by_domain = Counter(row["domain"] for row in reviews)
    risk_by_domain = Counter(row["domain"] for row in risk_rows)
    risk_rate = len(risk_rows) / max(1, len(reviews))
    summary = {
        "input": str(args.input) if args.input else "converted_tasks",
        "total_tasks": len(reviews),
        "by_domain": dict(sorted(by_domain.items())),
        "risk_count": len(risk_rows),
        "risk_rate": round(risk_rate, 3),
        "risk_by_domain": dict(sorted(risk_by_domain.items())),
        "risk_reasons": dict(sorted(Counter(reason for row in risk_rows for reason in row["risks"]).items())),
    }
    payload = {"summary": summary, "rows": reviews}
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    if args.markdown:
        _write_markdown(args.markdown, reviews)
    return 1 if args.fail_on_risk and risk_rate > args.max_risk_rate else 0


if __name__ == "__main__":
    raise SystemExit(main())
