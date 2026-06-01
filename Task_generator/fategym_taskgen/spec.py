"""Tau2-isomorphic contract for FATEGym-owned synthetic data.

Shape/API owner: tau2bench. Content/DB/tool responses/verifier owner: FATEGym.
"""

from __future__ import annotations

from fategym_taskgen import CONTRACT_VERSION

DOMAINS = ("retail", "airline", "telecom")

DOMAIN_POLICIES = {
    "retail": "Customer-support retail order workflows. Use the provided tools and do not invent unavailable order or product facts.",
    "airline": "Airline reservation support. Use reservation, flight, passenger, baggage, payment, and transfer tools exactly as exposed.",
    "telecom": "Telecom device troubleshooting and account support. Use assistant tools for CRM state and world-model user/device tools for device state.",
}

ISOMORPHIC_CONTRACT = {
    "contract_version": CONTRACT_VERSION,
    "same_as_tau2": [
        "runner_message_roles",
        "task_envelope_shape",
        "agent_tool_names",
        "agent_tool_json_schema",
        "tool_call_shape",
        "training_messages_shape",
    ],
    "fategym_owned": [
        "task_content",
        "database_records",
        "world_state",
        "tool_responses",
        "verifier_assertions",
        "failure_pattern_sampling",
    ],
    "anti_hackbench": [
        "no_tau2_task_ids",
        "no_tau2_db_records",
        "no_exact_tau2_user_prompts",
        "no_tau2_hidden_answers",
        "distribution_matching_only",
    ],
}

TOOL_BUDGETS = {
    "retail": {"Medium": (3, 8), "Hard": (5, 10), "Extreme": (7, 12)},
    "airline": {"Medium": (2, 7), "Hard": (4, 10), "Extreme": (6, 14)},
    "telecom": {"Medium": (3, 9), "Hard": (5, 13), "Extreme": (7, 16)},
}

CRM_AUXILIARY_TAG = "auxiliary_crm_not_tau2_telecom_main"
