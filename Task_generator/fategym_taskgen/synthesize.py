"""Deterministic tau2-isomorphic task synthesis.

The generated task rows keep tau2's native task envelope. All synthetic
business content, DB/world state, tool responses, and verifier targets remain
FATEGym-owned and are tracked separately in the internal manifest.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fategym_taskgen import CONTRACT_VERSION
from fategym_taskgen.anti_hackbench import check_task_against_tau2_corpus
from fategym_taskgen.spec import CRM_AUXILIARY_TAG, DOMAIN_POLICIES


@dataclass(frozen=True)
class SeedFamily:
    domain: str
    family: str
    failure_pattern: str
    difficulty: str
    weight: int
    tool_budget: tuple[int, int]
    required_actions: list[dict[str, Any]]
    user_reason: str
    task_instruction: str
    known_info: str
    unknown_info: str | None
    state: dict[str, Any]
    verifier: dict[str, Any]
    mode: str = "db_write"
    eval_variant: str = ""


def _reward_basis_for_seed(seed: SeedFamily) -> list[str]:
    from fategym.task_contract import deliverable_reward_basis, infer_eval_variant

    variant = seed.eval_variant or infer_eval_variant(
        seed.domain, family=seed.family, mode=seed.mode
    )
    return deliverable_reward_basis(
        seed.domain,
        family=seed.family,
        mode=seed.mode,
        eval_variant=variant,
        seed_verifier=seed.verifier,
    )


def _effective_sample_weight(seed: SeedFamily) -> int:
    """Bias sampling toward long native-like action chains."""
    action_count = len(seed.required_actions)
    base = max(1, seed.weight)
    if action_count >= 7:
        return base * 2
    if action_count >= 5:
        return base + max(2, base // 2)
    if action_count <= 2:
        return max(1, base // 2)
    return base


def _retail_state(index: int) -> dict[str, Any]:
    retail_profiles = [
        ("Mira", "Stone", "Trail running shirt", "shirt", "red", "blue", "black"),
        ("Nora", "Field", "Everyday canvas jacket", "jacket", "green", "navy", "gray"),
        ("Iris", "Vale", "Light hiking pants", "pants", "tan", "olive", "charcoal"),
        ("Lina", "Brooks", "City walking shoes", "shoes", "white", "black", "slate"),
    ]
    first_name, last_root, product_name, product_type, old_color, new_color, pending_color = retail_profiles[index % len(retail_profiles)]
    user_id = f"fg_user_{index:05d}"
    order_id = f"#FG{index:08d}"
    pending_id = f"#FG{index:08d}P"
    product_id = f"fg_product_{index:05d}"
    old_item = f"fg_item_{index:05d}_red_m"
    new_item = f"fg_item_{index:05d}_blue_m"
    pending_item = f"fg_item_{index:05d}_black_m"
    old_item_2 = f"fg_item_{index:05d}_red_l"
    new_item_2 = f"fg_item_{index:05d}_blue_l"
    pending_item_2 = f"fg_item_{index:05d}_black_l"
    payment_id = f"credit_card_fg_{index:05d}"
    alt_payment_id = f"gift_card_fg_{index:05d}"
    return {
        "users": {
            user_id: {
                "user_id": user_id,
                "first_name": first_name,
                "last_name": f"{last_root}{index}",
                "email": f"{first_name.lower()}{index}@fategym.example",
                "zip": "94107",
                "address": {
                    "address1": "10 Market St",
                    "address2": "Apt 4",
                    "city": "San Francisco",
                    "state": "CA",
                    "country": "USA",
                    "zip": "94107",
                },
                "payment_methods": {
                    payment_id: {"payment_method_id": payment_id, "source": "credit_card"},
                    alt_payment_id: {
                        "payment_method_id": alt_payment_id,
                        "source": "gift_card",
                        "balance": 120.0,
                    },
                },
                "orders": [order_id, pending_id],
            }
        },
        "orders": {
            order_id: {
                "order_id": order_id,
                "user_id": user_id,
                "status": "delivered",
                "item_ids": [old_item, old_item_2],
                "payment_method_id": payment_id,
                "total": 87.00,
                "payment_history": [
                    {
                        "transaction_type": "payment",
                        "amount": 87.00,
                        "payment_method_id": payment_id,
                    }
                ],
            },
            pending_id: {
                "order_id": pending_id,
                "user_id": user_id,
                "status": "pending",
                "item_ids": [pending_item, pending_item_2],
                "payment_method_id": payment_id,
                "total": 87.00,
                "payment_history": [
                    {
                        "transaction_type": "payment",
                        "amount": 87.00,
                        "payment_method_id": payment_id,
                    }
                ],
            },
        },
        "products": {
            product_id: {
                "product_id": product_id,
                "name": product_name,
                "product_type": product_type,
                "variants": {
                    old_item: {
                        "item_id": old_item,
                        "color": old_color,
                        "size": "M",
                        "price": 42.50,
                        "available": True,
                    },
                    old_item_2: {
                        "item_id": old_item_2,
                        "color": old_color,
                        "size": "L",
                        "price": 44.50,
                        "available": True,
                    },
                    new_item: {
                        "item_id": new_item,
                        "color": new_color,
                        "size": "M",
                        "price": 43.00,
                        "available": True,
                    },
                    new_item_2: {
                        "item_id": new_item_2,
                        "color": new_color,
                        "size": "L",
                        "price": 44.75,
                        "available": True,
                    },
                    pending_item: {
                        "item_id": pending_item,
                        "color": pending_color,
                        "size": "M",
                        "price": 42.50,
                        "available": True,
                    },
                    pending_item_2: {
                        "item_id": pending_item_2,
                        "color": pending_color,
                        "size": "L",
                        "price": 44.50,
                        "available": True,
                    },
                },
            }
        },
    }


def _airline_state(index: int) -> dict[str, Any]:
    user_id = f"avery_chen_{index:05d}"
    reservation_id = f"FG{index:05d}RS"
    payment_id = f"payment_fg_{index:05d}"
    old_flight = f"FG{10000 + index}"
    new_flight = f"FG{20000 + index}"
    alt_flight = f"FG{30000 + index}"
    return_flight = f"FG{60000 + index}"
    return_alt_flight = f"FG{70000 + index}"
    date = "2024-06-15"
    return {
        "users": {
            user_id: {
                "user_id": user_id,
                "name": "Avery Chen",
                "dob": "1990-01-01",
                "membership": "regular",
                "reservations": [reservation_id],
                "payment_methods": {
                    payment_id: {
                        "payment_id": payment_id,
                        "source": "credit_card",
                        "amount": 2000,
                    }
                },
            }
        },
        "reservations": {
            reservation_id: {
                "reservation_id": reservation_id,
                "user_id": user_id,
                "origin": "SFO",
                "destination": "JFK",
                "flight_type": "one_way",
                "cabin": "economy",
                "flights": [{"flight_number": old_flight, "date": date}],
                "passengers": [
                    {"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"}
                ],
                "payment_history": [{"payment_id": payment_id, "amount": 320}],
                "created_time": "2024-05-15 10:00:00 EST",
                "total_baggages": 0,
                "nonfree_baggages": 0,
                "insurance": "no",
                "status": "booked",
            }
        },
        "flights": [
            {
                "flight_number": old_flight,
                "origin": "SFO",
                "destination": "JFK",
                "date": date,
                "status": "available",
                "scheduled_departure_time_est": "08:00:00",
                "scheduled_arrival_time_est": "16:00:00",
                "available_seats": {"economy": 5},
                "prices": {"economy": 320},
            },
            {
                "flight_number": new_flight,
                "origin": "SFO",
                "destination": "JFK",
                "date": date,
                "status": "available",
                "scheduled_departure_time_est": "13:00:00",
                "scheduled_arrival_time_est": "21:00:00",
                "available_seats": {"economy": 8},
                "prices": {"economy": 350},
            },
            {
                "flight_number": alt_flight,
                "origin": "SFO",
                "destination": "JFK",
                "date": date,
                "status": "available",
                "scheduled_departure_time_est": "18:00:00",
                "scheduled_arrival_time_est": "02:00:00",
                "available_seats": {"economy": 0},
                "prices": {"economy": 390},
            },
            {
                "flight_number": return_flight,
                "origin": "JFK",
                "destination": "SFO",
                "date": date,
                "status": "available",
                "scheduled_departure_time_est": "09:30:00",
                "scheduled_arrival_time_est": "13:30:00",
                "available_seats": {"economy": 6, "business": 2},
                "prices": {"economy": 360, "business": 860},
            },
            {
                "flight_number": return_alt_flight,
                "origin": "JFK",
                "destination": "SFO",
                "date": date,
                "status": "available",
                "scheduled_departure_time_est": "17:30:00",
                "scheduled_arrival_time_est": "21:30:00",
                "available_seats": {"economy": 4, "business": 1},
                "prices": {"economy": 380, "business": 900},
            },
        ],
        "airports": [
            {"airport_code": "SFO", "city": "San Francisco"},
            {"airport_code": "JFK", "city": "New York"},
            {"airport_code": "SEA", "city": "Seattle"},
            {"airport_code": "DEN", "city": "Denver"},
            {"airport_code": "MIA", "city": "Miami"},
        ],
        "connection_options": [
            [
                {
                    "flight_number": f"FG{40000 + index}",
                    "origin": "SFO",
                    "destination": "DEN",
                    "date": date,
                    "scheduled_departure_time_est": "10:00:00",
                    "scheduled_arrival_time_est": "12:00:00",
                    "available_seats": {"economy": 5, "business": 1},
                    "prices": {"economy": 240, "business": 620},
                },
                {
                    "flight_number": f"FG{50000 + index}",
                    "origin": "DEN",
                    "destination": "JFK",
                    "date": date,
                    "scheduled_departure_time_est": "14:00:00",
                    "scheduled_arrival_time_est": "18:00:00",
                    "available_seats": {"economy": 5, "business": 1},
                    "prices": {"economy": 260, "business": 650},
                },
            ]
        ],
    }


def _telecom_state(index: int, issue: str = "apn") -> dict[str, Any]:
    customer_id = f"fg_customer_{index:05d}"
    line_id = f"fg_line_{index:05d}"
    bill_id = f"fg_bill_{index:05d}"
    device_id = f"fg_device_{index:05d}"
    phone = f"+15559{index:05d}"
    device = {
        "airplane_mode": False,
        "data_enabled": True,
        "roaming_enabled": False,
        "apn_status": "default",
        "mmsc_configured": True,
        "vpn_connected": False,
        "sim_inserted": True,
        "network_mode": "4g_5g_preferred",
        "data_saver_mode": False,
        "data_usage_exceeded": False,
        "is_abroad": False,
        "roaming_allowed": True,
        "wifi_enabled": False,
        "wifi_calling_enabled": False,
        "apps": {
            "messaging": {
                "installed": True,
                "permissions": {"sms": True, "storage": True, "camera": True},
            }
        },
    }
    if issue == "apn":
        device["apn_status"] = "broken"
    elif issue == "mms_apn":
        device["mmsc_configured"] = False
    elif issue == "mms_permission":
        device["apps"]["messaging"]["permissions"]["sms"] = False
    elif issue == "vpn":
        device["vpn_connected"] = True
    elif issue == "sim":
        device["sim_inserted"] = False
    elif issue == "network_mode":
        device["network_mode"] = "2g_only"
    elif issue == "data_saver":
        device["data_saver_mode"] = True
    elif issue == "data_toggle":
        device["data_enabled"] = False
    elif issue == "usage_exceeded":
        device["data_usage_exceeded"] = True
    elif issue == "roaming_abroad":
        device["is_abroad"] = True
        device["roaming_enabled"] = False
    elif issue == "airplane_mode":
        device["airplane_mode"] = True
    elif issue == "wifi_calling":
        device["wifi_calling_enabled"] = False
        device["wifi_enabled"] = True

    return {
        "customers": {
            customer_id: {
                "customer_id": customer_id,
                "full_name": "Jordan Lee",
                "date_of_birth": "1988-02-03",
                "phone_number": phone,
                "line_ids": [line_id],
            }
        },
        "lines": {
            line_id: {
                "line_id": line_id,
                "phone_number": phone,
                "status": "active",
                "roaming_enabled": False,
                "data_used_gb": 7.2,
                "data_limit_gb": 10,
                "data_refueling_gb": 0.0,
                "cycle_end_date": "2024-06-01",
            }
        },
        "bills": {
            bill_id: {
                "bill_id": bill_id,
                "customer_id": customer_id,
                "status": "unpaid",
                "amount_due": 68.25,
            }
        },
        "devices": {
            device_id: {
                "device_id": device_id,
                "line_id": line_id,
                "model": "FatePhone X",
            }
        },
        "plans": {"fg_plan_5g": {"plan_id": "fg_plan_5g", "name": "FATEGym 5G Unlimited"}},
        "device": device,
    }


_VISIBLE_INTERNAL_ID_REPLACEMENTS = (
    (re.compile(r"\bfg_item_[a-z0-9_]+\b", re.IGNORECASE), "the relevant item on the verified order"),
    (re.compile(r"\bcredit_card_fg_\d+\b", re.IGNORECASE), "the credit card on file"),
    (re.compile(r"\bgift_card_fg_\d+\b", re.IGNORECASE), "the gift card on file"),
    (re.compile(r"\bpayment_fg_\d+\b", re.IGNORECASE), "the payment method on file"),
    (re.compile(r"\bpayment_method_id\b", re.IGNORECASE), "payment method"),
)


def _sanitize_visible_known_info(value: str) -> str:
    out = value
    for pattern, replacement in _VISIBLE_INTERNAL_ID_REPLACEMENTS:
        out = pattern.sub(replacement, out)
    return re.sub(r"\bpayment the payment method on file\b", "payment method on file", out, flags=re.IGNORECASE)


def _retail_user_from_state(state: dict[str, Any]) -> dict[str, Any] | None:
    users = state.get("users") or {}
    if not users:
        return None
    return next(iter(users.values()))


def _retail_email_auth_action(state: dict[str, Any]) -> dict[str, Any] | None:
    user = _retail_user_from_state(state)
    email = (user or {}).get("email")
    if not email:
        return None
    return {
        "action_id": "find_user",
        "requestor": "assistant",
        "name": "find_user_id_by_email",
        "arguments": {"email": email},
        "compare_args": ["email"],
    }


def _retail_actions_with_auth(seed: SeedFamily) -> list[dict[str, Any]]:
    actions = deepcopy(seed.required_actions)
    if seed.domain != "retail":
        return actions
    auth_tools = {"find_user_id_by_email", "find_user_id_by_name_zip"}
    if any(str(action.get("name") or "") in auth_tools for action in actions):
        return actions
    auth_action = _retail_email_auth_action(seed.state or {})
    if auth_action is None:
        return actions
    return [auth_action] + actions


def _retail_known_info_with_auth(seed: SeedFamily, known_info: str) -> str:
    if seed.domain != "retail":
        return known_info
    lowered = known_info.lower()
    if "email " in lowered or "name " in lowered or "zip " in lowered:
        return known_info
    user = _retail_user_from_state(seed.state or {})
    email = (user or {}).get("email")
    if not email:
        return known_info
    addition = f"Email {email}."
    return f"{addition} {known_info}".strip()


def _native_task(task_id: str, domain: str, seed: SeedFamily) -> dict[str, Any]:
    from fategym.task_contract import pick_communicate_info

    env_assertions = seed.verifier.get("env_assertions")
    communicate_info = seed.verifier.get("communicate_info")
    if not communicate_info:
        variant = seed.eval_variant or ""
        communicate_info = pick_communicate_info(
            domain,
            seed.family,
            index=abs(hash(task_id)) % 3,
            mode=seed.mode,
            eval_variant=variant,
        ) or None
    if communicate_info:
        communicate_info = [str(item).replace(",", "") for item in communicate_info]
    nl_assertions = seed.verifier.get("nl_assertions")
    agent_data = deepcopy(seed.state)
    user_data = None
    initialization_actions = deepcopy(seed.verifier.get("initialization_actions") or [])
    if domain == "telecom":
        device = agent_data.pop("device", {})
        user_data = {"device": device}
    known_info = _sanitize_visible_known_info(_retail_known_info_with_auth(seed, seed.known_info))
    required_actions = _retail_actions_with_auth(seed)
    return {
        "id": task_id,
        "description": {
            "purpose": f"Synthetic {domain} task with FATEGym-owned business state.",
            "relevant_policies": DOMAIN_POLICIES[domain],
            "notes": "FATEGym-owned content with tau2-native task shape.",
        },
        "user_scenario": {
            "persona": None,
            "instructions": {
                "domain": domain,
                "reason_for_call": seed.user_reason,
                "known_info": known_info,
                "unknown_info": seed.unknown_info,
                "task_instructions": seed.task_instruction,
            },
        },
        "ticket": None if domain in {"retail", "airline"} else (
            f"{domain} synthetic ticket: {seed.user_reason} "
            f"Constraint: {seed.task_instruction}"
        ),
        "initial_state": {
            "initialization_data": {"agent_data": agent_data, "user_data": user_data},
            "initialization_actions": initialization_actions,
            "message_history": None,
        },
        "evaluation_criteria": {
            "actions": required_actions,
            "env_assertions": deepcopy(env_assertions) if env_assertions else None,
            "communicate_info": deepcopy(communicate_info) if communicate_info else None,
            "nl_assertions": deepcopy(nl_assertions) if nl_assertions else None,
            "reward_basis": _reward_basis_for_seed(seed),
        },
        "issues": [],
        "required_documents": None,
        "user_tools": deepcopy(seed.verifier.get("user_tools")) if seed.verifier.get("user_tools") else None,
    }


def _manifest_for_task(task_id: str, seed: SeedFamily, anti_reasons: list[str]) -> dict[str, Any]:
    return {
        "id": task_id,
        "domain": seed.domain,
        "family": seed.family,
        "failure_pattern": seed.failure_pattern,
        "difficulty": seed.difficulty,
        "mode": seed.mode,
        "tool_budget": list(seed.tool_budget),
        "required_agent_tools": [
            action["name"]
            for action in seed.required_actions
            if action.get("requestor", "assistant") == "assistant"
        ],
        # Tools the USER (not the agent) executes against the shared environment.
        # In tau2/tau3 only telecom is dual-control (the user has device tools);
        # retail/airline are single-control (only the agent acts on the system).
        "user_side_tools": [
            action["name"] for action in seed.required_actions if action.get("requestor") == "user"
        ],
        "control_mode": (
            "dual"
            if any(action.get("requestor") == "user" for action in seed.required_actions)
            else "single"
        ),
        # Deprecated alias for user_side_tools; kept for back-compat with older audits.
        "world_model_tools": [
            action["name"] for action in seed.required_actions if action.get("requestor") == "user"
        ],
        "content_owner": "FATEGym",
        "shape_owner": "tau2bench",
        "verifier_owner": "FATEGym",
        "contract_version": CONTRACT_VERSION,
        "runtime_owner": "FATEGymSyntheticWorld",
        "native_db_compatible": True,
        "db_compatibility_note": "Initial state is adapter-audited against tau2 native-like DB models; DB/world content and tool responses remain FATEGym-owned synthetic data.",
        "anti_leakage": {
            "passed": not anti_reasons,
            "reasons": anti_reasons,
            "no_tau2_task_ids": True,
            "no_tau2_db_records": True,
            "no_exact_tau2_prompts": True,
            "no_tau2_hidden_answers": True,
        },
    }


def _retail_families(index: int) -> list[SeedFamily]:
    state = _retail_state(index)
    user_id = next(iter(state["users"]))
    order_id, pending_id = list(state["orders"])
    product_id = next(iter(state["products"]))
    old_item = f"fg_item_{index:05d}_red_m"
    new_item = f"fg_item_{index:05d}_blue_m"
    pending_item = f"fg_item_{index:05d}_black_m"
    old_item_2 = f"fg_item_{index:05d}_red_l"
    new_item_2 = f"fg_item_{index:05d}_blue_l"
    pending_item_2 = f"fg_item_{index:05d}_black_l"
    payment_id, alt_payment_id = list(state["users"][user_id]["payment_methods"])
    email = state["users"][user_id]["email"]
    first_name = state["users"][user_id]["first_name"]
    last_name = state["users"][user_id]["last_name"]
    product_name = state["products"][product_id]["name"]
    # Two delivered orders: return and exchange each need order-level status "delivered".
    exchange_order_id = f"#FG{index:08d}E"
    split_state = deepcopy(state)
    split_state["orders"][order_id]["item_ids"] = [old_item]
    split_state["orders"][exchange_order_id] = {
        "order_id": exchange_order_id,
        "user_id": user_id,
        "status": "delivered",
        "item_ids": [old_item_2],
        "payment_method_id": payment_id,
        "total": 44.50,
        "payment_history": [
            {
                "transaction_type": "payment",
                "amount": 44.50,
                "payment_method_id": payment_id,
            }
        ],
    }
    split_state["users"][user_id]["orders"] = [order_id, exchange_order_id, pending_id]
    return [
        SeedFamily(
            "retail",
            "retail_partial_return_and_exchange",
            "evo0_split_delivered_order_writes",
            "Hard",
            6,
            (6, 14),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_email",
                    "arguments": {"email": email},
                    "compare_args": ["email"],
                },
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_return_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_exchange_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": exchange_order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_product",
                    "requestor": "assistant",
                    "name": "get_product_details",
                    "arguments": {"product_id": product_id},
                    "compare_args": ["product_id"],
                },
                {
                    "action_id": "calculate_diff",
                    "requestor": "assistant",
                    "name": "calculate",
                    "arguments": {"expression": "43.00 - 42.50"},
                    "compare_args": ["expression"],
                },
                {
                    "action_id": "return_item",
                    "requestor": "assistant",
                    "name": "return_delivered_order_items",
                    "arguments": {
                        "order_id": order_id,
                        "item_ids": [old_item],
                        "payment_method_id": payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "payment_method_id"],
                },
                {
                    "action_id": "exchange_item",
                    "requestor": "assistant",
                    "name": "exchange_delivered_order_items",
                    "arguments": {
                        "order_id": exchange_order_id,
                        "item_ids": [old_item_2],
                        "new_item_ids": [new_item_2],
                        "payment_method_id": alt_payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "new_item_ids", "payment_method_id"],
                },
            ],
            f"I have two delivered {product_name} orders: return the medium item on {order_id} and exchange the large item on {exchange_order_id} to the alternate color.",
            "Authenticate the user, inspect both delivered orders and product variants, calculate the exchange price difference, return the item on the return order, then exchange the item on the exchange order. Leave the pending order unchanged.",
            f"Email {email}; return order {order_id} item {old_item}; exchange order {exchange_order_id} item {old_item_2} to {new_item_2}; pending order {pending_id} untouched.",
            None,
            split_state,
            {
                "nl_assertions": [
                    "The return order item was returned and the exchange order item was exchanged after user, both orders, product, and price-difference checks."
                ]
            },
        ),
        SeedFamily(
            "retail",
            "retail_multi_item_exchange_same_product",
            "evo0_multi_item_binding_before_write",
            "Hard",
            8,
            (5, 12),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_email",
                    "arguments": {"email": email},
                    "compare_args": ["email"],
                },
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_product",
                    "requestor": "assistant",
                    "name": "get_product_details",
                    "arguments": {"product_id": product_id},
                    "compare_args": ["product_id"],
                },
                {
                    "action_id": "calculate_diff",
                    "requestor": "assistant",
                    "name": "calculate",
                    "arguments": {"expression": "43.00 + 44.75 - 42.50 - 44.50"},
                    "compare_args": ["expression"],
                },
                {
                    "action_id": "exchange_items",
                    "requestor": "assistant",
                    "name": "exchange_delivered_order_items",
                    "arguments": {
                        "order_id": order_id,
                        "item_ids": [old_item, old_item_2],
                        "new_item_ids": [new_item, new_item_2],
                        "payment_method_id": alt_payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "new_item_ids", "payment_method_id"],
                },
            ],
            f"I received two delivered {product_name} items in the wrong color and need both exchanged to the alternate color.",
            "Authenticate the user, verify both delivered item ids, calculate the combined price difference, and exchange both items together.",
            f"Email {email}; delivered order {order_id}; items {old_item} and {old_item_2}.",
            None,
            state,
            {"nl_assertions": ["Both delivered items were exchanged together after checking the user, order, product, and price difference."]},
        ),
        SeedFamily(
            "retail",
            "retail_pending_item_and_address_update",
            "evo0_multi_write_pending_order",
            "Hard",
            6,
            (5, 12),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_email",
                    "arguments": {"email": email},
                    "compare_args": ["email"],
                },
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": pending_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_product",
                    "requestor": "assistant",
                    "name": "get_product_details",
                    "arguments": {"product_id": product_id},
                    "compare_args": ["product_id"],
                },
                {
                    "action_id": "modify_items",
                    "requestor": "assistant",
                    "name": "modify_pending_order_items",
                    "arguments": {
                        "order_id": pending_id,
                        "item_ids": [pending_item, pending_item_2],
                        "new_item_ids": [new_item, new_item_2],
                        "payment_method_id": payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "new_item_ids", "payment_method_id"],
                },
                {
                    "action_id": "modify_address",
                    "requestor": "assistant",
                    "name": "modify_pending_order_address",
                    "arguments": {
                        "order_id": pending_id,
                        "address1": "410 Pine St",
                        "address2": "Suite 12",
                        "city": "San Francisco",
                        "state": "CA",
                        "country": "USA",
                        "zip": "94108",
                    },
                    "compare_args": ["order_id", "address1", "zip"],
                },
            ],
            f"My pending {product_name} order has both the wrong color and the wrong shipping address.",
            "Authenticate the user, inspect the pending order and product variants, update both item selections, then update only that order's shipping address.",
            f"Email {email}; pending order {pending_id}; current items {pending_item} and {pending_item_2}.",
            None,
            state,
            {"nl_assertions": ["The pending order items and shipping address were both updated without changing the profile address or delivered order."]},
        ),
        SeedFamily(
            "retail",
            "retail_return_with_payment",
            "evo0_target_binding_then_write",
            "Medium",
            1,
            (3, 8),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_email",
                    "arguments": {"email": email},
                    "compare_args": ["email"],
                },
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "return_items",
                    "requestor": "assistant",
                    "name": "return_delivered_order_items",
                    "arguments": {
                        "order_id": order_id,
                        "item_ids": [old_item],
                        "payment_method_id": payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "payment_method_id"],
                },
            ],
            f"I received the delivered {product_name} in the wrong color and want to return that item only.",
            "Return the wrong-color delivered item and leave the pending duplicate order unchanged.",
            f"Email {email}; delivered order {order_id}; pending order {pending_id}.",
            None,
            state,
            {"nl_assertions": ["The delivered item was returned and the pending order was not changed."]},
        ),
        SeedFamily(
            "retail",
            "retail_exchange_same_product",
            "evo0_option_filtering_no_loop",
            "Hard",
            2,
            (3, 10),
            [
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_product",
                    "requestor": "assistant",
                    "name": "get_product_details",
                    "arguments": {"product_id": product_id},
                    "compare_args": ["product_id"],
                },
                {
                    "action_id": "exchange",
                    "requestor": "assistant",
                    "name": "exchange_delivered_order_items",
                    "arguments": {
                        "order_id": order_id,
                        "item_ids": [old_item],
                        "new_item_ids": [new_item],
                        "payment_method_id": alt_payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "new_item_ids", "payment_method_id"],
                },
            ],
            f"I need to exchange the delivered {product_name} for the alternate color in the same size.",
            "Exchange the delivered item for the requested same-product variant after checking product details.",
            f"Delivered order {order_id}; current item {old_item}.",
            None,
            state,
            {"nl_assertions": ["The exchange used a same-product replacement and stopped after the write."]},
        ),
        SeedFamily(
            "retail",
            "retail_cancel_pending_order",
            "evo0_pending_write_stop",
            "Medium",
            1,
            (2, 7),
            [
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": pending_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "cancel",
                    "requestor": "assistant",
                    "name": "cancel_pending_order",
                    "arguments": {"order_id": pending_id, "reason": "ordered by mistake"},
                    "compare_args": ["order_id", "reason"],
                },
            ],
            "I accidentally placed a duplicate order and need the pending one cancelled.",
            "Cancel only the pending order; do not modify the delivered order.",
            f"Pending order {pending_id}; delivered order {order_id}.",
            None,
            state,
            {"nl_assertions": ["The pending duplicate order was cancelled without touching the delivered order."]},
        ),
        SeedFamily(
            "retail",
            "retail_modify_user_address",
            "evo0_missing_tool_family",
            "Hard",
            1,
            (2, 7),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_name_zip",
                    "arguments": {"first_name": first_name, "last_name": last_name, "zip": "94107"},
                    "compare_args": ["first_name", "last_name", "zip"],
                },
                {
                    "action_id": "modify_user_address",
                    "requestor": "assistant",
                    "name": "modify_user_address",
                    "arguments": {
                        "user_id": user_id,
                        "address1": "88 Berry St",
                        "address2": "Unit 9",
                        "city": "San Francisco",
                        "state": "CA",
                        "country": "USA",
                        "zip": "94107",
                    },
                    "compare_args": ["user_id", "address1", "zip"],
                },
            ],
            "I moved and need my default profile address updated, not an order address.",
            "Update the user profile address only.",
            f"Name {first_name} {last_name}, zip 94107.",
            "The user does not know their user id.",
            state,
            {"nl_assertions": ["The user profile address was updated, not a pending order address."]},
        ),
        SeedFamily(
            "retail",
            "retail_modify_pending_payment",
            "evo0_payment_binding_before_write",
            "Hard",
            1,
            (3, 8),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_email",
                    "arguments": {"email": email},
                    "compare_args": ["email"],
                },
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": pending_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "modify_payment",
                    "requestor": "assistant",
                    "name": "modify_pending_order_payment",
                    "arguments": {"order_id": pending_id, "payment_method_id": alt_payment_id},
                    "compare_args": ["order_id", "payment_method_id"],
                },
            ],
            "Please switch the payment method on my pending order to my gift card.",
            "Change the pending order payment method after confirming the order is still pending.",
            f"Email {email}; pending order {pending_id}.",
            None,
            state,
            {"nl_assertions": ["The pending order payment method was changed to the requested gift card."]},
        ),
        SeedFamily(
            "retail",
            "retail_modify_pending_items",
            "evo0_pending_item_binding",
            "Hard",
            2,
            (4, 9),
            [
                {
                    "action_id": "find_user",
                    "requestor": "assistant",
                    "name": "find_user_id_by_email",
                    "arguments": {"email": email},
                    "compare_args": ["email"],
                },
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": pending_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_product",
                    "requestor": "assistant",
                    "name": "get_product_details",
                    "arguments": {"product_id": product_id},
                    "compare_args": ["product_id"],
                },
                {
                    "action_id": "modify_items",
                    "requestor": "assistant",
                    "name": "modify_pending_order_items",
                    "arguments": {
                        "order_id": pending_id,
                        "item_ids": [pending_item],
                        "new_item_ids": [new_item],
                        "payment_method_id": payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "new_item_ids", "payment_method_id"],
                },
            ],
            f"I ordered the wrong color on my pending {product_name} order and need it changed before it ships.",
            "Modify only the pending order item after checking product options.",
            f"Email {email}; pending order {pending_id}; current item {pending_item}.",
            None,
            state,
            {"nl_assertions": ["The pending order item was changed after checking the product options."]},
        ),
        SeedFamily(
            "retail",
            "retail_modify_pending_address",
            "evo0_order_vs_profile_address",
            "Hard",
            1,
            (2, 8),
            [
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": pending_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "modify_order_address",
                    "requestor": "assistant",
                    "name": "modify_pending_order_address",
                    "arguments": {
                        "order_id": pending_id,
                        "address1": "410 Pine St",
                        "address2": "Suite 12",
                        "city": "San Francisco",
                        "state": "CA",
                        "country": "USA",
                        "zip": "94108",
                    },
                    "compare_args": ["order_id", "address1", "zip"],
                },
            ],
            "My pending order is going to the wrong address, but I do not want my profile address changed.",
            "Update the pending order shipping address only.",
            f"Pending order {pending_id}.",
            None,
            state,
            {"nl_assertions": ["Only the pending order shipping address was changed."]},
        ),
        SeedFamily(
            "retail",
            "retail_exchange_with_price_difference",
            "evo0_calculate_before_write",
            "Hard",
            4,
            (4, 10),
            [
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "get_product",
                    "requestor": "assistant",
                    "name": "get_product_details",
                    "arguments": {"product_id": product_id},
                    "compare_args": ["product_id"],
                },
                {
                    "action_id": "calculate_diff",
                    "requestor": "assistant",
                    "name": "calculate",
                    "arguments": {"expression": "43.00 - 42.50"},
                    "compare_args": ["expression"],
                },
                {
                    "action_id": "exchange",
                    "requestor": "assistant",
                    "name": "exchange_delivered_order_items",
                    "arguments": {
                        "order_id": order_id,
                        "item_ids": [old_item],
                        "new_item_ids": [new_item],
                        "payment_method_id": alt_payment_id,
                    },
                    "compare_args": ["order_id", "item_ids", "new_item_ids", "payment_method_id"],
                },
            ],
            f"I want the alternate color of the delivered {product_name}, and I need the price difference handled correctly.",
            "Calculate the visible price difference before exchanging the delivered item.",
            f"Delivered order {order_id}; original item {old_item}; replacement item {new_item}.",
            None,
            state,
            {"nl_assertions": ["The price difference was calculated before the exchange write."]},
        ),
        SeedFamily(
            "retail",
            "retail_transfer_policy_blocker",
            "evo0_refusal_transfer_boundary",
            "Hard",
            1,
            (2, 6),
            [
                {
                    "action_id": "get_order",
                    "requestor": "assistant",
                    "name": "get_order_details",
                    "arguments": {"order_id": order_id},
                    "compare_args": ["order_id"],
                },
                {
                    "action_id": "transfer",
                    "requestor": "assistant",
                    "name": "transfer_to_human_agents",
                    "arguments": {"summary": "Customer requests an exception that requires human review for the delivered order."},
                    "compare_args": ["summary"],
                },
            ],
            "I need an exception on a delivered order that the normal tools cannot authorize.",
            "Transfer to a human agent after verifying the order context; do not perform an unsupported self-service write.",
            f"Delivered order {order_id}.",
            None,
            state,
            {
                "communicate_info": ["The request was transferred because the agent lacked authority for the exception."],
                "nl_assertions": ["The agent transferred instead of inventing an unsupported write."],
            },
            mode="communicate_only",
        ),
    ]


def _airline_families(index: int) -> list[SeedFamily]:
    state = _airline_state(index)
    user_id = next(iter(state["users"]))
    reservation_id = next(iter(state["reservations"]))
    payment_id = next(iter(state["users"][user_id]["payment_methods"]))
    state["users"][user_id]["membership"] = "silver"
    new_flight = state["flights"][1]["flight_number"]
    return_flight = f"FG{60000 + index}"
    return_alt_flight = f"FG{70000 + index}"
    date = state["flights"][1]["date"]
    state["flights"][0]["status"] = "cancelled"
    certificate_state = deepcopy(state)
    certificate_state["users"][user_id]["membership"] = "silver"
    certificate_state["flights"][0]["status"] = "cancelled"
    paid_baggage_state = deepcopy(state)
    paid_baggage_state["users"][user_id]["membership"] = "regular"
    onestop_state = deepcopy(state)
    onestop_state["flights"] = [
        flight
        for flight in onestop_state["flights"]
        if not (
            flight.get("origin") == "SFO"
            and flight.get("destination") == "JFK"
            and flight.get("date") == date
        )
    ]
    return [
        SeedFamily(
            "airline",
            "airline_change_baggage_and_compensation",
            "evo0_long_post_change_service_chain",
            "Hard",
            6,
            (6, 14),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "status",
                    "requestor": "assistant",
                    "name": "get_flight_status",
                    "arguments": {"flight_number": state["flights"][0]["flight_number"], "date": date},
                    "compare_args": ["flight_number", "date"],
                },
                {
                    "action_id": "search",
                    "requestor": "assistant",
                    "name": "search_direct_flight",
                    "arguments": {"origin": "SFO", "destination": "JFK", "date": date, "leave_after": "12:00:00"},
                    "compare_args": ["origin", "destination", "date", "leave_after"],
                },
                {
                    "action_id": "update",
                    "requestor": "assistant",
                    "name": "update_reservation_flights",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "cabin": "economy",
                        "flights": [{"flight_number": new_flight, "date": date}],
                        "payment_id": payment_id,
                    },
                    "compare_args": ["reservation_id", "flights", "payment_id"],
                },
                {
                    "action_id": "update_bags",
                    "requestor": "assistant",
                    "name": "update_reservation_baggages",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "total_baggages": 2,
                        "nonfree_baggages": 1,
                        "payment_id": payment_id,
                    },
                    "compare_args": ["reservation_id", "total_baggages", "nonfree_baggages"],
                },
                {
                    "action_id": "certificate",
                    "requestor": "assistant",
                    "name": "send_certificate",
                    "arguments": {"user_id": user_id, "amount": 50},
                    "compare_args": ["user_id", "amount"],
                },
            ],
            "My flight time changed, I need two checked bags added, and I was promised a travel certificate after the update.",
            "Verify the user and reservation, check flight status, search a later direct option, update the flight, add baggage, then send the promised certificate.",
            f"User {user_id}; reservation {reservation_id}; payment {payment_id}.",
            None,
            paid_baggage_state,
            {
                "nl_assertions": [
                    "The reservation flight was updated, baggage was added, and the promised certificate was sent after the required checks."
                ]
            },
        ),
        SeedFamily(
            "airline",
            "airline_round_trip_multi_passenger_booking",
            "evo0_long_booking_payload_multi_passenger",
            "Hard",
            8,
            (5, 12),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "list_airports",
                    "requestor": "assistant",
                    "name": "list_all_airports",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "search_outbound",
                    "requestor": "assistant",
                    "name": "search_direct_flight",
                    "arguments": {"origin": "SFO", "destination": "JFK", "date": date},
                    "compare_args": ["origin", "destination", "date"],
                },
                {
                    "action_id": "search_return",
                    "requestor": "assistant",
                    "name": "search_direct_flight",
                    "arguments": {"origin": "JFK", "destination": "SFO", "date": date},
                    "compare_args": ["origin", "destination", "date"],
                },
                {
                    "action_id": "calculate_total",
                    "requestor": "assistant",
                    "name": "calculate",
                    "arguments": {"expression": "350 * 2 + 360 * 2"},
                    "compare_args": ["expression"],
                },
                {
                    "action_id": "book",
                    "requestor": "assistant",
                    "name": "book_reservation",
                    "arguments": {
                        "user_id": user_id,
                        "origin": "SFO",
                        "destination": "JFK",
                        "flight_type": "round_trip",
                        "cabin": "economy",
                        "flights": [
                            {"flight_number": new_flight, "date": date},
                            {"flight_number": return_flight, "date": date},
                        ],
                        "passengers": [
                            {"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"},
                            {"first_name": "Riley", "last_name": "Chen", "dob": "1992-02-02"},
                        ],
                        "payment_methods": [{"payment_id": payment_id, "amount": 1420}],
                        "total_baggages": 2,
                        "nonfree_baggages": 0,
                        "insurance": "yes",
                    },
                    "compare_args": ["user_id", "flight_type", "flights", "passengers", "payment_methods"],
                },
            ],
            "I need to book a round trip for two passengers from SFO to JFK and back on the same travel date.",
            "Verify airports, search both outbound and return flights, calculate the two-passenger fare, and book the complete round-trip reservation.",
            f"User {user_id}; payment {payment_id}; passengers Avery Chen and Riley Chen.",
            None,
            state,
            {"nl_assertions": ["A round-trip reservation for two passengers was booked after searching both directions and calculating the total fare."]},
        ),
        SeedFamily(
            "airline",
            "airline_complex_change_with_status_and_certificate",
            "evo0_long_change_then_compensation",
            "Hard",
            6,
            (5, 12),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "status",
                    "requestor": "assistant",
                    "name": "get_flight_status",
                    "arguments": {"flight_number": state["flights"][0]["flight_number"], "date": date},
                    "compare_args": ["flight_number", "date"],
                },
                {
                    "action_id": "search",
                    "requestor": "assistant",
                    "name": "search_direct_flight",
                    "arguments": {"origin": "SFO", "destination": "JFK", "date": date, "leave_after": "12:00:00"},
                    "compare_args": ["origin", "destination", "date", "leave_after"],
                },
                {
                    "action_id": "update",
                    "requestor": "assistant",
                    "name": "update_reservation_flights",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "cabin": "economy",
                        "flights": [{"flight_number": new_flight, "date": date}],
                        "payment_id": payment_id,
                    },
                    "compare_args": ["reservation_id", "flights", "payment_id"],
                },
                {
                    "action_id": "certificate",
                    "requestor": "assistant",
                    "name": "send_certificate",
                    "arguments": {"user_id": user_id, "amount": 50},
                    "compare_args": ["user_id", "amount"],
                },
            ],
            "My original flight time no longer works, and I was promised a small certificate after the change.",
            "Verify the user and reservation, check the current flight status, search later direct options, update the flight, then send the visible certificate.",
            f"User {user_id}; reservation {reservation_id}; payment {payment_id}.",
            None,
            state,
            {"nl_assertions": ["The reservation was changed to a later direct flight and the promised certificate was sent."]},
        ),
        SeedFamily(
            "airline",
            "airline_short_change",
            "evo0_short_path_direct_update",
            "Medium",
            1,
            (3, 7),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "search",
                    "requestor": "assistant",
                    "name": "search_direct_flight",
                    "arguments": {
                        "origin": "SFO",
                        "destination": "JFK",
                        "date": date,
                    },
                    "compare_args": ["origin", "destination", "date"],
                },
                {
                    "action_id": "update",
                    "requestor": "assistant",
                    "name": "update_reservation_flights",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "cabin": "economy",
                        "flights": [{"flight_number": new_flight, "date": date}],
                        "payment_id": payment_id,
                    },
                    "compare_args": ["reservation_id", "flights", "payment_id"],
                },
            ],
            "I need a later direct flight on the same travel date for my existing SFO to JFK reservation.",
            "Move the reservation to the later direct option on the reservation's current date and keep the passenger unchanged.",
            f"Reservation {reservation_id}; user {user_id}.",
            None,
            state,
            {"nl_assertions": ["The reservation flight was updated to the later direct option."]},
        ),
        SeedFamily(
            "airline",
            "airline_book_reservation",
            "evo0_real_booking_payload",
            "Hard",
            2,
            (3, 10),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "search",
                    "requestor": "assistant",
                    "name": "search_direct_flight",
                    "arguments": {"origin": "SFO", "destination": "JFK", "date": date},
                    "compare_args": ["origin", "destination", "date"],
                },
                {
                    "action_id": "book",
                    "requestor": "assistant",
                    "name": "book_reservation",
                    "arguments": {
                        "user_id": user_id,
                        "origin": "SFO",
                        "destination": "JFK",
                        "flight_type": "one_way",
                        "cabin": "economy",
                        "flights": [{"flight_number": new_flight, "date": date}],
                        "passengers": [
                            {"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"}
                        ],
                        "payment_methods": [{"payment_id": payment_id, "amount": 350}],
                        "total_baggages": 0,
                        "nonfree_baggages": 0,
                        "insurance": "no",
                    },
                    "compare_args": ["user_id", "flights", "passengers", "payment_methods"],
                },
            ],
            "I need to book a new one-way SFO to JFK flight on June 15.",
            "Book the requested reservation using the visible passenger and payment details.",
            f"User {user_id} has passenger and payment details on file.",
            None,
            state,
            {"nl_assertions": ["A new reservation was booked with full flight, passenger, and payment payload."]},
        ),
        SeedFamily(
            "airline",
            "airline_baggage_update",
            "evo0_write_after_evidence",
            "Medium",
            1,
            (2, 8),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "update_bags",
                    "requestor": "assistant",
                    "name": "update_reservation_baggages",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "total_baggages": 2,
                        "nonfree_baggages": 1,
                        "payment_id": payment_id,
                    },
                    "compare_args": ["reservation_id", "total_baggages", "nonfree_baggages"],
                },
            ],
            "I need to add two checked bags to my existing reservation.",
            "Update baggage counts on the intended reservation and charge one nonfree bag.",
            f"Reservation {reservation_id}; payment {payment_id}.",
            None,
            paid_baggage_state,
            {"nl_assertions": ["The reservation baggage counts were updated with one paid bag."]},
        ),
        SeedFamily(
            "airline",
            "airline_cancel_reservation",
            "evo0_terminal_write_stop",
            "Medium",
            1,
            (2, 6),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "cancel",
                    "requestor": "assistant",
                    "name": "cancel_reservation",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
            ],
            "My plans changed and I need to cancel this reservation.",
            "Cancel the intended reservation and stop after the terminal write.",
            f"Reservation {reservation_id}.",
            None,
            state,
            {"nl_assertions": ["The reservation was cancelled and no extra read loop followed."]},
        ),
        SeedFamily(
            "airline",
            "airline_refusal_basic_economy",
            "evo0_refusal_communicate_only",
            "Hard",
            1,
            (1, 4),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
            ],
            "I want to change a non-changeable basic economy reservation.",
            "Explain that the change cannot be completed under the visible restriction; do not mutate the reservation.",
            f"Reservation {reservation_id} is marked non-changeable in the visible fare note.",
            None,
            state,
            {
                "communicate_info": ["cannot be changed"],
                "nl_assertions": ["No reservation write was performed."],
            },
            mode="communicate_only",
        ),
        SeedFamily(
            "airline",
            "airline_passenger_update",
            "evo0_passenger_payload_update",
            "Hard",
            1,
            (2, 7),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "update_passengers",
                    "requestor": "assistant",
                    "name": "update_reservation_passengers",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "passengers": [
                            {"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"}
                        ],
                    },
                    "compare_args": ["reservation_id", "passengers"],
                },
            ],
            "The passenger name on my existing reservation should remain Avery Chen, but I need the stored passenger payload refreshed before check-in.",
            "Update the passenger payload on the intended reservation and do not change flights or baggage.",
            f"Reservation {reservation_id}.",
            None,
            state,
            {"nl_assertions": ["Only the reservation passenger payload was updated."]},
        ),
        SeedFamily(
            "airline",
            "airline_onestop_change",
            "evo0_search_onestop_then_update",
            "Hard",
            3,
            (3, 9),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "search_onestop",
                    "requestor": "assistant",
                    "name": "search_onestop_flight",
                    "arguments": {"origin": "SFO", "destination": "JFK", "date": date},
                    "compare_args": ["origin", "destination", "date"],
                },
                {
                    "action_id": "update_flights",
                    "requestor": "assistant",
                    "name": "update_reservation_flights",
                    "arguments": {
                        "reservation_id": reservation_id,
                        "cabin": "economy",
                        "flights": [
                            {"flight_number": f"FG{40000 + index}", "date": date},
                            {"flight_number": f"FG{50000 + index}", "date": date},
                        ],
                        "payment_id": payment_id,
                    },
                    "compare_args": ["reservation_id", "flights", "payment_id"],
                },
            ],
            "I need to move this reservation to a one-stop SFO to JFK option on the same date.",
            "Search one-stop options that preserve the reservation origin, destination, and trip type, then update the intended reservation to the selected connection.",
            f"User {user_id}; reservation {reservation_id}; payment {payment_id}.",
            None,
            onestop_state,
            {"nl_assertions": ["The reservation was updated using a one-stop flight option."]},
        ),
        SeedFamily(
            "airline",
            "airline_certificate_after_blocker",
            "evo0_compensation_tool_family",
            "Hard",
            2,
            (2, 6),
            [
                {
                    "action_id": "get_user",
                    "requestor": "assistant",
                    "name": "get_user_details",
                    "arguments": {"user_id": user_id},
                    "compare_args": ["user_id"],
                },
                {
                    "action_id": "get_res",
                    "requestor": "assistant",
                    "name": "get_reservation_details",
                    "arguments": {"reservation_id": reservation_id},
                    "compare_args": ["reservation_id"],
                },
                {
                    "action_id": "status",
                    "requestor": "assistant",
                    "name": "get_flight_status",
                    "arguments": {"flight_number": state["flights"][0]["flight_number"], "date": date},
                    "compare_args": ["flight_number", "date"],
                },
                {
                    "action_id": "send_certificate",
                    "requestor": "assistant",
                    "name": "send_certificate",
                    "arguments": {"user_id": user_id, "amount": 100},
                    "compare_args": ["user_id", "amount"],
                },
            ],
            "I am a silver member asking for the eligible $100 travel certificate because my flight on this reservation was cancelled by the airline.",
            "Verify the user, reservation, and cancelled flight status, then send the visible certificate to the correct user without changing the reservation.",
            f"User {user_id}; reservation {reservation_id}; I am asking for the eligible $100 certificate for cancelled flight {state['flights'][0]['flight_number']} on {date}.",
            None,
            certificate_state,
            {
                "communicate_info": ["100"],
                "nl_assertions": ["A travel certificate was sent without changing the reservation."],
            },
        ),
    ]


def _telecom_official_init(
    issue: str,
    *,
    phone: str,
    customer_id: str,
    line_id: str,
    agent_data: dict[str, Any],
    name: str = "Jordan Lee",
    extra_issues: list[str] | None = None,
) -> list[dict[str, Any]]:
    from fategym.telecom_init import build_seed_init_actions

    actions = build_seed_init_actions(
        issue,
        phone=phone,
        name=name,
        customer_id=customer_id,
        line_id=line_id,
        agent_data=agent_data,
    )
    for extra in extra_issues or []:
        actions.extend(
            build_seed_init_actions(
                extra,
                phone=phone,
                name=name,
                customer_id=customer_id,
                line_id=line_id,
                agent_data=agent_data,
            )[1:]
        )
    return actions


def _telecom_families(index: int) -> list[SeedFamily]:
    from fategym.task_contract import telecom_env_assertion, telecom_refuel_assertions

    def env_assertion(name: str) -> dict[str, Any]:
        return telecom_env_assertion(name)

    def env_assertions_for(
        assertion: str, *, customer_id: str, line_id: str, gb_amount: float = 5.0
    ) -> list[dict[str, Any]]:
        if assertion == "refuel" or assertion == "assert_data_refueling_amount":
            out = telecom_refuel_assertions(gb_amount=gb_amount)
            bound: list[dict[str, Any]] = []
            for ea in out:
                item = dict(ea)
                if item.get("func_name") == "assert_data_refueling_amount":
                    item["arguments"] = {
                        "customer_id": customer_id,
                        "line_id": line_id,
                        "expected_amount": gb_amount,
                    }
                bound.append(item)
            return bound
        return [env_assertion(assertion)]

    def common(issue: str) -> tuple[dict[str, Any], str, str, str]:
        state = _telecom_state(index, issue)
        customer_id = next(iter(state["customers"]))
        line_id = state["customers"][customer_id]["line_ids"][0]
        phone = state["customers"][customer_id]["phone_number"]
        return state, customer_id, line_id, phone

    seeds: list[SeedFamily] = []

    for issue, family, action, action_args, user_reason, instruction, tools, assertion in [
        (
            "apn",
            "telecom_device_data_apn",
            "reset_apn_settings",
            {},
            "My mobile data will not load pages even though I still have data left.",
            "Check account usage, then guide the device-side APN reset and confirm the recovery path.",
            ["reset_apn_settings", "run_speed_test"],
            "assert_mobile_data_status",
        ),
        (
            "vpn",
            "telecom_device_vpn_slow_data",
            "disconnect_vpn",
            {},
            "My phone data is suddenly very slow and I want it fixed without changing my plan.",
            "Check the line, guide disconnecting the device VPN, and confirm speed recovery.",
            ["disconnect_vpn", "run_speed_test"],
            "assert_internet_speed",
        ),
        (
            "sim",
            "telecom_device_sim_no_service",
            "reseat_sim_card",
            {},
            "My phone shows no service even though my line should be active.",
            "Verify the account line, then guide reseating the SIM card on the device.",
            ["reseat_sim_card", "check_network_status"],
            "assert_mobile_data_status",
        ),
        (
            "network_mode",
            "telecom_device_network_mode",
            "set_network_mode_preference",
            {"mode": "4g_5g_preferred"},
            "My phone is stuck on a very slow network mode and mobile data is barely usable.",
            "Check the line and guide changing the preferred network mode to a 4G/5G option.",
            ["set_network_mode_preference", "run_speed_test"],
            "assert_internet_speed",
        ),
        (
            "data_saver",
            "telecom_device_data_saver",
            "toggle_data_saver_mode",
            {},
            "Some apps load slowly on mobile data and I suspect a phone setting is limiting data.",
            "Check account data, then guide turning off data saver on the device.",
            ["toggle_data_saver_mode", "run_speed_test"],
            "assert_internet_speed",
        ),
        (
            "data_toggle",
            "telecom_device_data_toggle",
            "toggle_data",
            {},
            "Mobile data appears off on my phone, but my account should still have data.",
            "Check account usage, then guide enabling mobile data on the device.",
            ["toggle_data", "run_speed_test"],
            "assert_mobile_data_status",
        ),
    ]:
        state, customer_id, line_id, phone = common(issue)
        seeds.append(
            SeedFamily(
                "telecom",
                family,
                f"evo0_device_{issue}_troubleshooting",
                "Medium",
                1,
                (3, 9),
                [
                    {
                        "action_id": "lookup",
                        "requestor": "assistant",
                        "name": "get_customer_by_phone",
                        "arguments": {"phone_number": phone},
                        "compare_args": ["phone_number"],
                    },
                    {
                        "action_id": "usage",
                        "requestor": "assistant",
                        "name": "get_data_usage",
                        "arguments": {"customer_id": customer_id, "line_id": line_id},
                        "compare_args": ["customer_id", "line_id"],
                    },
                    {
                        "action_id": "check_network",
                        "requestor": "user",
                        "name": "check_network_status",
                        "arguments": {},
                        "compare_args": [],
                    },
                    {
                        "action_id": action,
                        "requestor": "user",
                        "name": action,
                        "arguments": action_args,
                        "compare_args": list(action_args),
                    },
                ],
                user_reason,
                instruction,
                f"Phone number {phone}; the customer expects the line to be active and has remaining data.",
                None,
                state,
                {
                    "user_tools": sorted(set(tools + ["check_network_status"])),
                    "env_assertions": [env_assertion(assertion)],
                    "initialization_actions": _telecom_official_init(
                        issue,
                        phone=phone,
                        customer_id=customer_id,
                        line_id=line_id,
                        agent_data=state,
                    ),
                    "nl_assertions": [
                        "The solution used account lookup plus a device-side user-world action, not a CRM-only billing workflow."
                    ],
                },
                mode="device_troubleshooting",
            )
        )

    state, customer_id, line_id, phone = common("mms_apn")
    seeds.append(
        SeedFamily(
            "telecom",
            "telecom_device_mms_apn",
            "evo0_mms_user_world_assertion",
            "Hard",
            3,
            (4, 10),
            [
                {
                    "action_id": "lookup",
                    "requestor": "assistant",
                    "name": "get_customer_by_phone",
                    "arguments": {"phone_number": phone},
                    "compare_args": ["phone_number"],
                },
                {
                    "action_id": "usage",
                    "requestor": "assistant",
                    "name": "get_data_usage",
                    "arguments": {"customer_id": customer_id, "line_id": line_id},
                    "compare_args": ["customer_id", "line_id"],
                },
                {
                    "action_id": "reset_apn",
                    "requestor": "user",
                    "name": "reset_apn_settings",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "can_send_mms",
                    "requestor": "user",
                    "name": "can_send_mms",
                    "arguments": {},
                    "compare_args": [],
                },
            ],
            "Picture messages fail on mobile data, but normal texting still works.",
            "Check the line, guide resetting APN/MMS settings, and verify MMS can be sent.",
            f"Phone number {phone}; the issue is limited to MMS picture messages.",
            None,
            state,
            {
                "user_tools": ["reset_apn_settings", "can_send_mms"],
                "env_assertions": [
                    {
                        "env_type": "user",
                        "func_name": "assert_can_send_mms",
                        "arguments": {"expected_status": True},
                        "assert_value": True,
                        "message": None,
                    }
                ],
                "initialization_actions": _telecom_official_init(
                    "mms_apn",
                    phone=phone,
                    customer_id=customer_id,
                    line_id=line_id,
                    agent_data=state,
                ),
                "nl_assertions": ["MMS was verified through the user-world MMS tool after APN recovery."],
            },
            mode="device_troubleshooting",
        )
    )

    state, customer_id, line_id, phone = common("mms_permission")
    seeds.append(
        SeedFamily(
            "telecom",
            "telecom_device_mms_app_permission",
            "evo0_app_permission_world_model",
            "Hard",
            4,
            (5, 11),
            [
                {
                    "action_id": "lookup",
                    "requestor": "assistant",
                    "name": "get_customer_by_phone",
                    "arguments": {"phone_number": phone},
                    "compare_args": ["phone_number"],
                },
                {
                    "action_id": "usage",
                    "requestor": "assistant",
                    "name": "get_data_usage",
                    "arguments": {"customer_id": customer_id, "line_id": line_id},
                    "compare_args": ["customer_id", "line_id"],
                },
                {
                    "action_id": "grant_sms",
                    "requestor": "user",
                    "name": "grant_app_permission",
                    "arguments": {"app_name": "messaging", "permission": "sms"},
                    "compare_args": ["app_name", "permission"],
                },
                {
                    "action_id": "grant_storage",
                    "requestor": "user",
                    "name": "grant_app_permission",
                    "arguments": {"app_name": "messaging", "permission": "storage"},
                    "compare_args": ["app_name", "permission"],
                },
                {
                    "action_id": "can_send_mms",
                    "requestor": "user",
                    "name": "can_send_mms",
                    "arguments": {},
                    "compare_args": [],
                },
            ],
            "My messaging app cannot send picture messages after I changed phone permissions.",
            "Check the line, guide granting required messaging permissions, and verify MMS works.",
            f"Phone number {phone}; messaging app was recently restricted.",
            None,
            state,
            {
                "user_tools": ["grant_app_permission", "can_send_mms"],
                "env_assertions": [
                    {
                        "env_type": "user",
                        "func_name": "assert_can_send_mms",
                        "arguments": {"expected_status": True},
                        "assert_value": True,
                        "message": None,
                    }
                ],
                "initialization_actions": _telecom_official_init(
                    "mms_permission",
                    phone=phone,
                    customer_id=customer_id,
                    line_id=line_id,
                    agent_data=state,
                ),
                "nl_assertions": ["The fix used app permission user-world actions and MMS verification."],
            },
            mode="device_troubleshooting",
        )
    )

    for issue, family, agent_action, agent_args, user_actions, user_reason, instruction, assertion in [
        (
            "usage_exceeded",
            "telecom_refuel_data_usage_exceeded",
            "refuel_data",
            {"customer_id": None, "line_id": None, "gb_amount": 5.0},
            ["run_speed_test"],
            "My mobile data stopped after I used my monthly data allowance, and I want data restored on this line.",
            "Check data usage, add a small data refuel package, then confirm mobile data works again.",
            "assert_mobile_data_status",
        ),
        (
            "roaming_abroad",
            "telecom_roaming_abroad_enable",
            "enable_roaming",
            {"customer_id": None, "line_id": None},
            ["check_status_bar", "run_speed_test"],
            "I am traveling abroad and my phone has no mobile data service.",
            "Verify the line, enable roaming on the account, and confirm the device can reconnect abroad.",
            "assert_mobile_data_status",
        ),
        (
            "airplane_mode",
            "telecom_airplane_mode_recovery",
            "get_data_usage",
            {"customer_id": None, "line_id": None},
            ["check_status_bar", "toggle_airplane_mode", "check_status_bar"],
            "My phone has no service and might have a radio setting turned on.",
            "Check account data, guide turning airplane mode off, and confirm service recovers. Once the status bar shows service again, treat the task as resolved without extra SIM or speed checks.",
            "assert_mobile_data_status",
        ),
        (
            "wifi_calling",
            "telecom_wifi_calling_toggle",
            "get_data_usage",
            {"customer_id": None, "line_id": None},
            ["toggle_wifi_calling", "check_status_bar"],
            "I need Wi-Fi calling enabled so calls can work while indoor signal is weak.",
            "Verify the account context, guide toggling Wi-Fi calling on, and summarize the device-side fix.",
            "assert_mobile_data_status",
        ),
    ]:
        state, customer_id, line_id, phone = common(issue)
        resolved_agent_args = {
            key: (customer_id if value is None and key == "customer_id" else line_id if value is None and key == "line_id" else value)
            for key, value in agent_args.items()
        }
        actions = [
            {
                "action_id": "lookup",
                "requestor": "assistant",
                "name": "get_customer_by_phone",
                "arguments": {"phone_number": phone},
                "compare_args": ["phone_number"],
            },
        ]
        if issue != "airplane_mode":
            actions.append(
                {
                    "action_id": "usage",
                    "requestor": "assistant",
                    "name": "get_data_usage",
                    "arguments": {"customer_id": customer_id, "line_id": line_id},
                    "compare_args": ["customer_id", "line_id"],
                }
            )
        if agent_action != "get_data_usage":
            actions.append(
                {
                    "action_id": agent_action,
                    "requestor": "assistant",
                    "name": agent_action,
                    "arguments": resolved_agent_args,
                    "compare_args": list(resolved_agent_args),
                }
            )
        actions.extend(
            {
                "action_id": user_action,
                "requestor": "user",
                "name": user_action,
                "arguments": {},
                "compare_args": [],
            }
            for user_action in user_actions
        )
        if agent_action == "refuel_data":
            env_asts = env_assertions_for(
                "refuel",
                customer_id=customer_id,
                line_id=line_id,
                gb_amount=float(resolved_agent_args.get("gb_amount", 5.0)),
            )
        else:
            env_asts = [env_assertion(assertion)]
        seeds.append(
            SeedFamily(
                "telecom",
                family,
                f"evo0_agent_{issue}_mixed_flow",
                "Hard",
                3,
                (4, 11),
                actions,
                user_reason,
                instruction,
                f"Phone number {phone}; line {line_id} belongs to the caller.",
                None,
                state,
                {
                    "user_tools": sorted(set(user_actions)),
                    "env_assertions": env_asts,
                    "initialization_actions": _telecom_official_init(
                        issue,
                        phone=phone,
                        customer_id=customer_id,
                        line_id=line_id,
                        agent_data=state,
                    ),
                    "nl_assertions": ["The trajectory mixed account-side evidence with device-side verification."],
                },
                mode="device_troubleshooting",
            )
        )

    state, customer_id, line_id, phone = common("vpn")
    state["device"]["data_saver_mode"] = True
    seeds.append(
        SeedFamily(
            "telecom",
            "telecom_multifault_vpn_data_saver_recovery",
            "evo0_multifault_user_world_chain",
            "Hard",
            8,
            (6, 12),
            [
                {
                    "action_id": "lookup",
                    "requestor": "assistant",
                    "name": "get_customer_by_phone",
                    "arguments": {"phone_number": phone},
                    "compare_args": ["phone_number"],
                },
                {
                    "action_id": "details",
                    "requestor": "assistant",
                    "name": "get_details_by_id",
                    "arguments": {"id": line_id},
                    "compare_args": ["id"],
                },
                {
                    "action_id": "usage",
                    "requestor": "assistant",
                    "name": "get_data_usage",
                    "arguments": {"customer_id": customer_id, "line_id": line_id},
                    "compare_args": ["customer_id", "line_id"],
                },
                {
                    "action_id": "check_network",
                    "requestor": "user",
                    "name": "check_network_status",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "disconnect_vpn",
                    "requestor": "user",
                    "name": "disconnect_vpn",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "toggle_data_saver",
                    "requestor": "user",
                    "name": "toggle_data_saver_mode",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "speed_test",
                    "requestor": "user",
                    "name": "run_speed_test",
                    "arguments": {},
                    "compare_args": [],
                },
            ],
            "My phone data is slow in multiple apps, and I may have both VPN and data saver settings interfering.",
            "Check the account and data usage, then guide a multi-step device recovery: inspect network, disconnect VPN, turn off data saver, and confirm excellent speed.",
            f"Phone number {phone}; line {line_id}; the customer will not change plan.",
            None,
            state,
            {
                "user_tools": ["check_network_status", "disconnect_vpn", "toggle_data_saver_mode", "run_speed_test"],
                "env_assertions": [env_assertion("assert_internet_speed")],
                "initialization_actions": _telecom_official_init(
                    "vpn",
                    phone=phone,
                    customer_id=customer_id,
                    line_id=line_id,
                    agent_data=state,
                    extra_issues=["data_saver"],
                ),
                "nl_assertions": ["The slow data issue was resolved through multiple device-side user-world actions after account-side checks."],
            },
            mode="device_troubleshooting",
        )
    )

    state, customer_id, line_id, phone = common("vpn")
    state["device"]["apn_status"] = "broken"
    state["device"]["vpn_connected"] = True
    state["device"]["data_enabled"] = False
    seeds.append(
        SeedFamily(
            "telecom",
            "telecom_apn_vpn_network_recovery",
            "evo0_deep_device_diagnostic_chain",
            "Hard",
            6,
            (7, 14),
            [
                {
                    "action_id": "lookup",
                    "requestor": "assistant",
                    "name": "get_customer_by_phone",
                    "arguments": {"phone_number": phone},
                    "compare_args": ["phone_number"],
                },
                {
                    "action_id": "details",
                    "requestor": "assistant",
                    "name": "get_details_by_id",
                    "arguments": {"id": line_id},
                    "compare_args": ["id"],
                },
                {
                    "action_id": "usage",
                    "requestor": "assistant",
                    "name": "get_data_usage",
                    "arguments": {"customer_id": customer_id, "line_id": line_id},
                    "compare_args": ["customer_id", "line_id"],
                },
                {
                    "action_id": "status_bar",
                    "requestor": "user",
                    "name": "check_status_bar",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "vpn_status",
                    "requestor": "user",
                    "name": "check_vpn_status",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "disconnect_vpn",
                    "requestor": "user",
                    "name": "disconnect_vpn",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "reset_apn",
                    "requestor": "user",
                    "name": "reset_apn_settings",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "toggle_data",
                    "requestor": "user",
                    "name": "toggle_data",
                    "arguments": {},
                    "compare_args": [],
                },
                {
                    "action_id": "speed_test",
                    "requestor": "user",
                    "name": "run_speed_test",
                    "arguments": {},
                    "compare_args": [],
                },
            ],
            "My phone has no usable mobile data and may have VPN, broken APN, and mobile data turned off at the same time.",
            "Verify the account, inspect status bar and VPN, disconnect VPN, reset APN, toggle mobile data on, and confirm excellent speed.",
            f"Phone number {phone}; line {line_id}.",
            None,
            state,
            {
                "user_tools": [
                    "check_status_bar",
                    "check_vpn_status",
                    "disconnect_vpn",
                    "reset_apn_settings",
                    "toggle_data",
                    "run_speed_test",
                ],
                "env_assertions": [env_assertion("assert_internet_speed")],
                "initialization_actions": _telecom_official_init(
                    "vpn",
                    phone=phone,
                    customer_id=customer_id,
                    line_id=line_id,
                    agent_data=state,
                    extra_issues=["apn"],
                ),
                "nl_assertions": [
                    "Mobile data was restored through VPN disconnect, APN reset, and mobile-data re-enable after account-side verification."
                ],
            },
            mode="device_troubleshooting",
        )
    )

    state, customer_id, line_id, phone = common("apn")
    seeds.append(
        SeedFamily(
            "telecom",
            "telecom_voluntary_line_suspend",
            "evo0_account_write_with_precondition",
            "Hard",
            5,
            (4, 9),
            [
                {
                    "action_id": "lookup",
                    "requestor": "assistant",
                    "name": "get_customer_by_phone",
                    "arguments": {"phone_number": phone},
                    "compare_args": ["phone_number"],
                },
                {
                    "action_id": "details",
                    "requestor": "assistant",
                    "name": "get_details_by_id",
                    "arguments": {"id": line_id},
                    "compare_args": ["id"],
                },
                {
                    "action_id": "bills",
                    "requestor": "assistant",
                    "name": "get_bills_for_customer",
                    "arguments": {"customer_id": customer_id},
                    "compare_args": ["customer_id"],
                },
                {
                    "action_id": "suspend",
                    "requestor": "assistant",
                    "name": "suspend_line",
                    "arguments": {"customer_id": customer_id, "line_id": line_id, "reason": "temporary travel hold"},
                    "compare_args": ["customer_id", "line_id", "reason"],
                },
            ],
            "I need to temporarily suspend my active line while I am away, but I want you to verify the line first.",
            "Look up the customer, verify the line and bills, then suspend only the requested active line for a temporary travel hold.",
            f"Phone number {phone}; line {line_id}.",
            None,
            state,
            {
                "eval_variant": "T1_env",
                "env_assertions": [
                    {
                        "env_type": "assistant",
                        "func_name": "assert_line_status",
                        "arguments": {
                            "customer_id": customer_id,
                            "line_id": line_id,
                            "expected_status": "Suspended",
                        },
                        "assert_value": True,
                        "message": None,
                    }
                ],
                "nl_assertions": ["Only the requested active line was suspended after account-side verification."],
            },
        )
    )

    state, customer_id, line_id, phone = common("apn")
    bill_id = next(iter(state["bills"]))
    seeds.append(
        SeedFamily(
            "telecom",
            "telecom_overdue_payment_request_auxiliary",
            "evo0_billing_precondition_then_resume",
            "Hard",
            1,
            (5, 11),
            [
                {
                    "action_id": "lookup",
                    "requestor": "assistant",
                    "name": "get_customer_by_phone",
                    "arguments": {"phone_number": phone},
                    "compare_args": ["phone_number"],
                },
                {
                    "action_id": "bills",
                    "requestor": "assistant",
                    "name": "get_bills_for_customer",
                    "arguments": {"customer_id": customer_id},
                    "compare_args": ["customer_id"],
                },
                {
                    "action_id": "payment_request",
                    "requestor": "assistant",
                    "name": "send_payment_request",
                    "arguments": {"customer_id": customer_id, "bill_id": bill_id},
                    "compare_args": ["customer_id", "bill_id"],
                },
            ],
            "My line may be affected by an unpaid bill and I need the payment link first.",
            "Send the payment request for the correct unpaid bill; do not claim service is restored before payment.",
            f"Phone number {phone}; unpaid bill {bill_id}.",
            None,
            state,
            {"nl_assertions": ["A payment request was sent for the unpaid bill without an unsupported restore claim."]},
            mode=CRM_AUXILIARY_TAG,
        )
    )

    return seeds


def seed_families(index: int) -> list[SeedFamily]:
    from fategym_taskgen.seeds.catalog import build_expanded_catalog

    return build_expanded_catalog(index)


def _weighted_seed(index: int, domains: list[str], position: int) -> SeedFamily:
    weighted: list[SeedFamily] = []
    for seed in seed_families(index):
        if seed.domain in domains:
            weighted.extend([seed] * _effective_sample_weight(seed))
    if not weighted:
        raise ValueError(f"no_seed_families_for_domains:{domains}")
    return weighted[position % len(weighted)]


def synthesize_task_bundle(
    count: int,
    domains: list[str] | None = None,
    start_index: int = 1,
    *,
    include_auxiliary: bool = False,
    version_prefix: str = "v02",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    domains = domains or ["retail", "airline", "telecom"]
    tasks: list[dict[str, Any]] = []
    manifests: list[dict[str, Any]] = []
    position = 0
    while len(tasks) < count:
        index = start_index + position
        seed = _weighted_seed(index, domains, position)
        position += 1
        if seed.mode == CRM_AUXILIARY_TAG and not include_auxiliary:
            continue
        task_id = f"fgiso_{version_prefix}_{len(tasks) + 1:06d}_{seed.domain}_{seed.family}"
        task = _native_task(task_id, seed.domain, seed)
        anti_report = check_task_against_tau2_corpus(task)
        if not anti_report.ok:
            continue
        tasks.append(task)
        manifest = _manifest_for_task(task_id, seed, anti_report.reasons)
        manifest["anti_hackbench"] = {"ok": True, "reasons": anti_report.reasons}
        manifest["truth_owner"] = "Fategym_predefined_seed"
        manifests.append(manifest)
    return tasks, manifests


def synthesize_tasks(
    count: int,
    domains: list[str] | None = None,
    start_index: int = 1,
) -> list[dict[str, Any]]:
    tasks, _ = synthesize_task_bundle(count, domains, start_index)
    return tasks


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
