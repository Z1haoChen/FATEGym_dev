"""Retail surface templates (persona often null)."""

from __future__ import annotations

from fategym_taskgen.synthesize import SeedFamily


_RETAIL_REASON_VARIANTS: dict[str, list[str]] = {
    "retail_transfer_policy_blocker": [
        "I need a human agent to approve an exception on a delivered order that self-service cannot handle.",
        "The website would not let me complete this change—please escalate to someone who can override policy.",
        "I was told to call back for a manager review on this delivered order exception.",
    ],
}


def retail_persona(seed: SeedFamily, index: int) -> str | None:
    return None


def retail_reason_variant(seed: SeedFamily, index: int) -> str | None:
    variants = _RETAIL_REASON_VARIANTS.get(seed.family)
    if not variants:
        return None
    return variants[index % len(variants)]
