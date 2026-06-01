"""Keep Fategym TelecomWorld device state aligned with official TelecomUserTools."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fategym.db_adapters import compile_telecom_user_native_like

if TYPE_CHECKING:
    from tau2.domains.fategym_telecom.tools import FategymTelecomTools, FategymTelecomUserTools


def sync_user_device_to_world(
    tools: "FategymTelecomTools", user_tools: "FategymTelecomUserTools"
) -> None:
    device_model = user_tools.db.device
    surroundings = user_tools.db.surroundings
    device: dict[str, Any] = tools._world.state.setdefault("device", {})
    device["airplane_mode"] = device_model.airplane_mode
    device["sim_inserted"] = not device_model.sim_card_missing
    device["data_enabled"] = device_model.data_enabled
    device["roaming_enabled"] = device_model.roaming_enabled
    device["data_saver_mode"] = device_model.data_saver_mode
    device["wifi_enabled"] = device_model.wifi_enabled
    device["wifi_calling_enabled"] = device_model.wifi_calling_enabled
    device["vpn_connected"] = device_model.vpn_connected
    device["network_mode"] = str(device_model.network_mode_preference.value)
    apn_name = device_model.active_apn_settings.apn_name
    device["apn_status"] = "broken" if apn_name == "broken" else "default"
    device["mmsc_configured"] = device_model.active_apn_settings.mmsc_url is not None
    device["is_abroad"] = surroundings.is_abroad
    device["roaming_allowed"] = surroundings.roaming_allowed
    device["data_usage_exceeded"] = surroundings.mobile_data_usage_exceeded
    messaging = device_model.app_statuses.get("messaging")
    if messaging is not None:
        perms = messaging.permissions
        apps = device.setdefault("apps", {})
        messaging_app = apps.setdefault(
            "messaging", {"installed": True, "permissions": {}}
        )
        messaging_app["permissions"] = {
            "sms": perms.sms,
            "storage": perms.storage,
            "phone": perms.phone,
            "network": perms.network,
        }


def sync_world_device_to_user(
    tools: "FategymTelecomTools", user_tools: "FategymTelecomUserTools"
) -> None:
    from tau2.domains.telecom.user_data_model import TelecomUserDB

    payload = compile_telecom_user_native_like(tools._world.state)
    user_tools.db = TelecomUserDB.model_validate(payload)
