"""50 telecom seeds: 15 legacy + 10 handwritten + 25 programmatic extras."""

from __future__ import annotations

from fategym_taskgen.seeds.handwritten_seeds import handwritten_telecom_seeds
from fategym_taskgen.seeds.legacy_import import legacy_telecom_seeds
from fategym_taskgen.seeds.programmatic_extras import build_telecom_extras
from fategym_taskgen.synthesize import SeedFamily


def telecom_seeds(index: int = 0) -> list[SeedFamily]:
    legacy = legacy_telecom_seeds(index)
    handwritten = handwritten_telecom_seeds(index)
    extras = build_telecom_extras(index)
    seeds = legacy + handwritten + extras
    assert len(legacy) == 15, f"telecom legacy count {len(legacy)}"
    assert len(handwritten) == 10, f"telecom handwritten count {len(handwritten)}"
    assert len(extras) == 25, f"telecom extras count {len(extras)}"
    assert len(seeds) == 50, f"telecom total {len(seeds)}"
    slugs = [s.failure_pattern for s in seeds]
    assert len(slugs) == len(set(slugs)), "duplicate telecom slugs"
    assert not any("catalog_" in s for s in slugs), "catalog slug leaked"
    return seeds
