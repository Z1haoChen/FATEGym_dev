"""Auditable evo0 weakness-to-task-family mapping."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from fategym_taskgen.paths import ensure_fategym_import_path
from fategym_taskgen.seeds.catalog import build_expanded_catalog
from fategym_taskgen.synthesize import SeedFamily

ensure_fategym_import_path()

from fategym.task_contract import deliverable_reward_basis, infer_eval_variant


def weakness_tag_for_seed(seed: SeedFamily) -> str:
    verifier_tag = (seed.verifier or {}).get("weakness_tag")
    if verifier_tag:
        return str(verifier_tag)
    return seed.failure_pattern


def weakness_source(seed: SeedFamily) -> str:
    slug = seed.failure_pattern
    if slug.startswith("evo0_hw_"):
        return "handwritten_evo0"
    if slug.startswith("evo0_"):
        return "programmatic_evo0"
    return "legacy_seed"


def pressure_type(seed: SeedFamily) -> str:
    slug = seed.failure_pattern.lower()
    family = seed.family.lower()
    text = f"{slug} {family}"
    if "communicate" in text or "refusal" in text or "transfer" in text:
        return "policy_communication"
    if "env" in text or "world" in text or seed.domain == "telecom":
        return "environment_assertion"
    if "calculate" in text or "payment" in text:
        return "calculation_or_payment_binding"
    if "long" in text or len(seed.required_actions) >= 7:
        return "long_tool_chain"
    if "binding" in text or "target" in text:
        return "entity_binding"
    return "db_write_sequence"


def build_weakness_records(
    *,
    index: int = 0,
    quota_by_slug: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    quota_by_slug = quota_by_slug or {}
    rows: list[dict[str, Any]] = []
    for seed in build_expanded_catalog(index):
        variant = seed.eval_variant or infer_eval_variant(
            seed.domain, family=seed.family, mode=seed.mode
        )
        rows.append(
            {
                "weakness_tag": weakness_tag_for_seed(seed),
                "failure_pattern": seed.failure_pattern,
                "domain": seed.domain,
                "family": seed.family,
                "eval_variant": variant,
                "reward_basis": deliverable_reward_basis(
                    seed.domain,
                    family=seed.family,
                    mode=seed.mode,
                    eval_variant=variant,
                    seed_verifier=seed.verifier,
                ),
                "quota": int(quota_by_slug.get(seed.failure_pattern, 0)),
                "difficulty": seed.difficulty,
                "mode": seed.mode,
                "source": weakness_source(seed),
                "pressure_type": pressure_type(seed),
                "tool_budget": list(seed.tool_budget),
                "action_count": len(seed.required_actions),
            }
        )
    return sorted(rows, key=lambda row: (row["domain"], row["weakness_tag"], row["family"]))


def summarize_weakness_records(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_domain = Counter(row["domain"] for row in rows)
    quota_by_domain = Counter()
    by_pressure_type = Counter(row["pressure_type"] for row in rows)
    for row in rows:
        quota_by_domain[row["domain"]] += int(row.get("quota") or 0)
    return {
        "count": len(rows),
        "by_domain": dict(sorted(by_domain.items())),
        "quota_by_domain": dict(sorted(quota_by_domain.items())),
        "by_pressure_type": dict(sorted(by_pressure_type.items())),
    }


def write_weakness_map_json(path: Path, *, quota_by_slug: dict[str, int] | None = None) -> dict[str, Any]:
    rows = build_weakness_records(quota_by_slug=quota_by_slug)
    payload = {
        "schema_version": "fategym_weakness_map_v1",
        "summary": summarize_weakness_records(rows),
        "rows": rows,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload
