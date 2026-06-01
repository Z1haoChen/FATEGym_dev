#!/usr/bin/env bash
# Pre-1200 gate: run before apply_evo0_family_quota --preset full1200_v2
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${FATEGYM_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
TG="${ROOT}/Task_generator"
export PYTHONPATH="${ROOT}/tau2-bench/src:${ROOT}:${TG}"

cd "${TG}"

echo "=== C1 pytest catalog_slug_binding ==="
python3 -m pytest tests/test_catalog_slug_binding.py tests/test_contract_reward_basis.py tests/test_retail_policy_chains.py tests/test_telecom_line_status_assert.py tests/test_native_task_contract.py tests/test_weakness_map.py -q

echo "=== C2 audit_seed_diversity ==="
python3 scripts/audit_seed_diversity.py

echo "=== C3 generate_weakness_map ==="
python3 scripts/generate_weakness_map.py

echo "=== C4 golden_per_seed (150/150) ==="
python3 scripts/golden_per_seed.py

echo "=== C5 compile_validate_150 ==="
python3 scripts/compile_validate_150.py

echo "=== C6 batch_anti_hack_seeds ==="
python3 scripts/batch_anti_hack_seeds.py

echo "=== C7 convert smoke30 or 150 jsonl ==="
INPUT="${TG}/data/output/v04_one_per_seed_150.jsonl"
python3 "${ROOT}/scripts/convert_v04_tasks_to_tau2_json.py" --input "${INPUT}"

echo "=== C8 audit_task_alignment ==="
python3 scripts/audit_task_alignment.py --input "${INPUT}"

echo "=== C9 audit_domain_distribution ==="
python3 scripts/audit_domain_distribution.py --fategym-jsonl "${INPUT}" --report "${TG}/data/output/domain_distribution_150.json"

echo "=== C10 audit_quota_generalization ==="
python3 scripts/audit_quota_generalization.py --input "${INPUT}"

echo "=== C11 audit_task_coherence ==="
python3 scripts/audit_task_coherence.py --input "${INPUT}" --report "${TG}/data/output/task_coherence_150.json"

echo "=== C12 audit_user_disclosure ==="
python3 scripts/audit_user_disclosure.py \
  --input "${INPUT}" \
  --report "${TG}/data/output/user_disclosure_150.json" \
  --fail-on-error

echo "=== C13 audit_official_alignment ==="
python3 scripts/audit_official_alignment.py \
  --input "${INPUT}" \
  --report "${TG}/data/output/official_alignment_150.json" \
  --markdown "${TG}/docs/OFFICIAL_ALIGNMENT_REVIEW.md" \
  --fail-on-risk \
  --max-risk-rate 0.35

echo "=== C14 audit_predefined_150_quality ==="
python3 scripts/audit_predefined_150_quality.py \
  --input "${INPUT}" \
  --report "${TG}/data/output/predefined_150_quality.json" \
  --markdown "${TG}/docs/PREDEFINED_150_QUALITY_REVIEW.md" \
  --fail-on-risk \
  --max-risk-rate 0.35

echo "=== C15 audit_fategym_native_contract ==="
python3 "${ROOT}/scripts/audit_fategym_native_contract.py"

echo "=== C16 audit_fategym_tool_contracts ==="
python3 "${ROOT}/scripts/audit_fategym_tool_contracts.py" \
  --report "${TG}/data/output/tool_contracts.json"

echo "=== C17 run_fategym_smoke (SKIP if no LLM) ==="
if [[ "${SKIP_FATEGYM_SMOKE:-}" == "1" ]]; then
  echo "SKIP_FATEGYM_SMOKE=1 — skipping tau2 run smoke"
else
  bash "${ROOT}/scripts/run_fategym_smoke.sh"
fi

echo "=== C18 ledger refresh ==="
python3 scripts/generate_seed_review_ledger.py

echo "=== verify_pre1200: ALL PASSED ==="
