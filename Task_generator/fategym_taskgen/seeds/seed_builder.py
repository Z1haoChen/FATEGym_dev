"""Build SeedFamily instances with eval_variant and distinct tool chains."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any

from fategym.task_contract import infer_eval_variant
from fategym_taskgen.synthesize import SeedFamily


def attach_eval_variant(seed: SeedFamily) -> SeedFamily:
    verifier = dict(seed.verifier)
    variant = (
        str(verifier.get("eval_variant") or "").strip()
        or seed.eval_variant
        or infer_eval_variant(seed.domain, family=seed.family, mode=seed.mode)
    )
    verifier["eval_variant"] = variant
    return replace(seed, eval_variant=variant, verifier=verifier)


def action(
    action_id: str,
    name: str,
    *,
    requestor: str = "assistant",
    arguments: dict[str, Any] | None = None,
    compare_args: list[str] | None = None,
) -> dict[str, Any]:
    arguments = arguments or {}
    return {
        "action_id": action_id,
        "requestor": requestor,
        "name": name,
        "arguments": arguments,
        "compare_args": compare_args if compare_args is not None else list(arguments),
    }


def dedupe_by_failure_pattern(seeds: list[SeedFamily]) -> list[SeedFamily]:
    seen: set[str] = set()
    out: list[SeedFamily] = []
    for seed in seeds:
        if seed.failure_pattern in seen:
            continue
        seen.add(seed.failure_pattern)
        out.append(attach_eval_variant(seed))
    return out


def retail_find_email_chain(state: dict, email: str, user_id: str) -> list[dict]:
    return [
        action("find_user", "find_user_id_by_email", arguments={"email": email}, compare_args=["email"]),
        action("get_user", "get_user_details", arguments={"user_id": user_id}, compare_args=["user_id"]),
    ]


def retail_order_chain(state: dict, order_id: str, user_id: str) -> list[dict]:
    return retail_find_email_chain(state, state["users"][user_id]["email"], user_id) + [
        action("get_order", "get_order_details", arguments={"order_id": order_id}, compare_args=["order_id"]),
    ]
