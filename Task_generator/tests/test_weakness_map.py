"""Coverage tests for the evo0 weakness map."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from fategym_taskgen.seeds.catalog import build_expanded_catalog
from fategym_taskgen.weakness_map import build_weakness_records, summarize_weakness_records


def test_weakness_map_has_one_record_per_seed() -> None:
    seeds = build_expanded_catalog(0)
    rows = build_weakness_records()
    assert len(rows) == len(seeds) == 150
    assert {row["failure_pattern"] for row in rows} == {seed.failure_pattern for seed in seeds}
    assert all(row["weakness_tag"] for row in rows)
    assert all(row["eval_variant"] for row in rows)
    assert all(row["reward_basis"] for row in rows)


def test_weakness_map_summary_tracks_quota_by_domain() -> None:
    quota = {
        "evo0_multi_item_binding_before_write": 3,
        "evo0_long_post_change_service_chain": 2,
        "evo0_multifault_user_world_chain": 4,
    }
    rows = build_weakness_records(quota_by_slug=quota)
    summary = summarize_weakness_records(rows)
    assert summary["quota_by_domain"]["retail"] == 3
    assert summary["quota_by_domain"]["airline"] == 2
    assert summary["quota_by_domain"]["telecom"] == 4
