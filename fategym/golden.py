"""Build native tau2 trajectories from golden reference actions."""

from __future__ import annotations

import json
from typing import Any

from tau2.data_model.message import AssistantMessage, ToolCall, ToolMessage, UserMessage
from tau2.data_model.simulation import SimulationRun, TerminationReason
from tau2.data_model.tasks import Action, Task
from tau2.environment.environment import Environment
from tau2.utils.utils import get_now


def _json_content(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def replay_golden_messages(env: Environment, task: Task) -> list[Any]:
    messages: list[Any] = []
    assistant_idx = 0
    user_idx = 0
    for action in task.evaluation_criteria.actions or []:
        if not isinstance(action, Action):
            action = Action.model_validate(action)
        requestor = action.requestor
        call_id = f"call_{assistant_idx:04d}" if requestor == "assistant" else f"ucall_{user_idx:04d}"
        if requestor == "assistant":
            assistant_idx += 1
            messages.append(
                AssistantMessage(
                    role="assistant",
                    content=None,
                    tool_calls=[
                        ToolCall(
                            id=call_id,
                            name=action.name,
                            arguments=dict(action.arguments or {}),
                            requestor="assistant",
                        )
                    ],
                )
            )
        else:
            user_idx += 1
            messages.append(
                UserMessage(
                    role="user",
                    content=None,
                    tool_calls=[
                        ToolCall(
                            id=call_id,
                            name=action.name,
                            arguments=dict(action.arguments or {}),
                            requestor="user",
                        )
                    ],
                )
            )
        response = env.make_tool_call(action.name, requestor=requestor, **(action.arguments or {}))
        env.sync_tools()
        messages.append(
            ToolMessage(
                role="tool",
                id=call_id,
                name=action.name,
                content=env.to_json_str(response),
                requestor=requestor,
            )
        )
    communicate = (task.evaluation_criteria.communicate_info or []) if task.evaluation_criteria else []
    if communicate:
        summary = " ".join(str(item) for item in communicate)
    else:
        summary = "Done."
    messages.append(AssistantMessage(role="assistant", content=summary))
    return messages


def build_golden_simulation(env: Environment, task: Task) -> SimulationRun:
    init = task.initial_state
    env.set_state(
        init.initialization_data if init else None,
        init.initialization_actions if init else None,
        [],
    )
    messages = replay_golden_messages(env, task)
    now = get_now()
    return SimulationRun(
        id=f"golden_{task.id}",
        task_id=task.id,
        start_time=now,
        end_time=now,
        duration=0.0,
        termination_reason=TerminationReason.AGENT_STOP,
        messages=messages,
    )
