"""Compile surface blueprints into tasks while preserving rule-owned truth."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from fategym_taskgen.anti_hackbench import check_task_against_tau2_corpus
from fategym_taskgen.blueprint_schema import FORBIDDEN_BLUEPRINT_KEYS, SurfaceBlueprint
from fategym_taskgen.surface_binding import SurfaceBindingMode, apply_surface_binding
from fategym_taskgen.synthesize import SeedFamily, _manifest_for_task, _native_task


def _assert_surface_only(raw_blueprint: dict[str, Any]) -> None:
    forbidden = sorted(FORBIDDEN_BLUEPRINT_KEYS & set(raw_blueprint))
    if forbidden:
        raise ValueError(f"blueprint_contains_forbidden_truth_fields:{forbidden}")


def compile_task_from_seed(
    task_id: str,
    seed: SeedFamily,
    blueprint: SurfaceBlueprint | dict[str, Any],
    *,
    apply_anti_hackbench: bool = False,
    surface_binding_mode: SurfaceBindingMode = "instructions_only",
) -> tuple[dict[str, Any], dict[str, Any]]:
    if isinstance(blueprint, dict):
        _assert_surface_only(blueprint)
        surface = SurfaceBlueprint.model_validate(blueprint)
    else:
        surface = blueprint

    task = deepcopy(_native_task(task_id, seed.domain, seed))
    instructions = task["user_scenario"]["instructions"]
    instructions["reason_for_call"] = surface.reason_for_call
    instructions["task_instructions"] = surface.task_instructions
    task["user_scenario"]["persona"] = surface.persona
    task = apply_surface_binding(task, seed, mode=surface_binding_mode)
    task["description"]["notes"] = (
        "FATEGym-owned content with tau2-native task shape. "
        "Visible wording may come from a surface-only blueprint; hidden truth is rule-compiled."
    )

    if apply_anti_hackbench:
        anti_report = check_task_against_tau2_corpus(task)
        reasons = anti_report.reasons
        anti_ok = anti_report.ok
    else:
        reasons = []
        anti_ok = True
    manifest = _manifest_for_task(task_id, seed, reasons)
    manifest["anti_hackbench"] = {"ok": anti_ok, "reasons": reasons}
    manifest["blueprint_owner"] = "deterministic_template_or_LLM_surface_only"
    manifest["truth_owner"] = "Fategym_rule_compiler"
    manifest["quality_inputs"] = {
        "known_info_style": surface.known_info_style,
        "urgency": surface.urgency,
    }
    manifest["eval_variant"] = seed.eval_variant or (seed.verifier or {}).get("eval_variant")
    return task, manifest
