"""Reviewed telecom user playbooks (surface-only)."""

from __future__ import annotations

from fategym_taskgen.synthesize import SeedFamily

# Template pool >=3 per high-volume family (plan diversity)
_TELECOM_PLAYBOOKS: dict[str, list[str]] = {
    "telecom_apn_vpn_network_recovery": [
        (
            "You are at home on Wi-Fi. Mobile data is on but pages barely load. "
            "VPN was on earlier; you may have changed APN or data saver settings while troubleshooting. "
            "Follow the agent's device checks step by step; reboot only if asked. "
            "Goal: stable mobile data and working browser without VPN interference."
        ),
        (
            "While commuting you toggled data saver and VPN. Now apps stall on cellular. "
            "You can use Wi-Fi calling but mobile data feels broken. "
            "Work with the agent through APN/VPN checks; confirm when browsing works again."
        ),
        (
            "After installing a security app, mobile data became unreliable. "
            "You are not traveling. Cooperate with guided fixes; report if browser data still fails."
        ),
    ],
    "telecom_refuel_mobile_data": [
        (
            "You hit the monthly data cap while traveling. Mobile data shows limited or off. "
            "You want a small refuel and confirmation that data works again. "
            "Answer usage questions; approve refuel amount the agent proposes."
        ),
    ],
}


_GENERIC_TELECOM: list[str] = [
    (
        "You are calling about a mobile service problem on your primary line. "
        "Describe symptoms clearly; follow each device or account step the agent requests. "
        "Confirm when the issue is resolved or say what still fails."
    ),
    (
        "The problem started recently without a plan change. "
        "You can answer billing and usage questions. "
        "If the agent escalates, summarize what you already tried on the phone."
    ),
    (
        "You need a reliable fix today—calls or data must work again. "
        "Stay on the guided troubleshooting path; do not skip verification steps."
    ),
]


_OFFICIAL_STYLE_GROUNDING = (
    "Follow the same troubleshooting discipline as a native telecom support task: report only what you can observe on the phone, "
    "and never make up a status-bar, MMS, APN, roaming, SIM, VPN, data-saver, billing, or speed-test result. "
    "If the agent asks for a user-side tool check, perform that check exactly once and answer with the observed result. "
    "If the agent asks about the account or line, let them look it up before changing device settings. "
    "Work through one hypothesis at a time: line status first when service may be suspended, then device settings such as airplane mode, roaming, APN, VPN, SIM, or data saver when relevant. "
    "Do not say the issue is resolved until the requested service is verified: mobile data should browse normally or show an excellent speed test, MMS should send or receive successfully, and roaming should work only after both line and device state are consistent. "
    "If the agent proposes a data refuel, billing action, or transfer, wait for the agent to explain the policy boundary and then give consent only when it matches your stated problem. "
    "End the call only after the final service state is explicit."
)


def pick_telecom_playbook(seed: SeedFamily, index: int) -> str | None:
    templates = _TELECOM_PLAYBOOKS.get(seed.family) or _GENERIC_TELECOM
    return f"{templates[index % len(templates)]} {_OFFICIAL_STYLE_GROUNDING}"
