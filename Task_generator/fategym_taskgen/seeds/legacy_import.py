"""Import legacy SeedFamily lists from synthesize with dedupe and eval_variant."""

from __future__ import annotations

from dataclasses import replace

from fategym_taskgen.seeds.seed_builder import attach_eval_variant, dedupe_by_failure_pattern
from fategym_taskgen.synthesize import (
    SeedFamily,
    _airline_families,
    _retail_families,
    _telecom_families,
)
from fategym_taskgen.spec import CRM_AUXILIARY_TAG


def _fix_telecom_device_slugs(seeds: list[SeedFamily]) -> list[SeedFamily]:
    """Give each device-troubleshooting family a unique failure_pattern slug."""
    issue_slug = {
        "telecom_device_data_apn": "evo0_device_apn_troubleshooting",
        "telecom_device_vpn_slow_data": "evo0_device_vpn_troubleshooting",
        "telecom_device_sim_no_service": "evo0_device_sim_troubleshooting",
        "telecom_device_network_mode": "evo0_device_network_mode_troubleshooting",
        "telecom_device_data_saver": "evo0_device_data_saver_troubleshooting",
        "telecom_device_data_toggle": "evo0_device_data_toggle_troubleshooting",
    }
    agent_slug = {
        "telecom_agent_user_world_mixed_flow": "evo0_agent_user_world_mixed_flow",
        "telecom_agent_user_world_mixed_flow_vpn": "evo0_agent_user_world_mixed_flow_vpn",
        "telecom_agent_user_world_mixed_flow_apn": "evo0_agent_user_world_mixed_flow_apn",
        "telecom_agent_user_world_mixed_flow_saver": "evo0_agent_user_world_mixed_flow_saver",
    }
    agent_count = 0
    out: list[SeedFamily] = []
    seen: set[str] = set()
    for seed in seeds:
        if seed.mode == CRM_AUXILIARY_TAG:
            continue
        slug = seed.failure_pattern
        if seed.family in issue_slug:
            slug = issue_slug[seed.family]
        elif seed.family.startswith("telecom_agent_user") or seed.failure_pattern == "evo0_agent_user_world_mixed_flow":
            keys = list(agent_slug.values())
            slug = keys[agent_count % len(keys)]
            agent_count += 1
        if slug in seen:
            continue
        seen.add(slug)
        out.append(replace(seed, failure_pattern=slug))
    return [attach_eval_variant(s) for s in out]


def _patch_retail_chain(seed: SeedFamily, tool_names: list[str]) -> SeedFamily:
    from fategym_taskgen.seeds.programmatic_extras import _bind_retail_action, _retail_ctx

    c = _retail_ctx(abs(hash(seed.failure_pattern)) % 10000)
    for action in seed.required_actions:
        args = dict(action.get("arguments") or {})
        name = action.get("name")
        if name == "find_user_id_by_email" and args.get("email"):
            c["email"] = args["email"]
        if name == "find_user_id_by_name_zip":
            c["first_name"] = args.get("first_name", c["first_name"])
            c["last_name"] = args.get("last_name", c["last_name"])
            c["zip"] = args.get("zip", c["zip"])
        if name == "get_order_details" and args.get("order_id"):
            if args["order_id"] == c.get("pending_id"):
                pass
            c["order_id"] = args["order_id"]
        if name == "get_user_details" and args.get("user_id"):
            c["user_id"] = args["user_id"]
    actions = [
        _bind_retail_action(c, name, use_pending="pending" in seed.failure_pattern)
        for name in tool_names
    ]
    return replace(seed, required_actions=actions)


def legacy_retail_seeds(index: int) -> list[SeedFamily]:
    return [attach_eval_variant(s) for s in _retail_families(index)]


def _patch_airline_chain(seed: SeedFamily, tool_names: list[str]) -> SeedFamily:
    from fategym_taskgen.seeds.programmatic_extras import _airline_ctx, _bind_airline_action

    c = _airline_ctx(abs(hash(seed.failure_pattern)) % 10000)
    for action in seed.required_actions:
        args = dict(action.get("arguments") or {})
        if action.get("name") == "get_user_details" and args.get("user_id"):
            c["user_id"] = args["user_id"]
        if action.get("name") == "get_reservation_details" and args.get("reservation_id"):
            c["reservation_id"] = args["reservation_id"]
        if action.get("name") == "get_flight_status":
            c["flight_number"] = args.get("flight_number", c["flight_number"])
            c["date"] = args.get("date", c["date"])
    actions = [_bind_airline_action(c, name) for name in tool_names]
    return replace(seed, required_actions=actions)


def legacy_airline_seeds(index: int) -> list[SeedFamily]:
    chain_patches = {
        "evo0_refusal_communicate_only": ["search_direct_flight", "get_reservation_details"],
    }
    out: list[SeedFamily] = []
    for seed in _airline_families(index):
        seed = attach_eval_variant(seed)
        if seed.failure_pattern in chain_patches:
            seed = _patch_airline_chain(seed, chain_patches[seed.failure_pattern])
        out.append(seed)
    return out


def legacy_telecom_seeds(index: int) -> list[SeedFamily]:
    raw = _telecom_families(index)
    return _fix_telecom_device_slugs(raw)
