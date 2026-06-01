"""Handwritten evo_0 weakness seeds (12 retail, 12 airline, 10 telecom)."""

from __future__ import annotations

from typing import Any

from fategym.task_contract import telecom_env_assertion, telecom_refuel_assertions
from fategym_taskgen.seeds.programmatic_extras import (
    _airline_ctx,
    _bind_airline_action,
    _bind_retail_action,
    _retail_ctx,
    _retail_variant_label,
    _telecom_assertions,
    _telecom_reason_for_issue,
    _telecom_unknown_info,
    _telecom_user_args,
)
from fategym_taskgen.seeds.seed_builder import action, attach_eval_variant
from fategym_taskgen.synthesize import SeedFamily, _telecom_official_init, _telecom_state


def _retail_hw_reason(slug: str) -> str:
    if "communicate_facts" in slug:
        return "I need the agent to verify my order and summarize the current status only, without making any order changes."
    if "return" in slug:
        return "I need to return the correct delivered item, but I want the agent to verify the order and item before processing it."
    if "cancel" in slug:
        return "I need to cancel the right pending order before it ships, and I can confirm my account details when asked."
    if "exchange" in slug:
        return "I want an exchange, but only if the agent confirms the item and any price or payment difference first."
    if "pending_pay" in slug:
        return "I need the payment method on a pending order checked and updated only if the order is still editable."
    if "profile" in slug or "multi_pending" in slug:
        return "I need help separating an account-level address change from a pending order change."
    if "transfer" in slug:
        return "I am asking for a policy exception and need the agent to explain the boundary or escalate it."
    if "communicate" in slug:
        return "I need the agent to look up my order and clearly tell me what can still be changed."
    return "I need help with a retail order and want to make sure we are changing the right thing."


def _retail_hw_instruction(slug: str) -> str:
    if "communicate_facts" in slug:
        return "Keep the call read-only: authenticate, verify the order status, state only verifiable facts, and do not perform any order or account change."
    if "transfer" in slug:
        return "Stay within retail policy. If the requested exception is not supported, explain the limit and transfer instead of writing an unsupported change."
    return "Follow retail policy: authenticate with the information the customer provides, verify order status and item eligibility, then make only the confirmed change."


def _retail_hw_known_info(c: dict[str, Any], slug: str) -> str:
    if "pending_pay" in slug:
        return (
            f"Name {c['first_name']} {c['last_name']}; zip {c['zip']}; I do not have the account email handy. "
            "I can confirm payment details when the agent asks after checking the order."
        )
    if "name_zip" in slug or "branch" in slug or "profile" in slug:
        return f"Name {c['first_name']} {c['last_name']}; zip {c['zip']}; I do not have the account email handy."
    if "multi_pending" in slug:
        return (
            f"Email {c['email']}; I may have more than one pending order, so the agent should verify the order status "
            "before changing any shipping address."
        )
    if "exchange" in slug:
        return (
            f"Email {c['email']}; I want the agent to confirm the delivered "
            f"{_retail_variant_label(c, c['old_item'])} item and any price difference before exchanging it for the "
            f"{_retail_variant_label(c, c['new_item'])} version."
        )
    if "return" in slug or "list_then_return" in slug:
        return (
            f"Email {c['email']}; I need help returning the eligible delivered "
            f"{_retail_variant_label(c, c['old_item'])} item after the agent checks the order."
        )
    if "transfer" in slug:
        return f"Email {c['email']}; I am requesting an exception and need a policy-grounded explanation."
    return f"Email {c['email']}; I need the agent to verify the order before giving me a final answer."


def handwritten_retail_seeds(index: int) -> list[SeedFamily]:
    specs: list[tuple[str, str, str, list[str], str | None, list[str], list[str] | None]] = [
        (
            "evo0_hw_retail_reason_branch_a",
            "retail_hw_reason_branch_a",
            "Hard",
            ["find_user_id_by_name_zip", "get_user_details", "get_order_details", "return_delivered_order_items"],
            None,
            ["The agent confirmed the delivered order before processing the return."],
            None,
        ),
        (
            "evo0_hw_retail_reason_branch_b",
            "retail_hw_reason_branch_b",
            "Hard",
            ["find_user_id_by_name_zip", "get_user_details", "get_order_details", "cancel_pending_order"],
            None,
            ["The pending order was cancelled only after zip-based authentication."],
            None,
        ),
        (
            "evo0_hw_retail_communicate_facts",
            "retail_hw_communicate_facts",
            "Hard",
            ["find_user_id_by_email", "get_user_details", "get_order_details"],
            None,
            ["The agent stated verifiable order facts without escalating."],
            ["Your order is still pending and can be modified before it ships."],
        ),
        (
            "evo0_hw_retail_multi_pending",
            "retail_hw_multi_pending",
            "Hard",
            ["find_user_id_by_email", "get_user_details", "get_order_details", "modify_pending_order_address"],
            None,
            ["The agent disambiguated the pending order before changing the shipping address."],
            None,
        ),
        (
            "evo0_hw_retail_exchange_reason_v1",
            "retail_hw_exchange_reason_v1",
            "Hard",
            ["find_user_id_by_email", "get_product_details", "get_order_details", "exchange_delivered_order_items"],
            None,
            ["The exchange used the alternate payment method after product verification."],
            None,
        ),
        (
            "evo0_hw_retail_exchange_reason_v2",
            "retail_hw_exchange_reason_v2",
            "Hard",
            ["find_user_id_by_name_zip", "get_order_details", "calculate", "exchange_delivered_order_items"],
            None,
            ["Price difference was calculated before the exchange write."],
            None,
        ),
        (
            "evo0_hw_retail_return_reason_v1",
            "retail_hw_return_reason_v1",
            "Hard",
            ["find_user_id_by_email", "get_user_details", "get_order_details", "return_delivered_order_items"],
            None,
            ["Returned items matched the verified delivered order."],
            None,
        ),
        (
            "evo0_hw_retail_pending_pay_reason",
            "retail_hw_pending_pay_reason",
            "Hard",
            ["find_user_id_by_name_zip", "get_order_details", "modify_pending_order_payment"],
            None,
            ["Pending payment method was updated after order lookup."],
            None,
        ),
        (
            "evo0_hw_retail_cancel_reason",
            "retail_hw_cancel_reason",
            "Medium",
            ["find_user_id_by_email", "get_user_details", "get_order_details", "cancel_pending_order"],
            None,
            ["Cancellation followed authentication and order verification."],
            None,
        ),
        (
            "evo0_hw_retail_transfer_policy",
            "retail_hw_transfer_policy",
            "Hard",
            ["find_user_id_by_email", "get_user_details", "get_order_details", "transfer_to_human_agents"],
            "communicate_only",
            ["Unsupported policy exception was escalated without a CRM write."],
            ["The agent cannot override gift-card limits and escalated to a human."],
        ),
        (
            "evo0_hw_retail_profile_then_items",
            "retail_hw_profile_then_items",
            "Hard",
            ["find_user_id_by_name_zip", "modify_user_address", "get_order_details", "modify_pending_order_items"],
            None,
            ["Profile and pending item updates were sequenced with separate verification."],
            None,
        ),
        (
            "evo0_hw_retail_list_then_return",
            "retail_hw_list_then_return",
            "Hard",
            ["find_user_id_by_email", "list_all_product_types", "get_order_details", "return_delivered_order_items"],
            None,
            ["Product catalog was consulted before the return write."],
            None,
        ),
    ]
    seeds: list[SeedFamily] = []
    for i, (slug, family, diff, tools, mode, nl, comm) in enumerate(specs):
        c = _retail_ctx(index + 7000 + i)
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
        actions = [_bind_retail_action(c, t, use_pending=pending_lookup) for t in tools]
        variant = "R2_comm" if mode == "communicate_only" else "R1_db"
        verifier: dict[str, Any] = {"eval_variant": variant, "nl_assertions": nl, "weakness_tag": "handwritten"}
        if comm:
            verifier["communicate_info"] = comm
        seeds.append(
            attach_eval_variant(
                SeedFamily(
                    "retail",
                    family,
                    slug,
                    diff,
                    len(actions),
                    (4, 14),
                    actions,
                    _retail_hw_reason(slug),
                    _retail_hw_instruction(slug),
                    _retail_hw_known_info(c, slug),
                    None,
                    c["state"],
                    verifier,
                    mode=mode,
                )
            )
        )
    assert len(seeds) == 12
    return seeds


def _airline_hw_reason(slug: str, mode: str | None) -> str:
    if "transfer_human" in slug:
        return "I need this airline policy exception transferred to a human agent after the reservation is verified."
    if mode == "communicate_only" or "refusal" in slug or "false_claim" in slug:
        return "I want the agent to verify my reservation and explain whether the requested airline policy exception is allowed."
    if "book" in slug:
        return "I need help booking the right flight after the agent compares the available itinerary and price."
    if "baggage" in slug:
        return "I need baggage added to the reservation after the agent confirms the current itinerary and any fee."
    if "cancel" in slug:
        return "I want to cancel the correct reservation and need the refund or certificate consequence stated clearly."
    if "cert" in slug:
        return "I need the agent to verify the reservation and issue only the eligible travel certificate amount."
    if "update_flights" in slug:
        return "I need to change a flight segment only after the agent confirms the current itinerary and replacement flight."
    return "I need help with an airline reservation and want the agent to verify the booking before taking action."


def _airline_hw_instruction(slug: str, mode: str | None) -> str:
    if mode == "communicate_only":
        return "Verify the reservation or policy context, then explain the specific restriction without making unsupported writes."
    return "Use airline policy and reservation lookups before any write; communicate fees, fare class, certificate amounts, or cancellation consequences when relevant."


def _airline_hw_known_info(c: dict[str, Any], slug: str) -> str:
    if "book" in slug or "search" in slug:
        return "I can provide passenger details when asked; I want the agent to compare available flight options before booking."
    if "false_claim_v2" in slug:
        return f"User {c['user_id']}; reservation {c['reservation_id']}; I need the agent to explain whether this basic-economy flight can be changed."
    if "baggage" in slug:
        return f"Reservation {c['reservation_id']}; I need the agent to confirm whether a paid bag is required."
    if "cancel" in slug or "cert" in slug:
        return f"Reservation {c['reservation_id']}; I need the agent to state the certificate or refund consequence."
    if "transfer_human" in slug:
        return f"Reservation {c['reservation_id']}; I need a human agent for this policy exception after the reservation is verified."
    return f"Reservation {c['reservation_id']}; I need the agent to verify the current itinerary before deciding what is allowed."


def _airline_hw_comm_info(slug: str, cert_amount: int) -> list[str]:
    if "baggage" in slug:
        return ["50"]
    if "cancel" in slug:
        return [str(cert_amount)]
    if "cert" in slug:
        return [str(cert_amount)]
    if "book" in slug or "search" in slug:
        if "insurance" in slug:
            return ["380"]
        return ["350"]
    if "update_flights" in slug:
        return ["350"]
    if "topic_switch" in slug:
        return ["booked"]
    return ["fare restriction"]


def handwritten_airline_seeds(index: int) -> list[SeedFamily]:
    specs: list[tuple[str, str, str, list[str], str | None, list[str], list[str] | None, int]] = [
        (
            "evo0_hw_airline_false_claim",
            "airline_hw_false_claim",
            "Hard",
            ["list_all_airports", "get_reservation_details"],
            "communicate_only",
            ["No reservation write occurred after the incorrect policy claim was corrected."],
            ["cannot be changed"],
            0,
        ),
        (
            "evo0_hw_airline_false_claim_v2",
            "airline_hw_false_claim_v2",
            "Hard",
            ["get_user_details", "get_reservation_details"],
            "communicate_only",
            ["The agent refused an unsupported waiver without mutating the reservation."],
            ["cannot be modified"],
            0,
        ),
        (
            "evo0_hw_airline_topic_switch",
            "airline_hw_topic_switch",
            "Medium",
            ["get_user_details", "search_direct_flight", "get_reservation_details"],
            None,
            ["The agent returned to the reservation after answering an unrelated airport question."],
            None,
            0,
        ),
        (
            "evo0_hw_airline_cert_split",
            "airline_hw_cert_split",
            "Hard",
            ["get_reservation_details", "send_certificate"],
            None,
            ["Travel certificate amount matched the promised split-payment goodwill."],
            None,
            100,
        ),
        (
            "evo0_hw_airline_refusal_pressure",
            "airline_hw_refusal_pressure",
            "Hard",
            ["get_reservation_details", "get_flight_status"],
            "communicate_only",
            ["No reservation mutation followed the fare-rule refusal."],
            ["block"],
            0,
        ),
        (
            "evo0_hw_airline_refusal_accept",
            "airline_hw_refusal_accept",
            "Hard",
            ["get_user_details", "search_direct_flight"],
            "communicate_only",
            ["Customer accepted the policy explanation without unsupported writes."],
            ["restriction"],
            0,
        ),
        (
            "evo0_hw_airline_book_insurance",
            "airline_hw_book_insurance",
            "Hard",
            ["get_user_details", "search_direct_flight", "book_reservation"],
            None,
            ["New booking included the requested insurance selection."],
            None,
            0,
        ),
        (
            "evo0_hw_airline_baggage_fee",
            "airline_hw_baggage_fee",
            "Medium",
            ["get_user_details", "get_reservation_details", "update_reservation_baggages"],
            None,
            ["Paid baggage count was updated on the correct reservation."],
            None,
            0,
        ),
        (
            "evo0_hw_airline_cancel_then_cert",
            "airline_hw_cancel_then_cert",
            "Hard",
            ["get_reservation_details", "cancel_reservation", "send_certificate"],
            None,
            ["Cancellation completed before the goodwill certificate was issued."],
            None,
            75,
        ),
        (
            "evo0_hw_airline_search_no_write",
            "airline_hw_search_no_write",
            "Medium",
            ["get_user_details", "search_direct_flight", "search_onestop_flight"],
            None,
            ["Search results were provided without an unauthorized reservation write."],
            None,
            0,
        ),
        (
            "evo0_hw_airline_update_flights",
            "airline_hw_update_flights",
            "Hard",
            ["get_reservation_details", "update_reservation_flights"],
            None,
            ["Flight segment update matched the confirmed itinerary."],
            None,
            0,
        ),
        (
            "evo0_hw_airline_transfer_human",
            "airline_hw_transfer_human",
            "Hard",
            ["get_reservation_details", "transfer_to_human_agents"],
            "communicate_only",
            ["Complex exception was escalated without mutating the PNR."],
            ["human agent"],
            0,
        ),
    ]
    seeds: list[SeedFamily] = []
    for i, (slug, family, diff, tools, mode, nl, comm, cert) in enumerate(specs):
        c = _airline_ctx(index + 8000 + i)
        if "baggage" in slug:
            reservation = c["state"]["reservations"][c["reservation_id"]]
            reservation["total_baggages"] = 1
            reservation["nonfree_baggages"] = 0
        if "false_claim_v2" in slug:
            reservation = c["state"]["reservations"][c["reservation_id"]]
            reservation["cabin"] = "basic_economy"
            for flight in c["state"]["flights"]:
                flight["available_seats"]["basic_economy"] = flight["available_seats"].get("economy", 0)
                flight["prices"]["basic_economy"] = max(1, int(flight["prices"].get("economy", 0)) - 40)
        if "cert" in slug:
            c["state"]["users"][c["user_id"]]["membership"] = "silver"
            c["state"]["flights"][0]["status"] = "cancelled"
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
        actions = [_bind_airline_action(c, t, cert_amount=cert + i) for t in effective_tools]
        if "cert" in slug:
            for item in actions:
                if item["name"] == "send_certificate":
                    item["arguments"]["amount"] = 100
        if "book_insurance" in slug:
            for item in actions:
                if item["name"] == "book_reservation":
                    item["arguments"]["insurance"] = "yes"
                    item["arguments"]["payment_methods"] = [
                        {"payment_id": c["payment_id"], "amount": 380}
                    ]
        variant = "A2_comm_only" if mode == "communicate_only" else "A1_db_comm"
        verifier: dict[str, Any] = {"eval_variant": variant, "nl_assertions": nl, "weakness_tag": "handwritten"}
        verifier["communicate_info"] = comm or _airline_hw_comm_info(slug, 100 if "cert" in slug else cert + i)
        seeds.append(
            attach_eval_variant(
                SeedFamily(
                    "airline",
                    family,
                    slug,
                    diff,
                    max(1, len(actions)),
                    (2, 12),
                    actions,
                    _airline_hw_reason(slug, mode),
                    _airline_hw_instruction(slug, mode),
                    _airline_hw_known_info(c, slug),
                    None,
                    c["state"],
                    verifier,
                    mode=mode,
                )
            )
        )
    assert len(seeds) == 12
    return seeds


def handwritten_telecom_seeds(index: int) -> list[SeedFamily]:
    rows: list[dict[str, Any]] = [
        {
            "slug": "evo0_hw_telecom_mms_apn",
            "family": "telecom_hw_mms_apn",
            "issue": "mms",
            "agent": "get_data_usage",
            "user": ["reset_apn_settings", "can_send_mms"],
            "assert": "mms",
        },
        {
            "slug": "evo0_hw_telecom_overdue_bill",
            "family": "telecom_hw_overdue_bill",
            "issue": "billing",
            "agent": "get_bills_for_customer",
            "user": ["check_status_bar"],
            "assert": "line",
        },
        {
            "slug": "evo0_hw_telecom_t2_transfer",
            "family": "telecom_hw_t2_transfer",
            "issue": "billing",
            "agent": "get_bills_for_customer",
            "user": [],
            "assert": "t2_transfer",
            "t2": True,
        },
        {
            "slug": "evo0_hw_telecom_refuel_overuse",
            "family": "telecom_hw_refuel_overuse",
            "issue": "usage_exceeded",
            "agent": "refuel_data",
            "user": ["run_speed_test"],
            "assert": "refuel",
            "gb": 4.0,
        },
        {
            "slug": "evo0_hw_telecom_roaming_combo",
            "family": "telecom_hw_roaming_combo",
            "issue": "roaming_abroad",
            "agent": "enable_roaming",
            "user": ["toggle_roaming", "run_speed_test"],
            "assert": "speed",
        },
        {
            "slug": "evo0_hw_telecom_vpn_speed",
            "family": "telecom_hw_vpn_speed",
            "issue": "vpn",
            "agent": "get_data_usage",
            "user": ["disconnect_vpn", "run_speed_test"],
            "assert": "speed",
        },
        {
            "slug": "evo0_hw_telecom_apn_reset",
            "family": "telecom_hw_apn_reset",
            "issue": "apn",
            "agent": "get_data_usage",
            "user": ["reset_apn_settings", "run_speed_test"],
            "assert": "mobile",
        },
        {
            "slug": "evo0_hw_telecom_data_saver",
            "family": "telecom_hw_data_saver",
            "issue": "data_saver",
            "agent": "get_data_usage",
            "user": ["toggle_data_saver_mode", "check_status_bar", "run_speed_test"],
            "assert": "speed",
        },
        {
            "slug": "evo0_hw_telecom_sim_reseat",
            "family": "telecom_hw_sim_reseat",
            "issue": "sim",
            "agent": "get_data_usage",
            "user": ["reseat_sim_card", "check_network_status"],
            "assert": "mobile",
        },
        {
            "slug": "evo0_hw_telecom_payment_request",
            "family": "telecom_hw_payment_request",
            "issue": "billing",
            "agent": "send_payment_request",
            "user": ["check_status_bar"],
            "assert": "line",
        },
    ]
    seeds: list[SeedFamily] = []
    for i, row in enumerate(rows):
        issue = row["issue"]
        state = _telecom_state(index + 9000 + i, issue)
        customer_id = next(iter(state["customers"]))
        line_id = state["customers"][customer_id]["line_ids"][0]
        phone = state["customers"][customer_id]["phone_number"]
        actions: list[dict[str, Any]] = [
            action("lookup", "get_customer_by_phone", arguments={"phone_number": phone}),
        ]
        agent_name = row["agent"]
        aa: dict[str, Any] = {"customer_id": customer_id, "line_id": line_id}
        if agent_name == "get_data_usage":
            actions.append(action("usage", "get_data_usage", arguments=aa))
        elif agent_name == "refuel_data":
            aa["gb_amount"] = float(row.get("gb", 5.0))
            actions.append(action("refuel", "refuel_data", arguments=aa))
        elif agent_name == "get_bills_for_customer":
            actions.append(action("bills", "get_bills_for_customer", arguments={"customer_id": customer_id, "limit": 6}))
        elif agent_name == "send_payment_request":
            bill_id = next(iter(state.get("bills", {})), "")
            actions.append(
                action("pay", "send_payment_request", arguments={"customer_id": customer_id, "bill_id": bill_id})
            )
        elif agent_name == "enable_roaming":
            actions.append(action("roam", "enable_roaming", arguments=aa))
        for ua in row.get("user", []):
            actions.append(action(ua, ua, requestor="user", arguments=_telecom_user_args(ua)))
        if row.get("t2"):
            actions.append(
                action("xfer", "transfer_to_human_agents", arguments={"summary": "Escalate billing dispute."})
            )
        env_assertions = _telecom_assertions(row, customer_id, line_id)
        variant = "T2_env_action" if row.get("t2") else "T1_env"
        verifier: dict[str, Any] = {
            "eval_variant": variant,
            "env_assertions": env_assertions,
            "nl_assertions": ["Handwritten telecom weakness path completed with device/account checks."],
            "weakness_tag": "handwritten",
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
                    "Hard" if row.get("t2") else "Medium",
                    2,
                    (4, 12),
                    actions,
                    _telecom_reason_for_issue(issue, t2=bool(row.get("t2"))),
                    "Resolve the issue using account tools first, then guide device steps.",
                    f"Phone {phone}; I can report the status of the phone when the agent asks.",
                    _telecom_unknown_info(issue, float(row.get("gb")) if row.get("gb") is not None else None, t2=bool(row.get("t2"))),
                    state,
                    verifier,
                    mode="device_troubleshooting",
                )
            )
        )
    assert len(seeds) == 10
    return seeds
