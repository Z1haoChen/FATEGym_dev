#!/usr/bin/env bash
# Run selected FATEGym task ids through the native tau2 runner and export ledgers.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${ROOT}/Task_generator:${PYTHONPATH:-}"
if [[ -n "${DASHSCOPE_API_KEY:-}" ]]; then
  export OPENAI_API_KEY="${OPENAI_API_KEY:-${DASHSCOPE_API_KEY}}"
  export OPENAI_BASE_URL="${OPENAI_BASE_URL:-https://dashscope.aliyuncs.com/compatible-mode/v1}"
fi

SELECTION_JSON="${SELECTION_JSON:?set SELECTION_JSON to scripts/select_fategym_rollout_tasks.py output}"
if [[ "${SELECTION_JSON}" != /* ]]; then
  SELECTION_JSON="${ROOT}/${SELECTION_JSON}"
fi
AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.6-plus}"
USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
export TAU2_LLM_NL_ASSERTIONS="${TAU2_LLM_NL_ASSERTIONS:-dashscope/qwen3.6-plus}"
AGENT_MAX_TOKENS="${AGENT_MAX_TOKENS:-2048}"
USER_MAX_TOKENS="${USER_MAX_TOKENS:-2048}"
if [[ -z "${AGENT_LLM_ARGS_JSON:-}" ]]; then
  AGENT_LLM_ARGS_JSON="{\"temperature\": 0, \"max_tokens\": ${AGENT_MAX_TOKENS}}"
fi
if [[ -z "${USER_LLM_ARGS_JSON:-}" ]]; then
  USER_LLM_ARGS_JSON="{\"temperature\": 0, \"max_tokens\": ${USER_MAX_TOKENS}}"
fi
MAX_STEPS="${MAX_STEPS:-200}"
TIMEOUT="${TIMEOUT:-300}"
MAX_ERRORS="${MAX_ERRORS:-5}"
MAX_RETRIES="${MAX_RETRIES:-0}"
PARALLEL_TASKS="${PARALLEL_TASKS:-20}"
TASK_EXTERNAL_TIMEOUT="${TASK_EXTERNAL_TIMEOUT:-$((TIMEOUT + 240))}"
EXPORT_EXTERNAL_TIMEOUT="${EXPORT_EXTERNAL_TIMEOUT:-300}"
RUN_START_STAGGER_SECONDS="${RUN_START_STAGGER_SECONDS:-0}"
PARALLEL_DEGRADE_REASON="${PARALLEL_DEGRADE_REASON:-}"
SFT_DIR="${SFT_DIR:-${ROOT}/data/sft}"
if [[ "${SFT_DIR}" != /* ]]; then
  SFT_DIR="${ROOT}/${SFT_DIR}"
fi
SAVE_PREFIX="${SAVE_PREFIX:-fategym_selected_qwen_$(date +%Y%m%d_%H%M%S)}"
SUMMARY_JSON="${SUMMARY_JSON:-${SFT_DIR}/${SAVE_PREFIX}_rollout_summary.json}"
if [[ "${SUMMARY_JSON}" != /* ]]; then
  SUMMARY_JSON="${ROOT}/${SUMMARY_JSON}"
fi
ASSET_SOURCE="${ASSET_SOURCE:-unknown}"
RECOMPUTE_REWARD="${RECOMPUTE_REWARD:-1}"
RUN_CLEAN_GATE="${RUN_CLEAN_GATE:-1}"
STREAM_TAU2_UI="${STREAM_TAU2_UI:-0}"
RESUME_EXISTING="${RESUME_EXISTING:-0}"
LOCAL_AGENT_ONLY_GUARD="${LOCAL_AGENT_ONLY_GUARD:-0}"

AGENT_LLM_ARGS_JSON="${AGENT_LLM_ARGS_JSON}" USER_LLM_ARGS_JSON="${USER_LLM_ARGS_JSON}" python3 - <<'PY'
import json
import os

for name in ("AGENT_LLM_ARGS_JSON", "USER_LLM_ARGS_JSON"):
    try:
        parsed = json.loads(os.environ[name])
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{name} is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise SystemExit(f"{name} must decode to a JSON object")
PY

if [[ "${LOCAL_AGENT_ONLY_GUARD}" == "1" ]]; then
  if [[ "${AGENT_LLM}" != openai/* ]]; then
    echo "LOCAL_AGENT_ONLY_GUARD requires AGENT_LLM to use the local OpenAI-compatible vLLM model, got: ${AGENT_LLM}" >&2
    exit 2
  fi
  if [[ "${USER_LLM}" != "dashscope/qwen3.6-plus" ]]; then
    echo "LOCAL_AGENT_ONLY_GUARD requires USER_LLM=dashscope/qwen3.6-plus, got: ${USER_LLM}" >&2
    exit 2
  fi
  if [[ "${TAU2_LLM_NL_ASSERTIONS}" != "dashscope/qwen3.6-plus" ]]; then
    echo "LOCAL_AGENT_ONLY_GUARD requires TAU2_LLM_NL_ASSERTIONS=dashscope/qwen3.6-plus, got: ${TAU2_LLM_NL_ASSERTIONS}" >&2
    exit 2
  fi
  if [[ ":${PYTHONPATH:-}:" == *"/stricteva/runtime:"* || ":${PYTHONPATH:-}:" == *"/stricteva/runtime/"* ]]; then
    echo "LOCAL_AGENT_ONLY_GUARD refuses stricteva runtime patch in PYTHONPATH because it can reroute judge/user models locally." >&2
    exit 2
  fi
  AGENT_LLM_ARGS_JSON="${AGENT_LLM_ARGS_JSON}" USER_LLM_ARGS_JSON="${USER_LLM_ARGS_JSON}" OPENAI_BASE_URL="${OPENAI_BASE_URL:-}" python3 - <<'PY'
import json
import os
from urllib.parse import urlparse

agent_args = json.loads(os.environ["AGENT_LLM_ARGS_JSON"])
user_args = json.loads(os.environ["USER_LLM_ARGS_JSON"])
agent_base = agent_args.get("api_base") or os.environ.get("OPENAI_BASE_URL", "")
if agent_base:
    host = urlparse(agent_base).hostname or ""
    if host not in {"127.0.0.1", "localhost"}:
        raise SystemExit(f"LOCAL_AGENT_ONLY_GUARD requires local agent api_base/OPENAI_BASE_URL, got: {agent_base}")
else:
    raise SystemExit("LOCAL_AGENT_ONLY_GUARD requires OPENAI_BASE_URL or AGENT_LLM_ARGS_JSON.api_base for the local agent")

user_base = user_args.get("api_base")
if user_base and "dashscope.aliyuncs.com" not in user_base:
    raise SystemExit(f"LOCAL_AGENT_ONLY_GUARD requires qwen3.6-plus user api_base to stay on DashScope, got: {user_base}")
PY
fi

mkdir -p "${SFT_DIR}"
cd "${ROOT}/tau2-bench"

run_one_task() {
  local domain="$1"
  local idx="$2"
  local total="$3"
  local task_id="$4"
  local run_name="${SAVE_PREFIX}_${domain}_task$(printf '%03d' "${idx}")"
  local results="${ROOT}/tau2-bench/data/simulations/${run_name}/results.json"
  local task_reward="${SFT_DIR}/${run_name}_reward1_sft.jsonl"
  local task_failure="${SFT_DIR}/${run_name}_failure_ledger.jsonl"
  local task_status="${SFT_DIR}/${run_name}.status"
  local task_log="${SFT_DIR}/${run_name}.log"

  echo "--- selected ${domain} task ${idx}/${total} ${task_id} ---"
  if [[ "${RESUME_EXISTING}" == "1" && -f "${task_status}" ]] && grep -qx "ok" "${task_status}" && { [[ -s "${task_reward}" ]] || [[ -s "${task_failure}" ]]; }; then
    echo "resume_existing: skipping completed ${run_name}"
    return 0
  fi
  echo "running" > "${task_status}"
  local tau2_status=0
  local tau2_cmd=(
    python3 -m tau2.cli run
    --domain "${domain}"
    --task-set-name "${domain}"
    --task-ids "${task_id}"
    --agent llm_agent
    --user user_simulator
    --agent-llm "${AGENT_LLM}"
    --user-llm "${USER_LLM}"
    --agent-llm-args "${AGENT_LLM_ARGS_JSON}"
    --user-llm-args "${USER_LLM_ARGS_JSON}"
    --num-trials 1
    --max-steps "${MAX_STEPS}"
    --max-errors "${MAX_ERRORS}"
    --timeout "${TIMEOUT}"
    --max-concurrency 1
    --max-retries "${MAX_RETRIES}"
    --save-to "${run_name}"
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
    local export_cmd=(
      python3 "${ROOT}/scripts/export_fategym_sft_from_results.py"
      --results "${results}"
      --output "${task_reward}"
      --failure-ledger "${task_failure}"
    )
    if [[ "${RECOMPUTE_REWARD}" == "1" ]]; then
      export_cmd+=(--recompute-reward)
    fi
    local export_status=0
    set +e
    timeout --kill-after=30s "${EXPORT_EXTERNAL_TIMEOUT}s" "${export_cmd[@]}" >>"${task_log}" 2>&1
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
    python3 - "${task_log}" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
if path.exists():
    print(f"--- last log lines for {path.name} ---")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]:
        print(line)
PY
  fi
}

domains=(fategym-retail fategym-airline fategym-telecom)
queue_file="${SFT_DIR}/${SAVE_PREFIX}_global_queue.tsv"
: > "${queue_file}"

for domain in "${domains[@]}"; do
  aggregate_reward="${SFT_DIR}/${SAVE_PREFIX}_${domain}_reward1_sft.jsonl"
  aggregate_failure="${SFT_DIR}/${SAVE_PREFIX}_${domain}_failure_ledger.jsonl"
  : > "${aggregate_reward}"
  : > "${aggregate_failure}"
  if [[ -n "${PARALLEL_DEGRADE_REASON}" ]]; then
    printf '{"scope": "global", "domain": "%s", "parallel_tasks": %s, "degrade_reason": "%s"}\n' "${domain}" "${PARALLEL_TASKS}" "${PARALLEL_DEGRADE_REASON}" >> "${SFT_DIR}/${SAVE_PREFIX}_parallel_runtime_ledger.jsonl"
  fi
done

SELECTION_JSON="${SELECTION_JSON}" ROOT="${ROOT}" python3 - <<'PY' > "${queue_file}"
import json
import os
from pathlib import Path

domains = ["fategym-retail", "fategym-airline", "fategym-telecom"]
root = Path(os.environ["ROOT"])
selection = json.loads(Path(os.environ["SELECTION_JSON"]).read_text(encoding="utf-8"))
tasks_by_domain = {}
for domain in domains:
    task_id_file = Path(selection["task_id_files"][domain])
    if not task_id_file.is_absolute():
        task_id_file = root / task_id_file
    tasks_by_domain[domain] = [
        line.strip()
        for line in task_id_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

max_len = max((len(tasks) for tasks in tasks_by_domain.values()), default=0)
for idx in range(max_len):
    for domain in domains:
        tasks = tasks_by_domain[domain]
        if idx < len(tasks):
            print(f"{domain}\t{idx + 1}\t{len(tasks)}\t{tasks[idx]}")
PY

SELECTION_JSON="${SELECTION_JSON}" ROOT="${ROOT}" python3 - <<'PY'
import json
import os
from pathlib import Path

domains = ["fategym-retail", "fategym-airline", "fategym-telecom"]
root = Path(os.environ["ROOT"])
selection = json.loads(Path(os.environ["SELECTION_JSON"]).read_text(encoding="utf-8"))
errors = []
for domain in domains:
    task_id_file = Path(selection["task_id_files"][domain])
    if not task_id_file.is_absolute():
        task_id_file = root / task_id_file
    selected_ids = [
        line.strip()
        for line in task_id_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    tasks_path = root / "data" / "tau2" / "domains" / domain / "tasks.json"
    if not tasks_path.exists():
        errors.append(f"{domain}: missing converted task file {tasks_path}")
        continue
    available = {str(row["id"]) for row in json.loads(tasks_path.read_text(encoding="utf-8"))}
    missing = [task_id for task_id in selected_ids if task_id not in available]
    if missing:
        preview = ", ".join(missing[:5])
        errors.append(f"{domain}: {len(missing)} selected task ids missing from converted assets: {preview}")
if errors:
    raise SystemExit("selection_asset_mismatch\n" + "\n".join(errors))
PY

total_queue_tasks="$(wc -l < "${queue_file}" | tr -d ' ')"
echo "=== selected rollout global_queue tasks=${total_queue_tasks} parallel_tasks=${PARALLEL_TASKS} start_stagger=${RUN_START_STAGGER_SECONDS}s ==="

while IFS=$'\t' read -r domain idx total task_id; do
  run_one_task "${domain}" "${idx}" "${total}" "${task_id}" &
  if [[ "${RUN_START_STAGGER_SECONDS}" != "0" ]]; then
    sleep "${RUN_START_STAGGER_SECONDS}"
  fi
  while [[ "$(jobs -pr | wc -l)" -ge "${PARALLEL_TASKS}" ]]; do
    wait -n || true
  done
done < "${queue_file}"

while [[ "$(jobs -pr | wc -l)" -gt 0 ]]; do
  wait -n || true
done

for domain in "${domains[@]}"; do
  task_id_file="$(
    SELECTION_JSON="${SELECTION_JSON}" DOMAIN="${domain}" python3 - <<'PY'
import json
import os
from pathlib import Path

row = json.loads(Path(os.environ["SELECTION_JSON"]).read_text(encoding="utf-8"))
print(row["task_id_files"][os.environ["DOMAIN"]])
PY
  )"
  if [[ "${task_id_file}" != /* ]]; then
    task_id_file="${ROOT}/${task_id_file}"
  fi
  mapfile -t task_ids < "${task_id_file}"
  idx=0
  for task_id in "${task_ids[@]}"; do
    idx=$((idx + 1))
    run_name="${SAVE_PREFIX}_${domain}_task$(printf '%03d' "${idx}")"
    task_reward="${SFT_DIR}/${run_name}_reward1_sft.jsonl"
    task_failure="${SFT_DIR}/${run_name}_failure_ledger.jsonl"
    for pair in "${task_reward}:${aggregate_reward}" "${task_failure}:${aggregate_failure}"; do
      src="${pair%%:*}"
      dst="${pair#*:}"
      if [[ -s "${src}" ]]; then
        cat "${src}" >> "${dst}"
      fi
    done
  done
done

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
    --asset-source "${ASSET_SOURCE}" \
    --selection "${SELECTION_JSON}" \
    --fail-on-reject
fi
