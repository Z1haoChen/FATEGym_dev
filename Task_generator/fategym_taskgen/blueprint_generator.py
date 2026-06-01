"""Deterministic blueprint generator used until an external LLM is wired in."""

from __future__ import annotations

from fategym_taskgen.airline_surface_templates import pick_airline_playbook
from fategym_taskgen.blueprint_schema import SurfaceBlueprint
from fategym_taskgen.retail_surface_templates import retail_persona, retail_reason_variant
from fategym_taskgen.synthesize import SeedFamily
from fategym_taskgen.telecom_surface_templates import pick_telecom_playbook


def _telecom_persona(seed: SeedFamily) -> str | None:
    difficulty = seed.difficulty.strip().lower()
    if difficulty == "none":
        return None
    if difficulty == "easy":
        return "Comfortable with phone settings; follows troubleshooting steps and reports results precisely."
    if difficulty == "hard":
        return "Frustrated after failed self-service attempts, but willing to follow one guided step at a time."
    return "Plain-spoken caller who describes symptoms and waits for account or device checks."


def _native_like_context(seed: SeedFamily, index: int) -> str:
    """Add official tau2-style business texture without changing hidden truth."""
    action_count = len(seed.required_actions)
    if seed.domain == "retail":
        action_names = {action.get("name") for action in seed.required_actions if isinstance(action, dict)}
        write_actions = {
            "cancel_pending_order",
            "modify_pending_order_address",
            "modify_pending_order_payment",
            "modify_pending_order_items",
            "return_delivered_order_items",
            "exchange_delivered_order_items",
            "modify_user_address",
            "transfer_to_human_agents",
        }
        if action_names and not (action_names & write_actions):
            return (
                "Only ask for the account or order lookup today. Once the details are clear, do not ask for any cancellation, return, "
                "exchange, payment change, address change, profile update, exception, or escalation. If the agent needs to verify you, "
                "give only the requested email, name, or ZIP detail."
            )
        # Caller-posture only. These describe how the CUSTOMER behaves; they must
        # not tell the agent which tool to call, what to check first, or the order
        # of operations (that would leak the solution into the user channel).
        options = [
            "If your request touches more than one order or item, answer the agent's questions one at a time instead of lumping them together.",
            "If something is refused, ask once for a plain explanation and don't push for an exception you weren't offered.",
            "Only share account details you actually have; if you're unsure about something, say so rather than guessing.",
            "When several products sound similar, describe what you remember (colour, size) and let the agent figure out which one you mean.",
            "Ask the agent to recap what will change before you confirm it.",
            "If money is involved, say you want it handled correctly but don't tell the agent how to do it.",
            "Answer what's asked and avoid volunteering unrelated requests.",
            "You're fine waiting while the agent looks things up.",
        ]
        auth_context = "If the agent needs to verify you, provide only the requested email, name, or ZIP detail."
    elif seed.domain == "airline":
        # Caller-posture only (see retail note above).
        options = [
            "Keep your trip goal specific and confirm passenger names and dates when the agent asks.",
            "If a fare rule blocks your request, ask once for the reason and accept a clear explanation.",
            "Spell passenger names and give dates exactly when asked, and don't change your trip goal midway through the call.",
            "Ask the agent to restate the amount and what the reservation will show before you approve a change.",
            "If something isn't allowed, don't keep pressing for it.",
            "Answer the agent's questions directly and wait while they search.",
            "You care about getting the booking right more than finishing fastest.",
            "Confirm only after the agent tells you what will change.",
        ]
        auth_context = ""
    else:
        # Caller-posture only. Telecom is dual-control, so the customer DOES perform
        # device actions -- but only when the agent guides them. These lines must not
        # name which setting is wrong or the order to try fixes (that is the agent's
        # job to diagnose); they only say "describe symptoms, follow steps, report
        # results accurately".
        options = [
            "Describe the symptom you see on your phone and follow the agent's steps one at a time.",
            "When the agent asks you to try something on the device, do it and report exactly what you see.",
            "Don't guess whether the problem is fixed; tell the agent what the screen or a test actually shows.",
            "If you already tried something before calling, mention it when asked.",
            "Answer account questions when asked and let the agent lead the troubleshooting.",
            "Only do the device actions the agent asks for, and report the result plainly.",
            "Stay patient through multiple steps and keep reporting what changed.",
            "If the issue resolves, confirm the specific thing that now works rather than giving a vague yes.",
        ]
        auth_context = ""
    # Keep this short to match tau2's user-instruction length distribution: a single
    # caller-posture clause plus the auth note. (Temperament lives in `persona`, and
    # over-long instructions both diverge from tau2 and dilute the signal.)
    return f"{options[index % len(options)]} {auth_context}".strip()


def deterministic_surface_blueprint(seed: SeedFamily, index: int) -> SurfaceBlueprint:
    urgency = ("normal", "high", "low")[index % 3]
    style = ("natural", "detail_heavy", "concise")[index % 3]
    prefix = ""
    # Customer-visible instruction = caller BEHAVIOUR only. The oracle agent plan
    # (seed.task_instruction and the domain playbooks) is internal verification truth
    # and must NOT be shown to the user simulator: it leaks the solution and bloats
    # the text far past tau2's length. The customer's actual goal lives in
    # reason_for_call; the per-field disclosures live in known/unknown_info.
    instructions = _native_like_context(seed, index)
    if seed.domain == "retail":
        persona = retail_persona(seed, index)
    elif seed.domain == "telecom":
        persona = _telecom_persona(seed)
    else:
        persona = None
    reason = retail_reason_variant(seed, index) or seed.user_reason
    read_only_retail = False
    if seed.domain == "retail":
        action_names = {action.get("name") for action in seed.required_actions if isinstance(action, dict)}
        read_only_retail = bool(action_names) and not (
            action_names
            & {
                "cancel_pending_order",
                "modify_pending_order_address",
                "modify_pending_order_payment",
                "modify_pending_order_items",
                "return_delivered_order_items",
                "exchange_delivered_order_items",
                "modify_user_address",
                "transfer_to_human_agents",
            }
        )
    reason_contexts = (
        "I already tried self-service once and want to make sure this is handled the right way.",
        "I am calling now because I want the issue resolved without changing unrelated account details.",
        "I can provide account details if asked, and I want to make sure we are working from the right record.",
        "Please keep the call focused on this change and explain any restriction clearly.",
        "I am not in a rush; I would rather get the details right than rush through it.",
        "I am following up on a confusing online flow and need the agent to ground the next step in the records.",
        "I need the final answer to be specific enough that I know what changed after the call.",
    )
    read_only_reason_contexts = (
        "I only need the lookup and do not want to change, cancel, return, exchange, or update anything.",
        "Once the account or order status is clear, the call can end.",
        "Please keep the call focused on verification rather than changing anything.",
    )
    reason = f"{reason} {(read_only_reason_contexts if read_only_retail else reason_contexts)[(index // 3) % (len(read_only_reason_contexts) if read_only_retail else len(reason_contexts))]}"
    return SurfaceBlueprint(
        persona=persona,
        reason_for_call=prefix + reason,
        task_instructions=instructions,
        known_info_style=style,
        urgency=urgency,
    )
