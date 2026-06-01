"""Programmatic true seeds: +38 retail, +39 airline, +35 telecom (unique tool chains)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from fategym.task_contract import telecom_env_assertion, telecom_refuel_assertions
from fategym_taskgen.seeds.seed_builder import action, attach_eval_variant
from fategym_taskgen.synthesize import (
    SeedFamily,
    _airline_state,
    _retail_state,
    _telecom_official_init,
    _telecom_state,
)


def _retail_ctx(index: int) -> dict[str, Any]:
    state = _retail_state(index)
    user_id = next(iter(state["users"]))
    order_id, pending_id = list(state["orders"])
    product_id = next(iter(state["products"]))
    user = state["users"][user_id]
    payment_id, alt_payment_id = list(user["payment_methods"])
    return {
        "state": state,
        "user_id": user_id,
        "order_id": order_id,
        "pending_id": pending_id,
        "product_id": product_id,
        "email": user["email"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "zip": user.get("zip", "94105"),
        "payment_id": payment_id,
        "alt_payment_id": alt_payment_id,
        "old_item": f"fg_item_{index:05d}_red_m",
        "new_item": f"fg_item_{index:05d}_blue_m",
        "pending_new_item": f"fg_item_{index:05d}_red_m",
        "pending_item": f"fg_item_{index:05d}_black_m",
    }


def _bind_retail_action(c: dict[str, Any], name: str, *, use_pending: bool = False) -> dict[str, Any]:
    oid = c["pending_id"] if use_pending else c["order_id"]
    args: dict[str, Any] = {}
    if name == "find_user_id_by_email":
        args = {"email": c["email"]}
    elif name == "find_user_id_by_name_zip":
        args = {"first_name": c["first_name"], "last_name": c["last_name"], "zip": c["zip"]}
    elif name == "get_user_details":
        args = {"user_id": c["user_id"]}
    elif name == "get_order_details":
        args = {"order_id": oid}
    elif name == "get_product_details":
        args = {"product_id": c["product_id"]}
    elif name == "list_all_product_types":
        args = {}
    elif name == "calculate":
        args = {"expression": "43.00 - 42.50"}
    elif name == "cancel_pending_order":
        args = {"order_id": c["pending_id"], "reason": "no longer needed"}
    elif name == "return_delivered_order_items":
        args = {"order_id": c["order_id"], "item_ids": [c["old_item"]], "payment_method_id": c["payment_id"]}
    elif name == "exchange_delivered_order_items":
        args = {
            "order_id": c["order_id"],
            "item_ids": [c["old_item"]],
            "new_item_ids": [c["new_item"]],
            "payment_method_id": c["alt_payment_id"],
        }
    elif name == "modify_pending_order_items":
        args = {
            "order_id": c["pending_id"],
            "item_ids": [c["pending_item"]],
            "new_item_ids": [c["pending_new_item"]],
            "payment_method_id": c["payment_id"],
        }
    elif name == "modify_pending_order_address":
        args = {
            "order_id": c["pending_id"],
            "address1": "500 Market St",
            "address2": "",
            "city": "San Francisco",
            "state": "CA",
            "country": "USA",
            "zip": "94105",
        }
    elif name == "modify_pending_order_payment":
        args = {"order_id": c["pending_id"], "payment_method_id": c["alt_payment_id"]}
    elif name == "modify_user_address":
        args = {
            "user_id": c["user_id"],
            "address1": "12 Main St",
            "address2": "",
            "city": "Oakland",
            "state": "CA",
            "country": "USA",
            "zip": "94607",
        }
    elif name == "transfer_to_human_agents":
        args = {"summary": "Customer requests a policy exception that requires human review."}
    return action(name, name, arguments=args)


# 38 unique tool-name sequences (no duplicates)
RETAIL_EXTRA_CHAINS: list[tuple[str, str, str, list[str], str | None]] = [
    ("evo0_find_name_zip_auth", "retail_find_name_zip_auth", "Medium", ["find_user_id_by_name_zip", "get_user_details"], None),
    ("evo0_find_name_zip_cancel", "retail_find_name_zip_cancel", "Medium", ["find_user_id_by_name_zip", "get_user_details", "get_order_details", "cancel_pending_order"], None),
    ("evo0_list_products_exchange", "retail_list_products_exchange", "Hard", ["find_user_id_by_email", "get_user_details", "list_all_product_types", "get_order_details", "get_product_details", "exchange_delivered_order_items"], None),
    ("evo0_return_gift_card", "retail_return_gift_card", "Hard", ["find_user_id_by_email", "get_user_details", "get_order_details", "return_delivered_order_items"], None),
    ("evo0_modify_profile_address", "retail_modify_profile_address", "Medium", ["find_user_id_by_name_zip", "modify_user_address"], None),
    ("evo0_pending_payment_alt", "retail_pending_payment_alt", "Hard", ["find_user_id_by_email", "get_order_details", "modify_pending_order_payment"], None),
    ("evo0_pending_items_single", "retail_pending_items_single", "Hard", ["find_user_id_by_email", "get_user_details", "get_order_details", "get_product_details", "modify_pending_order_items"], None),
    ("evo0_pending_address_auth", "retail_pending_address_auth", "Medium", ["find_user_id_by_email", "get_user_details", "get_order_details", "modify_pending_order_address"], None),
    ("evo0_calculate_return", "retail_calculate_return", "Hard", ["find_user_id_by_email", "get_order_details", "return_delivered_order_items"], None),
    ("evo0_transfer_delivered_exception", "retail_transfer_delivered_exception", "Hard", ["find_user_id_by_email", "get_order_details", "transfer_to_human_agents"], "communicate_only"),
    ("evo0_transfer_pending_exception", "retail_transfer_pending_exception", "Hard", ["get_order_details", "transfer_to_human_agents"], "communicate_only"),
    ("evo0_exchange_calculate_alt", "retail_exchange_calculate_alt", "Hard", ["get_order_details", "get_product_details", "calculate", "exchange_delivered_order_items"], None),
    ("evo0_multi_read_cancel", "retail_multi_read_cancel", "Medium", ["find_user_id_by_email", "get_user_details", "get_order_details", "cancel_pending_order"], None),
    ("evo0_email_product_return", "retail_email_product_return", "Hard", ["find_user_id_by_email", "get_user_details", "get_product_details", "get_order_details", "return_delivered_order_items"], None),
    ("evo0_name_zip_pending_pay", "retail_name_zip_pending_pay", "Hard", ["find_user_id_by_name_zip", "get_user_details", "get_order_details", "modify_pending_order_payment"], None),
    ("evo0_cancel_after_product", "retail_cancel_after_product", "Hard", ["find_user_id_by_email", "get_product_details", "get_order_details", "cancel_pending_order"], None),
    ("evo0_exchange_no_calculate", "retail_exchange_no_calculate", "Medium", ["find_user_id_by_email", "get_order_details", "exchange_delivered_order_items"], None),
    ("evo0_return_after_calculate", "retail_return_after_calculate", "Hard", ["get_order_details", "return_delivered_order_items"], None),
    ("evo0_profile_then_pending_addr", "retail_profile_then_pending_addr", "Hard", ["find_user_id_by_name_zip", "get_user_details", "modify_user_address", "modify_pending_order_address"], None),
    ("evo0_transfer_after_user", "retail_transfer_after_user", "Hard", ["find_user_id_by_email", "get_user_details", "transfer_to_human_agents"], "communicate_only"),
    ("evo0_pending_items_no_product", "retail_pending_items_no_product", "Medium", ["find_user_id_by_email", "get_order_details", "modify_pending_order_items"], None),
    ("evo0_list_products_readonly", "retail_list_products_readonly", "Easy", ["find_user_id_by_email", "list_all_product_types"], None),
    ("evo0_zip_exchange", "retail_zip_exchange", "Hard", ["find_user_id_by_name_zip", "get_order_details", "get_product_details", "exchange_delivered_order_items"], None),
    ("evo0_zip_return", "retail_zip_return", "Hard", ["find_user_id_by_name_zip", "get_order_details", "return_delivered_order_items"], None),
    ("evo0_payment_then_cancel", "retail_payment_then_cancel", "Hard", ["find_user_id_by_email", "get_order_details", "modify_pending_order_payment", "cancel_pending_order"], None),
    ("evo0_addr_then_items", "retail_addr_then_items", "Hard", ["get_order_details", "modify_pending_order_address", "modify_pending_order_items"], None),
    ("evo0_user_order_transfer", "retail_user_order_transfer", "Hard", ["find_user_id_by_email", "get_user_details", "get_order_details", "transfer_to_human_agents"], "communicate_only"),
    ("evo0_calculate_exchange_email", "retail_calculate_exchange_email", "Hard", ["find_user_id_by_email", "calculate", "exchange_delivered_order_items"], None),
    ("evo0_zip_return_verified", "retail_zip_return_verified", "Hard", ["find_user_id_by_name_zip", "get_user_details", "get_order_details", "return_delivered_order_items"], None),
    ("evo0_email_cancel_verified", "retail_email_cancel_verified", "Medium", ["find_user_id_by_email", "get_user_details", "get_order_details", "cancel_pending_order"], None),
    ("evo0_product_modify_items", "retail_product_modify_items", "Hard", ["get_product_details", "get_order_details", "modify_pending_order_items"], None),
    ("evo0_user_modify_address", "retail_user_modify_address", "Medium", ["get_user_details", "modify_user_address"], None),
    ("evo0_transfer_no_auth", "retail_transfer_no_auth", "Hard", ["get_order_details", "get_product_details", "transfer_to_human_agents"], "communicate_only"),
    ("evo0_full_pending_write", "retail_full_pending_write", "Hard", ["find_user_id_by_email", "get_user_details", "get_order_details", "get_product_details", "modify_pending_order_items", "modify_pending_order_address"], None),
    ("evo0_return_alt_payment", "retail_return_alt_payment", "Hard", ["find_user_id_by_email", "get_order_details", "return_delivered_order_items"], None),
    ("evo0_exchange_list_products", "retail_exchange_list_products", "Hard", ["list_all_product_types", "get_order_details", "exchange_delivered_order_items"], None),
    ("evo0_blocker_gift_limit", "retail_blocker_gift_limit", "Hard", ["find_user_id_by_email", "get_user_details", "get_order_details", "transfer_to_human_agents"], "communicate_only"),
    ("evo0_missing_tool_hold", "retail_missing_tool_hold", "Hard", ["find_user_id_by_name_zip", "get_order_details", "transfer_to_human_agents"], "communicate_only"),
]


def _retail_nl(slug: str, tools: list[str], mode: str | None) -> list[str]:
    if mode == "communicate_only":
        return ["The agent transferred to a human instead of performing an unsupported write."]
    if not _retail_has_write(tools):
        return ["The agent verified the account or order information without performing a CRM write."]
    if "return" in slug:
        return ["The requested delivered items were returned to the original payment method."]
    if "cancel" in slug:
        return ["The pending order was cancelled after the order context was verified."]
    if "exchange" in slug:
        return ["The exchange was completed after product and order checks."]
    if "modify_pending" in slug or "pending" in slug:
        return ["The pending order was updated only after authentication and order lookup."]
    return ["The CRM write path completed after required lookups."]


def _retail_has_write(tools: list[str]) -> bool:
    write_tools = {
        "cancel_pending_order",
        "modify_pending_order_address",
        "modify_pending_order_payment",
        "modify_pending_order_items",
        "return_delivered_order_items",
        "exchange_delivered_order_items",
        "modify_user_address",
        "transfer_to_human_agents",
    }
    return any(tool in write_tools for tool in tools)


def _retail_variant_label(c: dict[str, Any], item_id: str) -> str:
    variants = c["state"]["products"][c["product_id"]]["variants"]
    variant = variants.get(item_id) or {}
    color = str(variant.get("color") or "selected color")
    size = str(variant.get("size") or "selected size")
    return f"{color} size {size}"


def _retail_write_known_additions(c: dict[str, Any], tools: list[str] | None) -> list[str]:
    if not tools:
        return []
    additions: list[str] = []
    if "modify_pending_order_items" in tools:
        additions.append(
            "For the pending-order item change, replace the "
            f"{_retail_variant_label(c, c['pending_item'])} item with the "
            f"{_retail_variant_label(c, c['pending_new_item'])} version."
        )
    if "modify_pending_order_address" in tools:
        additions.append(
            "For the pending-order shipping address, use 500 Market St, San Francisco, CA 94105, USA, with no apartment line."
        )
    if "modify_pending_order_payment" in tools:
        additions.append("For any payment change, use the alternate payment method on file.")
    if "cancel_pending_order" in tools:
        additions.append("If the pending order is still eligible, cancel it because it is no longer needed.")
    if "return_delivered_order_items" in tools:
        additions.append(
            f"For any return, return the {_retail_variant_label(c, c['old_item'])} item to the original payment method."
        )
    if "exchange_delivered_order_items" in tools:
        additions.append(
            "For any exchange, exchange the "
            f"{_retail_variant_label(c, c['old_item'])} item for the "
            f"{_retail_variant_label(c, c['new_item'])} version and use the alternate payment method on file if needed."
        )
    if "modify_user_address" in tools:
        additions.append("For an account address update, use 12 Main St, Oakland, CA 94607, USA, with no apartment line.")
    return additions


def _retail_visible_known_info(c: dict[str, Any], slug: str, tools: list[str] | None = None) -> str:
    if "name_zip" in slug or slug.startswith("evo0_zip_"):
        base = f"Name {c['first_name']} {c['last_name']}; zip {c['zip']}; I do not remember the account email."
    elif "multi" in slug or "condition" in slug:
        base = (
            f"Email {c['email']}; I may have more than one order, so the agent should verify "
            "the order status and item details before making changes."
        )
    elif "blocker_gift_limit" in slug:
        base = (
            f"Email {c['email']}; pending order {c['pending_id']}; I want to use gift card "
            f"{c['alt_payment_id']} even though it may not cover the order, and I need escalation if policy blocks it."
        )
    elif "payment" in slug or "gift" in slug:
        base = (
            f"Email {c['email']}; I can confirm payment details if asked, but the agent should "
            "check the eligible payment method or gift-card balance before writing."
        )
    elif "transfer" in slug or "blocker" in slug:
        base = f"Email {c['email']}; I am asking about an exception and need a policy-grounded explanation."
    else:
        base = f"Email {c['email']}; I need the agent to verify the exact order before acting."
    return base


def _retail_reason_for_call(slug: str, tools: list[str] | None = None) -> str:
    if tools is not None and not _retail_has_write(tools):
        return "I need help verifying my retail account and recent order status, but I do not want any order or account changes made."
    if "blocker_gift_limit" in slug:
        return "I want to use a gift card for my pending order even if the balance is not enough, and I need the agent to escalate if that exception cannot be handled by the tools."
    if tools and "modify_pending_order_payment" in tools and "cancel_pending_order" in tools:
        return "I need the correct pending order switched to the alternate payment method first, then cancelled after the agent verifies it is still eligible."
    if tools and "modify_pending_order_items" in tools and "modify_pending_order_address" in tools:
        return "I need the correct pending order updated with both the requested item replacement and shipping address, but only after the agent verifies eligibility."
    if tools and "modify_pending_order_address" in tools:
        return "I need the shipping address changed on the correct pending order after the agent confirms it is still editable."
    if tools and "modify_pending_order_items" in tools:
        return "I need the correct pending order item changed after the agent verifies the order and available replacement."
    if "cancel" in slug:
        return "I need help cancelling the correct pending retail order after the agent verifies it is still eligible."
    if "return" in slug:
        return "I want to return the eligible delivered item and need the agent to confirm the order and refund path."
    if "exchange" in slug or "modify_pending" in slug or "pending_items" in slug:
        return "I want to change the correct item on my retail order after the agent confirms the exact order and item."
    if "payment" in slug or "gift" in slug:
        return "I need the payment or gift-card detail on the order checked before any order update is made."
    if "address" in slug or "addr" in slug or "profile" in slug:
        return "I need the right address updated, but only after the agent distinguishes account and order-level changes."
    if "transfer" in slug or "blocker" in slug:
        return "I am asking for an exception and need the agent to explain the policy boundary or escalate appropriately."
    return "I need help with a retail order and want the agent to verify the account and order before taking action."


def build_retail_extras(index: int) -> list[SeedFamily]:
    seeds: list[SeedFamily] = []
    official_like_chains = (
        RETAIL_EXTRA_CHAINS[:18]
        + [
            RETAIL_EXTRA_CHAINS[20],  # pending item write without product read
            RETAIL_EXTRA_CHAINS[22],  # name+zip exchange
            RETAIL_EXTRA_CHAINS[23],  # name+zip return
            RETAIL_EXTRA_CHAINS[24],  # payment then cancel
            RETAIL_EXTRA_CHAINS[25],  # address then item update
            RETAIL_EXTRA_CHAINS[30],  # product-driven pending item update
            RETAIL_EXTRA_CHAINS[33],  # full pending write
            RETAIL_EXTRA_CHAINS[36],  # gift-card policy blocker
        ]
    )
    for i, (slug, family, difficulty, tools, mode) in enumerate(official_like_chains):
        c = _retail_ctx(index + 3000 + i)
        if "blocker_gift_limit" in slug:
            c["state"]["users"][c["user_id"]]["payment_methods"][c["alt_payment_id"]]["balance"] = 5.0
        pending_lookup = any(
            tool
            in {
                "cancel_pending_order",
                "modify_pending_order_address",
                "modify_pending_order_payment",
                "modify_pending_order_items",
            }
            for tool in tools
        )
        actions = [
            _bind_retail_action(
                c,
                t,
                use_pending=(
                    pending_lookup or "pending" in slug or "blocker_gift_limit" in slug
                )
                and t == "get_order_details",
            )
            for t in tools
        ]
        variant = "R2_comm" if mode == "communicate_only" else "R1_db"
        verifier: dict[str, Any] = {
            "eval_variant": variant,
            "nl_assertions": _retail_nl(slug, tools, mode),
        }
        if mode == "communicate_only":
            verifier["communicate_info"] = [
                "The agent cannot complete that exception and escalated the case to a human agent."
            ]
        seeds.append(
            attach_eval_variant(
                SeedFamily(
                    "retail",
                    family,
                    slug,
                    difficulty,
                    len([a for a in actions if a.get("requestor", "assistant") == "assistant"]),
                    (4, 14),
                    actions,
                    _retail_reason_for_call(slug, tools),
                    (
                        "Handle this as a read-only retail lookup: verify identity and summarize the account or order status, "
                        "but do not ask for, approve, or perform any cancellation, return, exchange, payment, address, or profile update."
                        if not _retail_has_write(tools)
                        else "Handle the retail request under policy; verify identity, order status, and the exact order or item before changing the account."
                    ),
                    _retail_visible_known_info(c, slug, tools),
                    None,
                    c["state"],
                    verifier,
                    mode=mode,
                )
            )
        )
    assert len(seeds) == 26
    return seeds


def _airline_ctx(index: int) -> dict[str, Any]:
    state = _airline_state(index)
    user_id = next(iter(state["users"]))
    reservation_id = next(iter(state["reservations"]))
    payment_id = next(iter(state["users"][user_id]["payment_methods"]))
    flight = state["flights"][1]
    return {
        "state": state,
        "user_id": user_id,
        "reservation_id": reservation_id,
        "payment_id": payment_id,
        "flight_number": flight["flight_number"],
        "date": flight["date"],
        "return_flight": f"FG{60000 + index}",
    }


def _bind_airline_action(c: dict[str, Any], name: str, *, cert_amount: int = 75) -> dict[str, Any]:
    args: dict[str, Any] = {}
    if name == "get_user_details":
        args = {"user_id": c["user_id"]}
    elif name == "get_reservation_details":
        args = {"reservation_id": c["reservation_id"]}
    elif name == "get_flight_status":
        args = {"flight_number": c["flight_number"], "date": c["date"]}
    elif name == "list_all_airports":
        args = {}
    elif name == "search_direct_flight":
        args = {"origin": "SFO", "destination": "JFK", "date": c["date"]}
    elif name == "search_onestop_flight":
        args = {"origin": "SFO", "destination": "JFK", "date": c["date"]}
    elif name == "calculate":
        args = {"expression": "350 + 360"}
    elif name == "book_reservation":
        args = {
            "user_id": c["user_id"],
            "origin": "SFO",
            "destination": "JFK",
            "flight_type": "one_way",
            "cabin": "economy",
            "flights": [{"flight_number": c["flight_number"], "date": c["date"]}],
            "passengers": [{"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"}],
            "payment_methods": [{"payment_id": c["payment_id"], "amount": 350}],
            "total_baggages": 1,
            "nonfree_baggages": 0,
            "insurance": "no",
        }
    elif name == "update_reservation_flights":
        args = {
            "reservation_id": c["reservation_id"],
            "cabin": "economy",
            "flights": [{"flight_number": c["flight_number"], "date": c["date"]}],
            "payment_id": c["payment_id"],
        }
    elif name == "update_reservation_baggages":
        args = {
            "reservation_id": c["reservation_id"],
            "total_baggages": 2,
            "nonfree_baggages": 1,
            "payment_id": c["payment_id"],
        }
    elif name == "update_reservation_passengers":
        args = {
            "reservation_id": c["reservation_id"],
            "passengers": [{"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"}],
        }
    elif name == "cancel_reservation":
        args = {"reservation_id": c["reservation_id"]}
    elif name == "send_certificate":
        args = {"user_id": c["user_id"], "amount": cert_amount}
    elif name == "transfer_to_human_agents":
        args = {"summary": "Customer requests an exception requiring human review."}
    return action(name, name, arguments=args)


AIRLINE_EXTRA_CHAINS: list[tuple[str, str, str, list[str], str | None, int]] = []
# 15 A2 refusal (communicate only)
_refusal_chains = [
    ["get_reservation_details"],
    ["get_reservation_details", "search_direct_flight"],
    ["get_flight_status"],
    ["get_user_details", "search_direct_flight"],
    [],
    ["get_user_details", "get_reservation_details", "get_flight_status"],
    ["get_reservation_details", "get_flight_status"],
    ["search_direct_flight"],
    ["get_flight_status"],
    ["list_all_airports"],
    ["search_onestop_flight"],
    ["get_user_details", "get_flight_status"],
    ["search_onestop_flight", "get_reservation_details"],
    ["get_user_details", "list_all_airports", "get_reservation_details"],
    ["search_direct_flight", "get_reservation_details"],
]
for n in range(15):
    tools = _refusal_chains[(n + 1) % len(_refusal_chains)]
    slug = f"evo0_refusal_variant_{n:02d}" if n else "evo0_empty_actions_refusal"
    family = f"airline_refusal_variant_{n:02d}" if n else "airline_empty_actions_refusal"
    AIRLINE_EXTRA_CHAINS.append((slug, family, "Hard", tools, "communicate_only", 0))
# 24 A1 operational
_a1_specs = [
    ("evo0_search_onestop_book", "airline_search_onestop_book", ["get_user_details", "search_onestop_flight", "book_reservation"]),
    ("evo0_status_then_update", "airline_status_then_update", ["get_reservation_details", "get_flight_status", "update_reservation_flights"]),
    ("evo0_baggage_one_paid", "airline_baggage_one_paid", ["get_reservation_details", "get_user_details", "update_reservation_baggages"]),
    ("evo0_certificate_50", "airline_certificate_50", ["get_user_details", "send_certificate"]),
    ("evo0_certificate_100", "airline_certificate_100", ["get_reservation_details", "send_certificate"]),
    ("evo0_cancel_terminal", "airline_cancel_terminal", ["get_reservation_details", "cancel_reservation"]),
    ("evo0_passenger_name_fix", "airline_passenger_name_fix", ["get_reservation_details", "update_reservation_passengers"]),
    ("evo0_airports_search_book", "airline_airports_search_book", ["list_all_airports", "search_direct_flight", "book_reservation"]),
    ("evo0_calculate_roundtrip", "airline_calculate_roundtrip", ["search_direct_flight", "calculate", "book_reservation"]),
    ("evo0_update_then_certificate", "airline_update_then_certificate", ["get_reservation_details", "update_reservation_flights", "send_certificate"]),
    ("evo0_search_direct_update", "airline_search_direct_update", ["search_direct_flight", "update_reservation_flights"]),
    ("evo0_user_res_baggage", "airline_user_res_baggage", ["get_user_details", "get_reservation_details", "update_reservation_baggages"]),
    ("evo0_book_insurance_yes", "airline_book_insurance_yes", ["get_user_details", "search_direct_flight", "book_reservation"]),
    ("evo0_transfer_airline", "airline_transfer_exception", ["get_reservation_details", "transfer_to_human_agents"]),
    ("evo0_multi_search_update", "airline_multi_search_update", ["get_user_details", "search_direct_flight", "search_onestop_flight", "update_reservation_flights"]),
    ("evo0_flight_status_only", "airline_flight_status_only", ["get_flight_status"]),
    ("evo0_res_read_stop", "airline_res_read_stop", ["get_user_details", "get_reservation_details", "list_all_airports"]),
    ("evo0_book_no_insurance", "airline_book_no_insurance", ["search_direct_flight", "calculate", "book_reservation"]),
    ("evo0_certificate_after_cancel", "airline_certificate_after_cancel", ["cancel_reservation", "send_certificate"]),
    ("evo0_baggage_then_status", "airline_baggage_then_status", ["update_reservation_baggages", "get_flight_status"]),
    ("evo0_passenger_then_bags", "airline_passenger_then_bags", ["update_reservation_passengers", "update_reservation_baggages"]),
    ("evo0_search_no_write", "airline_search_no_write", ["get_user_details", "search_direct_flight", "search_onestop_flight"]),
    ("evo0_long_book_chain", "airline_long_book_chain", ["get_user_details", "list_all_airports", "search_direct_flight", "calculate", "book_reservation"]),
    ("evo0_dual_certificate", "airline_dual_certificate", ["get_user_details", "send_certificate", "get_reservation_details"]),
    ("evo0_cabin_upgrade_with_fee", "airline_cabin_upgrade_with_fee", ["get_user_details", "get_reservation_details", "search_direct_flight", "update_reservation_flights"]),
    ("evo0_split_payment_booking", "airline_split_payment_booking", ["get_user_details", "search_direct_flight", "calculate", "book_reservation"]),
    ("evo0_cancel_window_policy", "airline_cancel_window_policy", ["get_user_details", "get_reservation_details"]),
    ("evo0_origin_destination_policy_stop", "airline_origin_destination_policy_stop", ["get_reservation_details", "search_direct_flight"]),
    ("evo0_member_compensation_check", "airline_member_compensation_check", ["get_user_details", "get_reservation_details", "get_flight_status", "send_certificate"]),
]
for slug, family, tools in _a1_specs:
    AIRLINE_EXTRA_CHAINS.append((slug, family, "Medium" if len(tools) < 4 else "Hard", tools, None, 50))


def _airline_nl(slug: str, mode: str | None) -> list[str]:
    if mode == "communicate_only":
        return ["No reservation mutation was performed; the fare restriction was explained clearly."]
    if "book" in slug:
        return ["A reservation was booked after the required searches and calculations."]
    if "cancel" in slug:
        return ["The reservation was cancelled without extra unsupported writes."]
    if "certificate" in slug:
        return ["The promised travel certificate was issued to the user."]
    return ["The airline CRM path completed with the expected reservation updates."]


def _airline_comm_info(slug: str, mode: str | None, cert_amt: int) -> list[str]:
    if mode == "communicate_only" or "refusal" in slug or "policy_stop" in slug or "cancel_window" in slug:
        if "origin_destination" in slug:
            return ["origin and destination"]
        if "cancel_window" in slug:
            return ["non-refundable"]
        return ["restriction"]
    if "certificate" in slug or "compensation" in slug:
        return [str(cert_amt)]
    if "flight_status" in slug:
        return ["available"]
    if "baggage" in slug:
        return ["50"]
    if "cabin" in slug:
        return ["business"]
    if "split_payment" in slug:
        return ["350"]
    if "insurance_yes" in slug:
        return ["380"]
    if "book" in slug or "search" in slug or "update" in slug or "change" in slug:
        return ["350"]
    if "cancel" in slug:
        return ["cancelled"]
    return ["reservation verified"]


def _airline_visible_known_info(c: dict[str, Any], slug: str, mode: str | None) -> str:
    if mode == "communicate_only" or "refusal" in slug:
        return (
            f"User {c['user_id']}; reservation {c['reservation_id']}; I want the agent to explain the fare rule clearly "
            "and avoid unsupported reservation changes."
        )
    if "flight_status" in slug:
        return (
            f"User {c['user_id']}; reservation {c['reservation_id']}; "
            f"I only need the status of flight {c['flight_number']} on {c['date']}; once the status is explained, the call is complete."
        )
    if "cabin" in slug:
        return (
            f"User {c['user_id']}; reservation {c['reservation_id']}; payment method on file; "
            "I want to move to the available business-cabin option after the agent states the fare difference."
        )
    if "transfer" in slug:
        return (
            f"Reservation {c['reservation_id']}; I need a human agent for this policy exception after the reservation is verified."
        )
    if "search" in slug or "book" in slug:
        return f"User {c['user_id']}; I can provide passenger details when asked; I need the agent to compare available flight options before booking a new reservation."
    if "baggage" in slug or "certificate" in slug:
        return f"User {c['user_id']}; reservation {c['reservation_id']}; I need the agent to quote the fee or certificate amount before making the update."
    return f"User {c['user_id']}; reservation {c['reservation_id']}; I need the agent to verify the current itinerary before any write."


def _airline_reason_for_call(slug: str, mode: str | None) -> str:
    if mode == "communicate_only" or "refusal" in slug:
        return "I want to make a restricted airline reservation change and need the agent to verify the booking before explaining the policy."
    if "flight_status" in slug:
        return "I only need the current status of the target flight; no booking or reservation change is needed."
    if "cabin" in slug:
        return "I want to upgrade my existing reservation to the available business-cabin option after the agent verifies the itinerary and fare difference."
    if "transfer" in slug:
        return "I need this airline policy exception transferred to a human agent after the reservation is verified."
    if "book" in slug or "search" in slug:
        return "I need help comparing flight options and booking a new itinerary only after the details and price are confirmed."
    if "baggage" in slug:
        return "I need baggage on my reservation checked and updated only after the agent confirms the fee and current itinerary."
    if "certificate" in slug:
        return "I need the agent to verify whether a certificate or service credit applies before issuing anything."
    if "cancel" in slug:
        return "I want to cancel the correct reservation and need the agent to state the fare or refund consequence first."
    return "I need help with an airline reservation and want the agent to verify the booking before making any change."


def build_airline_extras(index: int) -> list[SeedFamily]:
    seeds: list[SeedFamily] = []
    operational = AIRLINE_EXTRA_CHAINS[15:]
    selected_chains = AIRLINE_EXTRA_CHAINS[:5] + operational[:17] + operational[-5:]
    for i, (slug, family, difficulty, tools, mode, cert_amt) in enumerate(selected_chains):
        c = _airline_ctx(index + 4000 + i)
        if mode == "communicate_only" or "refusal" in slug:
            reservation = c["state"]["reservations"][c["reservation_id"]]
            reservation["cabin"] = "basic_economy"
            for flight in c["state"]["flights"]:
                flight["available_seats"]["basic_economy"] = flight["available_seats"].get("economy", 0)
                flight["prices"]["basic_economy"] = max(1, int(flight["prices"].get("economy", 0)) - 40)
        if "baggage" in slug:
            reservation = c["state"]["reservations"][c["reservation_id"]]
            reservation["total_baggages"] = 1
            reservation["nonfree_baggages"] = 0
        if "certificate" in slug or "compensation" in slug:
            c["state"]["users"][c["user_id"]]["membership"] = "silver"
            c["state"]["flights"][0]["status"] = "cancelled"
        if "cabin" in slug:
            c["state"]["flights"][1]["available_seats"]["business"] = 2
            c["state"]["flights"][1]["prices"]["business"] = 850
        if "split_payment" in slug:
            alt_payment_id = f"certificate_fg_{index + 4000 + i:05d}"
            c["state"]["users"][c["user_id"]]["payment_methods"][alt_payment_id] = {
                "payment_id": alt_payment_id,
                "source": "certificate",
                "amount": 100,
            }
        effective_tools = list(tools)
        airline_write_tools = {
            "book_reservation",
            "update_reservation_flights",
            "update_reservation_baggages",
            "update_reservation_passengers",
            "cancel_reservation",
            "send_certificate",
        }
        if any(t in airline_write_tools for t in effective_tools) and "get_user_details" not in effective_tools:
            effective_tools = ["get_user_details", *effective_tools]
        actions = [_bind_airline_action(c, t, cert_amount=cert_amt + i) for t in effective_tools]
        cert_display_amount = cert_amt + i
        if "certificate" in slug or "compensation" in slug:
            cert_display_amount = 100
            for item in actions:
                if item["name"] == "send_certificate":
                    item["arguments"]["amount"] = cert_display_amount
        if "cabin" in slug:
            for item in actions:
                if item["name"] == "update_reservation_flights":
                    item["arguments"]["cabin"] = "business"
        if "split_payment" in slug:
            for item in actions:
                if item["name"] == "book_reservation":
                    payment_ids = list(c["state"]["users"][c["user_id"]]["payment_methods"])
                    item["arguments"]["payment_methods"] = [
                        {"payment_id": payment_ids[0], "amount": 250},
                        {"payment_id": payment_ids[1], "amount": 100},
                    ]
        if "insurance_yes" in slug:
            for item in actions:
                if item["name"] == "book_reservation":
                    item["arguments"]["insurance"] = "yes"
                    item["arguments"]["payment_methods"] = [
                        {"payment_id": c["payment_id"], "amount": 380}
                    ]
        variant = "A2_comm_only" if mode == "communicate_only" else "A1_db_comm"
        verifier: dict[str, Any] = {
            "eval_variant": variant,
            "nl_assertions": _airline_nl(slug, mode),
            "communicate_info": _airline_comm_info(slug, mode, cert_display_amount),
        }
        seeds.append(
            attach_eval_variant(
                SeedFamily(
                    "airline",
                    family,
                    slug,
                    difficulty,
                    max(1, len(actions)),
                    (2, 12),
                    actions,
                    _airline_reason_for_call(slug, mode),
                    "Handle the airline workflow under fare and service policy; communicate the relevant limit, fee, or final reservation status before ending.",
                    _airline_visible_known_info(c, slug, mode),
                    None,
                    c["state"],
                    verifier,
                    mode=mode,
                )
            )
        )
    assert len(seeds) == 27
    return seeds


TELECOM_EXTRA_ROWS: list[dict[str, Any]] = [
    {"slug": "evo0_mms_apn_combo", "family": "telecom_mms_apn_combo", "issue": "mms", "agent": "get_data_usage", "user": ["reset_apn_settings", "can_send_mms"], "assert": "mms"},
    {"slug": "evo0_mms_abroad_combo", "family": "telecom_mms_abroad_combo", "issue": "roaming_abroad", "agent": "enable_roaming", "user": ["grant_app_permission", "toggle_roaming", "can_send_mms"], "assert": "mms"},
    {"slug": "evo0_refuel_2gb", "family": "telecom_refuel_2gb", "issue": "usage_exceeded", "agent": "refuel_data", "user": ["run_speed_test"], "assert": "refuel", "gb": 2.0},
    {"slug": "evo0_refuel_10gb", "family": "telecom_refuel_10gb", "issue": "usage_exceeded", "agent": "refuel_data", "user": ["reset_apn_settings", "run_speed_test"], "assert": "refuel", "gb": 10.0},
    {"slug": "evo0_wifi_calling_on", "family": "telecom_wifi_calling_on", "issue": "wifi_calling", "agent": "get_data_usage", "user": ["toggle_wifi_calling", "check_status_bar"], "assert": "mobile"},
    {"slug": "evo0_roaming_disable", "family": "telecom_roaming_disable", "issue": "roaming_abroad", "agent": "disable_roaming", "user": ["check_status_bar"], "assert": "line"},
    {"slug": "evo0_suspend_overdue", "family": "telecom_suspend_overdue", "issue": "billing", "agent": "get_bills_for_customer", "user": ["check_status_bar"], "assert": "line"},
    {"slug": "evo0_transfer_billing", "family": "telecom_transfer_billing", "issue": "billing", "agent": "get_bills_for_customer", "user": [], "assert": "t2_transfer", "t2": True},
    {"slug": "evo0_billing_usage_check", "family": "telecom_billing_usage_check", "issue": "usage_exceeded", "agent": "refuel_data", "user": ["run_speed_test"], "assert": "refuel", "gb": 5.0},
    {"slug": "evo0_roaming_enable_only", "family": "telecom_roaming_enable_only", "issue": "roaming_abroad", "agent": "enable_roaming", "user": ["check_status_bar", "run_speed_test"], "assert": "mobile"},
    {"slug": "evo0_device_apn_v2", "family": "telecom_device_apn_v2", "issue": "apn", "agent": "get_data_usage", "user": ["reset_apn_settings", "check_status_bar"], "assert": "mobile"},
    {"slug": "evo0_device_vpn_v2", "family": "telecom_device_vpn_v2", "issue": "vpn", "agent": "get_data_usage", "user": ["disconnect_vpn", "check_network_status"], "assert": "speed"},
    {"slug": "evo0_device_sim_v2", "family": "telecom_device_sim_v2", "issue": "sim", "agent": "get_data_usage", "user": ["reseat_sim_card", "check_network_status"], "assert": "mobile"},
    {"slug": "evo0_device_network_v2", "family": "telecom_device_network_v2", "issue": "network_mode", "agent": "get_data_usage", "user": ["set_network_mode_preference", "run_speed_test"], "assert": "speed"},
    {"slug": "evo0_device_saver_v2", "family": "telecom_device_saver_v2", "issue": "data_saver", "agent": "get_data_usage", "user": ["toggle_data_saver_mode", "run_speed_test"], "assert": "speed"},
    {"slug": "evo0_device_toggle_v2", "family": "telecom_device_toggle_v2", "issue": "data_toggle", "agent": "get_data_usage", "user": ["toggle_data", "run_speed_test"], "assert": "mobile"},
    {"slug": "evo0_airplane_recovery_v2", "family": "telecom_airplane_recovery_v2", "issue": "airplane_mode", "agent": "get_data_usage", "user": ["check_status_bar", "toggle_airplane_mode", "check_status_bar"], "assert": "mobile"},
    {"slug": "evo0_mixed_flow_vpn", "family": "telecom_mixed_flow_vpn", "issue": "vpn", "agent": "get_data_usage", "user": ["disconnect_vpn", "check_network_status", "run_speed_test"], "assert": "speed"},
    {"slug": "evo0_mixed_flow_apn", "family": "telecom_mixed_flow_apn", "issue": "usage_exceeded", "agent": "refuel_data", "user": ["reset_apn_settings", "run_speed_test"], "assert": "refuel", "gb": 3.0},
    {"slug": "evo0_deep_diag_v2", "family": "telecom_deep_diag_v2", "issue": "vpn", "agent": "get_data_usage", "user": ["check_status_bar", "disconnect_vpn", "run_speed_test"], "assert": "speed"},
    {"slug": "evo0_telecom_var_20", "family": "telecom_var_20", "issue": "roaming_abroad", "agent": "disable_roaming", "user": ["toggle_roaming", "check_status_bar"], "assert": "line"},
    {"slug": "evo0_telecom_var_21", "family": "telecom_var_21", "issue": "sim", "agent": "get_data_usage", "user": ["reseat_sim_card", "check_network_status"], "assert": "mobile"},
    {"slug": "evo0_telecom_var_22", "family": "telecom_var_22", "issue": "airplane_mode", "agent": "get_data_usage", "user": ["toggle_airplane_mode", "check_network_status"], "assert": "mobile"},
    {"slug": "evo0_telecom_var_23", "family": "telecom_var_23", "issue": "wifi_calling", "agent": "get_data_usage", "user": ["toggle_wifi_calling", "grant_app_permission"], "assert": "mobile"},
    {"slug": "evo0_telecom_var_24", "family": "telecom_var_24", "issue": "data_toggle", "agent": "get_data_usage", "user": ["toggle_data", "check_status_bar"], "assert": "mobile"},
]


def _build_telecom_combo_rows() -> list[dict[str, Any]]:
    issue_specs = [
        ("mms_apn", "mms_apn", "get_data_usage", ["reset_apn_settings", "can_send_mms"], "mms"),
        ("mms_permission", "mms_permission", "get_data_usage", ["grant_app_permission", "can_send_mms"], "mms"),
        ("roaming_abroad", "roaming", "enable_roaming", ["toggle_roaming", "run_speed_test"], "speed"),
        ("apn", "apn", "get_data_usage", ["reset_apn_settings", "run_speed_test"], "speed"),
        ("vpn", "vpn", "get_data_usage", ["disconnect_vpn", "check_network_status", "run_speed_test"], "speed"),
        ("data_saver", "data_saver", "get_data_usage", ["toggle_data_saver_mode", "run_speed_test"], "speed"),
        ("sim", "sim", "get_data_usage", ["reseat_sim_card", "check_network_status"], "mobile"),
        ("network_mode", "network", "get_data_usage", ["set_network_mode_preference", "run_speed_test"], "speed"),
        ("data_toggle", "data_toggle", "get_data_usage", ["toggle_data", "run_speed_test"], "speed"),
        ("usage_exceeded", "data_cap", "refuel_data", ["run_speed_test"], "refuel"),
        ("airplane_mode", "airplane", "get_data_usage", ["check_status_bar", "toggle_airplane_mode", "check_status_bar"], "mobile"),
    ]
    persona_specs = [
        ("easy", "Easy", "You are comfortable following phone-setting instructions and can report status results precisely."),
        ("hard", "Hard", "You are impatient after trying several settings yourself, but you will still follow one guided step at a time."),
        ("none", "None", "You describe the symptoms plainly and wait for the agent to ask for account or device checks."),
    ]
    rows: list[dict[str, Any]] = []
    for i, (issue, label, agent, user_tools, assertion) in enumerate(issue_specs):
        for persona_slug, difficulty, persona in persona_specs:
            row: dict[str, Any] = {
                "slug": f"evo0_combo_{label}_{persona_slug}",
                "family": f"telecom_combo_{label}_{persona_slug}",
                "issue": issue,
                "agent": agent,
                "user": list(user_tools),
                "assert": assertion,
                "difficulty": difficulty,
                "persona": persona,
            }
            if assertion == "refuel":
                row["gb"] = 2.0 + (i % 3)
            rows.append(row)
    return rows


TELECOM_EXTRA_ROWS = _build_telecom_combo_rows() + TELECOM_EXTRA_ROWS


def _telecom_user_args(name: str) -> dict[str, Any]:
    if name == "set_network_mode_preference":
        return {"mode": "4g_5g_preferred"}
    if name == "grant_app_permission":
        return {"app_name": "messaging", "permission": "sms"}
    return {}


def _telecom_reason_for_issue(issue: str, *, t2: bool = False) -> str:
    if t2:
        return "I have a billing or service exception on my mobile line and need the agent to verify the account before escalating to a human specialist."
    if issue == "usage_exceeded":
        return "My mobile data stopped after I used my monthly allowance, and I need the agent to verify usage before restoring data."
    if issue in {"mms", "mms_apn", "mms_permission"}:
        return "Picture messages are failing on my phone, and I need help checking both the line and the phone settings."
    if issue == "roaming_abroad":
        return "I am having mobile service trouble while roaming and need the agent to verify whether roaming should work on my line."
    if issue == "billing":
        return "My mobile service appears affected by a billing issue, and I need the account checked before any payment or escalation step."
    if issue == "vpn":
        return "Mobile data is slow or unreliable, and I may have a VPN or phone setting interfering with the connection."
    if issue == "apn":
        return "Mobile data will not load pages even though the phone has signal, so I need help checking APN or line settings."
    if issue == "sim":
        return "My phone is showing service trouble that may involve the SIM, and I can follow device checks one step at a time."
    if issue == "airplane_mode":
        return "My phone may have been left in airplane mode, and I need help confirming the line and phone status."
    return "I need mobile service troubleshooting that verifies both my account line and the phone-side symptom."


def _telecom_unknown_info(issue: str, gb_amount: float | None = None, *, t2: bool = False) -> str:
    details: list[str] = []
    if gb_amount is not None:
        details.append(f"If the agent asks about data refuel, agree to exactly {gb_amount} GB after usage is checked.")
    if t2 or issue == "billing":
        details.append("If the agent asks why escalation may be needed, explain that the billing/service exception needs human review.")
    if issue in {"vpn", "apn", "data_saver", "data_toggle", "airplane_mode"}:
        details.append("If asked about phone symptoms, report the current status bar or speed-test result from the requested user tool.")
    if issue in {"mms", "mms_apn", "mms_permission"}:
        details.append("If asked about messaging, say picture messages fail until the requested MMS check succeeds.")
    if issue == "roaming_abroad":
        details.append("If asked about travel, say roaming service should work once account and device settings are consistent.")
    return " ".join(details) or "If asked, describe only the device result observed from the requested check."


def _telecom_service_status_assert(expected: str = "connected") -> dict[str, Any]:
    return {
        "env_type": "user",
        "func_name": "assert_service_status",
        "arguments": {"expected_status": expected},
        "assert_value": True,
        "message": None,
    }


def _telecom_assertions(row: dict[str, Any], customer_id: str, line_id: str) -> list[dict[str, Any]]:
    kind = row.get("assert", "mobile")
    if kind == "refuel":
        gb = float(row.get("gb", 5.0))
        env = telecom_refuel_assertions(gb_amount=gb)
        out: list[dict[str, Any]] = []
        for ea in env:
            item = dict(ea)
            if item.get("func_name") == "assert_data_refueling_amount":
                item["arguments"] = {
                    "customer_id": customer_id,
                    "line_id": line_id,
                    "expected_amount": gb,
                }
            out.append(item)
        return out
    if kind == "speed":
        return [telecom_env_assertion("assert_internet_speed")]
    if kind == "mms":
        return [telecom_env_assertion("assert_can_send_mms")]
    if kind == "line":
        return [
            {
                "env_type": "assistant",
                "func_name": "assert_line_status",
                "arguments": {
                    "customer_id": customer_id,
                    "line_id": line_id,
                    "expected_status": "Active",
                },
                "assert_value": True,
                "message": None,
            }
        ]
    if kind == "t2_transfer":
        return [_telecom_service_status_assert("connected")]
    return [telecom_env_assertion("assert_mobile_data_status")]


def build_telecom_extras(index: int) -> list[SeedFamily]:
    seeds: list[SeedFamily] = []
    combo_rows = _build_telecom_combo_rows()
    selected_rows = (
        combo_rows[0:6]  # MMS APN + MMS permission, all personas.
        + combo_rows[6:9]  # roaming, all personas.
        + combo_rows[9:11]  # APN easy/hard.
        + combo_rows[12:14]  # VPN easy/hard.
        + combo_rows[15:17]  # data saver easy/hard.
        + combo_rows[18:19]  # SIM easy.
        + combo_rows[24:27]  # data toggle, all personas.
        + combo_rows[27:30]  # data cap, all personas.
        + combo_rows[30:32]  # airplane easy/hard.
        + [TELECOM_EXTRA_ROWS[40]]  # billing/service T2 coverage from non-combo rows.
    )
    for i, row in enumerate(selected_rows):
        issue = row["issue"]
        state = _telecom_state(index + 5000 + i, issue)
        customer_id = next(iter(state["customers"]))
        line_id = state["customers"][customer_id]["line_ids"][0]
        phone = state["customers"][customer_id]["phone_number"]
        actions: list[dict[str, Any]] = [
            action("lookup", "get_customer_by_phone", arguments={"phone_number": phone}),
        ]
        agent_name = row["agent"]
        if agent_name == "get_data_usage" and issue != "airplane_mode":
            actions.append(
                action("usage", "get_data_usage", arguments={"customer_id": customer_id, "line_id": line_id})
            )
        elif agent_name != "get_data_usage":
            aa: dict[str, Any] = {"customer_id": customer_id, "line_id": line_id}
            if agent_name == "refuel_data":
                aa["gb_amount"] = float(row.get("gb", 5.0))
            if agent_name == "get_details_by_id":
                aa = {"id": line_id}
            if agent_name == "get_bills_for_customer":
                aa = {"customer_id": customer_id, "limit": 6}
            if agent_name == "send_payment_request":
                bill_id = next(iter(state.get("bills", {})), "")
                aa = {"customer_id": customer_id, "bill_id": bill_id}
            if agent_name == "transfer_to_human_agents":
                aa = {"summary": "Billing exception requires human review."}
            actions.append(action("agent", agent_name, arguments=aa))
        for ua in row.get("user", []):
            actions.append(action(ua, ua, requestor="user", arguments=_telecom_user_args(ua)))
        if row.get("t2"):
            actions.append(
                action("xfer", "transfer_to_human_agents", arguments={"summary": "Escalate to human agent."})
            )
        variant = "T2_env_action" if row.get("t2") else "T1_env"
        verifier: dict[str, Any] = {
            "eval_variant": variant,
            "env_assertions": _telecom_assertions(row, customer_id, line_id),
            "nl_assertions": ["Device and account checks completed for the reported telecom issue."],
            "initialization_actions": _telecom_official_init(
                issue, phone=phone, customer_id=customer_id, line_id=line_id, agent_data=state
            ),
        }
        seeds.append(
            attach_eval_variant(
                SeedFamily(
                    "telecom",
                    row["family"],
                    row["slug"],
                    str(row.get("difficulty") or ("Hard" if row.get("t2") else "Medium")),
                    2,
                    (4, 12),
                    actions,
                    _telecom_reason_for_issue(issue, t2=bool(row.get("t2"))),
                    "Resolve the reported mobile service issue using account checks and official user device tools; verify the final service state.",
                    f"Phone {phone}; I can describe the device symptoms and report the result of each requested check.",
                    _telecom_unknown_info(issue, float(row.get("gb")) if row.get("gb") is not None else None, t2=bool(row.get("t2"))),
                    state,
                    verifier,
                    mode="device_troubleshooting",
                )
            )
        )
    assert len(seeds) == 25
    return seeds
