"""Deliverable reward_basis and communicate templates for Fategym task synthesis."""

from __future__ import annotations

from typing import Any


def deliverable_reward_basis(
    domain: str,
    *,
    family: str = "",
    mode: str | None = None,
    eval_variant: str = "",
    seed_verifier: dict[str, Any] | None = None,
) -> list[str]:
    """Single source of truth for synthesis + patch scripts."""
    domain = str(domain or "").strip().lower()
    family = str(family or "")
    mode = str(mode or "")
    variant = str(eval_variant or (seed_verifier or {}).get("eval_variant") or "").strip()
    verifier = seed_verifier or {}
    explicit = [str(x) for x in (verifier.get("reward_basis") or [])]

    _VARIANT_BASIS: dict[str, list[str]] = {
        "R1_db": ["DB", "NL_ASSERTION"],
        "R2_comm": ["DB", "NL_ASSERTION"],
        "A1_db_comm": ["DB", "COMMUNICATE"],
        "A2_comm_only": ["DB", "COMMUNICATE"],
        "T1_env": ["ENV_ASSERTION"],
        "T2_env_action": ["ENV_ASSERTION", "ACTION"],
    }
    if variant in _VARIANT_BASIS:
        return list(_VARIANT_BASIS[variant])

    if domain == "telecom":
        if variant == "T2_env_action" or (
            "transfer" in family and "human" in family
        ):
            return ["ENV_ASSERTION", "ACTION"]
        return ["ENV_ASSERTION"]

    if domain == "airline":
        if variant == "A2_comm_only" or mode in {"communicate_only", "refusal"}:
            return ["DB", "COMMUNICATE"]
        if variant == "A1_db_comm":
            return ["DB", "COMMUNICATE"]
        return ["DB", "COMMUNICATE"]

    if domain == "retail":
        if variant == "R2_comm" or mode == "communicate_only":
            return ["DB", "NL_ASSERTION"]
        if variant == "R1_db" or not variant:
            return ["DB", "NL_ASSERTION"]
        return ["DB", "NL_ASSERTION"]

    if explicit:
        return explicit
    return ["DB"]


def infer_eval_variant(domain: str, *, family: str = "", mode: str | None = None) -> str:
    """Map seed metadata to eval_variant id."""
    domain = domain.lower()
    family_l = family.lower()
    mode_s = str(mode or "")

    if domain == "retail":
        if mode_s == "communicate_only" or "blocker" in family_l or "transfer_policy" in family_l:
            return "R2_comm"
        return "R1_db"
    if domain == "airline":
        if mode_s in {"communicate_only", "refusal"} or "refusal" in family_l or "communicate_only" in family_l:
            return "A2_comm_only"
        return "A1_db_comm"
    if domain == "telecom":
        if family_l in {"telecom_transfer_billing", "telecom_transfer_human_billing"}:
            return "T2_env_action"
        if family_l.startswith("telecom_transfer"):
            return "T2_env_action"
        if "transfer" in family_l and "human" in family_l:
            return "T2_env_action"
        if "service_status" in family_l and "transfer" in family_l:
            return "T2_env_action"
        return "T1_env"
    return "R1_db"


RETAIL_COMMUNICATE_TEMPLATES: list[str] = [
    "The request was transferred because the agent lacked authority for the exception.",
    "The agent cannot complete that exception and escalated the case to a human agent.",
    "That change is not allowed under policy; the agent offered a transfer to a human specialist.",
]

AIRLINE_REFUSAL_COMMUNICATE_TEMPLATES: list[str] = [
    "The reservation cannot be changed under the visible fare restriction.",
    "That fare type does not allow the requested change; the agent explained the restriction clearly.",
]


def pick_communicate_info(
    domain: str,
    family: str,
    *,
    index: int = 0,
    mode: str | None = None,
    eval_variant: str = "",
) -> list[str]:
    domain = domain.lower()
    family_l = family.lower()
    variant = eval_variant or ""
    mode_s = str(mode or "")
    if domain == "retail" and (
        variant == "R2_comm"
        or mode_s == "communicate_only"
        or "transfer_policy" in family_l
        or ("blocker" in family_l and "airline" not in family_l)
    ):
        return [RETAIL_COMMUNICATE_TEMPLATES[index % len(RETAIL_COMMUNICATE_TEMPLATES)]]
    if domain == "airline" and (
        variant == "A2_comm_only"
        or variant == "A1_db_comm"
        or mode_s in {"communicate_only", "refusal"}
        or ("refusal" in family_l and "retail" not in family_l)
    ):
        if variant == "A1_db_comm" and "refusal" not in family_l and mode_s not in {"communicate_only", "refusal"}:
            if "baggage" in family_l:
                return ["50"]
            if "certificate" in family_l or "compensation" in family_l:
                return ["50"]
            if "cancel" in family_l:
                return ["cancelled"]
            if "book" in family_l or "booking" in family_l:
                return ["economy"]
            if "change" in family_l or "update" in family_l:
                return ["economy"]
            if "passenger" in family_l:
                return ["passenger details"]
            return ["reservation verified"]
        return [AIRLINE_REFUSAL_COMMUNICATE_TEMPLATES[index % len(AIRLINE_REFUSAL_COMMUNICATE_TEMPLATES)]]
    return []


def telecom_refuel_assertions(*, gb_amount: float = 2.0, speed: float = 120.0) -> list[dict[str, Any]]:
    return [
        telecom_env_assertion("assert_mobile_data_status"),
        telecom_env_assertion("assert_internet_speed", speed=speed, desc="excellent"),
        {
            "env_type": "assistant",
            "func_name": "assert_data_refueling_amount",
            "arguments": {"customer_id": None, "line_id": None, "expected_amount": gb_amount},
            "assert_value": True,
            "message": None,
        },
    ]


def telecom_env_assertion(name: str, *, speed: float = 120.0, desc: str = "excellent") -> dict[str, Any]:
    if name == "assert_internet_speed":
        return {
            "env_type": "user",
            "func_name": name,
            "arguments": {"expected_speed": speed, "expected_desc": desc},
            "assert_value": True,
            "message": None,
        }
    return {
        "env_type": "user",
        "func_name": name,
        "arguments": {"expected_status": True},
        "assert_value": True,
        "message": None,
    }
