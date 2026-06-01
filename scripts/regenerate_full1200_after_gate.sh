#!/usr/bin/env bash
# Regenerate full1200 only after the predefined-150 gates have passed.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
TG="${ROOT}/Task_generator"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${TG}:${PYTHONPATH:-}"

cd "${TG}"

PRESET="${PRESET:-full1200_v3}"
OUTPUT="${OUTPUT:-${TG}/data/output/v06_native_tasks_1200_evo0.jsonl}"
MANIFEST="${MANIFEST:-${TG}/data/output/v06_internal_manifest_1200_evo0.jsonl}"
COHERENCE_REPORT="${COHERENCE_REPORT:-${TG}/data/output/task_coherence_full1200_v3.json}"
DISCLOSURE_REPORT="${DISCLOSURE_REPORT:-${TG}/data/output/user_disclosure_full1200_v3.json}"
DOMAIN_REPORT="${DOMAIN_REPORT:-${TG}/data/output/domain_distribution_full1200_v3.json}"
ALIGNMENT_REPORT="${ALIGNMENT_REPORT:-${TG}/data/output/official_alignment_full1200_v3.json}"
ALIGNMENT_MARKDOWN="${ALIGNMENT_MARKDOWN:-${TG}/docs/OFFICIAL_ALIGNMENT_REVIEW_FULL1200_V3.md}"
TOOL_CONTRACT_REPORT="${TOOL_CONTRACT_REPORT:-${TG}/data/output/tool_contracts_full1200_v3.json}"
RUN_PRE1200_GATE="${RUN_PRE1200_GATE:-0}"
CONVERT_FULL1200="${CONVERT_FULL1200:-0}"

if [[ "${RUN_PRE1200_GATE}" == "1" ]]; then
  SKIP_FATEGYM_SMOKE="${SKIP_FATEGYM_SMOKE:-1}" bash "${ROOT}/scripts/verify_pre1200.sh"
fi

python3 scripts/apply_evo0_family_quota.py \
  --preset "${PRESET}" \
  --output "${OUTPUT}" \
  --manifest "${MANIFEST}"

python3 scripts/audit_quota_generalization.py --input "${OUTPUT}"
python3 scripts/audit_task_coherence.py \
  --input "${OUTPUT}" \
  --report "${COHERENCE_REPORT}"
python3 scripts/audit_user_disclosure.py \
  --input "${OUTPUT}" \
  --report "${DISCLOSURE_REPORT}" \
  --fail-on-error
python3 scripts/audit_domain_distribution.py \
  --fategym-jsonl "${OUTPUT}" \
  --report "${DOMAIN_REPORT}"
python3 scripts/audit_official_alignment.py \
  --input "${OUTPUT}" \
  --report "${ALIGNMENT_REPORT}" \
  --markdown "${ALIGNMENT_MARKDOWN}" \
  --fail-on-risk \
  --max-risk-rate "${MAX_ALIGNMENT_RISK_RATE:-0.35}"

if [[ "${CONVERT_FULL1200}" == "1" ]]; then
  python3 "${ROOT}/scripts/convert_v04_tasks_to_tau2_json.py" --input "${OUTPUT}"
  python3 "${ROOT}/scripts/audit_fategym_native_contract.py"
  python3 "${ROOT}/scripts/audit_fategym_tool_contracts.py" \
    --report "${TOOL_CONTRACT_REPORT}"
fi

echo "full1200 regeneration gate passed: ${OUTPUT}"
