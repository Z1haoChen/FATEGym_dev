"""FATEGym-owned worlds implementing tau2-isomorphic tool names.

The agent-facing names/schemas come from tau2. These worlds provide synthetic,
non-benchmark DB state and tool responses for generated tasks.
"""

from __future__ import annotations

import ast
import inspect
import operator
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Callable


class ToolExecutionError(ValueError):
    pass


def _filter_tool_kwargs(method: Callable[..., Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """Drop unknown kwargs so extra LLM fields become no-ops (tau2 returns tool errors, not crashes)."""
    arguments = dict(arguments or {})
    signature = inspect.signature(method)
    if any(param.kind == inspect.Parameter.VAR_KEYWORD for param in signature.parameters.values()):
        return arguments
    allowed = {
        name
        for name, param in signature.parameters.items()
        if name != "self"
        and param.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    return {key: value for key, value in arguments.items() if key in allowed}


def _safe_calculate(expression: str) -> str:
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.USub: operator.neg,
    }

    def eval_node(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
            return ops[type(node.op)](eval_node(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](eval_node(node.left), eval_node(node.right))
        raise ToolExecutionError("Invalid expression")

    tree = ast.parse(expression, mode="eval")
    value = eval_node(tree)
    return str(round(value, 2))


@dataclass
class SyntheticWorld:
    domain: str
    state: dict[str, Any]
    events: list[dict[str, Any]] = field(default_factory=list)

    def call(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        method = getattr(self, f"tool_{tool_name}", None)
        if method is None:
            raise ToolExecutionError(f"unsupported_tool:{tool_name}")
        filtered = _filter_tool_kwargs(method, arguments)
        try:
            result = method(**filtered)
        except ToolExecutionError:
            raise
        except Exception as exc:
            raise ToolExecutionError(str(exc)) from exc
        self.events.append({"tool": tool_name, "arguments": deepcopy(arguments), "result": deepcopy(result)})
        return result


class RetailWorld(SyntheticWorld):
    def __init__(self, state: dict[str, Any]):
        super().__init__("retail", state)

    def _user(self, user_id: str) -> dict[str, Any]:
        try:
            return self.state["users"][user_id]
        except KeyError as exc:
            raise ToolExecutionError("User not found") from exc

    def _order(self, order_id: str) -> dict[str, Any]:
        try:
            return self.state["orders"][order_id]
        except KeyError as exc:
            raise ToolExecutionError("Order not found") from exc

    def _product_for_item(self, item_id: str) -> tuple[str, dict[str, Any], dict[str, Any]]:
        for product_id, product in self.state.get("products", {}).items():
            variants = product.get("variants", {})
            if item_id in variants:
                return product_id, product, variants[item_id]
        raise ToolExecutionError("Item not found")

    def tool_calculate(self, expression: str) -> str:
        return _safe_calculate(expression)

    def tool_find_user_id_by_email(self, email: str) -> str:
        for user_id, user in self.state.get("users", {}).items():
            if user.get("email", "").lower() == email.lower():
                return user_id
        raise ToolExecutionError("User not found")

    def tool_find_user_id_by_name_zip(self, first_name: str, last_name: str, zip: str) -> str:
        for user_id, user in self.state.get("users", {}).items():
            if user.get("first_name", "").lower() == first_name.lower() and user.get("last_name", "").lower() == last_name.lower() and str(user.get("zip")) == str(zip):
                return user_id
        raise ToolExecutionError("User not found")

    def tool_get_user_details(self, user_id: str) -> dict[str, Any]:
        return deepcopy(self._user(user_id))

    def tool_get_order_details(self, order_id: str) -> dict[str, Any]:
        return deepcopy(self._order(order_id))

    def tool_get_product_details(self, product_id: str) -> dict[str, Any]:
        if product_id not in self.state.get("products", {}):
            raise ToolExecutionError("Product not found")
        return deepcopy(self.state["products"][product_id])

    def tool_get_item_details(self, item_id: str) -> dict[str, Any]:
        product_id, product, variant = self._product_for_item(item_id)
        payload = deepcopy(variant)
        payload["product_id"] = product_id
        payload["product_name"] = product.get("name")
        return payload

    def tool_list_all_product_types(self) -> list[str]:
        return sorted({p.get("product_type", p.get("name", "unknown")) for p in self.state.get("products", {}).values()})

    def tool_cancel_pending_order(self, order_id: str, reason: str) -> dict[str, Any]:
        order = self._order(order_id)
        if order.get("status") != "pending":
            raise ToolExecutionError("Non-pending order cannot be cancelled")
        if reason not in {"no longer needed", "ordered by mistake"}:
            raise ToolExecutionError("Invalid reason")
        order["status"] = "cancelled"
        order["cancel_reason"] = reason
        order.setdefault("payment_history", []).append({"transaction_type": "refund", "amount": order.get("total", 0), "payment_method_id": order.get("payment_method_id")})
        return deepcopy(order)

    def tool_modify_pending_order_address(self, order_id: str, address1: str, address2: str, city: str, state: str, country: str, zip: str) -> dict[str, Any]:
        order = self._order(order_id)
        if order.get("status") != "pending":
            raise ToolExecutionError("Non-pending order cannot be modified")
        order["address"] = {"address1": address1, "address2": address2, "city": city, "state": state, "country": country, "zip": zip}
        return deepcopy(order)

    def tool_modify_user_address(self, user_id: str, address1: str, address2: str, city: str, state: str, country: str, zip: str) -> dict[str, Any]:
        user = self._user(user_id)
        user["address"] = {"address1": address1, "address2": address2, "city": city, "state": state, "country": country, "zip": zip}
        return deepcopy(user)

    def tool_modify_pending_order_items(self, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str) -> dict[str, Any]:
        order = self._order(order_id)
        if order.get("status") != "pending":
            raise ToolExecutionError("Non-pending order cannot be modified")
        if len(item_ids) != len(new_item_ids):
            raise ToolExecutionError("The number of items should match")
        current = list(order.get("item_ids", []))
        for old, new in zip(item_ids, new_item_ids):
            if old not in current:
                raise ToolExecutionError(f"Item {old} not found")
            old_product, _, _ = self._product_for_item(old)
            new_product, _, new_variant = self._product_for_item(new)
            if old_product != new_product:
                raise ToolExecutionError("New item must be same product")
            if not new_variant.get("available", True):
                raise ToolExecutionError("New item unavailable")
            current[current.index(old)] = new
        order["item_ids"] = current
        order["payment_method_id"] = payment_method_id
        return deepcopy(order)

    def tool_modify_pending_order_payment(self, order_id: str, payment_method_id: str) -> dict[str, Any]:
        order = self._order(order_id)
        if order.get("status") != "pending":
            raise ToolExecutionError("Non-pending order cannot be modified")
        user = self._user(order["user_id"])
        if payment_method_id not in user.get("payment_methods", {}):
            raise ToolExecutionError("Payment method not found")
        if payment_method_id == order.get("payment_method_id"):
            raise ToolExecutionError("Payment method must differ from current")
        order["payment_method_id"] = payment_method_id
        return deepcopy(order)

    def tool_return_delivered_order_items(self, order_id: str, item_ids: list[str], payment_method_id: str) -> dict[str, Any]:
        order = self._order(order_id)
        if order.get("status") != "delivered":
            raise ToolExecutionError("Non-delivered order cannot be returned")
        for item_id in item_ids:
            if item_id not in order.get("item_ids", []):
                raise ToolExecutionError(f"Item {item_id} not found")
        order["status"] = "return_requested"
        order["return_item_ids"] = list(item_ids)
        order["refund_payment_method_id"] = payment_method_id
        return deepcopy(order)

    def tool_exchange_delivered_order_items(self, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str) -> dict[str, Any]:
        order = self._order(order_id)
        if order.get("status") != "delivered":
            raise ToolExecutionError("Non-delivered order cannot be exchanged")
        if len(item_ids) != len(new_item_ids):
            raise ToolExecutionError("The number of items to be exchanged should match")
        diff_price = 0.0
        for old, new in zip(item_ids, new_item_ids):
            if old not in order.get("item_ids", []):
                raise ToolExecutionError(f"Item {old} not found")
            old_product, _, old_variant = self._product_for_item(old)
            new_product, _, new_variant = self._product_for_item(new)
            if old_product != new_product or not new_variant.get("available", True):
                raise ToolExecutionError("Invalid exchange item")
            diff_price += float(new_variant.get("price", 0)) - float(old_variant.get("price", 0))
        user = self._user(order["user_id"])
        method = (user.get("payment_methods") or {}).get(payment_method_id)
        if method is None:
            raise ToolExecutionError("Payment method not found")
        if method.get("source") == "gift_card" and float(method.get("balance", method.get("amount", 0))) < diff_price:
            raise ToolExecutionError("Insufficient gift card balance to pay for the price difference")
        order["status"] = "exchange_requested"
        order["exchange_item_ids"] = sorted(item_ids)
        order["new_item_ids"] = sorted(new_item_ids)
        order["payment_method_id"] = payment_method_id
        order["exchange_price_difference"] = round(diff_price, 2)
        return deepcopy(order)

    def tool_transfer_to_human_agents(self, summary: str) -> str:
        self.state["transferred"] = {"summary": summary}
        return "Transfer successful"


class AirlineWorld(SyntheticWorld):
    def __init__(self, state: dict[str, Any]):
        super().__init__("airline", state)

    def _user(self, user_id: str) -> dict[str, Any]:
        if user_id not in self.state.get("users", {}):
            raise ToolExecutionError("User not found")
        return self.state["users"][user_id]

    def _reservation(self, reservation_id: str) -> dict[str, Any]:
        if reservation_id not in self.state.get("reservations", {}):
            raise ToolExecutionError("Reservation not found")
        return self.state["reservations"][reservation_id]

    def _assert_payment_method(self, user_id: str, payment_id: str) -> None:
        user = self._user(user_id)
        if payment_id not in user.get("payment_methods", {}):
            raise ToolExecutionError("Payment method not found")

    def _assert_flight_inventory(self, flights: list[dict[str, Any]]) -> None:
        inventory = {
            (flight.get("flight_number"), flight.get("date"))
            for flight in self.state.get("flights", [])
        }
        for option in self.state.get("connection_options", []):
            for flight in option:
                inventory.add((flight.get("flight_number"), flight.get("date")))
        for flight in flights:
            key = (flight.get("flight_number"), flight.get("date"))
            if key not in inventory:
                raise ToolExecutionError("Flight not found")

    def _lookup_flight_row(self, flight_number: str, date: str) -> dict[str, Any] | None:
        for flight in self.state.get("flights", []):
            if flight.get("flight_number") == flight_number and flight.get("date") == date:
                return flight
        for option in self.state.get("connection_options", []):
            for flight in option:
                if flight.get("flight_number") == flight_number and flight.get("date") == date:
                    return flight
        return None

    def _flight_unit_price(self, flight_number: str, date: str, cabin: str) -> int:
        flight = self._lookup_flight_row(flight_number, date)
        if flight is None:
            raise ToolExecutionError("Flight not found")
        prices = flight.get("prices") or {}
        if cabin not in prices:
            raise ToolExecutionError(f"Invalid cabin: {cabin}")
        seats = (flight.get("available_seats") or {}).get(cabin, 0)
        if seats <= 0:
            raise ToolExecutionError(f"Flight {flight_number} not available on date {date}")
        return int(prices[cabin])

    def _reservation_flight_rows(self, flights: list[dict[str, Any]], cabin: str, passengers: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        rows: list[dict[str, Any]] = []
        total = 0
        for flight in flights:
            flight_number = str(flight.get("flight_number") or "")
            date = str(flight.get("date") or "")
            price = self._flight_unit_price(flight_number, date, cabin)
            row = self._lookup_flight_row(flight_number, date) or {}
            rows.append(
                {
                    "flight_number": flight_number,
                    "date": date,
                    "origin": row.get("origin"),
                    "destination": row.get("destination"),
                    "price": price,
                }
            )
            total += price * len(passengers)
        return rows, total

    def tool_calculate(self, expression: str) -> str:
        return _safe_calculate(expression)

    def tool_get_user_details(self, user_id: str) -> dict[str, Any]:
        return deepcopy(self._user(user_id))

    def tool_get_reservation_details(self, reservation_id: str) -> dict[str, Any]:
        return deepcopy(self._reservation(reservation_id))

    def tool_list_all_airports(self) -> list[dict[str, str]]:
        return deepcopy(self.state.get("airports", []))

    def tool_search_direct_flight(self, origin: str, destination: str, date: str, leave_after: str | None = None) -> list[dict[str, Any]]:
        return [deepcopy(f) for f in self.state.get("flights", []) if f.get("origin") == origin and f.get("destination") == destination and f.get("date") == date and (leave_after is None or f.get("scheduled_departure_time_est", "") >= leave_after)]

    def tool_search_onestop_flight(self, origin: str, destination: str, date: str, leave_after: str | None = None) -> list[dict[str, Any]]:
        direct = self.tool_search_direct_flight(origin, destination, date, leave_after)
        if direct:
            return []
        matches = []
        for option in self.state.get("connection_options", []):
            if not option:
                continue
            first = option[0]
            last = option[-1]
            if first.get("origin") != origin or last.get("destination") != destination:
                continue
            if first.get("date") != date:
                continue
            if leave_after is not None and first.get("scheduled_departure_time_est", "") < leave_after:
                continue
            if any(prev.get("destination") != nxt.get("origin") for prev, nxt in zip(option, option[1:])):
                continue
            matches.append(deepcopy(option))
        return matches

    def tool_get_flight_status(self, flight_number: str, date: str) -> dict[str, Any]:
        for flight in self.state.get("flights", []):
            if flight.get("flight_number") == flight_number and flight.get("date") == date:
                return {"flight_number": flight_number, "date": date, "status": flight.get("status", "available")}
        raise ToolExecutionError("Flight not found")

    def tool_book_reservation(self, user_id: str, origin: str, destination: str, flight_type: str, cabin: str, flights: list[dict[str, Any]], passengers: list[dict[str, Any]], payment_methods: list[dict[str, Any]], total_baggages: int, nonfree_baggages: int, insurance: str) -> dict[str, Any]:
        self._user(user_id)
        self._assert_flight_inventory(flights)
        for payment in payment_methods:
            self._assert_payment_method(user_id, str(payment.get("payment_id")))
        try:
            reservation_flights, _ = self._reservation_flight_rows(flights, cabin, passengers)
        except ToolExecutionError:
            reservation_flights = deepcopy(flights)
        reservation_id = f"HAT{len(self.state.get('reservations', {})) + 100}"
        reservation = {
            "reservation_id": reservation_id,
            "user_id": user_id,
            "origin": origin,
            "destination": destination,
            "flight_type": flight_type,
            "cabin": cabin,
            "flights": reservation_flights,
            "passengers": deepcopy(passengers),
            "payment_history": deepcopy(payment_methods),
            "total_baggages": total_baggages,
            "nonfree_baggages": nonfree_baggages,
            "insurance": insurance,
            "status": "booked",
        }
        self.state.setdefault("reservations", {})[reservation_id] = reservation
        self.state["users"][user_id].setdefault("reservations", []).append(reservation_id)
        return deepcopy(reservation)

    def tool_cancel_reservation(self, reservation_id: str) -> dict[str, Any]:
        reservation = self._reservation(reservation_id)
        reservation["status"] = "cancelled"
        return deepcopy(reservation)

    def tool_update_reservation_flights(self, reservation_id: str, cabin: str, flights: list[dict[str, Any]], payment_id: str) -> dict[str, Any]:
        reservation = self._reservation(reservation_id)
        self._assert_payment_method(reservation["user_id"], payment_id)
        self._assert_flight_inventory(flights)
        passengers = reservation.get("passengers") or []
        try:
            reservation_flights, _ = self._reservation_flight_rows(flights, cabin, passengers)
        except ToolExecutionError:
            reservation_flights = deepcopy(flights)
        reservation["cabin"] = cabin
        reservation["flights"] = reservation_flights
        reservation.setdefault("payment_history", []).append({"payment_id": payment_id, "amount": 0})
        return deepcopy(reservation)

    def tool_update_reservation_baggages(self, reservation_id: str, total_baggages: int, nonfree_baggages: int, payment_id: str) -> dict[str, Any]:
        reservation = self._reservation(reservation_id)
        self._assert_payment_method(reservation["user_id"], payment_id)
        old_nonfree = int(reservation.get("nonfree_baggages", 0))
        delta = 50 * max(0, int(nonfree_baggages) - old_nonfree)
        reservation["total_baggages"] = total_baggages
        reservation["nonfree_baggages"] = nonfree_baggages
        reservation.setdefault("payment_history", []).append({"payment_id": payment_id, "amount": delta})
        return deepcopy(reservation)

    def tool_update_reservation_passengers(self, reservation_id: str, passengers: list[dict[str, Any]]) -> dict[str, Any]:
        reservation = self._reservation(reservation_id)
        reservation["passengers"] = deepcopy(passengers)
        return deepcopy(reservation)

    def tool_send_certificate(self, user_id: str, amount: int) -> str:
        user = self._user(user_id)
        certificate_id = f"certificate_{len(user.setdefault('payment_methods', {})) + 1}"
        user["payment_methods"][certificate_id] = {"payment_id": certificate_id, "source": "certificate", "amount": amount}
        return certificate_id

    def tool_transfer_to_human_agents(self, summary: str) -> str:
        self.state["transferred"] = {"summary": summary}
        return "Transfer successful"


class TelecomWorld(SyntheticWorld):
    def __init__(self, state: dict[str, Any]):
        super().__init__("telecom", state)

    def _customer(self, customer_id: str) -> dict[str, Any]:
        if customer_id not in self.state.get("customers", {}):
            raise ToolExecutionError("Customer not found")
        return self.state["customers"][customer_id]

    def _line(self, line_id: str) -> dict[str, Any]:
        if line_id not in self.state.get("lines", {}):
            raise ToolExecutionError("Line not found")
        return self.state["lines"][line_id]

    def tool_get_customer_by_phone(self, phone_number: str) -> dict[str, Any]:
        for customer in self.state.get("customers", {}).values():
            if customer.get("phone_number") == phone_number:
                return deepcopy(customer)
            for line_id in customer.get("line_ids", []):
                if self.state.get("lines", {}).get(line_id, {}).get("phone_number") == phone_number:
                    return deepcopy(customer)
        raise ToolExecutionError("Customer with phone number not found")

    def tool_get_customer_by_id(self, customer_id: str) -> dict[str, Any]:
        return deepcopy(self._customer(customer_id))

    def tool_get_customer_by_name(self, full_name: str, dob: str) -> list[dict[str, Any]]:
        return [deepcopy(c) for c in self.state.get("customers", {}).values() if c.get("full_name", "").lower() == full_name.lower() and c.get("date_of_birth") == dob]

    def tool_get_details_by_id(self, id: str) -> dict[str, Any]:
        for container in ("customers", "lines", "devices", "bills", "plans"):
            if id in self.state.get(container, {}):
                return deepcopy(self.state[container][id])
        raise ToolExecutionError("Unknown ID format or type")

    def tool_suspend_line(self, customer_id: str, line_id: str, reason: str) -> dict[str, Any]:
        customer = self._customer(customer_id)
        if line_id not in customer.get("line_ids", []):
            raise ToolExecutionError("Line not found for customer")
        line = self._line(line_id)
        if line.get("status") != "active":
            raise ToolExecutionError("Line must be active to suspend")
        line["status"] = "suspended"
        line["suspension_reason"] = reason
        return {"message": "Line suspended successfully. $5/month holding fee will apply.", "line": deepcopy(line)}

    def tool_resume_line(self, customer_id: str, line_id: str) -> dict[str, Any]:
        customer = self._customer(customer_id)
        if line_id not in customer.get("line_ids", []):
            raise ToolExecutionError("Line not found for customer")
        line = self._line(line_id)
        if line.get("status") not in {"suspended", "pending_activation"}:
            raise ToolExecutionError("Line must be suspended to resume")
        line["status"] = "active"
        return {"message": "Line resumed successfully.", "line": deepcopy(line)}

    def tool_get_bills_for_customer(self, customer_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        bills = [deepcopy(b) for b in self.state.get("bills", {}).values() if b.get("customer_id") == customer_id]
        return bills[:limit] if limit else bills

    def tool_send_payment_request(self, customer_id: str, bill_id: str) -> dict[str, Any]:
        self._customer(customer_id)
        bill = self.state.get("bills", {}).get(bill_id)
        if not bill or bill.get("customer_id") != customer_id:
            raise ToolExecutionError("Bill not found")
        bill["payment_request_sent"] = True
        return {"message": "Payment request sent", "bill": deepcopy(bill)}

    def tool_get_data_usage(self, customer_id: str, line_id: str) -> dict[str, Any]:
        self._customer(customer_id)
        line = self._line(line_id)
        return {"line_id": line_id, "data_used_gb": line.get("data_used_gb", 0), "data_limit_gb": line.get("data_limit_gb", 10), "cycle_end_date": line.get("cycle_end_date", "2024-06-01")}

    def tool_enable_roaming(self, customer_id: str, line_id: str) -> dict[str, Any]:
        self._customer(customer_id)
        line = self._line(line_id)
        line["roaming_enabled"] = True
        self.state.setdefault("device", {})["roaming_enabled"] = True
        return {"message": "Roaming enabled", "line": deepcopy(line)}

    def tool_disable_roaming(self, customer_id: str, line_id: str) -> dict[str, Any]:
        self._customer(customer_id)
        line = self._line(line_id)
        line["roaming_enabled"] = False
        return {"message": "Roaming disabled", "line": deepcopy(line)}

    def tool_set_data_usage(self, customer_id: str, line_id: str, data_used_gb: float) -> dict[str, Any]:
        """Align with official TelecomTools.set_data_usage for init / evaluation."""
        self._customer(customer_id)
        line = self._line(line_id)
        line["data_used_gb"] = float(data_used_gb)
        plan_limit = float(line.get("data_limit_gb", 10))
        refuel = float(line.get("data_refueling_gb", 0))
        self._device()["data_usage_exceeded"] = line["data_used_gb"] >= plan_limit + refuel
        return {"customer_id": customer_id, "line_id": line_id, "data_used_gb": line["data_used_gb"]}

    def tool_refuel_data(self, customer_id: str, line_id: str, gb_amount: float) -> dict[str, Any]:
        self._customer(customer_id)
        line = self._line(line_id)
        line["data_refueling_gb"] = float(line.get("data_refueling_gb", 0)) + float(gb_amount)
        plan_limit = float(line.get("data_limit_gb", 10))
        self._device()["data_usage_exceeded"] = float(line.get("data_used_gb", 0)) >= plan_limit + line[
            "data_refueling_gb"
        ]
        return {
            "message": f"Added {gb_amount}GB data",
            "line": deepcopy(line),
            "new_data_refueling_gb": line["data_refueling_gb"],
        }

    def tool_transfer_to_human_agents(self, summary: str) -> str:
        self.state["transferred"] = {"summary": summary}
        return "Transfer successful"

    # World-model user/device tools. These are not agent-facing tools, but they
    # let synthetic telecom tasks model tau2 native device troubleshooting.
    def _device(self) -> dict[str, Any]:
        user_data = self.state.setdefault("user_data", {})
        if isinstance(user_data, dict) and "device" in user_data and "device" not in self.state:
            self.state["device"] = user_data["device"]
        return self.state.setdefault("device", {})

    def apply_initialization_action(self, func_name: str, arguments: dict[str, Any] | None = None) -> str:
        arguments = arguments or {}
        issue = arguments.get("issue")
        device = self._device()
        if func_name in {"break_apn_settings", "set_fategym_device_issue_apn"} or issue == "apn":
            device["apn_status"] = "broken"
        elif func_name in {"break_apn_mms_setting", "set_fategym_device_issue_mms_apn"} or issue == "mms_apn":
            device["mmsc_configured"] = False
        elif func_name in {"remove_app_permission", "set_fategym_device_issue_mms_permission"} or issue == "mms_permission":
            permissions = device.setdefault("apps", {}).setdefault("messaging", {"permissions": {}}).setdefault("permissions", {})
            permissions["sms"] = False
            permissions["storage"] = False
        elif func_name in {"break_vpn", "connect_vpn", "set_fategym_device_issue_vpn"} or issue == "vpn":
            device["vpn_connected"] = True
        elif func_name in {"remove_sim_card", "set_fategym_device_issue_sim"} or issue == "sim":
            device["sim_inserted"] = False
        elif func_name in {"set_network_mode_preference", "set_fategym_device_issue_network_mode"} or issue == "network_mode":
            device["network_mode"] = arguments.get("mode", "2g_only")
        elif func_name in {"turn_data_saver_mode_on", "set_fategym_device_issue_data_saver"} or issue == "data_saver":
            device["data_saver_mode"] = True
        elif func_name in {"turn_mobile_data_off", "set_fategym_device_issue_data_toggle"} or issue == "data_toggle":
            device["data_enabled"] = False
        elif func_name in {"exceed_mobile_data_usage", "set_fategym_device_issue_usage_exceeded"} or issue == "usage_exceeded":
            device["data_usage_exceeded"] = True
        elif func_name in {"set_user_location_abroad", "set_fategym_device_issue_roaming_abroad"} or issue == "roaming_abroad":
            device["is_abroad"] = True
            device["roaming_enabled"] = False
        elif func_name in {"turn_airplane_mode_on", "set_fategym_device_issue_airplane_mode"} or issue == "airplane_mode":
            device["airplane_mode"] = True
        elif func_name in {"turn_wifi_calling_off", "set_fategym_device_issue_wifi_calling"} or issue == "wifi_calling":
            device["wifi_calling_enabled"] = False
            device["wifi_enabled"] = True
        else:
            raise ToolExecutionError(f"unsupported_initialization_action:{func_name}")
        return f"Initialized telecom user world with {func_name}."

    def assert_env(self, func_name: str, arguments: dict[str, Any] | None = None) -> bool:
        arguments = arguments or {}
        if func_name == "assert_mobile_data_status":
            return self._mobile_data_working() is bool(arguments.get("expected_status"))
        if func_name == "assert_internet_speed":
            expected_speed = float(arguments.get("expected_speed", 0))
            expected_desc = arguments.get("expected_desc")
            mbps, desc = self._speed_quality()
            return mbps >= expected_speed and (expected_desc is None or desc.lower() == str(expected_desc).lower())
        if func_name == "assert_can_send_mms":
            expected_status = bool(arguments.get("expected_status"))
            return self._can_send_mms() is expected_status
        return False

    def _mobile_data_working(self) -> bool:
        device = self._device()
        if device.get("airplane_mode"):
            return False
        if not device.get("sim_inserted", True):
            return False
        if not device.get("data_enabled", True):
            return False
        if device.get("apn_status", "default") != "default":
            return False
        if device.get("network_mode") == "2g_only":
            return False
        if device.get("data_usage_exceeded"):
            return False
        if device.get("is_abroad") and not (device.get("roaming_enabled") and device.get("roaming_allowed", True)):
            return False
        return True

    def _speed_quality(self) -> tuple[int, str]:
        if not self._mobile_data_working():
            return 0, "none"
        device = self._device()
        if device.get("vpn_connected"):
            return 6, "poor"
        if device.get("data_saver_mode"):
            return 18, "fair"
        return 120, "excellent"

    def world_tool_check_status_bar(self) -> str:
        device = self._device()
        service = "No Service" if not self._mobile_data_working() else "5G"
        return (
            f"Status Bar: service={service}; airplane_mode={'ON' if device.get('airplane_mode') else 'OFF'}; "
            f"mobile_data={'ON' if device.get('data_enabled', True) else 'OFF'}; "
            f"network_mode={device.get('network_mode', '4g_5g_preferred')}."
        )

    def world_tool_check_network_status(self) -> str:
        mbps, performance = self._speed_quality()
        status = "connected" if self._mobile_data_working() else "no_service"
        return f"Network Status: {status}. Speed Test Result: {mbps:.2f} Mbps ({performance.title()})."

    def world_tool_check_network_mode_preference(self) -> str:
        return f"Network Mode Preference: {self._device().get('network_mode', '4g_5g_preferred')}"

    def world_tool_set_network_mode_preference(self, mode: str) -> str:
        if mode not in {"2g_only", "3g_only", "4g_only", "4g_5g_preferred"}:
            raise ToolExecutionError("Invalid network mode")
        self._device()["network_mode"] = mode
        return f"Preferred Network Mode set to: {mode}. {self.world_tool_check_status_bar()}"

    def world_tool_toggle_airplane_mode(self) -> str:
        device = self._device()
        device["airplane_mode"] = not device.get("airplane_mode", False)
        return f"Airplane mode is now {'ON' if device['airplane_mode'] else 'OFF'}."

    def world_tool_toggle_data(self) -> str:
        device = self._device()
        device["data_enabled"] = not device.get("data_enabled", True)
        return f"Mobile data is now {'ON' if device['data_enabled'] else 'OFF'}."

    def world_tool_toggle_roaming(self) -> str:
        device = self._device()
        device["roaming_enabled"] = not device.get("roaming_enabled", False)
        return f"Data roaming is now {'ON' if device['roaming_enabled'] else 'OFF'}."

    def world_tool_check_data_restriction_status(self) -> str:
        return f"Data Saver mode is {'ON' if self._device().get('data_saver_mode', False) else 'OFF'}."

    def world_tool_toggle_data_saver_mode(self) -> str:
        device = self._device()
        device["data_saver_mode"] = not device.get("data_saver_mode", False)
        return f"Data Saver Mode is now {'ON' if device['data_saver_mode'] else 'OFF'}. {self.world_tool_check_status_bar()}"

    def world_tool_check_apn_settings(self) -> str:
        device = self._device()
        mmsc = "http://mms.carrier.com/mms/wapenc" if device.get("mmsc_configured", True) else "Not Set"
        return f"Current APN Name: {device.get('apn_status', 'default')}\nMMSC URL (for picture messages): {mmsc}"

    def world_tool_reset_apn_settings(self) -> str:
        device = self._device()
        device["apn_status"] = "default"
        device["mmsc_configured"] = True
        return f"APN settings will reset at reboot. {self.world_tool_check_status_bar()}"

    def world_tool_toggle_wifi(self) -> str:
        device = self._device()
        device["wifi_enabled"] = not device.get("wifi_enabled", False)
        return f"Wi-Fi is now {'ON' if device['wifi_enabled'] else 'OFF'}."

    def world_tool_toggle_wifi_calling(self) -> str:
        device = self._device()
        device["wifi_calling_enabled"] = not device.get("wifi_calling_enabled", False)
        return f"Wi-Fi Calling is now {'ON' if device['wifi_calling_enabled'] else 'OFF'}."

    def world_tool_check_vpn_status(self) -> str:
        return f"VPN is {'ON and connected' if self._device().get('vpn_connected', False) else 'OFF'}."

    def world_tool_disconnect_vpn(self) -> str:
        self._device()["vpn_connected"] = False
        return f"VPN disconnected. {self.world_tool_check_network_status()}"

    def world_tool_check_sim_status(self) -> str:
        return f"SIM Status: {'Active' if self._device().get('sim_inserted', True) else 'Missing'}."

    def world_tool_reseat_sim_card(self) -> str:
        self._device()["sim_inserted"] = True
        return f"SIM card reseated. {self.world_tool_check_network_status()}"

    def world_tool_check_app_permissions(self, app_name: str) -> str:
        app = self._device().setdefault("apps", {}).get(app_name)
        if not app:
            return f"App '{app_name}' is not installed."
        allowed = [name for name, enabled in (app.get("permissions") or {}).items() if enabled]
        return f"App '{app_name}' has permission for: {', '.join(allowed) if allowed else 'none'}."

    def world_tool_grant_app_permission(self, app_name: str, permission: str) -> str:
        apps = self._device().setdefault("apps", {})
        app = apps.setdefault(app_name, {"installed": True, "permissions": {}})
        app.setdefault("permissions", {})[permission] = True
        return f"Success. Permission '{permission}' granted to app '{app_name}'. {self.world_tool_check_status_bar()}"

    def world_tool_can_send_mms(self) -> str:
        can_send = self._can_send_mms()
        return "Your messaging app can send MMS messages." if can_send else "Your messaging app cannot send MMS messages."

    def _can_send_mms(self) -> bool:
        device = self._device()
        permissions = (
            device.setdefault("apps", {})
            .setdefault("messaging", {"installed": True, "permissions": {}})
            .setdefault("permissions", {})
        )
        can_send = (
            self._mobile_data_working()
            and device.get("mmsc_configured", True)
            and permissions.get("sms", False)
            and permissions.get("storage", False)
        )
        return can_send

    def world_tool_run_speed_test(self) -> str:
        mbps, performance = self._speed_quality()
        return f"Speed Test Result: {mbps:.2f} Mbps ({performance.title()})."


def world_for_domain(domain: str, state: dict[str, Any]) -> SyntheticWorld:
    if domain == "retail":
        return RetailWorld(state)
    if domain == "airline":
        return AirlineWorld(state)
    if domain == "telecom":
        return TelecomWorld(state)
    raise ValueError(f"unsupported_domain:{domain}")
