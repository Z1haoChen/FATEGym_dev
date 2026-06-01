"""50 retail seeds: 12 legacy + 12 handwritten + 26 programmatic extras."""

from __future__ import annotations

from fategym_taskgen.seeds.handwritten_seeds import handwritten_retail_seeds
from fategym_taskgen.seeds.legacy_import import legacy_retail_seeds
from fategym_taskgen.seeds.programmatic_extras import build_retail_extras
from fategym_taskgen.synthesize import SeedFamily


def retail_seeds(index: int = 0) -> list[SeedFamily]:
    legacy = legacy_retail_seeds(index)
    handwritten = handwritten_retail_seeds(index)
    extras = build_retail_extras(index)
    seeds = legacy + handwritten + extras
    assert len(legacy) == 12, f"retail legacy count {len(legacy)}"
    assert len(handwritten) == 12, f"retail handwritten count {len(handwritten)}"
    assert len(extras) == 26, f"retail extras count {len(extras)}"
    assert len(seeds) == 50, f"retail total {len(seeds)}"
    slugs = [s.failure_pattern for s in seeds]
    assert len(slugs) == len(set(slugs)), "duplicate retail slugs"
    assert not any("catalog_" in s for s in slugs), "catalog slug leaked"
    return seeds
