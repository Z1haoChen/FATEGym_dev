#!/usr/bin/env bash
# Official tau2 A/B harness. Run the same official task sets for baseline and treatment models.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${ROOT}/Task_generator:${PYTHONPATH:-}"

cd "${ROOT}/tau2-bench"

DOMAINS="${DOMAINS:-retail airline telecom}"
BASELINE_LLM="${BASELINE_LLM:?Set BASELINE_LLM to the pre-SFT agent model}"
TREATMENT_LLM="${TREATMENT_LLM:?Set TREATMENT_LLM to the FATEGym-SFT agent model}"
USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"
MAX_STEPS="${MAX_STEPS:-200}"
MAX_ERRORS="${MAX_ERRORS:-5}"
MAX_RETRIES="${MAX_RETRIES:-0}"
TIMEOUT="${TIMEOUT:-300}"
SAVE_PREFIX="${SAVE_PREFIX:-tau2_official_ab_$(date +%Y%m%d_%H%M%S)}"

for arm in baseline treatment; do
  if [[ "${arm}" == "baseline" ]]; then
    agent_llm="${BASELINE_LLM}"
  else
    agent_llm="${TREATMENT_LLM}"
  fi
  for domain in ${DOMAINS}; do
    save_to="${SAVE_PREFIX}_${arm}_${domain}"
    echo "=== official A/B arm=${arm} domain=${domain} agent=${agent_llm} ==="
    tau2 run \
      --domain "${domain}" \
      --task-set "${domain}" \
      --agent llm_agent \
      --user user_simulator \
      --agent-llm "${agent_llm}" \
      --user-llm "${USER_LLM}" \
      --num-trials 1 \
      --max-steps "${MAX_STEPS}" \
      --max-errors "${MAX_ERRORS}" \
      --max-retries "${MAX_RETRIES}" \
      --timeout "${TIMEOUT}" \
      --max-concurrency 1 \
      --save-to "${save_to}"
  done
done

echo "official A/B runs saved with prefix ${SAVE_PREFIX}"
