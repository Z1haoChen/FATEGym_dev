"""Airline conditional user playbooks (surface-only)."""

from __future__ import annotations

from fategym_taskgen.synthesize import SeedFamily

_AIRLINE_CONDITIONAL: dict[str, list[str]] = {
    "airline_refusal_communicate_only": [
        (
            "You want to change a restricted reservation that may be blocked by fare rules. "
            "If the agent says the fare rules block the change, ask for a clear explanation. "
            "Do not insist on an unsupported exception unless policy allows."
        ),
    ],
    "airline_search_onestop_book": [
        (
            "You need a one-stop itinerary. If the agent finds a suitable option, confirm passenger "
            "details and baggage before authorizing payment."
        ),
    ],
    "airline_status_then_update": [
        (
            "Confirm the current flight status first. Only approve a flight change after the agent "
            "quotes the updated itinerary and any fare difference."
        ),
    ],
    "airline_baggage_one_paid": [
        (
            "You want one additional paid bag. If the agent quotes a fee, confirm the payment method "
            "before the baggage update is submitted."
        ),
    ],
    "airline_certificate_50": [
        (
            "You expect a travel certificate for the inconvenience described. "
            "If the agent offers a certificate, confirm the amount before closing the case."
        ),
    ],
    "airline_certificate_100": [
        (
            "You are asking for compensation after a service issue on an existing reservation. "
            "Accept only a certificate that matches what the agent can issue under policy."
        ),
    ],
    "airline_cancel_terminal": [
        (
            "You need to cancel the reservation entirely. If cancellation is allowed, "
            "confirm refund timing; do not request a new booking in the same call."
        ),
    ],
    "airline_passenger_name_fix": [
        (
            "Correct the passenger legal name on the reservation. Provide spelling if asked; "
            "do not change flights unless the agent says it is required."
        ),
    ],
    "airline_airports_search_book": [
        (
            "You are flexible on airports within the metro area. Approve the search the agent proposes, "
            "then confirm dates and cabin before booking."
        ),
    ],
    "airline_calculate_roundtrip": [
        (
            "Ask for a fare estimate before committing. Book only after the agent shows the calculated total."
        ),
    ],
    "airline_update_then_certificate": [
        (
            "You want a flight change and a goodwill certificate. Complete the change first; "
            "ask for the certificate only after the reservation reflects the new flights."
        ),
    ],
    "airline_search_direct_update": [
        (
            "You prefer a direct flight on the same date. If no direct is available, ask for the closest "
            "available option the agent can actually book before approving an update."
        ),
    ],
    "airline_transfer_exception": [
        (
            "You believe you deserve an exception to fare rules. Pressure once, then accept a clear explanation "
            "or human transfer without unsupported writes."
        ),
    ],
    "airline_dual_certificate": [
        (
            "You reference two separate inconveniences. If the agent can issue only one certificate, "
            "ask which policy limit applies rather than demanding duplicate writes."
        ),
    ],
}


_GENERIC_AIRLINE: list[str] = [
    (
        "State your reservation goal in one sentence. "
        "If the agent asks for IDs or dates, provide them promptly. "
        "If a change is refused, ask which fare rule blocks it before accepting."
    ),
    (
        "You are flexible on timing but not on policy violations. "
        "Follow search and update steps; confirm baggage or certificate details when offered."
    ),
    (
        "For refusal scenarios: pressure once for an exception, then accept a clear policy explanation. "
        "Do not request unsupported writes after a refusal."
    ),
]


def pick_airline_playbook(seed: SeedFamily, index: int) -> str | None:
    fam = seed.family
    if "refusal" in fam or seed.eval_variant == "A2_comm_only" or seed.mode == "communicate_only":
        templates = _AIRLINE_CONDITIONAL.get("airline_refusal_communicate_only") or _GENERIC_AIRLINE
    else:
        templates = _AIRLINE_CONDITIONAL.get(fam) or _GENERIC_AIRLINE
    return templates[index % len(templates)]
