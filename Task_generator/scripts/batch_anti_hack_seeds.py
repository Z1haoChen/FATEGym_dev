#!/usr/bin/env python3
"""Run anti_hackbench on one compiled task per seed (150)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    sys.path.insert(0, str(path))

from fategym_taskgen.anti_hackbench import check_task_against_tau2_corpus
from fategym_taskgen.blueprint_generator import deterministic_surface_blueprint
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.seeds.catalog import build_expanded_catalog


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=TASK_GEN_ROOT / "data/output/anti_hack_seeds_report.json")
    args = parser.parse_args()

    catalog = build_expanded_catalog(0)
    failures: list[dict] = []
    for i, seed in enumerate(catalog):
        task_id = f"fg_{seed.domain}_{seed.failure_pattern}"
        blueprint = deterministic_surface_blueprint(seed, i)
        task_dict, _ = compile_task_from_seed(task_id, seed, blueprint, apply_anti_hackbench=False)
        report = check_task_against_tau2_corpus(task_dict)
        if not report.ok:
            failures.append(
                {
                    "failure_pattern": seed.failure_pattern,
                    "domain": seed.domain,
                    "reasons": report.reasons,
                }
            )

    out = {
        "total": len(catalog),
        "passed": len(catalog) - len(failures),
        "failed": len(failures),
        "failures": failures,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"total": out["total"], "passed": out["passed"], "failed": out["failed"]}))
    if failures:
        for item in failures[:10]:
            print(item["failure_pattern"], item["reasons"])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
