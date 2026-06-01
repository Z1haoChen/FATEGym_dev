"""Tau2-native task contract helpers for FATEGym synthesis outputs."""

from __future__ import annotations

from typing import Any

from fategym_taskgen.paths import ensure_tau2_import_path

ensure_tau2_import_path()

from tau2.data_model.tasks import Task

NATIVE_TASK_TOP_LEVEL_KEYS = frozenset(Task.model_fields)

FATEGYM_REGISTRY_DOMAINS = {
    "retail": "fategym-retail",
    "airline": "fategym-airline",
    "telecom": "fategym-telecom",
}

LEGACY_RUNTIME_MARKERS = (
    "llm_runner",
    "tau2_reward",
    "native_prompts",
    "ROLLOUT_STABILITY_INSTRUCTION",
    "FATEGYM_GENERALIZED_STABILITY_INSTRUCTION",
)


def infer_domain_from_task(row: dict[str, Any]) -> str:
    """Infer the FATEGym source domain without relying on non-native fields."""
    explicit = row.get("domain")
    if explicit:
        return str(explicit)

    instructions = ((row.get("user_scenario") or {}).get("instructions") or {})
    if isinstance(instructions, dict) and instructions.get("domain"):
        return str(instructions["domain"])

    task_id = str(row.get("id") or "")
    for candidate in FATEGYM_REGISTRY_DOMAINS:
        if f"_{candidate}_" in task_id or task_id.endswith(f"_{candidate}"):
            return candidate
    raise ValueError(f"cannot_infer_domain:{task_id}")


def to_native_task_row(row: dict[str, Any]) -> dict[str, Any]:
    """Validate and return a JSON-serializable row with only tau2 Task fields."""
    task = Task.model_validate(row)
    native = task.model_dump(mode="json", exclude_none=False)
    return {key: native.get(key) for key in Task.model_fields}


def extra_top_level_keys(row: dict[str, Any]) -> set[str]:
    return set(row) - set(NATIVE_TASK_TOP_LEVEL_KEYS)


def assert_native_runtime_contract(row: dict[str, Any]) -> None:
    """Fail fast on legacy runtime hints that would make the bench non-native."""
    Task.model_validate(row)
    payload = str(row)
    legacy = [marker for marker in LEGACY_RUNTIME_MARKERS if marker in payload]
    if legacy:
        raise ValueError(f"legacy_runtime_marker_present:{legacy}")

    criteria = row.get("evaluation_criteria") or {}
    if not criteria.get("reward_basis"):
        raise ValueError(f"missing_reward_basis:{row.get('id')}")

    domain = infer_domain_from_task(row)
    if domain not in FATEGYM_REGISTRY_DOMAINS:
        raise ValueError(f"unsupported_fategym_domain:{domain}")
