"""150 true seeds (50/domain), 1:1 failure_pattern slugs — zero catalog cloning."""

from __future__ import annotations

from fategym_taskgen.seeds.airline_seeds import airline_seeds
from fategym_taskgen.seeds.retail_seeds import retail_seeds
from fategym_taskgen.seeds.telecom_seeds import telecom_seeds
from fategym_taskgen.synthesize import SeedFamily


def build_expanded_catalog(index: int = 0) -> list[SeedFamily]:
    retail = retail_seeds(index)
    airline = airline_seeds(index)
    telecom = telecom_seeds(index)
    catalog = retail + airline + telecom
    assert len(retail) == len(airline) == len(telecom) == 50
    assert len(catalog) == 150
    slugs = [s.failure_pattern for s in catalog]
    assert len(slugs) == len(set(slugs)), "global duplicate slugs"
    assert not any("catalog_" in s for s in slugs), "catalog_ slug present"
    return catalog


def _slugs(domain: str) -> list[str]:
    if domain == "retail":
        return [s.failure_pattern for s in retail_seeds(0)]
    if domain == "airline":
        return [s.failure_pattern for s in airline_seeds(0)]
    if domain == "telecom":
        return [s.failure_pattern for s in telecom_seeds(0)]
    raise ValueError(domain)


def slugs_for_domain(domain: str) -> list[str]:
    return _slugs(domain.lower())


def quota_for_domain(domain: str, total: int) -> dict[str, int]:
    slugs = slugs_for_domain(domain)
    base = total // len(slugs)
    rem = total % len(slugs)
    quota = {slug: base for slug in slugs}
    for i in range(rem):
        quota[slugs[i]] += 1
    return quota
