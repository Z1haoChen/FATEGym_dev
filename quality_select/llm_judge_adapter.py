"""Adapt tau2-native rollout rows to FATEGym QualityJudge inputs."""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

FATEGYM_ROOT = Path(__file__).resolve().parents[2] / "FATEGym"
if str(FATEGYM_ROOT) not in sys.path:
    sys.path.insert(0, str(FATEGYM_ROOT))

from FATEGym.quality_judge import QualityJudge  # noqa: E402


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def audit_log_from_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    log: list[dict[str, Any]] = []
    for message in messages:
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            name = function.get("name") or call.get("name")
            if name:
                log.append({"tool": str(name)})
    return log


def first_user_message(messages: list[dict[str, Any]]) -> str:
    for message in messages:
        if message.get("role") != "user":
            continue
        content = str(message.get("content") or "").strip()
        if content and not content.startswith("###"):
            return content
    return ""


def terminal_user_message(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def task_for_judge(native_task: dict[str, Any], meta: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    instructions = ((native_task.get("user_scenario") or {}).get("instructions") or {})
    reason = str(instructions.get("reason_for_call") or "")
    opening = first_user_message(messages) or reason
    domain = str(meta.get("domain") or instructions.get("domain") or "")
    if domain.startswith("fategym-"):
        domain = domain.replace("fategym-", "", 1)
    return {
        "task_id": native_task["id"],
        "domain": domain,
        "difficulty_tag": meta.get("difficulty"),
        "user_visible_task_prompt": reason or opening,
        "task_prompt": reason or opening,
        "client_script": {"initial_message": opening or reason},
        "visible_constraints": [],
    }


def load_task_assets(
    native_tasks_path: Path,
    selection_path: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    native = {str(row["id"]): row for row in read_jsonl(native_tasks_path)}
    selection = {
        str(row["task_id"]): row
        for row in json.loads(selection_path.read_text(encoding="utf-8")).get("selected", [])
        if row.get("task_id")
    }
    return native, selection


def load_judge_cache(path: Path) -> dict[str, dict[str, Any]]:
    return {str(row["task_id"]): row for row in read_jsonl(path) if row.get("task_id")}


def run_quality_judge_batch(
    rows: list[dict[str, Any]],
    sft_by_task: dict[str, dict[str, Any]],
    native_by_id: dict[str, dict[str, Any]],
    selection_by_id: dict[str, dict[str, Any]],
    judge_config_path: Path,
    cache_path: Path,
    workers: int = 8,
) -> dict[str, dict[str, Any]]:
    judge = QualityJudge.from_config_file(judge_config_path)
    cache = load_judge_cache(cache_path)
    pending: list[dict[str, Any]] = []
    for row in rows:
        task_id = str(row["task_id"])
        if task_id in cache:
            continue
        sft_row = sft_by_task.get(task_id)
        native = native_by_id.get(task_id)
        meta = selection_by_id.get(task_id, {})
        if sft_row is None or native is None:
            cache[task_id] = {
                "task_id": task_id,
                "enabled": False,
                "error": "missing_sft_or_native_task",
            }
            continue
        pending.append(row)

    def _score_one(row: dict[str, Any]) -> dict[str, Any]:
        task_id = str(row["task_id"])
        sft_row = sft_by_task[task_id]
        messages = sft_row.get("messages") or []
        task = task_for_judge(native_by_id[task_id], selection_by_id.get(task_id, {}), messages)
        result = judge.score(
            task,
            audit_log_from_messages(messages),
            terminal_user_message(messages),
            tau2_messages=messages,
        )
        payload = result.as_dict()
        payload["task_id"] = task_id
        payload["enabled"] = result.error is None
        return payload

    if pending:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(_score_one, row): row for row in pending}
            done = 0
            for future in as_completed(futures):
                payload = future.result()
                cache[str(payload["task_id"])] = payload
                done += 1
                if done % 25 == 0 or done == len(pending):
                    write_jsonl(cache_path, list(cache.values()))
                    print(f"llm_judge_progress {done}/{len(pending)}", flush=True)
        write_jsonl(cache_path, list(cache.values()))
    return cache
