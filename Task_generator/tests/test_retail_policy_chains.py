"""Retail policy: return/cancel paths must include get_order_details."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

from fategym_taskgen.seeds.programmatic_extras import RETAIL_EXTRA_CHAINS
from fategym_taskgen.seeds.retail_seeds import retail_seeds

FORBIDDEN_SLUGS = {
    "evo0_return_only_zip",
    "evo0_cancel_only_email",
    "evo0_pending_address_only",
}


def _assistant_tools(seed) -> list[str]:
    return [a["name"] for a in seed.required_actions if a.get("requestor", "assistant") == "assistant"]


@pytest.mark.parametrize("slug,family,diff,tools,mode", RETAIL_EXTRA_CHAINS)
def test_retail_extra_chains_policy(slug, family, diff, tools, mode) -> None:
    assert slug not in FORBIDDEN_SLUGS
    if "return" in slug or "cancel" in slug:
        assert "get_order_details" in tools
    if mode != "communicate_only" and any(t in tools for t in ("return_delivered_order_items", "cancel_pending_order")):
        assert "get_order_details" in tools or "get_user_details" in tools


def test_retail_seeds_no_forbidden_slugs() -> None:
    slugs = {s.failure_pattern for s in retail_seeds(0)}
    assert not slugs & FORBIDDEN_SLUGS
