#!/usr/bin/env python3
"""Review the predefined 150 tasks as the pre-synthesis quality gate.

This audit treats official tau2 tasks as a shape/reference corpus only. It
does not copy official content; it checks whether each FATEGym seed compiles
into a task with comparable visible length, business capability, difficulty,
reward basis, and user-disclosure hygiene.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
TAU2_DOMAIN_ROOT = FATEGYM_V1_ROOT / "tau2-bench" / "data" / "tau2" / "domains"

for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.anti_hackbench import check_task_against_tau2_corpus
from fategym_taskgen.disclosure_audit import audit_task
from fategym_taskgen.native_task_contract import infer_domain_from_task


ANSWER_ADJACENT_RE = re.compile(
    r"\b("
    r"fg_item_[a-z0-9_]+|"
    r"credit_card_fg_\d+|gift_card_fg_\d+|payment_fg_\d+|"
    r"payment_method_id|"
    r"\d+\s+Market\s+St|410\s+Pine\s+St|500\s+Market\s+St|"
    r"expected_amount|gb_amount"
    r")\b",
    re.IGNORECASE,
)

TELECOM_GROUNDING_TERMS = (
    "tool",
    "status bar",
    "speed test",
    "mms",
    "apn",
    "roaming",
    "device",
    "line",
    "do not guess",
    "do not make up",
)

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


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _instructions(row: dict[str, Any]) -> dict[str, Any]:
    return ((row.get("user_scenario") or {}).get("instructions") or {})


def _visible_parts(row: dict[str, Any]) -> dict[str, str]:
    instructions = _instructions(row)
    return {
        "persona": str((row.get("user_scenario") or {}).get("persona") or ""),
        "reason_for_call": str(instructions.get("reason_for_call") or ""),
        "known_info": str(instructions.get("known_info") or ""),
        "task_instructions": str(instructions.get("task_instructions") or ""),
        "ticket": str(row.get("ticket") or ""),
    }


def _visible_text(row: dict[str, Any]) -> str:
    parts = _visible_parts(row)
    desc = row.get("description") or {}
    return " ".join(
        part
        for part in (
            str(desc.get("purpose") or "") if isinstance(desc, dict) else "",
            parts["persona"],
            parts["ticket"],
            parts["reason_for_call"],
            parts["known_info"],
            parts["task_instructions"],
        )
        if part
    )


def _action_names(row: dict[str, Any]) -> list[str]:
    actions = ((row.get("evaluation_criteria") or {}).get("actions") or [])
    return [str(action.get("name") or "") for action in actions]


def _reward_basis(row: dict[str, Any]) -> list[str]:
    return [str(item) for item in ((row.get("evaluation_criteria") or {}).get("reward_basis") or [])]


def _capabilities(domain: str, text: str, actions: list[str]) -> list[str]:
    haystack = f"{text.lower()} {' '.join(actions).lower()}"
    found: list[str] = []
    for cap, needles in CAPABILITY_KEYWORDS[domain].items():
        if any(needle in haystack for needle in needles):
            found.append(cap)
    return found


def _official_stats() -> dict[str, dict[str, float]]:
    stats: dict[str, dict[str, float]] = {}
    for domain in ("retail", "airline", "telecom"):
        rows = list(_read_json(TAU2_DOMAIN_ROOT / domain / "tasks.json"))
        visible_lengths = [len(_visible_text(row)) for row in rows]
        instruction_lengths = [len(_visible_parts(row)["task_instructions"]) for row in rows]
        action_lengths = [len(_action_names(row)) for row in rows]
        stats[domain] = {
            "visible_median": float(median(visible_lengths)),
            "instruction_median": float(median(instruction_lengths)),
            "action_median": float(median(action_lengths)),
        }
    return stats


def _expected_basis(domain: str, family: str, basis: list[str]) -> tuple[bool, str | None]:
    basis_set = set(basis)
    if domain == "retail":
        if "DB" not in basis_set:
            return False, "retail_missing_db_basis"
        if "COMMUNICATE" in basis_set:
            return False, "retail_communicate_basis_non_native"
    elif domain == "airline":
        if not ({"DB", "COMMUNICATE"} <= basis_set or basis == ["COMMUNICATE"]):
            return False, "airline_basis_not_db_communicate_or_comm_only"
    elif domain == "telecom":
        if "ENV_ASSERTION" not in basis_set:
            return False, "telecom_missing_env_assertion_basis"
        if "ACTION" in basis_set and "transfer" not in family.lower():
            return False, "telecom_action_basis_without_transfer_family"
    return True, None


def _difficulty_risks(
    difficulty: str,
    action_len: int,
    visible_len: int,
    domain: str,
    basis: list[str],
    family: str,
) -> list[str]:
    value = difficulty.lower()
    risks: list[str] = []
    if value == "medium" and action_len >= 8:
        risks.append("medium_action_chain_too_long")
    communicate_only = basis == ["COMMUNICATE"]
    airline_refusal = domain == "airline" and "refusal" in family.lower()
    if value == "hard" and action_len <= 1 and not (communicate_only or airline_refusal):
        risks.append("hard_action_chain_too_short")
    if domain == "telecom" and value == "hard" and visible_len < 800:
        risks.append("hard_telecom_visible_text_short")
    return risks


def _review_row(row: dict[str, Any], official_stats: dict[str, dict[str, float]]) -> dict[str, Any]:
    domain = infer_domain_from_task(row)
    manifest = row.get("manifest") or {}
    family = str(manifest.get("family") or "")
    difficulty = str(manifest.get("difficulty") or "")
    parts = _visible_parts(row)
    visible_text = _visible_text(row)
    visible_len = len(visible_text)
    task_instruction_len = len(parts["task_instructions"])
    known_info = parts["known_info"]
    action_names = _action_names(row)
    basis = _reward_basis(row)
    caps = _capabilities(domain, visible_text, action_names)
    stats = official_stats[domain]
    visible_ratio = round(visible_len / max(1.0, stats["visible_median"]), 3)
    instruction_ratio = round(task_instruction_len / max(1.0, stats["instruction_median"]), 3)

    risks: list[str] = []
    if ANSWER_ADJACENT_RE.search(known_info):
        risks.append("known_info_answer_adjacent")
    if "PERSONA:" in known_info:
        risks.append("persona_in_known_info")
    if not caps:
        risks.append("business_capability_missing")
    if visible_ratio < 0.45:
        risks.append("visible_text_much_shorter_than_official_median")
    max_visible_ratio = 3.0 if len(action_names) >= 7 else 2.5
    if visible_ratio > max_visible_ratio:
        risks.append("visible_text_much_longer_than_official_median")
    if domain == "telecom":
        lower_instructions = parts["task_instructions"].lower()
        if sum(1 for term in TELECOM_GROUNDING_TERMS if term in lower_instructions) < 3:
            risks.append("telecom_tool_grounding_thin")
        if task_instruction_len < max(700, int(stats["instruction_median"] * 0.6)):
            risks.append("telecom_instruction_short")
    ok_basis, basis_risk = _expected_basis(domain, family, basis)
    if not ok_basis and basis_risk:
        risks.append(basis_risk)
    risks.extend(_difficulty_risks(difficulty, len(action_names), visible_len, domain, basis, family))

    anti = check_task_against_tau2_corpus(row)
    if not anti.ok:
        risks.extend(anti.reasons)
    disclosure_findings = audit_task(row)
    risks.extend(f"disclosure_{finding.reason}" for finding in disclosure_findings if finding.severity == "error")

    return {
        "task_id": row.get("id"),
        "domain": domain,
        "family": family,
        "failure_pattern": manifest.get("failure_pattern"),
        "difficulty": difficulty,
        "eval_variant": manifest.get("eval_variant"),
        "reward_basis": basis,
        "action_len": len(action_names),
        "visible_len": visible_len,
        "known_info_len": len(known_info),
        "task_instruction_len": task_instruction_len,
        "visible_len_ratio_vs_official_median": visible_ratio,
        "task_instruction_ratio_vs_official_median": instruction_ratio,
        "capabilities": caps,
        "required_agent_tools": manifest.get("required_agent_tools") or [],
        "anti_hackbench_ok": anti.ok,
        "disclosure_findings": [finding.model_dump() for finding in disclosure_findings],
        "risks": risks,
    }


def _write_markdown(path: Path, rows: list[dict[str, Any]]) -> None:
    lines = [
        "# Predefined 150 Quality Review",
        "",
        "| domain | failure_pattern | difficulty | action_len | visible_len | instr_len | basis | capabilities | risks |",
        "|--------|-----------------|------------|------------|-------------|-----------|-------|--------------|-------|",
    ]
    for row in rows:
        lines.append(
            "| {domain} | {failure_pattern} | {difficulty} | {action_len} | {visible_len} | {task_instruction_len} | {basis} | {caps} | {risks} |".format(
                domain=row["domain"],
                failure_pattern=row["failure_pattern"],
                difficulty=row["difficulty"],
                action_len=row["action_len"],
                visible_len=row["visible_len"],
                task_instruction_len=row["task_instruction_len"],
                basis="+".join(row["reward_basis"]),
                caps=",".join(row["capabilities"]) or "missing",
                risks=",".join(row["risks"]) or "ok",
            )
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=TASK_GEN_ROOT / "data/output/v04_one_per_seed_150.jsonl")
    parser.add_argument("--report", type=Path, default=TASK_GEN_ROOT / "data/output/predefined_150_quality.json")
    parser.add_argument("--markdown", type=Path, default=TASK_GEN_ROOT / "docs/PREDEFINED_150_QUALITY_REVIEW.md")
    parser.add_argument("--fail-on-risk", action="store_true")
    parser.add_argument("--max-risk-rate", type=float, default=0.35)
    args = parser.parse_args()

    rows = _read_jsonl(args.input)
    official_stats = _official_stats()
    reviews = [_review_row(row, official_stats) for row in rows]
    risk_rows = [row for row in reviews if row["risks"]]
    summary = {
        "input": str(args.input),
        "total_tasks": len(reviews),
        "by_domain": dict(sorted(Counter(row["domain"] for row in reviews).items())),
        "risk_count": len(risk_rows),
        "risk_rate": round(len(risk_rows) / max(1, len(reviews)), 3),
        "risk_by_domain": dict(sorted(Counter(row["domain"] for row in risk_rows).items())),
        "risk_reasons": dict(sorted(Counter(reason for row in risk_rows for reason in row["risks"]).items())),
    }
    payload = {"summary": summary, "rows": reviews}
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(text + "\n", encoding="utf-8")
    if args.markdown:
        _write_markdown(args.markdown, reviews)
    if args.fail_on_risk and summary["risk_rate"] > args.max_risk_rate:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
