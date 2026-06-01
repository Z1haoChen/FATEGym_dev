#!/usr/bin/env python3
"""Compare FATEGym task distributions against tau2 native domain corpora."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
TAU2_DATA_ROOT = FATEGYM_V1_ROOT / "tau2-bench" / "data" / "tau2" / "domains"
FATEGYM_DATA_ROOT = FATEGYM_V1_ROOT / "data" / "tau2" / "domains"
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT, FATEGYM_V1_ROOT / "tau2-bench" / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.native_task_contract import infer_domain_from_task

DOMAIN_KEYWORDS = {
    "retail": [
        "order",
        "return",
        "exchange",
        "pending",
        "delivered",
        "gift",
        "refund",
        "zip",
        "payment",
        "policy",
    ],
    "airline": [
        "reservation",
        "flight",
        "fare",
        "cancel",
        "change",
        "baggage",
        "certificate",
        "refund",
        "passenger",
        "policy",
    ],
    "telecom": [
        "mobile",
        "data",
        "mms",
        "roaming",
        "apn",
        "vpn",
        "sim",
        "speed",
        "billing",
        "line",
    ],
}

FORBIDDEN_SPLITS = {"train", "val", "test", "small", "full"}


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _official_rows(domain: str) -> list[dict[str, Any]]:
    return list(_load_json(TAU2_DATA_ROOT / domain / "tasks.json"))


def _fategym_rows(domain: str, jsonl: Path | None) -> list[dict[str, Any]]:
    if jsonl is not None:
        return [row for row in _load_jsonl(jsonl) if infer_domain_from_task(row) == domain]
    return list(_load_json(FATEGYM_DATA_ROOT / f"fategym-{domain}" / "tasks.json"))


def _instructions(row: dict[str, Any]) -> dict[str, Any]:
    return ((row.get("user_scenario") or {}).get("instructions") or {})


def _text(row: dict[str, Any]) -> str:
    instructions = _instructions(row)
    pieces = [
        str(row.get("ticket") or ""),
        str((row.get("description") or {}).get("purpose") or ""),
        str(row.get("user_scenario", {}).get("persona") or ""),
        str(instructions.get("reason_for_call") or ""),
        str(instructions.get("known_info") or ""),
        str(instructions.get("task_instructions") or ""),
    ]
    return " ".join(pieces).lower()


def _action_len(row: dict[str, Any]) -> int:
    return len(((row.get("evaluation_criteria") or {}).get("actions") or []))


def _reward_basis(row: dict[str, Any]) -> tuple[str, ...]:
    return tuple((row.get("evaluation_criteria") or {}).get("reward_basis") or [])


def _persona_bucket(row: dict[str, Any]) -> str:
    text = _text(row)
    for bucket in ("easy", "medium", "hard", "none"):
        if f"persona:{bucket}" in text or f"persona: {bucket}" in text:
            return bucket
    persona = (row.get("user_scenario") or {}).get("persona")
    if persona is None:
        return "none"
    return "custom"


def _known_info_len(row: dict[str, Any]) -> int:
    return len(str(_instructions(row).get("known_info") or ""))


def _keyword_coverage(domain: str, rows: list[dict[str, Any]]) -> dict[str, int]:
    counter: dict[str, int] = {}
    for keyword in DOMAIN_KEYWORDS[domain]:
        counter[keyword] = sum(1 for row in rows if keyword in _text(row))
    return counter


def _summarize(domain: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    action_lengths = [_action_len(row) for row in rows]
    known_lengths = [_known_info_len(row) for row in rows]
    basis = Counter(_reward_basis(row) for row in rows)
    persona = Counter(_persona_bucket(row) for row in rows)
    action_hist = Counter(action_lengths)
    return {
        "count": len(rows),
        "action_len": {
            "min": min(action_lengths) if action_lengths else 0,
            "max": max(action_lengths) if action_lengths else 0,
            "mean": round(statistics.mean(action_lengths), 2) if action_lengths else 0,
            "hist": dict(sorted(action_hist.items())),
        },
        "reward_basis": {"|".join(key) or "NONE": value for key, value in sorted(basis.items())},
        "known_info_len": {
            "mean": round(statistics.mean(known_lengths), 2) if known_lengths else 0,
            "max": max(known_lengths) if known_lengths else 0,
        },
        "persona": dict(sorted(persona.items())),
        "keywords": _keyword_coverage(domain, rows),
    }


def _gap_findings(domain: str, official: dict[str, Any], fategym: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    if domain == "airline":
        db_comm = sum(
            count
            for basis, count in fategym["reward_basis"].items()
            if basis == "DB|COMMUNICATE"
        )
        if db_comm < int(fategym["count"] * 0.8):
            findings.append("airline_db_communicate_underrepresented")
    if domain == "telecom":
        env = sum(
            count
            for basis, count in fategym["reward_basis"].items()
            if "ENV_ASSERTION" in basis
        )
        if env < int(fategym["count"] * 0.85):
            findings.append("telecom_env_assertion_underrepresented")
        if not any(key in fategym["persona"] for key in ("easy", "hard")):
            findings.append("telecom_persona_difficulty_missing")
    if domain == "retail":
        if fategym["keywords"].get("zip", 0) < int(fategym["count"] * 0.25):
            findings.append("retail_name_zip_underrepresented")
        if fategym["keywords"].get("policy", 0) < int(fategym["count"] * 0.15):
            findings.append("retail_policy_boundary_underrepresented")
    if fategym["action_len"]["max"] > max(official["action_len"]["max"] + 4, 14):
        findings.append("action_chain_longer_than_native_range")
    return findings


def _audit_splits() -> dict[str, list[str]]:
    findings: dict[str, list[str]] = defaultdict(list)
    for domain in ("retail", "airline", "telecom"):
        path = FATEGYM_DATA_ROOT / f"fategym-{domain}" / "split_tasks.json"
        if not path.exists():
            continue
        splits = _load_json(path)
        if FORBIDDEN_SPLITS & set(splits):
            findings[domain].append(f"forbidden_splits:{sorted(FORBIDDEN_SPLITS & set(splits))}")
    return dict(findings)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fategym-jsonl", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--fail-on-gap", action="store_true")
    args = parser.parse_args()

    report: dict[str, Any] = {"domains": {}, "split_findings": _audit_splits()}
    all_findings: list[str] = []
    for domain in ("retail", "airline", "telecom"):
        official = _summarize(domain, _official_rows(domain))
        fategym = _summarize(domain, _fategym_rows(domain, args.fategym_jsonl))
        findings = _gap_findings(domain, official, fategym)
        report["domains"][domain] = {
            "official": official,
            "fategym": fategym,
            "findings": findings,
        }
        all_findings.extend(f"{domain}:{finding}" for finding in findings)

    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    return 1 if args.fail_on_gap and all_findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
