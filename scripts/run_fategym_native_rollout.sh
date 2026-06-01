#!/usr/bin/env bash
# Run FATEGym tasks through tau2's native runner and export reward==1 SFT rows.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${ROOT}/Task_generator:${PYTHONPATH:-}"

cd "${ROOT}/tau2-bench"

MODE="${MODE:-smoke}" # default rollout uses DashScope qwen unless AGENT_LLM/USER_LLM override it.
DOMAINS="${DOMAINS:-fategym-retail fategym-airline fategym-telecom}"
TASK_SPLIT="${TASK_SPLIT:-}" # Empty means tau2 loads every task in tasks.json.
NUM_TRIALS="${NUM_TRIALS:-1}"
MAX_STEPS="${MAX_STEPS:-40}"
MAX_ERRORS="${MAX_ERRORS:-5}"
SAVE_PREFIX="${SAVE_PREFIX:-fategym_native_${MODE}}"
SFT_DIR="${SFT_DIR:-${ROOT}/data/sft}"

if [[ "${MODE}" == "smoke" ]]; then
  AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.5-flash}"
  USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
else
  AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.5-flash}"
  USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
fi

mkdir -p "${SFT_DIR}"

for domain in ${DOMAINS}; do
  split_label="${TASK_SPLIT:-all}"
  run_name="${SAVE_PREFIX}_${domain}_${split_label}"
  task_split_args=()
  if [[ -n "${TASK_SPLIT}" ]]; then
    task_split_args=(--task-split-name "${TASK_SPLIT}")
  fi
  echo "=== native rollout ${domain} split=${split_label} agent=${AGENT_LLM} user=${USER_LLM} ==="
  tau2 run \
    --domain "${domain}" \
    --task-set "${domain}" \
    "${task_split_args[@]}" \
    --agent llm_agent \
    --user user_simulator \
    --agent-llm "${AGENT_LLM}" \
    --user-llm "${USER_LLM}" \
    --num-trials "${NUM_TRIALS}" \
    --max-steps "${MAX_STEPS}" \
    --max-errors "${MAX_ERRORS}" \
    --save-to "${run_name}"

  results="${ROOT}/tau2-bench/data/simulations/${run_name}/results.json"
  python3 "${ROOT}/scripts/export_fategym_sft_from_results.py" \
    --results "${results}" \
    --output "${SFT_DIR}/${run_name}_reward1_sft.jsonl" \
    --failure-ledger "${SFT_DIR}/${run_name}_failure_ledger.jsonl"
done
