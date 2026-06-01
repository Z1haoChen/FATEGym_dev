"""Progressive-disclosure coverage checks for FATEGym tasks.

Golden replay proves that verifier targets are internally consistent. This
audit checks a different invariant: whether user-held facts needed by gold
actions are available to the official user simulator through natural task
surface text, preferably `unknown_info`.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any

INTERNAL_ID_RE = re.compile(
    r"\b("
    r"fg_item_[a-z0-9_]+|credit_card_fg_\d+|gift_card_fg_\d+|payment_fg_\d+|"
    r"fg_air_user_\d+|fg_customer_\d+|fg_line_\d+|fg_bill_\d+|"
    r"payment_method_id"
    r")\b",
    re.IGNORECASE,
)

SANITIZED_PLACEHOLDER_RE = re.compile(
    r"eligible item or payment detail shown in the order record",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DisclosureFinding:
    task_id: str
    domain: str
    severity: str
    reason: str
    action_name: str | None = None
    field: str | None = None
    missing_fact: str | None = None
    recommended_surface_slot: str = "unknown_info"

    def model_dump(self) -> dict[str, Any]:
        return asdict(self)


def _instructions(task: dict[str, Any]) -> dict[str, Any]:
    return ((task.get("user_scenario") or {}).get("instructions") or {})


def disclosure_text(task: dict[str, Any]) -> str:
    instructions = _instructions(task)
    parts = [
        instructions.get("reason_for_call"),
        instructions.get("known_info"),
        instructions.get("unknown_info"),
        instructions.get("task_instructions"),
        (task.get("user_scenario") or {}).get("persona"),
    ]
    return " ".join(str(part or "") for part in parts).lower()


def _known_info(task: dict[str, Any]) -> str:
    return str(_instructions(task).get("known_info") or "")


def _has_all(text: str, tokens: list[str]) -> bool:
    return all(str(token).lower() in text for token in tokens if token)


def _agent_data(task: dict[str, Any]) -> dict[str, Any]:
    data = ((task.get("initial_state") or {}).get("initialization_data") or {}).get("agent_data") or {}
    return data if isinstance(data, dict) else {}


def _actions(task: dict[str, Any]) -> list[dict[str, Any]]:
    return list(((task.get("evaluation_criteria") or {}).get("actions") or []))


def _domain(task: dict[str, Any]) -> str:
    task_id = str(task.get("id") or "")
    instructions = _instructions(task)
    raw = str(instructions.get("domain") or "")
    if raw in {"retail", "airline", "telecom"}:
        return raw
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id or task_id.startswith(f"fg_{candidate}_"):
            return candidate
    return raw or "unknown"


def _variant_label(agent_data: dict[str, Any], item_id: str) -> tuple[str, list[str]]:
    for product in (agent_data.get("products") or {}).values():
        variants = product.get("variants") or {}
        if item_id in variants:
            variant = variants[item_id] or {}
            name = str(product.get("name") or "")
            color = str(variant.get("color") or "")
            size = str(variant.get("size") or "")
            label = " ".join(part for part in (name, color, f"size {size}" if size else "") if part)
            tokens = [token for token in (color, size) if token]
            if name:
                tokens.append(name.split()[0])
            return label or item_id, tokens
    return item_id, []


def _payment_label(agent_data: dict[str, Any], payment_id: str) -> tuple[str, list[str]]:
    for user in (agent_data.get("users") or {}).values():
        method = (user.get("payment_methods") or {}).get(payment_id)
        if method:
            source = str(method.get("source") or "")
            if source == "credit_card":
                return "credit card on file", ["credit", "card"]
            if source == "gift_card":
                return "gift card on file", ["gift", "card"]
            if source == "certificate":
                return "travel certificate", ["certificate"]
            return source.replace("_", " "), [source.replace("_", " ")]
    return payment_id, []


def _check_tokens(
    *,
    findings: list[DisclosureFinding],
    task: dict[str, Any],
    domain: str,
    action_name: str,
    field: str,
    fact: str,
    tokens: list[str],
    severity: str = "error",
) -> None:
    text = disclosure_text(task)
    if tokens and _has_all(text, tokens):
        return
    findings.append(
        DisclosureFinding(
            task_id=str(task.get("id")),
            domain=domain,
            severity=severity,
            reason="gold_fact_missing_from_user_disclosure",
            action_name=action_name,
            field=field,
            missing_fact=fact,
        )
    )


def _audit_retail(task: dict[str, Any], findings: list[DisclosureFinding]) -> None:
    domain = "retail"
    agent_data = _agent_data(task)
    for action in _actions(task):
        name = str(action.get("name") or "")
        args = action.get("arguments") or {}
        if name in {"modify_pending_order_address", "modify_user_address"}:
            address_tokens = [
                str(args.get("address1") or ""),
                str(args.get("city") or ""),
                str(args.get("zip") or ""),
            ]
            fact = ", ".join(token for token in address_tokens if token)
            _check_tokens(
                findings=findings,
                task=task,
                domain=domain,
                action_name=name,
                field="address",
                fact=fact,
                tokens=address_tokens,
            )
        if name in {"modify_pending_order_items", "exchange_delivered_order_items"}:
            for field in ("item_ids", "new_item_ids"):
                for item_id in args.get(field) or []:
                    label, tokens = _variant_label(agent_data, str(item_id))
                    _check_tokens(
                        findings=findings,
                        task=task,
                        domain=domain,
                        action_name=name,
                        field=field,
                        fact=label,
                        tokens=tokens,
                    )
        if name in {
            "modify_pending_order_payment",
            "return_delivered_order_items",
            "exchange_delivered_order_items",
            "modify_pending_order_items",
        }:
            payment_id = str(args.get("payment_method_id") or "")
            if payment_id:
                label, tokens = _payment_label(agent_data, payment_id)
                _check_tokens(
                    findings=findings,
                    task=task,
                    domain=domain,
                    action_name=name,
                    field="payment_method_id",
                    fact=label,
                    tokens=tokens,
                    severity="warn",
                )


def _audit_airline(task: dict[str, Any], findings: list[DisclosureFinding]) -> None:
    domain = "airline"
    known_info = _known_info(task)
    if re.search(r"\b(fg_air_user_\d+|payment_fg_\d+)\b", known_info, re.IGNORECASE):
        findings.append(
            DisclosureFinding(
                task_id=str(task.get("id")),
                domain=domain,
                severity="error",
                reason="known_info_internal_id_leak",
                recommended_surface_slot="known_info",
            )
        )
    for action in _actions(task):
        name = str(action.get("name") or "")
        args = action.get("arguments") or {}
        if name == "update_reservation_baggages":
            total = str(args.get("total_baggages") or "")
            nonfree = str(args.get("nonfree_baggages") or "")
            _check_tokens(
                findings=findings,
                task=task,
                domain=domain,
                action_name=name,
                field="baggage",
                fact=f"{total} total bags, {nonfree} paid",
                tokens=[total, "bag"],
                severity="warn",
            )
        if name == "send_certificate":
            amount = str(args.get("amount") or "")
            if amount:
                _check_tokens(
                    findings=findings,
                    task=task,
                    domain=domain,
                    action_name=name,
                    field="amount",
                    fact=f"{amount} certificate",
                    tokens=[amount],
                    severity="warn",
                )


def _audit_telecom(task: dict[str, Any], findings: list[DisclosureFinding]) -> None:
    domain = "telecom"
    known_info = _known_info(task)
    if re.search(r"\b(fg_line_\d+|fg_customer_\d+|fg_bill_\d+)\b", known_info, re.IGNORECASE):
        findings.append(
            DisclosureFinding(
                task_id=str(task.get("id")),
                domain=domain,
                severity="error",
                reason="known_info_internal_id_leak",
                recommended_surface_slot="known_info",
            )
        )
    for action in _actions(task):
        name = str(action.get("name") or "")
        args = action.get("arguments") or {}
        if name == "refuel_data":
            gb = str(args.get("gb_amount") or "")
            _check_tokens(
                findings=findings,
                task=task,
                domain=domain,
                action_name=name,
                field="gb_amount",
                fact=f"{gb} GB refuel",
                tokens=[gb.rstrip("0").rstrip(".") if "." in gb else gb, "gb"],
            )
        if name == "transfer_to_human_agents":
            text = disclosure_text(task)
            if not any(token in text for token in ("transfer", "human", "supervisor", "escalat", "billing", "exception")):
                findings.append(
                    DisclosureFinding(
                        task_id=str(task.get("id")),
                        domain=domain,
                        severity="error",
                        reason="transfer_reason_missing_from_user_disclosure",
                        action_name=name,
                        field="summary",
                        missing_fact=str(args.get("summary") or "transfer reason"),
                    )
                )


def audit_task(task: dict[str, Any]) -> list[DisclosureFinding]:
    findings: list[DisclosureFinding] = []
    domain = _domain(task)
    known_info = _known_info(task)
    if INTERNAL_ID_RE.search(known_info):
        findings.append(
            DisclosureFinding(
                task_id=str(task.get("id")),
                domain=domain,
                severity="error",
                reason="known_info_internal_id_leak",
                recommended_surface_slot="known_info",
            )
        )
    if SANITIZED_PLACEHOLDER_RE.search(known_info):
        findings.append(
            DisclosureFinding(
                task_id=str(task.get("id")),
                domain=domain,
                severity="error",
                reason="known_info_sanitized_placeholder",
                recommended_surface_slot="unknown_info",
            )
        )
    if domain == "retail":
        _audit_retail(task, findings)
    elif domain == "airline":
        _audit_airline(task, findings)
    elif domain == "telecom":
        _audit_telecom(task, findings)
    return findings


def audit_tasks(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    findings = [finding for task in tasks for finding in audit_task(task)]
    error_count = sum(1 for finding in findings if finding.severity == "error")
    warn_count = sum(1 for finding in findings if finding.severity == "warn")
    by_reason: dict[str, int] = {}
    by_domain: dict[str, int] = {}
    for finding in findings:
        by_reason[finding.reason] = by_reason.get(finding.reason, 0) + 1
        by_domain[finding.domain] = by_domain.get(finding.domain, 0) + 1
    return {
        "total_tasks": len(tasks),
        "finding_count": len(findings),
        "error_count": error_count,
        "warn_count": warn_count,
        "by_reason": dict(sorted(by_reason.items())),
        "by_domain": dict(sorted(by_domain.items())),
        "findings": [finding.model_dump() for finding in findings],
    }


def loads_json_or_jsonl(path_text: str) -> list[dict[str, Any]]:
    text = path_text.strip()
    if not text:
        return []
    if text.startswith("["):
        return list(json.loads(text))
    return [json.loads(line) for line in text.splitlines() if line.strip()]
