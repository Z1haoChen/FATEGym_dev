#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}"
cd "${ROOT}/tau2-bench"

DOMAIN="${1:-fategym-retail}"
SAVE_TO="${2:-fategym_batch_${DOMAIN}}"
AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.5-flash}"
USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
MAX_STEPS="${MAX_STEPS:-200}"
MAX_ERRORS="${MAX_ERRORS:-10}"
NUM_TRIALS="${NUM_TRIALS:-1}"

tau2 run \
  --domain "${DOMAIN}" \
  --task-set "${DOMAIN}" \
  --agent llm_agent \
  --user user_simulator \
  --agent-llm "${AGENT_LLM}" \
  --user-llm "${USER_LLM}" \
  --num-trials "${NUM_TRIALS}" \
  --max-steps "${MAX_STEPS}" \
  --max-errors "${MAX_ERRORS}" \
  --save-to "${SAVE_TO}"
