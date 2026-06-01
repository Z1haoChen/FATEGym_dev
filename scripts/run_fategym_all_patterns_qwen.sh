#!/usr/bin/env bash
# Native qwen rollout covering one task per FATEGym failure_pattern per domain.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${ROOT}/Task_generator:${PYTHONPATH:-}"
if [[ -n "${DASHSCOPE_API_KEY:-}" ]]; then
  export OPENAI_API_KEY="${OPENAI_API_KEY:-${DASHSCOPE_API_KEY}}"
  export OPENAI_BASE_URL="${OPENAI_BASE_URL:-https://dashscope.aliyuncs.com/compatible-mode/v1}"
fi

cd "${ROOT}/tau2-bench"

AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.6-plus}"
USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
export TAU2_LLM_NL_ASSERTIONS="${TAU2_LLM_NL_ASSERTIONS:-dashscope/qwen3.6-plus}"
AGENT_MAX_TOKENS="${AGENT_MAX_TOKENS:-2048}"
USER_MAX_TOKENS="${USER_MAX_TOKENS:-2048}"
MAX_STEPS="${MAX_STEPS:-200}"
TIMEOUT="${TIMEOUT:-300}"
MAX_ERRORS="${MAX_ERRORS:-5}"
MAX_CONCURRENCY="${MAX_CONCURRENCY:-1}"
MAX_RETRIES="${MAX_RETRIES:-0}"
PARALLEL_TASKS="${PARALLEL_TASKS:-20}"
TASK_EXTERNAL_TIMEOUT="${TASK_EXTERNAL_TIMEOUT:-$((TIMEOUT + 240))}"
EXPORT_EXTERNAL_TIMEOUT="${EXPORT_EXTERNAL_TIMEOUT:-300}"
RUN_START_STAGGER_SECONDS="${RUN_START_STAGGER_SECONDS:-2}"
PARALLEL_DEGRADE_REASON="${PARALLEL_DEGRADE_REASON:-}"
SFT_DIR="${SFT_DIR:-${ROOT}/data/sft}"
SAVE_PREFIX="${SAVE_PREFIX:-fategym_all_patterns_qwen_$(date +%Y%m%d_%H%M%S)}"
MANIFEST="${MANIFEST:-${ROOT}/Task_generator/data/output/v06_internal_manifest_1200_evo0.jsonl}"
MAX_PATTERNS_PER_DOMAIN="${MAX_PATTERNS_PER_DOMAIN:-0}"
DRY_RUN="${DRY_RUN:-0}"
SUMMARY_JSON="${SUMMARY_JSON:-${SFT_DIR}/${SAVE_PREFIX}_rollout_summary.json}"
STREAM_TAU2_UI="${STREAM_TAU2_UI:-0}"
ASSET_SOURCE="${ASSET_SOURCE:-v06_full1200_sample150}"
RUN_CLEAN_GATE="${RUN_CLEAN_GATE:-1}"

mkdir -p "${SFT_DIR}"

for domain in fategym-retail fategym-airline fategym-telecom; do
  task_id_file="${SFT_DIR}/${SAVE_PREFIX}_${domain}_task_ids.txt"
  DOMAIN="${domain}" \
  MANIFEST="${MANIFEST}" \
  MAX_PATTERNS_PER_DOMAIN="${MAX_PATTERNS_PER_DOMAIN}" \
  TASK_ID_FILE="${task_id_file}" \
  python3 - <<'PY'
import json
import os
from pathlib import Path

from fategym.paths import FATEGYM_TASKS_ROOT

domain = os.environ["DOMAIN"].replace("fategym-", "")
manifest_path = Path(os.environ["MANIFEST"])
limit = int(os.environ["MAX_PATTERNS_PER_DOMAIN"])
out = Path(os.environ["TASK_ID_FILE"])

tasks = json.loads((FATEGYM_TASKS_ROOT / f"fategym-{domain}" / "tasks.json").read_text())
task_ids = {row["id"] for row in tasks}
selected: dict[str, str] = {}
if manifest_path.exists():
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("domain") != domain:
            continue
        task_id = row.get("id")
        pattern = row.get("failure_pattern")
        if task_id not in task_ids or not pattern or pattern in selected:
            continue
        selected[pattern] = task_id

if len(selected) != 50:
    selected = {}
    prefix = f"fg_{domain}_"
    marker = f"_{domain}_"
    for row in tasks:
        task_id = row.get("id")
        manifest = row.get("manifest") or {}
        pattern = manifest.get("failure_pattern")
        if not pattern and isinstance(task_id, str):
            if task_id.startswith(prefix):
                pattern = task_id[len(prefix):]
            elif marker in task_id:
                pattern = task_id.split(marker, 1)[1]
        if task_id in task_ids and pattern and pattern not in selected:
            selected[pattern] = task_id

expected = 50
if len(selected) != expected:
    raise SystemExit(f"expected_{expected}_failure_patterns_for_{domain}_got_{len(selected)}")

items = list(selected.items())
if limit > 0:
    items = items[:limit]
out.write_text("\n".join(task_id for _, task_id in items) + "\n", encoding="utf-8")
print(f"{domain}: selected {len(items)} task ids covering {len(selected)} failure patterns -> {out}")
PY

  mapfile -t task_ids < "${task_id_file}"
  run_name="${SAVE_PREFIX}_${domain}"
  aggregate_reward="${SFT_DIR}/${run_name}_reward1_sft.jsonl"
  aggregate_failure="${SFT_DIR}/${run_name}_failure_ledger.jsonl"
  : > "${aggregate_reward}"
  : > "${aggregate_failure}"
  echo "=== qwen all-pattern ${domain} tasks=${#task_ids[@]} max_steps=${MAX_STEPS} timeout=${TIMEOUT}s one_task_per_run parallel_tasks=${PARALLEL_TASKS} ==="
  if [[ "${DRY_RUN}" == "1" ]]; then
    continue
  fi

  run_one_task() {
    local idx="$1"
    local task_id="$2"
    local single_run_name="${run_name}_task$(printf '%03d' "${idx}")"
    local results="${ROOT}/tau2-bench/data/simulations/${single_run_name}/results.json"
    local task_reward="${SFT_DIR}/${single_run_name}_reward1_sft.jsonl"
    local task_failure="${SFT_DIR}/${single_run_name}_failure_ledger.jsonl"
    local task_status="${SFT_DIR}/${single_run_name}.status"
    local task_log="${SFT_DIR}/${single_run_name}.log"

    echo "--- qwen all-pattern ${domain} task ${idx}/${#task_ids[@]} ${task_id} ---"
    echo "running" > "${task_status}"
    local tau2_status=0
    local tau2_cmd=(
      python3 -m tau2.cli run
      --domain "${domain}" \
      --task-set-name "${domain}" \
      --task-ids "${task_id}" \
      --agent llm_agent \
      --user user_simulator \
      --agent-llm "${AGENT_LLM}" \
      --user-llm "${USER_LLM}" \
      --agent-llm-args "{\"temperature\": 0, \"max_tokens\": ${AGENT_MAX_TOKENS}}" \
      --user-llm-args "{\"temperature\": 0, \"max_tokens\": ${USER_MAX_TOKENS}}" \
      --num-trials 1 \
      --max-steps "${MAX_STEPS}" \
      --max-errors "${MAX_ERRORS}" \
      --timeout "${TIMEOUT}" \
      --max-concurrency 1 \
      --max-retries "${MAX_RETRIES}" \
      --save-to "${single_run_name}"
    )
    set +e
    if [[ "${STREAM_TAU2_UI}" == "1" ]]; then
      timeout --kill-after=30s "${TASK_EXTERNAL_TIMEOUT}s" "${tau2_cmd[@]}" 2>&1 | tee "${task_log}"
      tau2_status="${PIPESTATUS[0]}"
    else
      timeout --kill-after=30s "${TASK_EXTERNAL_TIMEOUT}s" "${tau2_cmd[@]}" >"${task_log}" 2>&1
      tau2_status="$?"
    fi
    set -e
    if [[ "${tau2_status}" -eq 0 ]]; then
      local export_status=0
      set +e
      timeout --kill-after=30s "${EXPORT_EXTERNAL_TIMEOUT}s" python3 "${ROOT}/scripts/export_fategym_sft_from_results.py" \
        --results "${results}" \
        --output "${task_reward}" \
        --failure-ledger "${task_failure}" \
        --recompute-reward >>"${task_log}" 2>&1
      export_status="$?"
      set -e
      if [[ "${export_status}" -eq 0 ]]; then
        echo "ok" > "${task_status}"
      else
        local export_reason="export_failed"
        if [[ "${export_status}" -eq 124 || "${export_status}" -eq 137 ]]; then
          export_reason="export_external_timeout"
        fi
        echo "${export_reason}" > "${task_status}"
        printf '{"task_id": "%s", "domain": "%s", "failure_type": "provider_runtime", "reason": "%s", "exit_code": %s, "parallel_tasks": %s}\n' "${task_id}" "${domain}" "${export_reason}" "${export_status}" "${PARALLEL_TASKS}" > "${task_failure}"
        : > "${task_reward}"
      fi
    else
      local reason="tau2_run_failed"
      if [[ "${tau2_status}" -eq 124 || "${tau2_status}" -eq 137 ]]; then
        reason="tau2_run_external_timeout"
      fi
      echo "${reason}" > "${task_status}"
      printf '{"task_id": "%s", "domain": "%s", "failure_type": "provider_runtime", "reason": "%s", "exit_code": %s, "parallel_tasks": %s}\n' "${task_id}" "${domain}" "${reason}" "${tau2_status}" "${PARALLEL_TASKS}" > "${task_failure}"
      : > "${task_reward}"
      TASK_LOG="${task_log}" python3 - <<'PY'
import os
from pathlib import Path

path = Path(os.environ["TASK_LOG"])
if path.exists():
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    print(f"--- last log lines for {path.name} ---")
    for line in lines[-40:]:
        print(line)
PY
    fi
  }

  idx=0
  if [[ -n "${PARALLEL_DEGRADE_REASON}" ]]; then
    printf '{"domain": "%s", "parallel_tasks": %s, "degrade_reason": "%s"}\n' "${domain}" "${PARALLEL_TASKS}" "${PARALLEL_DEGRADE_REASON}" >> "${SFT_DIR}/${SAVE_PREFIX}_parallel_runtime_ledger.jsonl"
  fi
  for task_id in "${task_ids[@]}"; do
    idx=$((idx + 1))
    run_one_task "${idx}" "${task_id}" &
    if [[ "${RUN_START_STAGGER_SECONDS}" != "0" ]]; then
      sleep "${RUN_START_STAGGER_SECONDS}"
    fi
    while [[ "$(jobs -pr | wc -l)" -ge "${PARALLEL_TASKS}" ]]; do
      wait -n || true
    done
  done
  while [[ "$(jobs -pr | wc -l)" -gt 0 ]]; do
    wait -n || true
  done

  idx=0
  for task_id in "${task_ids[@]}"; do
    idx=$((idx + 1))
    single_run_name="${run_name}_task$(printf '%03d' "${idx}")"
    task_reward="${SFT_DIR}/${single_run_name}_reward1_sft.jsonl"
    task_failure="${SFT_DIR}/${single_run_name}_failure_ledger.jsonl"
    TASK_REWARD="${task_reward}" TASK_FAILURE="${task_failure}" \
      AGGREGATE_REWARD="${aggregate_reward}" AGGREGATE_FAILURE="${aggregate_failure}" \
      python3 - <<'PY'
import os
from pathlib import Path

for src_name, dst_name in [
    ("TASK_REWARD", "AGGREGATE_REWARD"),
    ("TASK_FAILURE", "AGGREGATE_FAILURE"),
]:
    src = Path(os.environ[src_name])
    dst = Path(os.environ[dst_name])
    if src.exists() and src.stat().st_size > 0:
        with src.open("r", encoding="utf-8") as fin, dst.open("a", encoding="utf-8") as fout:
            for line in fin:
                fout.write(line)
PY
  done
done

if [[ "${DRY_RUN}" != "1" ]]; then
  python3 "${ROOT}/scripts/summarize_fategym_rollout.py" \
    --sft-dir "${SFT_DIR}" \
    --prefix "${SAVE_PREFIX}" \
    --asset-source "${ASSET_SOURCE}" \
    --output "${SUMMARY_JSON}"
  if [[ "${RUN_CLEAN_GATE}" == "1" ]]; then
    python3 "${ROOT}/scripts/audit_clean_sft_export.py" \
      --reward-input "${SFT_DIR}/${SAVE_PREFIX}_*_task*_reward1_sft.jsonl" \
      --failure-input "${SFT_DIR}/${SAVE_PREFIX}_*_task*_failure_ledger.jsonl" \
      --output "${SFT_DIR}/${SAVE_PREFIX}_reward1_sft.jsonl" \
      --failure-ledger "${SFT_DIR}/${SAVE_PREFIX}_failure_ledger.jsonl" \
      --summary "${SFT_DIR}/${SAVE_PREFIX}_clean_export_summary.json" \
      --asset-provenance "${SFT_DIR}/${SAVE_PREFIX}_asset_provenance.json" \
      --asset-source "${ASSET_SOURCE}"
  fi
fi
