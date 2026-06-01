#!/usr/bin/env bash
# Native qwen sample rollout for the smoke300 task set.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${ROOT}/Task_generator:${PYTHONPATH:-}"

cd "${ROOT}/tau2-bench"

AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.5-flash}"
USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
SAMPLE_PER_DOMAIN="${SAMPLE_PER_DOMAIN:-10}"
MAX_STEPS="${MAX_STEPS:-40}"
MAX_ERRORS="${MAX_ERRORS:-5}"
SFT_DIR="${SFT_DIR:-${ROOT}/data/sft}"
SAVE_PREFIX="${SAVE_PREFIX:-fategym_smoke_qwen_$(date +%Y%m%d_%H%M%S)}"

mkdir -p "${SFT_DIR}"

for domain in fategym-retail fategym-airline fategym-telecom; do
  mapfile -t task_ids < <(DOMAIN="${domain}" SAMPLE_PER_DOMAIN="${SAMPLE_PER_DOMAIN}" python3 - <<'PY'
import json
import os
from pathlib import Path

from fategym.paths import FATEGYM_TASKS_ROOT

domain = os.environ["DOMAIN"].replace("fategym-", "")
limit = int(os.environ["SAMPLE_PER_DOMAIN"])
rows = json.loads((FATEGYM_TASKS_ROOT / f"fategym-{domain}" / "tasks.json").read_text())
for row in rows[:limit]:
    print(row["id"])
PY
)
  run_name="${SAVE_PREFIX}_${domain}"
  echo "=== qwen smoke300 ${domain} tasks=${#task_ids[@]} ==="
  tau2 run \
    --domain "${domain}" \
    --task-set "${domain}" \
    --task-ids "${task_ids[@]}" \
    --agent llm_agent \
    --user user_simulator \
    --agent-llm "${AGENT_LLM}" \
    --user-llm "${USER_LLM}" \
    --num-trials 1 \
    --max-steps "${MAX_STEPS}" \
    --max-errors "${MAX_ERRORS}" \
    --save-to "${run_name}"

  results="${ROOT}/tau2-bench/data/simulations/${run_name}/results.json"
  python3 "${ROOT}/scripts/export_fategym_sft_from_results.py" \
    --results "${results}" \
    --output "${SFT_DIR}/${run_name}_reward1_sft.jsonl" \
    --failure-ledger "${SFT_DIR}/${run_name}_failure_ledger.jsonl" \
    --recompute-reward
done
