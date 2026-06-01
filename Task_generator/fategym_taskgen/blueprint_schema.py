"""Surface-only blueprint schema for optional LLM task wording.

Blueprints may affect only user-visible wording. Hidden truth, DB state,
tool arguments, verifier assertions, and final answers are compiler-owned.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, ConfigDict


class SurfaceBlueprint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: str | None = Field(default=None, max_length=160)
    reason_for_call: str = Field(min_length=12, max_length=800)
    task_instructions: str = Field(min_length=12, max_length=2000)
    known_info_style: Literal["concise", "natural", "detail_heavy"] = "natural"
    urgency: Literal["low", "normal", "high"] = "normal"

    def forbidden_truth_fields(self) -> list[str]:
        return []


FORBIDDEN_BLUEPRINT_KEYS = {
    "answer",
    "final_answer",
    "verifier",
    "evaluation_criteria",
    "actions",
    "tool_calls",
    "db",
    "database",
    "state",
    "record_id",
    "task_id",
    "hidden",
}
