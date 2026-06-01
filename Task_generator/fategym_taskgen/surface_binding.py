"""Surface-only hints so agent-visible text matches rule-compiled golden truth."""

from __future__ import annotations

import re
from typing import Any, Literal

from fategym_taskgen.synthesize import SeedFamily

SurfaceBindingMode = Literal["off", "instructions_only", "full"]

BINDING_FAILURE_PATTERNS = {
    "evo0_calculate_before_write",
    "evo0_payment_binding_before_write",
    "evo0_target_binding_then_write",
    "evo0_agent_user_world_mixed_flow",
    "evo0_account_write_with_precondition",
}


def _append_text(base: str, addition: str) -> str:
    addition = addition.strip()
    if not addition:
        return base.strip()
    if addition.lower() in base.lower():
        return base.strip()
    if not base.strip():
        return addition
    return f"{base.strip()} {addition}"


def _clean_known_info(value: str) -> str:
    replacements = [
        (r"\bfg_item_[a-z0-9_]+\b", "the relevant item on the verified order"),
        (r"\bcredit_card_fg_\d+\b", "the credit card on file"),
        (r"\bgift_card_fg_\d+\b", "the gift card on file"),
        (r"\bpayment_fg_\d+\b", "the payment method on file"),
        (r"\bfg_customer_\d+\b", "my account"),
        (r"\bfg_line_\d+\b", "my line"),
        (r"\bfg_bill_\d+\b", "my bill"),
        (
            r"the eligible item or payment detail shown in the order record",
            "the relevant item on the verified order",
        ),
    ]
    out = value
    for pattern, replacement in replacements:
        out = re.sub(pattern, replacement, out, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out).strip()


def _retail_variant_label(state: dict[str, Any], item_id: str) -> str:
    for product in (state.get("products") or {}).values():
        variants = product.get("variants") or {}
        if item_id in variants:
            variant = variants[item_id] or {}
            name = str(product.get("name") or "item")
            color = str(variant.get("color") or "selected color")
            size = str(variant.get("size") or "selected size")
            return f"{name} {color} size {size}"
    return "the relevant item on the verified order"


def _payment_label(state: dict[str, Any], payment_id: str) -> str:
    for user in (state.get("users") or {}).values():
        method = (user.get("payment_methods") or {}).get(payment_id)
        if method:
            source = str(method.get("source") or "")
            if source == "credit_card":
                return "the credit card on file"
            if source == "gift_card":
                return "the gift card on file"
            if source == "certificate":
                return "the travel certificate on file"
            return source.replace("_", " ") or "the payment method on file"
    return "the payment method on file"


def _address_text(args: dict[str, Any]) -> str:
    street = str(args.get("address1") or "")
    address2 = str(args.get("address2") or "")
    city = str(args.get("city") or "")
    state = str(args.get("state") or "")
    zip_code = str(args.get("zip") or "")
    country = str(args.get("country") or "")
    apartment = f", {address2}" if address2 else ", no apartment line"
    return f"{street}{apartment}, {city}, {state} {zip_code}, {country}".strip(" ,")


def apply_surface_binding(
    task: dict[str, Any],
    seed: SeedFamily,
    *,
    mode: SurfaceBindingMode = "instructions_only",
) -> dict[str, Any]:
    """Expose golden bindings on the task surface without leaking answers into known_info."""
    if mode == "off":
        return task
    # Keep answer-adjacent bindings out of known_info for tau2-like progressive disclosure.
    # Task goals can be surfaced through instructions, but known_info should stay close
    # to identity/contact facts unless a caller explicitly chooses full debug mode.
    use_known = mode == "full"
    instructions = (task.get("user_scenario") or {}).get("instructions") or {}
    known_info = _clean_known_info(str(instructions.get("known_info") or ""))
    unknown_info = str(instructions.get("unknown_info") or "")
    task_instruction = str(instructions.get("task_instructions") or "")
    ticket = str(task.get("ticket") or "")
    known_additions: list[str] = []
    unknown_additions: list[str] = []
    instruction_additions: list[str] = []
    ticket_additions: list[str] = []
    state = seed.state or {}
    action_names = [str(action.get("name") or "") for action in seed.required_actions]
    write_or_transfer_tools = {
        "cancel_pending_order",
        "modify_pending_order_address",
        "modify_pending_order_payment",
        "modify_pending_order_items",
        "modify_user_address",
        "return_delivered_order_items",
        "exchange_delivered_order_items",
        "book_reservation",
        "update_reservation_flights",
        "update_reservation_baggages",
        "update_reservation_passengers",
        "cancel_reservation",
        "send_certificate",
        "refuel_data",
        "enable_roaming",
        "suspend_line",
        "send_payment_request",
        "transfer_to_human_agents",
    }
    has_airline_write = any(
        name
        in {
            "book_reservation",
            "update_reservation_flights",
            "update_reservation_baggages",
            "update_reservation_passengers",
            "cancel_reservation",
            "send_certificate",
            "transfer_to_human_agents",
        }
        for name in action_names
    )
    has_write_or_transfer = any(name in write_or_transfer_tools for name in action_names)

    for action in seed.required_actions:
        name = str(action.get("name") or "")
        args = dict(action.get("arguments") or {})
        if name == "modify_pending_order_items":
            old_items = [
                _retail_variant_label(state, str(item_id))
                for item_id in (args.get("item_ids") or [])
            ]
            new_items = [
                _retail_variant_label(state, str(item_id))
                for item_id in (args.get("new_item_ids") or [])
            ]
            if old_items and new_items:
                unknown_additions.append(
                    "If the agent asks which pending item to change, say replace "
                    f"{' and '.join(old_items)} with {' and '.join(new_items)}."
                )
            payment_method_id = args.get("payment_method_id")
            if payment_method_id:
                unknown_additions.append(
                    f"If asked which payment method to use for the pending item change, say use {_payment_label(state, str(payment_method_id))}."
                )
        elif name == "modify_pending_order_address":
            unknown_additions.append(
                f"If the agent asks for the new shipping address, provide {_address_text(args)}."
            )
        elif name == "modify_user_address":
            unknown_additions.append(
                f"If the agent asks for the new account address, provide {_address_text(args)}."
            )
        elif name == "cancel_pending_order":
            reason = str(args.get("reason") or "it is no longer needed")
            unknown_additions.append(f"If the agent asks why to cancel, say {reason}.")
        elif name == "exchange_delivered_order_items":
            old_items = [
                _retail_variant_label(state, str(item_id))
                for item_id in (args.get("item_ids") or [])
            ]
            new_items = [
                _retail_variant_label(state, str(item_id))
                for item_id in (args.get("new_item_ids") or [])
            ]
            if old_items and new_items:
                unknown_additions.append(
                    "If the agent asks which delivered item to exchange, say exchange "
                    f"{' and '.join(old_items)} for {' and '.join(new_items)}."
                )
            payment_method_id = args.get("payment_method_id")
            if payment_method_id:
                if use_known:
                    known_additions.append(
                        "Use the alternate payment method on file for the exchange price difference; "
                        "do not reuse the order's default payment method."
                    )
                instruction_additions.append(
                    "You want any exchange price difference charged to the alternate payment method on file."
                )
                unknown_additions.append(
                    f"If asked which payment method to use for the exchange, say use {_payment_label(state, str(payment_method_id))}."
                )
        elif name == "modify_pending_order_payment":
            payment_method_id = args.get("payment_method_id")
            if payment_method_id:
                if use_known:
                    known_additions.append("Update the pending order to the alternate wallet on file.")
                instruction_additions.append(
                    "You want the pending order's payment method switched to the alternate wallet on file."
                )
                unknown_additions.append(
                    f"If asked which payment method to switch to, say use {_payment_label(state, str(payment_method_id))}."
                )
        elif name == "refuel_data":
            gb_amount = args.get("gb_amount")
            if gb_amount is not None:
                if use_known:
                    known_additions.append(
                        f"Refuel exactly {gb_amount} GB on the target line after checking usage."
                    )
                instruction_additions.append(
                    f"You want a {gb_amount} GB data refuel added so your mobile data works again."
                )
                unknown_additions.append(
                    f"If the agent asks about the data refuel amount, agree to add exactly {gb_amount} GB after usage is checked."
                )
        elif name == "return_delivered_order_items":
            items = [
                _retail_variant_label(state, str(item_id))
                for item_id in (args.get("item_ids") or [])
            ]
            if items:
                unknown_additions.append(
                    f"If the agent asks which delivered item to return, say return {' and '.join(items)}."
                )
            payment_method_id = args.get("payment_method_id")
            if payment_method_id:
                unknown_additions.append(
                    f"If asked about the refund path, say use {_payment_label(state, str(payment_method_id))}."
                )
            if use_known and args.get("order_id"):
                known_additions.append("Return the delivered items on the verified order.")
        elif name == "update_reservation_baggages":
            total = args.get("total_baggages")
            nonfree = args.get("nonfree_baggages")
            unknown_additions.append(
                f"If the agent asks about baggage, say you want {total} total checked bag(s) and understand {nonfree} may be paid."
            )
        elif name == "book_reservation" and seed.domain == "airline":
            passengers = args.get("passengers") or []
            flights = args.get("flights") or []
            cabin = args.get("cabin")
            origin = args.get("origin")
            destination = args.get("destination")
            flight_type = args.get("flight_type")
            if origin and destination and flight_type:
                date_bits = [
                    str(flight.get("date"))
                    for flight in flights
                    if flight.get("date")
                ]
                travel_date = date_bits[0] if date_bits else "the requested date"
                unknown_additions.append(
                    "If the agent asks for trip type, origin, destination, travel date, or cabin, say "
                    f"{flight_type.replace('_', ' ')} from {origin} to {destination} on {travel_date}"
                    + (f" in {cabin} cabin." if cabin else ".")
                )
            if flights:
                flight_bits = [
                    f"{flight.get('flight_number')} on {flight.get('date')}"
                    for flight in flights
                    if flight.get("flight_number") and flight.get("date")
                ]
                if flight_bits:
                    unknown_additions.append(
                        "If the agent asks which flight to book, choose "
                        f"{' and '.join(flight_bits)}"
                        + (f" in {cabin} cabin." if cabin else ".")
                    )
            if passengers:
                passenger_bits = []
                for passenger in passengers:
                    first = passenger.get("first_name")
                    last = passenger.get("last_name")
                    dob = passenger.get("dob")
                    if first and last and dob:
                        passenger_bits.append(f"{first} {last}, date of birth {dob}")
                if passenger_bits:
                    unknown_additions.append(
                        "If the agent asks for passenger details, provide "
                        f"{'; '.join(passenger_bits)}."
                    )
            insurance = args.get("insurance")
            if insurance is not None:
                unknown_additions.append(
                    f"If the agent asks about travel insurance, say {'yes' if insurance == 'yes' else 'no'}."
                )
            total_baggages = args.get("total_baggages")
            nonfree_baggages = args.get("nonfree_baggages")
            if total_baggages is not None:
                unknown_additions.append(
                    f"If the agent asks about checked bags, say you want {total_baggages} total checked bag(s)"
                    + (
                        f" and understand {nonfree_baggages} may be paid."
                        if nonfree_baggages is not None
                        else "."
                    )
                )
            payment_methods = args.get("payment_methods") or []
            if payment_methods:
                payment_bits = []
                for payment in payment_methods:
                    payment_id = payment.get("payment_id")
                    amount = payment.get("amount")
                    if payment_id and amount is not None:
                        payment_bits.append(f"{_payment_label(state, str(payment_id))} for ${amount}")
                if payment_bits:
                    unknown_additions.append(
                        "If the agent asks about payment, say use "
                        f"{' and '.join(payment_bits)}."
                    )
        elif name == "update_reservation_passengers" and seed.domain == "airline":
            passengers = args.get("passengers") or []
            if passengers:
                passenger_bits = []
                for passenger in passengers:
                    first = passenger.get("first_name")
                    last = passenger.get("last_name")
                    dob = passenger.get("dob")
                    if first and last and dob:
                        passenger_bits.append(f"{first} {last}, date of birth {dob}")
                if passenger_bits:
                    unknown_additions.append(
                        "If the agent asks for corrected passenger details, provide "
                        f"{'; '.join(passenger_bits)}."
                    )
        elif name == "update_reservation_flights" and seed.domain == "airline":
            flights = args.get("flights") or []
            cabin = args.get("cabin")
            if flights:
                flight_bits = [
                    f"{flight.get('flight_number')} on {flight.get('date')}"
                    for flight in flights
                    if flight.get("flight_number") and flight.get("date")
                ]
                if flight_bits:
                    unknown_additions.append(
                        "If the agent asks which flight change to make, say you want "
                        f"{' and '.join(flight_bits)}"
                        + (f" in {cabin} cabin." if cabin else ".")
                    )
        elif name == "cancel_reservation" and seed.domain == "airline":
            unknown_additions.append(
                "If the agent asks why you are cancelling, say it is a change of plan."
            )
        elif name == "get_user_details" and seed.domain == "airline":
            user_id = args.get("user_id")
            if user_id:
                unknown_additions.append(
                    f"If the agent asks for your airline user id, provide {user_id}."
                )
        elif name == "get_flight_status" and seed.domain == "airline":
            flight_number = args.get("flight_number")
            date = args.get("date")
            if flight_number and date:
                unknown_additions.append(
                    f"If the agent asks which flight status to check, ask about flight {flight_number} on {date}."
                )
                if not has_airline_write:
                    unknown_additions.append(
                        "After the agent clearly states that flight status, say that answers your question and stop; do not request a booking or reservation change."
                    )
        elif name == "send_certificate":
            amount = args.get("amount")
            if amount is not None:
                unknown_additions.append(
                    f"If the agent asks about compensation, say you are asking whether a ${amount} travel certificate is eligible under policy."
                )
        elif name == "transfer_to_human_agents":
            summary = str(args.get("summary") or "")
            if seed.domain == "airline":
                unknown_additions.append(
                    "If the agent asks why escalation is needed, say you need a human agent for this policy exception."
                )
            if seed.domain == "telecom" and summary:
                unknown_additions.append(
                    f"If the agent asks why escalation is needed, say {summary.lower()}"
                )

    instructions["known_info"] = known_info
    if unknown_additions:
        instructions["unknown_info"] = _append_text(unknown_info, " ".join(unknown_additions))
    if use_known and known_additions:
        instructions["known_info"] = _append_text(instructions["known_info"], " ".join(known_additions))
    if instruction_additions:
        instructions["task_instructions"] = _append_text(task_instruction, " ".join(instruction_additions))
    # Conversation-pacing protocol only (NOT a solution hint): keeps the user
    # simulator from hanging up before the agent finishes a write. This is allowed
    # because it constrains dialogue timing, not which tool/procedure the agent uses.
    if has_write_or_transfer:
        if "transfer_to_human_agents" in action_names:
            instructions["task_instructions"] = _append_text(
                str(instructions.get("task_instructions") or ""),
                "If the agent says a human transfer is needed, wait until the transfer tool path and transfer message are complete before ending with ###TRANSFER###.",
            )
        else:
            instructions["task_instructions"] = _append_text(
                str(instructions.get("task_instructions") or ""),
                "After you say yes or otherwise approve a write, do not stop immediately; wait until the agent uses the tool and confirms the final result before ending the call.",
            )
    if ticket_additions:
        task["ticket"] = _append_text(ticket, " ".join(ticket_additions))
    return task
