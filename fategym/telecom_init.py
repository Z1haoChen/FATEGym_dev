"""Map Fategym telecom seeds/tasks to official tau2 EnvFunctionCall init sequences."""

from __future__ import annotations

from typing import Any

# Legacy init names used in v04 jsonl
LEGACY_USER_INIT = {
    "break_vpn",
    "turn_data_saver_mode_on",
    "break_apn_settings",
    "turn_mobile_data_off",
    "break_apn_mms_setting",
    "remove_app_permission",
    "exceed_mobile_data_usage",
    "set_user_location_abroad",
    "turn_airplane_mode_on",
    "turn_wifi_calling_off",
    "remove_sim_card",
    "set_network_mode_preference",
}


def _customer_context(agent_data: dict[str, Any]) -> tuple[str, str, str, str]:
    customers = agent_data.get("customers") or {}
    if isinstance(customers, dict):
        customer_id, customer = next(iter(customers.items()))
    else:
        customer = customers[0]
        customer_id = customer["customer_id"]
    line_id = (customer.get("line_ids") or [None])[0]
    lines = agent_data.get("lines") or {}
    line = lines.get(line_id, {}) if isinstance(lines, dict) else {}
    phone = customer.get("phone_number") or line.get("phone_number") or "+15550000000"
    name = customer.get("full_name") or "Jordan Lee"
    return customer_id, line_id, phone, name


def build_seed_init_actions(
    issue: str,
    *,
    phone: str,
    name: str,
    customer_id: str,
    line_id: str,
    agent_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Official init sequence for new synthesis (taskgen should call this only)."""
    actions: list[dict[str, Any]] = [
        {
            "env_type": "user",
            "func_name": "set_user_info",
            "arguments": {"name": name, "phone_number": phone},
        }
    ]
    if issue == "usage_exceeded":
        lines = (agent_data or {}).get("lines") or {}
        line = lines.get(line_id, {}) if isinstance(lines, dict) else {}
        plan_limit = float(line.get("data_limit_gb", 10))
        actions.append(
            {
                "env_type": "assistant",
                "func_name": "set_data_usage",
                "arguments": {
                    "customer_id": customer_id,
                    "line_id": line_id,
                    "data_used_gb": plan_limit + 5.0,
                },
            }
        )
        return actions
    if issue == "roaming_abroad":
        actions.extend(
            [
                {"env_type": "user", "func_name": "set_user_location", "arguments": {"abroad": True}},
                {"env_type": "user", "func_name": "turn_roaming_off", "arguments": {}},
            ]
        )
        return actions
    if issue == "mms_permission":
        actions.append(
            {
                "env_type": "user",
                "func_name": "remove_app_permission",
                "arguments": {"app_name": "messaging", "permission": "sms"},
            }
        )
        return actions
    if issue == "network_mode":
        actions.append(
            {
                "env_type": "user",
                "func_name": "set_network_mode_preference",
                "arguments": {"mode": "2g_only"},
            }
        )
        return actions
    if issue == "sim":
        actions.append({"env_type": "user", "func_name": "unseat_sim_card", "arguments": {}})
        return actions
    legacy_map = {
        "apn": "break_apn_settings",
        "vpn": "break_vpn",
        "data_saver": "turn_data_saver_mode_on",
        "data_toggle": "turn_data_off",
        "mms_apn": "break_apn_mms_setting",
        "airplane_mode": "turn_airplane_mode_on",
        "wifi_calling": "set_wifi_calling",
    }
    if issue == "wifi_calling":
        actions.append(
            {
                "env_type": "user",
                "func_name": "set_wifi_calling",
                "arguments": {"enabled": False, "mms_over_wifi": False},
            }
        )
        return actions
    func = legacy_map.get(issue)
    if func:
        actions.append({"env_type": "user", "func_name": func, "arguments": {}})
    return actions


def expand_initialization_actions(
    task: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (official_actions, legacy_world_only_actions).

    official_actions run via EnvFunctionCall on FategymTelecomEnvironment.
    legacy_world_only_actions still need TelecomWorld.apply_initialization_action.
    """
    init = ((task.get("initial_state") or {}).get("initialization_actions")) or []
    agent_data = ((task.get("initial_state") or {}).get("initialization_data") or {}).get(
        "agent_data"
    ) or {}
    if not init:
        cid, lid, phone, name = _customer_context(agent_data)
        return (
            [{"env_type": "user", "func_name": "set_user_info", "arguments": {"name": name, "phone_number": phone}}],
            [],
        )

    cid, lid, phone, name = _customer_context(agent_data)
    official: list[dict[str, Any]] = [
        {"env_type": "user", "func_name": "set_user_info", "arguments": {"name": name, "phone_number": phone}}
    ]
    legacy: list[dict[str, Any]] = []

    for action in init:
        func = action.get("func_name")
        args = dict(action.get("arguments") or {})
        issue = args.pop("issue", None)

        if func == "exceed_mobile_data_usage" or issue == "usage_exceeded":
            lines = agent_data.get("lines") or {}
            line = lines.get(lid, {}) if isinstance(lines, dict) else {}
            plan_limit = float(line.get("data_limit_gb", 10))
            official.append(
                {
                    "env_type": "assistant",
                    "func_name": "set_data_usage",
                    "arguments": {
                        "customer_id": cid,
                        "line_id": lid,
                        "data_used_gb": plan_limit + 5.0,
                    },
                }
            )
            continue
        if func == "set_user_location_abroad" or issue == "roaming_abroad":
            official.extend(
                [
                    {"env_type": "user", "func_name": "set_user_location", "arguments": {"abroad": True}},
                    {"env_type": "user", "func_name": "turn_roaming_off", "arguments": {}},
                ]
            )
            continue
        if func == "turn_mobile_data_off":
            official.append({"env_type": "user", "func_name": "turn_data_off", "arguments": {}})
            continue
        if func == "remove_sim_card":
            official.append({"env_type": "user", "func_name": "unseat_sim_card", "arguments": {}})
            continue
        if func == "remove_app_permission" or (issue == "mms_permission" and func == "remove_app_permission"):
            official.append(
                {
                    "env_type": "user",
                    "func_name": "remove_app_permission",
                    "arguments": {
                        "app_name": args.get("app_name", "messaging"),
                        "permission": args.get("permission", "sms"),
                    },
                }
            )
            continue
        if func == "set_network_mode_preference":
            official.append(
                {
                    "env_type": "user",
                    "func_name": "set_network_mode_preference",
                    "arguments": {"mode": args.get("mode", "2g_only")},
                }
            )
            continue
        if func == "turn_wifi_calling_off":
            official.append(
                {
                    "env_type": "user",
                    "func_name": "set_wifi_calling",
                    "arguments": {"enabled": False, "mms_over_wifi": False},
                }
            )
            continue
        if func in {
            "break_vpn",
            "break_apn_settings",
            "break_apn_mms_setting",
            "turn_data_saver_mode_on",
            "turn_airplane_mode_on",
        }:
            official.append({"env_type": action.get("env_type", "user"), "func_name": func, "arguments": args})
            continue
        if func and func.startswith("set_fategym_device_issue"):
            legacy.append(action)
            continue
        if issue:
            legacy.append(action)
            continue
        official.append(
            {
                "env_type": action.get("env_type", "user"),
                "func_name": func,
                "arguments": args,
            }
        )

    return official, legacy
