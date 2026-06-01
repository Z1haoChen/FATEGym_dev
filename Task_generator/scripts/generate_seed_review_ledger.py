#!/usr/bin/env python3
"""Generate SEED_REVIEW_LEDGER.md from expanded catalog."""

from __future__ import annotations

import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    sys.path.insert(0, str(path))

from fategym.task_contract import infer_eval_variant
from fategym_taskgen.seeds.catalog import build_expanded_catalog
from fategym_taskgen.weakness_map import pressure_type, weakness_source, weakness_tag_for_seed

OUT = TASK_GEN_ROOT / "docs" / "SEED_REVIEW_LEDGER.md"


def main() -> None:
    seeds = build_expanded_catalog(0)
    lines = [
        "# SEED_REVIEW_LEDGER",
        "",
        "Pre-1200 gate: `golden_ok` / `anti_hack_ok` filled after `verify_pre1200.sh`.",
        "",
        "| domain | family | failure_pattern | eval_variant | weakness_tag | source | pressure_type | official_similarity | business_realism | hidden_leak_risk | gold_path_rigidity | domain_fit | golden_ok | anti_hack_ok | status |",
        "|--------|--------|-----------------|--------------|--------------|--------|---------------|---------------------|------------------|------------------|--------------------|------------|-----------|--------------|--------|",
    ]
    for seed in sorted(seeds, key=lambda s: (s.domain, s.failure_pattern)):
        variant = seed.eval_variant or infer_eval_variant(
            seed.domain, family=seed.family, mode=seed.mode
        )
        wtag = weakness_tag_for_seed(seed)
        lines.append(
            f"| {seed.domain} | {seed.family} | {seed.failure_pattern} | {variant} | {wtag} | {weakness_source(seed)} | {pressure_type(seed)} | pending | pending | pending | pending | pending | pending | pending | seed_150 |"
        )
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(seeds)} rows to {OUT}")


if __name__ == "__main__":
    main()
