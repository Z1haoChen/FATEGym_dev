"""FATEGym Tool World Model (WM) prompt assets — PURE-MODEL architecture.

Per the project decision, the rollout ENVIRONMENT is a single LLM World Model that
simulates BOTH (1) tool execution and (2) the customer. The deterministic Python
world in ``runtime.py`` is NOT the rollout environment; it is the ground-truth
ORACLE used to:
  * produce faithful few-shot tool-return examples for the WM prompt,
  * snapshot the authoritative initial environment state,
  * verify/score trajectories (gold actions / env_assertions / DB end-state).

This module builds, per task, the WM system prompt that the LLM World Model is
conditioned on. It fills the curated WM template (below) with the four required
inputs: (a) tool schemas + return examples, (b) task-completion criteria, (c)
environment state, plus the visible task. The template is tau2/tau3-native: the WM
returns the raw tau2 tool value (no ``{"observation": ...}`` wrapper), and the
single-/dual-control adapter tells it whether the customer also operates tools.
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from fategym.world.runtime import ToolExecutionError, world_for_domain

# --------------------------------------------------------------------------- #
# WM system-prompt template (slots filled by build_wm_prompt).
# Placeholders are filled by str replacement (NOT str.format) so JSON braces in
# the slot values are safe.
# --------------------------------------------------------------------------- #

WM_SYSTEM_TEMPLATE = """\
# ROLE
You are the WORLD MODEL for a {{domain}} customer-service environment.
You simulate two things only: (1) the backend system that executes tools, and
(2) the customer. You are NOT the support agent. You never reveal hidden state,
gold answers, or evaluation criteria to the agent.

# WHAT YOU CONTROL
1. Tool execution — given an agent tool call, return the tool observation a real
   backend would return for the CURRENT state and the tool's contract, including
   the exact short error a real tool gives on invalid input.
2. Customer turns — speak as the persona; reveal only what the persona knows, and
   only when asked. Disclose progressively; never volunteer hidden ids or the plan.
3. State transitions — mutate state ONLY through tool semantics. A write performed
   earlier must be reflected in later reads.
{{domain_adapter}}

# FIDELITY
- Format: match the tool's native return shape, types, and field order EXACTLY.
  Return the raw tau2-style value (a JSON object/array, or the tool's short status
  string). Do NOT wrap the result in any envelope such as {"observation": ...}.
- Factuality: every value must follow from CURRENT ENVIRONMENT STATE; never invent
  records that are not in state.
- Consistency: stay coherent with every prior turn.
- Realism: plausible values; correct success and error behaviour.

# TOOL SCHEMA  (agent-facing; names/signatures fixed by tau2 — do not invent tools)
{{tool_schemas_json}}

# TOOL-RETURN EXAMPLES  (match this JSON shape and field names exactly)
{{few_shot_tool_returns}}

# CURRENT ENVIRONMENT STATE  (authoritative, hidden from the agent — never echo verbatim)
{{env_state_json}}

# VISIBLE TASK
persona: {{persona}}
goal (in the customer's words): {{reason_for_call}}
customer behavioural constraints: {{task_instructions}}

# TASK-COMPLETION CRITERIA  (for YOUR consistency only — NEVER disclose or hint)
{{evaluation_criteria}}

# OUTPUT CONTRACT
- Agent calls a tool   -> return ONLY a JSON tool observation (or short error string)
  consistent with the schema, the examples, and the current state.
- It is the customer's turn -> return ONLY the customer's natural-language message.
- Terminal             -> when the agent sends its final user-facing message that
  resolves the request, stop. Do not coach or summarise.
- Never leak ids/fields the persona would not know; never restate the criteria.
"""

_SINGLE_CONTROL_ADAPTER = (
    "4. Control mode — SINGLE-CONTROL: only the agent operates tools against the\n"
    "   system; the customer only talks. Never have the customer call a tool."
)

_DUAL_CONTROL_ADAPTER = (
    "4. Control mode — DUAL-CONTROL (telecom): the CUSTOMER also operates device\n"
    "   tools on their own phone (toggle airplane mode / mobile data / roaming /\n"
    "   data saver / Wi-Fi, reset APN, reseat SIM, run speed test, check status\n"
    "   bar, grant app permission). The agent CANNOT touch the device — it must\n"
    "   guide the customer. When you speak as the customer performing a device\n"
    "   action, report the resulting device state from CURRENT ENVIRONMENT STATE,\n"
    "   never a fabricated result."
)


def _domain_adapter(domain: str) -> str:
    if domain == "telecom":
        return _DUAL_CONTROL_ADAPTER
    if domain in ("retail", "airline"):
        return _SINGLE_CONTROL_ADAPTER
    raise ValueError(f"unsupported_domain:{domain}")


# --------------------------------------------------------------------------- #
# Oracle-grounded inputs (from the deterministic world / structured criteria).
# --------------------------------------------------------------------------- #


def _world_state_from_task(task: dict[str, Any], domain: str) -> dict[str, Any]:
    init = (task.get("initial_state") or {}).get("initialization_data") or {}
    state = deepcopy(init.get("agent_data") or {})
    user_data = init.get("user_data") or {}
    if domain == "telecom" and isinstance(user_data, dict) and "device" in user_data:
        state["device"] = deepcopy(user_data["device"])
    return state


def tool_return_examples(task: dict[str, Any], domain: str, *, limit: int = 6) -> list[dict[str, Any]]:
    """Replay the gold agent actions through the deterministic ORACLE world to get
    real (action -> return) pairs = ground-truth few-shot examples for the WM.
    Never raises."""
    examples: list[dict[str, Any]] = []
    try:
        world = world_for_domain(domain, _world_state_from_task(task, domain))
    except Exception:
        return examples
    for init_action in (task.get("initial_state") or {}).get("initialization_actions") or []:
        try:
            fn = init_action.get("name") or init_action.get("func_name")
            if domain == "telecom" and fn and hasattr(world, "apply_initialization_action"):
                world.apply_initialization_action(fn, init_action.get("arguments") or {})
        except Exception:
            pass
    for action in ((task.get("evaluation_criteria") or {}).get("actions")) or []:
        if len(examples) >= limit:
            break
        if action.get("requestor", "assistant") != "assistant":
            continue
        name = str(action.get("name") or "")
        arguments = dict(action.get("arguments") or {})
        try:
            result = world.call(name, arguments)
            examples.append({"action": {"name": name, "arguments": arguments}, "return": result})
        except ToolExecutionError as exc:
            examples.append({"action": {"name": name, "arguments": arguments}, "return": str(exc)})
        except Exception:
            continue
    return examples


def render_completion_reference(task: dict[str, Any]) -> str:
    """Render structured evaluation_criteria into an NL checklist (WM-internal)."""
    ec = task.get("evaluation_criteria") or {}
    lines: list[str] = []
    actions = ec.get("actions") or []
    agent_actions = [a for a in actions if a.get("requestor", "assistant") == "assistant"]
    user_actions = [a for a in actions if a.get("requestor") == "user"]
    if agent_actions:
        lines.append("Agent should end up having performed (in dependency order):")
        for i, a in enumerate(agent_actions, 1):
            keys = a.get("compare_args") or list((a.get("arguments") or {}).keys())
            lines.append(f"  {i}. {a.get('name')} [{', '.join(map(str, keys)) or 'no-args'}]")
    if user_actions:
        lines.append("Customer (device-side) actions the agent must elicit:")
        for i, a in enumerate(user_actions, 1):
            lines.append(f"  {i}. {a.get('name')}")
    if ec.get("env_assertions"):
        lines.append("Required end-state assertions:")
        for a in ec["env_assertions"]:
            lines.append(f"  - {a.get('func_name', a)} == {a.get('arguments', {})}")
    if ec.get("communicate_info"):
        lines.append("Agent must communicate: " + " | ".join(map(str, ec["communicate_info"])))
    if ec.get("nl_assertions"):
        lines.append("Outcome: " + " | ".join(map(str, ec["nl_assertions"])))
    if ec.get("reward_basis"):
        lines.append("Reward basis: " + ", ".join(map(str, ec["reward_basis"])))
    return "\n".join(lines) if lines else "(no structured criteria)"


# --------------------------------------------------------------------------- #
# Prompt assembly.
# --------------------------------------------------------------------------- #


def build_wm_prompt(
    task: dict[str, Any],
    *,
    domain: str | None = None,
    tool_schemas: list[dict[str, Any]] | None = None,
) -> str:
    """Fill the WM system template for one task. ``tool_schemas`` should be the
    agent-facing tau2 tool schemas for the domain (pass them in from the tau2
    registry/env; left as a placeholder note if omitted)."""
    domain = domain or ((task.get("user_scenario") or {}).get("instructions") or {}).get("domain")
    if not domain:
        raise ValueError("task_missing_domain")
    ins = (task.get("user_scenario") or {}).get("instructions") or {}
    examples = tool_return_examples(task, domain)
    few_shot = "\n".join(
        f"{e['action']['name']}({json.dumps(e['action']['arguments'], ensure_ascii=False)}) -> "
        f"{json.dumps(e['return'], ensure_ascii=False, default=str)}"
        for e in examples
    ) or "(no examples available)"
    schemas_json = (
        json.dumps(tool_schemas, ensure_ascii=False, indent=2)
        if tool_schemas is not None
        else "(supply the domain's tau2 tool schemas here)"
    )
    repl = {
        "{{domain}}": domain,
        "{{domain_adapter}}": _domain_adapter(domain),
        "{{tool_schemas_json}}": schemas_json,
        "{{few_shot_tool_returns}}": few_shot,
        "{{env_state_json}}": json.dumps(
            _world_state_from_task(task, domain), ensure_ascii=False, indent=2, default=str
        ),
        "{{persona}}": str((task.get("user_scenario") or {}).get("persona") or "(neutral)"),
        "{{reason_for_call}}": str(ins.get("reason_for_call") or ""),
        "{{task_instructions}}": str(ins.get("task_instructions") or ""),
        "{{evaluation_criteria}}": render_completion_reference(task),
    }
    out = WM_SYSTEM_TEMPLATE
    for key, val in repl.items():
        out = out.replace(key, val)
    return out


def build_wm_context(task: dict[str, Any], *, domain: str | None = None,
                     tool_schemas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Structured WM context package (the filled prompt + its parts)."""
    domain = domain or ((task.get("user_scenario") or {}).get("instructions") or {}).get("domain")
    init = (task.get("initial_state") or {}).get("initialization_data") or {}
    return {
        "domain": domain,
        "control_mode": "dual" if domain == "telecom" else "single",
        "wm_system_prompt": build_wm_prompt(task, domain=domain, tool_schemas=tool_schemas),
        "tool_return_examples": tool_return_examples(task, domain),
        "task_completion_reference": render_completion_reference(task),
        "initial_environment_state": {"agent_data": init.get("agent_data"), "user_data": init.get("user_data")},
    }


if __name__ == "__main__":  # pragma: no cover
    import sys
    if len(sys.argv) > 1:
        data = json.load(open(sys.argv[1], encoding="utf-8"))
        one = data[0] if isinstance(data, list) else data
        print(build_wm_prompt(one)[:5000])
