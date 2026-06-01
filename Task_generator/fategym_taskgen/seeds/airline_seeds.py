"""50 airline seeds: 11 legacy + 12 handwritten + 27 programmatic extras."""

from __future__ import annotations

from fategym_taskgen.seeds.handwritten_seeds import handwritten_airline_seeds
from fategym_taskgen.seeds.legacy_import import legacy_airline_seeds
from fategym_taskgen.seeds.programmatic_extras import build_airline_extras
from fategym_taskgen.synthesize import SeedFamily


def airline_seeds(index: int = 0) -> list[SeedFamily]:
    legacy = legacy_airline_seeds(index)
    handwritten = handwritten_airline_seeds(index)
    extras = build_airline_extras(index)
    seeds = legacy + handwritten + extras
    assert len(legacy) == 11, f"airline legacy count {len(legacy)}"
    assert len(handwritten) == 12, f"airline handwritten count {len(handwritten)}"
    assert len(extras) == 27, f"airline extras count {len(extras)}"
    assert len(seeds) == 50, f"airline total {len(seeds)}"
    slugs = [s.failure_pattern for s in seeds]
    assert len(slugs) == len(set(slugs)), "duplicate airline slugs"
    assert not any("catalog_" in s for s in slugs), "catalog slug leaked"
    return seeds
