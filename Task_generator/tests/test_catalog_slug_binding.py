"""Catalog slug binding: 50 seeds/domain, zero catalog_, golden slug regressions."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from fategym_taskgen.seeds.catalog import build_expanded_catalog, slugs_for_domain
from fategym_taskgen.seeds.retail_seeds import retail_seeds


def _tool_chain(seed) -> tuple[str, ...]:
    return tuple(a["name"] for a in seed.required_actions if a.get("requestor", "assistant") == "assistant")


@pytest.mark.parametrize("domain,expected", [("retail", 50), ("airline", 50), ("telecom", 50)])
def test_seed_count_per_domain(domain: str, expected: int) -> None:
    slugs = slugs_for_domain(domain)
    assert len(slugs) == expected
    assert len(slugs) == len(set(slugs))
    assert not any("catalog_" in s for s in slugs)


def test_catalog_total_150_unique() -> None:
    catalog = build_expanded_catalog(0)
    assert len(catalog) == 150
    slugs = [s.failure_pattern for s in catalog]
    assert len(slugs) == len(set(slugs))
    assert not any("catalog_" in s for s in slugs)


def test_slug_matches_seed_failure_pattern() -> None:
    for seed in build_expanded_catalog(0):
        assert seed.failure_pattern
        assert "catalog_" not in seed.failure_pattern


def test_retail_refusal_transfer_golden() -> None:
    seeds = {s.failure_pattern: s for s in retail_seeds(0)}
    assert "evo0_refusal_transfer_boundary" in seeds
    transfer = seeds["evo0_refusal_transfer_boundary"]
    names = _tool_chain(transfer)
    assert "transfer_to_human_agents" in names
    assert transfer.eval_variant == "R2_comm"


def test_retail_refusal_communicate_only_not_airline_template() -> None:
    """Families with 'refusal' substring must not pick airline communicate templates at synthesis."""
    from fategym.task_contract import pick_communicate_info

    info = pick_communicate_info(
        "retail",
        "retail_modify_pending_address",
        eval_variant="R1_db",
    )
    assert info == []


def test_airline_refusal_communicate_only_slug() -> None:
    catalog = {s.failure_pattern: s for s in build_expanded_catalog(0)}
    seed = catalog["evo0_refusal_communicate_only"]
    assert seed.eval_variant == "A2_comm_only"
    chain = _tool_chain(seed)
    assert "get_reservation_details" in chain
    assert not any(
        n in chain
        for n in ("book_reservation", "cancel_reservation", "update_reservation_flights")
    )
