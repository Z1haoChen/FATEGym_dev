"""Shared ShareGPT-with-tools export helpers for FATEGym v06 + official tau2 SFT."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FATEGYM_TAU2_SRC = ROOT / "tau2-bench" / "src"
WORLDGYM_TAU2_SRC = Path("/root/autodl-tmp/worldgym/tau2-bench/src")
STABILITY_INSTRUCTION_PATH = Path(
    "/root/autodl-tmp/FATEGym_v1/sft/fategym_agent_stability_instruction.txt"
)

for candidate in (FATEGYM_TAU2_SRC, WORLDGYM_TAU2_SRC):
    if candidate.is_dir() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from tau2.agent.llm_agent import AGENT_INSTRUCTION as TAU2_AGENT_INSTRUCTION  # noqa: E402
from tau2.registry import registry  # noqa: E402
from tau2.user.user_simulator_base import STOP as USER_STOP_TOKEN  # noqa: E402

AGENT_STOP_TOKEN = "###STOP###"

_ASSISTANT_FOLLOWUP_PATTERNS = (
    re.compile(r"\s*is there anything else i can help you with\??\s*$", re.IGNORECASE),
    re.compile(r"\s*is there anything else i can assist you with(?: today)?\??\s*$", re.IGNORECASE),
    re.compile(r"\s*let me know if you need anything else\.?\s*$", re.IGNORECASE),
)

SYSTEM_PROMPT_TEMPLATE = (
    "<instructions>\n{agent_instruction}\n\n{stability_instruction}\n</instructions>\n"
    "<policy>\n{domain_policy}\n</policy>"
)


def load_stability_instruction(path: Path | None = None) -> str:
    target = path or STABILITY_INSTRUCTION_PATH
    return target.read_text(encoding="utf-8").strip()


def normalize_registry_domain(domain: str | None, task_id: str) -> str:
    if domain in {"fategym-retail", "fategym-airline", "fategym-telecom"}:
        return domain
    if domain in {"retail", "airline", "telecom"}:
        return domain
    for candidate in ("retail", "airline", "telecom"):
        if f"_{candidate}_" in task_id or task_id.startswith(f"{candidate}_"):
            return candidate
        if f"fategym-{candidate}" in task_id:
            return f"fategym-{candidate}"
    raise ValueError(f"cannot infer registry domain from task_id={task_id!r}, domain={domain!r}")


def build_domain_context(domain: str, *, stability_instruction: str) -> tuple[str, str]:
    env = registry.get_env_constructor(domain)()
    policy = env.get_policy() if hasattr(env, "get_policy") else env.policy
    system = SYSTEM_PROMPT_TEMPLATE.format(
        agent_instruction=TAU2_AGENT_INSTRUCTION.strip(),
        stability_instruction=stability_instruction.strip(),
        domain_policy=policy,
    )
    tool_schemas = [tool.openai_schema for tool in env.get_tools()]
    return system, json.dumps(tool_schemas, ensure_ascii=False)


def is_canonical_greeting(msg: dict[str, Any]) -> bool:
    if msg.get("role") != "assistant":
        return False
    if msg.get("tool_calls"):
        return False
    content = (msg.get("content") or "").strip()
    return content in {"Hi! How can I help you today?", "Hi, how can I help you today?"}


def _fc_value(tc: dict[str, Any]) -> str:
    fn = tc.get("function", tc)
    name = fn.get("name") or tc.get("name", "")
    args = fn.get("arguments") or tc.get("arguments", {})
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            pass
    return json.dumps({"name": name, "arguments": args}, ensure_ascii=False)


def _strip_assistant_followup(text: str | None) -> tuple[str | None, bool]:
    if not text:
        return text, False
    updated = text
    changed = False
    for pattern in _ASSISTANT_FOLLOWUP_PATTERNS:
        new_text = pattern.sub("", updated).rstrip()
        if new_text != updated and new_text:
            updated = new_text
            changed = True
    return updated, changed


def _strip_agent_stop_token(text: str | None) -> tuple[str | None, bool]:
    if not text or AGENT_STOP_TOKEN not in text:
        return text, False
    updated = text.replace(AGENT_STOP_TOKEN, "").strip()
    return updated or None, True


def normalize_train_view_messages(messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stats = {
        "rows_changed": 0,
        "rows_trimmed": 0,
        "rows_assistant_followup_stripped": 0,
        "rows_agent_stop_stripped": 0,
        "total_turns_dropped": 0,
    }
    normalized = [json.loads(json.dumps(message)) for message in messages]

    stop_idx = None
    for idx, message in enumerate(normalized):
        if message.get("role") != "user":
            continue
        content = (message.get("content") or "").strip()
        if content in {USER_STOP_TOKEN, "###TRANSFER###", "###OUT-OF-SCOPE###"}:
            stop_idx = idx
            break

    if stop_idx is not None and stop_idx > 0 and normalized[stop_idx - 1].get("role") == "assistant":
        assistant = normalized[stop_idx - 1]
        changed = False
        stripped_text, stripped = _strip_assistant_followup(assistant.get("content"))
        if stripped:
            assistant["content"] = stripped_text
            stats["rows_assistant_followup_stripped"] = 1
            changed = True
        no_stop_text, stop_stripped = _strip_agent_stop_token(assistant.get("content"))
        if stop_stripped:
            assistant["content"] = no_stop_text
            stats["rows_agent_stop_stripped"] = 1
            changed = True
        if changed:
            stats["rows_changed"] = 1

    if stop_idx is not None:
        trimmed = len(normalized) - stop_idx
        if trimmed > 0:
            normalized = normalized[:stop_idx]
            stats["rows_trimmed"] = 1
            stats["total_turns_dropped"] = trimmed
            stats["rows_changed"] = 1

    return normalized, stats


def has_user_tool_calls(messages: list[dict[str, Any]]) -> bool:
    return any(
        message.get("role") == "user" and message.get("tool_calls")
        for message in messages
    )


def normalize_half_duplex_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop assistant natural-language content on tool-call turns for ShareGPT export."""
    normalized: list[dict[str, Any]] = []
    for message in messages:
        row = json.loads(json.dumps(message))
        if row.get("role") == "assistant" and row.get("tool_calls"):
            row["content"] = ""
        normalized.append(row)
    return normalized


def has_assistant_content_with_tool_calls(messages: list[dict[str, Any]]) -> bool:
    for message in messages:
        if message.get("role") != "assistant":
            continue
        if message.get("tool_calls") and str(message.get("content") or "").strip():
            return True
    return False


def messages_to_sharegpt(messages: list[dict[str, Any]]) -> list[dict[str, str]] | None:
    msgs = list(messages)
    if msgs and is_canonical_greeting(msgs[0]):
        msgs = msgs[1:]

    if not msgs or msgs[0].get("role") != "user":
        return None

    out: list[dict[str, str]] = []
    i = 0
    while i < len(msgs):
        message = msgs[i]
        role = message.get("role")
        content = (message.get("content") or "").strip()
        tool_calls = message.get("tool_calls") or []

        if role == "user":
            tool_calls = message.get("tool_calls") or []
            if tool_calls:
                j = i + 1
                remaining = len(tool_calls)
                while j < len(msgs) and msgs[j].get("role") == "tool" and remaining > 0:
                    j += 1
                    remaining -= 1
                if content:
                    out.append({"from": "human", "value": content})
                i = j
                continue
            if not content:
                return None
            out.append({"from": "human", "value": content})
            i += 1
        elif role == "system":
            i += 1
        elif role == "tool":
            i += 1
        elif role == "assistant":
            if not tool_calls:
                if content:
                    out.append({"from": "gpt", "value": content})
                i += 1
            else:
                obs_payloads: list[str] = []
                j = i + 1
                while j < len(msgs) and msgs[j].get("role") == "tool" and len(obs_payloads) < len(tool_calls):
                    obs_payloads.append(msgs[j].get("content") or "")
                    j += 1
                if not obs_payloads:
                    return None
                for k, tc in enumerate(tool_calls):
                    if k >= len(obs_payloads):
                        break
                    out.append({"from": "function_call", "value": _fc_value(tc)})
                    out.append({"from": "observation", "value": obs_payloads[k]})
                i = j
        else:
            return None

    merged: list[dict[str, str]] = []
    for item in out:
        if merged and merged[-1]["from"] == item["from"] and item["from"] in {"human", "gpt"}:
            merged[-1]["value"] = merged[-1]["value"].rstrip() + "\n\n" + item["value"].lstrip()
        else:
            merged.append(item)
    out = merged

    while out and out[-1]["from"] in {"function_call", "observation"}:
        out.pop()
    while out and out[-1]["from"] == "human":
        out.pop()

    if len(out) % 2 != 0:
        return None
    if not any(item["from"] in {"gpt", "function_call"} for item in out):
        return None

    odd_tags = {"human", "observation"}
    even_tags = {"gpt", "function_call"}
    for idx, item in enumerate(out):
        bucket = odd_tags if idx % 2 == 0 else even_tags
        if item["from"] not in bucket:
            return None
    return out


def build_sharegpt_row(
    *,
    task_id: str,
    domain: str,
    messages: list[dict[str, Any]],
    stability_instruction: str,
    source: str,
    extra_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    registry_domain = normalize_registry_domain(domain, task_id)
    reasons: list[str] = []

    normalized_half_duplex = normalize_half_duplex_messages(messages)
    normalized, cleanup_stats = normalize_train_view_messages(normalized_half_duplex)
    conversations = messages_to_sharegpt(normalized)
    if conversations is None:
        reasons.append("sharegpt_conversion_failed")

    if reasons:
        return None, {"task_id": task_id, "domain": domain, "reasons": reasons, "source": source}

    system, tools = build_domain_context(registry_domain, stability_instruction=stability_instruction)
    meta = {
        "task_id": task_id,
        "domain": domain,
        "registry_domain": registry_domain,
        "source": source,
    }
    if extra_meta:
        meta.update(extra_meta)
    row = {
        "system": system,
        "tools": tools,
        "conversations": conversations,
        "_meta": meta,
    }
    return row, cleanup_stats
