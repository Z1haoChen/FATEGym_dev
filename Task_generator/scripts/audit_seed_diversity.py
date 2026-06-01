#!/usr/bin/env python3
"""Audit unique golden tool chains across 150 seeds."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

from fategym_taskgen.seeds.catalog import build_expanded_catalog


def tool_chain(seed) -> tuple[str, ...]:
    return tuple(a["name"] for a in seed.required_actions)


def scenario_chain(seed) -> tuple[str, ...]:
    """Tool chain plus task family.

    Native telecom often reuses the same tool names across different device
    faults; the meaningful diversity unit is the business scenario/family plus
    tool path, not the bare function-name tuple.
    """
    return (seed.family, *tool_chain(seed))


def main() -> int:
    catalog = build_expanded_catalog(0)
    chains = [tool_chain(s) for s in catalog]
    scenario_chains = [scenario_chain(s) for s in catalog]
    unique = len(set(chains))
    unique_scenarios = len(set(scenario_chains))
    print(f"seeds={len(catalog)} unique_chains_global={unique} unique_scenario_chains_global={unique_scenarios}")
    by_domain: dict[str, Counter] = {}
    for seed in catalog:
        by_domain.setdefault(seed.domain, Counter())[scenario_chain(seed)] += 1
    ok = True
    for domain, counter in sorted(by_domain.items()):
        dupes = [(c, n) for c, n in counter.items() if n > 2]
        print(f"  {domain}: {len(counter)} unique chains, dupes>2: {len(dupes)}")
        if dupes:
            ok = False
            for chain, n in dupes[:5]:
                print(f"    x{n}: {' -> '.join(chain)}")
    if not ok:
        print("FAIL: scenario chain repeated more than twice in a domain")
        return 1
    print("PASS: per-domain scenario chain diversity (max 2 repeats)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
