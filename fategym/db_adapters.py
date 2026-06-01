"""Compile Fategym world state into tau2-native pydantic DB payloads."""

from __future__ import annotations

from copy import deepcopy
from datetime import date
from typing import Any

DEFAULT_ADDRESS = {
    "address1": "100 Fategym Plaza",
    "address2": "",
    "city": "San Francisco",
    "state": "CA",
    "country": "USA",
    "zip": "94107",
}

TELECOM_ADDRESS = {
    "street": "100 Fategym Plaza",
    "city": "San Francisco",
    "state": "CA",
    "zip_code": "94107",
}


def _telecom_address(raw: dict[str, Any] | None) -> dict[str, str]:
    if not raw:
        return dict(TELECOM_ADDRESS)
    if "street" in raw:
        return {
            "street": str(raw.get("street")),
            "city": str(raw.get("city", "San Francisco")),
            "state": str(raw.get("state", "CA")),
            "zip_code": str(raw.get("zip_code", raw.get("zip", "94107"))),
        }
    street = str(raw.get("address1") or raw.get("street") or TELECOM_ADDRESS["street"])
    if raw.get("address2"):
        street = f"{street}, {raw.get('address2')}"
    return {
        "street": street,
        "city": str(raw.get("city", "San Francisco")),
        "state": str(raw.get("state", "CA")),
        "zip_code": str(raw.get("zip_code", raw.get("zip", "94107"))),
    }


def _status_to_tau2_retail(status: str) -> str:
    return {
        "return_requested": "return requested",
        "exchange_requested": "exchange requested",
    }.get(status, status)


def _line_status(value: str) -> str:
    mapping = {
        "active": "Active",
        "suspended": "Suspended",
        "pending_activation": "Pending Activation",
        "closed": "Closed",
    }
    return mapping.get(str(value).lower(), value)


def _bill_status(value: str) -> str:
    mapping = {
        "unpaid": "Awaiting Payment",
        "paid": "Paid",
        "overdue": "Overdue",
        "draft": "Draft",
        "issued": "Issued",
        "disputed": "Disputed",
    }
    return mapping.get(str(value).lower(), "Awaiting Payment")


def compile_retail_native_like(state: dict[str, Any]) -> dict[str, Any]:
    products: dict[str, Any] = {}
    for product_id, product in state.get("products", {}).items():
        products[product_id] = {
            "name": product.get("name"),
            "product_id": product_id,
            "variants": {
                item_id: {
                    "item_id": item_id,
                    "options": {
                        "color": variant.get("color", "unknown"),
                        "size": variant.get("size", "M"),
                    },
                    "available": bool(variant.get("available", True)),
                    "price": float(variant.get("price", 0)),
                }
                for item_id, variant in (product.get("variants") or {}).items()
            },
        }

    users: dict[str, Any] = {}
    for user_id, user in state.get("users", {}).items():
        methods: dict[str, Any] = {}
        for method_id, method in (user.get("payment_methods") or {}).items():
            source = method.get("source")
            if source == "gift_card":
                methods[method_id] = {
                    "id": method_id,
                    "source": "gift_card",
                    "balance": float(method.get("balance", 0)),
                }
            elif source == "paypal":
                methods[method_id] = {"id": method_id, "source": "paypal"}
            else:
                methods[method_id] = {
                    "id": method_id,
                    "source": "credit_card",
                    "brand": "visa",
                    "last_four": method_id[-4:],
                }
        users[user_id] = {
            "user_id": user_id,
            "name": {
                "first_name": user.get("first_name", "Fate"),
                "last_name": user.get("last_name", "Gym"),
            },
            "address": deepcopy(user.get("address") or DEFAULT_ADDRESS),
            "email": user.get("email"),
            "payment_methods": methods,
            "orders": list(user.get("orders") or []),
        }

    item_lookup: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {}
    for product_id, product in products.items():
        for item_id, variant in product["variants"].items():
            item_lookup[item_id] = (product_id, product, variant)

    orders: dict[str, Any] = {}
    for order_id, order in state.get("orders", {}).items():
        user = users.get(order.get("user_id"), {})
        items = []
        for item_id in order.get("item_ids") or []:
            product_id, product, variant = item_lookup[item_id]
            items.append(
                {
                    "name": product.get("name"),
                    "product_id": product_id,
                    "item_id": item_id,
                    "price": variant.get("price", 0),
                    "options": deepcopy(variant.get("options") or {}),
                }
            )
        orders[order_id] = {
            "order_id": order_id,
            "user_id": order.get("user_id"),
            "address": deepcopy(user.get("address") or DEFAULT_ADDRESS),
            "items": items,
            "status": _status_to_tau2_retail(str(order.get("status"))),
            "fulfillments": [
                {
                    "tracking_id": [f"fg_track_{order_id[-4:]}"],
                    "item_ids": list(order.get("item_ids") or []),
                }
            ],
            "payment_history": deepcopy(order.get("payment_history") or []),
            "cancel_reason": order.get("cancel_reason"),
            "exchange_items": order.get("exchange_item_ids"),
            "exchange_new_items": order.get("new_item_ids"),
            "exchange_payment_method_id": order.get("payment_method_id"),
            "exchange_price_difference": order.get("exchange_price_difference"),
            "return_items": order.get("return_item_ids"),
            "return_payment_method_id": order.get("refund_payment_method_id"),
        }
    return {"products": products, "users": users, "orders": orders}


def compile_airline_native_like(state: dict[str, Any]) -> dict[str, Any]:
    flights: dict[str, Any] = {}
    for flight in state.get("flights", []):
        flight_number = flight["flight_number"]
        flight_date = flight.get("date", "2024-06-15")
        flights[flight_number] = {
            "flight_number": flight_number,
            "origin": flight.get("origin"),
            "destination": flight.get("destination"),
            "scheduled_departure_time_est": flight.get("scheduled_departure_time_est", "08:00:00"),
            "scheduled_arrival_time_est": flight.get("scheduled_arrival_time_est", "16:00:00"),
            "dates": {
                flight_date: {
                    "status": flight.get("status", "available"),
                    "available_seats": flight.get(
                        "available_seats",
                        {"economy": 1, "business": 0, "basic_economy": 0},
                    ),
                    "prices": flight.get(
                        "prices", {"economy": 100, "business": 300, "basic_economy": 80}
                    ),
                }
            },
        }
    for connection in state.get("connection_options", []):
        for flight in connection:
            flight_number = flight["flight_number"]
            flight_date = flight.get("date", "2024-06-15")
            flights.setdefault(
                flight_number,
                {
                    "flight_number": flight_number,
                    "origin": flight.get("origin"),
                    "destination": flight.get("destination"),
                    "scheduled_departure_time_est": "12:00:00",
                    "scheduled_arrival_time_est": "15:00:00",
                    "dates": {
                        flight_date: {
                            "status": "available",
                            "available_seats": {
                                "economy": 5,
                                "business": 1,
                                "basic_economy": 5,
                            },
                            "prices": {
                                "economy": 240,
                                "business": 620,
                                "basic_economy": 190,
                            },
                        }
                    },
                },
            )

    users: dict[str, Any] = {}
    for user_id, user in state.get("users", {}).items():
        payment_methods = {}
        for payment_id, method in (user.get("payment_methods") or {}).items():
            source = method.get("source", "credit_card")
            if source == "certificate":
                payment_methods[payment_id] = {
                    "id": payment_id,
                    "source": "certificate",
                    "amount": float(method.get("amount", 0)),
                }
            elif source == "gift_card":
                payment_methods[payment_id] = {
                    "id": payment_id,
                    "source": "gift_card",
                    "amount": float(method.get("amount", 0)),
                }
            else:
                payment_methods[payment_id] = {
                    "id": payment_id,
                    "source": "credit_card",
                    "brand": "visa",
                    "last_four": payment_id[-4:],
                }
        users[user_id] = {
            "user_id": user_id,
            "name": {"first_name": "Avery", "last_name": "Chen"},
            "address": DEFAULT_ADDRESS,
            "email": f"{user_id}@fategym.example",
            "dob": "1990-01-01",
            "payment_methods": payment_methods,
            "saved_passengers": [{"first_name": "Avery", "last_name": "Chen", "dob": "1990-01-01"}],
            "membership": "regular",
            "reservations": list(user.get("reservations") or []),
        }

    reservations: dict[str, Any] = {}
    for reservation_id, reservation in state.get("reservations", {}).items():
        native_reservation = {
            **deepcopy(reservation),
            "flights": [
                {
                    "flight_number": flight.get("flight_number"),
                    "origin": flight.get("origin") or reservation.get("origin"),
                    "destination": flight.get("destination") or reservation.get("destination"),
                    "date": flight.get("date"),
                    "price": int(flight.get("price", 0)),
                }
                for flight in reservation.get("flights") or []
            ],
            "payment_history": [
                {
                    "payment_id": p.get("payment_id", p.get("id", "payment_fg")),
                    "amount": int(p.get("amount", 0)),
                }
                for p in reservation.get("payment_history", [])
            ],
            "created_at": "2024-05-01T10:00:00",
        }
        if native_reservation.get("status") != "cancelled":
            native_reservation.pop("status", None)
        reservations[reservation_id] = native_reservation
    return {"flights": flights, "users": users, "reservations": reservations}


def compile_telecom_user_native_like(state: dict[str, Any]) -> dict[str, Any]:
    device = deepcopy((state.get("user_data") or {}).get("device") or state.get("device") or {})
    network_mode = device.get("network_mode", "4g_5g_preferred")
    network_status = "connected"
    network_technology = "5G"
    signal_strength = "excellent"
    if device.get("airplane_mode") or not device.get("sim_inserted", True):
        network_status = "no_service"
        network_technology = "none"
        signal_strength = "none"
    elif network_mode == "2g_only":
        network_technology = "2G"
        signal_strength = "poor"
    app_statuses = {}
    for app_name, app in (device.get("apps") or {}).items():
        app_statuses[app_name] = {
            "app_name": app_name,
            "permissions": {
                "sms": bool((app.get("permissions") or {}).get("sms", False)),
                "storage": bool((app.get("permissions") or {}).get("storage", False)),
                "phone": bool((app.get("permissions") or {}).get("phone", False)),
                "network": bool((app.get("permissions") or {}).get("network", False)),
            },
        }
    phone_number = None
    name = None
    customers = state.get("customers") or {}
    if isinstance(customers, dict) and customers:
        first = next(iter(customers.values()))
        phone_number = first.get("phone_number")
        name = first.get("full_name")
    vpn_connected = bool(device.get("vpn_connected", False))
    device_payload: dict[str, Any] = {
            "airplane_mode": bool(device.get("airplane_mode", False)),
            "sim_card_status": "active" if device.get("sim_inserted", True) else "missing",
            "sim_card_missing": not bool(device.get("sim_inserted", True)),
            "network_signal_strength": signal_strength,
            "network_technology_connected": network_technology,
            "network_connection_status": network_status,
            "data_enabled": bool(device.get("data_enabled", True)),
            "roaming_enabled": bool(device.get("roaming_enabled", False)),
            "data_saver_mode": bool(device.get("data_saver_mode", False)),
            "network_mode_preference": network_mode,
            "active_apn_settings": {
                "apn_name": "broken" if device.get("apn_status") == "broken" else "internet",
                "mmsc_url": "http://mms.carrier.com/mms/wapenc"
                if device.get("mmsc_configured", True)
                else None,
            },
            "wifi_enabled": bool(device.get("wifi_enabled", False)),
            "wifi_connected": bool(device.get("wifi_enabled", False)),
            "wifi_calling_enabled": bool(device.get("wifi_calling_enabled", False)),
            "vpn_enabled_setting": vpn_connected,
            "vpn_connected": vpn_connected,
            "app_statuses": app_statuses,
        }
    if vpn_connected:
        device_payload["vpn_details"] = {
            "server_address": "192.168.1.1",
            "protocol": "OpenVPN",
            "server_performance": "excellent",
        }
    return {
        "device": device_payload,
        "surroundings": {
            "name": name,
            "phone_number": phone_number,
            "is_abroad": bool(device.get("is_abroad", False)),
            "roaming_allowed": bool(device.get("roaming_allowed", True)),
            "mobile_data_usage_exceeded": bool(device.get("data_usage_exceeded", False)),
        },
    }


def compile_telecom_agent_native_like(state: dict[str, Any]) -> dict[str, Any]:
    plans_raw = state.get("plans") or {}
    if isinstance(plans_raw, dict):
        plans = [
            {
                "plan_id": plan.get("plan_id", plan_id),
                "name": plan.get("name", plan_id),
                "data_limit_gb": float(plan.get("data_limit_gb", 10)),
                "price_per_month": float(plan.get("price_per_month", 60)),
                "data_refueling_price_per_gb": float(plan.get("data_refueling_price_per_gb", 5)),
            }
            for plan_id, plan in plans_raw.items()
        ]
    else:
        plans = list(plans_raw)

    plan_limits = {p["plan_id"]: p["data_limit_gb"] for p in plans}
    default_plan_id = plans[0]["plan_id"] if plans else "fg_plan_5g"

    customers_raw = state.get("customers") or {}
    lines_raw = state.get("lines") or {}
    bills_raw = state.get("bills") or {}
    devices_raw = state.get("devices") or {}

    customers = []
    for customer_id, customer in (customers_raw.items() if isinstance(customers_raw, dict) else []):
        line_ids = list(customer.get("line_ids") or [])
        bill_ids = [
            bill_id
            for bill_id, bill in (
                bills_raw.items() if isinstance(bills_raw, dict) else []
            )
            if bill.get("customer_id") == customer_id
        ]
        customers.append(
            {
                "customer_id": customer_id,
                "full_name": customer.get("full_name", customer_id),
                "date_of_birth": customer.get("date_of_birth", "1990-01-01"),
                "email": customer.get("email", f"{customer_id}@fategym.example"),
                "phone_number": customer.get("phone_number", "+15550000000"),
                "address": _telecom_address(customer.get("address")),
                "account_status": "Active",
                "payment_methods": [],
                "line_ids": line_ids,
                "bill_ids": bill_ids,
            }
        )

    lines = []
    for line_id, line in (lines_raw.items() if isinstance(lines_raw, dict) else []):
        plan_id = line.get("plan_id") or default_plan_id
        lines.append(
            {
                "line_id": line_id,
                "phone_number": line.get("phone_number", "+15550000000"),
                "status": _line_status(line.get("status", "active")),
                "plan_id": plan_id,
                "device_id": line.get("device_id"),
                "data_used_gb": float(line.get("data_used_gb", 0)),
                "data_refueling_gb": float(
                    line.get("data_refueling_gb", line.get("data_refuel_gb", 0))
                ),
                "roaming_enabled": bool(line.get("roaming_enabled", False)),
            }
        )

    bills = []
    for bill_id, bill in (bills_raw.items() if isinstance(bills_raw, dict) else []):
        bills.append(
            {
                "bill_id": bill_id,
                "customer_id": bill.get("customer_id"),
                "period_start": bill.get("period_start", "2024-05-01"),
                "period_end": bill.get("period_end", "2024-05-31"),
                "issue_date": bill.get("issue_date", "2024-05-31"),
                "total_due": float(bill.get("amount_due", bill.get("total_due", 0))),
                "due_date": bill.get("due_date", "2024-06-15"),
                "line_items": bill.get("line_items") or [],
                "status": _bill_status(bill.get("status", "unpaid")),
            }
        )

    devices = []
    for device_id, device in (devices_raw.items() if isinstance(devices_raw, dict) else []):
        devices.append(
            {
                "device_id": device_id,
                "device_type": str(device.get("device_type", "phone")),
                "model": device.get("model", "FatePhone"),
                "imei": device.get("imei", f"imei_{device_id[-6:]}"),
                "is_esim_capable": bool(device.get("is_esim_capable", device.get("is_esim", False))),
                "activated": bool(device.get("activated", True)),
            }
        )

    return {
        "plans": plans,
        "customers": customers,
        "lines": lines,
        "bills": bills,
        "devices": devices,
    }


def merge_initialization_state(update_data: dict[str, Any] | None) -> dict[str, Any]:
    if not update_data:
        return {}
    state = deepcopy(update_data.get("agent_data") or update_data)
    user_data = deepcopy(update_data.get("user_data") or {})
    if isinstance(user_data, dict) and user_data:
        state["user_data"] = user_data
        device = user_data.get("device")
        if device is not None:
            state["device"] = device
    return state
