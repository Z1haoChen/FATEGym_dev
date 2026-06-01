#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}"
cd "${ROOT}/tau2-bench"

AGENT_LLM="${AGENT_LLM:-dashscope/qwen3.5-flash}"
USER_LLM="${USER_LLM:-dashscope/qwen3.6-plus}"

for domain in fategym-retail fategym-airline fategym-telecom; do
  task_id="$(python3 - <<PY
import json
from pathlib import Path
from fategym.paths import FATEGYM_TASKS_ROOT
name = "${domain}".replace("fategym-", "")
path = FATEGYM_TASKS_ROOT / f"fategym-{name}" / "tasks.json"
rows = json.loads(path.read_text())
print(rows[0]["id"])
PY
)"
  echo "=== smoke ${domain} ${task_id} ==="
  tau2 run \
    --domain "${domain}" \
    --task-set "${domain}" \
    --task-ids "${task_id}" \
    --agent llm_agent \
    --user user_simulator \
    --agent-llm "${AGENT_LLM}" \
    --user-llm "${USER_LLM}" \
    --num-trials 1 \
    --max-steps 30 \
    --max-errors 5 \
    --save-to "fategym_smoke_${domain}"
done
