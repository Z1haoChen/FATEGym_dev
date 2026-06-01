# FATEGym v06 1600 Quality Selection

This folder owns all new code, configs, ledgers, and outputs for filtering the completed `1600` rollout into a training-ready SFT subset.

## Inputs
- Rollout reward candidates: `data/sft/fategym_v06_all1600_reward1_sft_aggregate.jsonl`
- Judgment ledgers: `Task_generator/data/output/fategym_v06_all1600_batch*judgment.json`
- Final rollout summary: `Task_generator/data/output/fategym_v06_all1600_final_rollout_summary.json`

## Core Principle
Filtering must prevent two mistakes:

1. Do not treat raw `reward=1` as proof that the trajectory truly solved the business task.
2. Do not sacrifice pass precision just to reach the `700-900` target size.

Priority order:

```text
pass precision > trajectory quality > coverage balance > target count
```

## Enhanced Business Pass
Only rows that pass `enhanced_business_pass` may enter quality scoring.

Required conditions:
- `reward == 1.0`
- `tau2_style_verdict == aligned_pass`
- `patch_required == false`
- `route_ok == true`
- all `reward_breakdown` components are `1.0`
- no assistant content mixed with tool calls
- no multi-tool assistant turn
- no hidden marker leakage
- terminal marker is compatible with the business outcome
- no clean export rejection

`reward=1` is only a candidate signal. It is not enough by itself.

## Quality Check
Quality scoring runs only after enhanced business pass. It should select trajectories that are not only correct, but also good training examples.

Use the FATEGym mainline factor structure:

```text
quality_score =
  0.30 * procedure_discipline
+ 0.25 * tool_grounding
+ 0.20 * interaction_handling
+ 0.15 * outcome_closure
+ 0.10 * efficiency_control
```

An optional visible-only LLM judge may raise only:
- `interaction_handling`
- `outcome_closure`

The judge must not change pass/fail status.

## Target Size
The desired final set size is `700-900` total rows, balanced by domain and failure-pattern coverage.

Suggested bands:
- retail: `300-360`
- airline: `140-190`
- telecom: `260-330`

If high-precision pass plus quality filtering yields fewer than `700`, keep the smaller high-quality set and write near-misses to a review pool. Do not weaken enhanced business pass to fill quota.

## Expected Outputs
- `fategym_v06_all1600_enhanced_pass_ledger.json`
- `fategym_v06_all1600_quality_ledger.json`
- `fategym_v06_all1600_train_high_quality.jsonl`
- `fategym_v06_all1600_train_review_pool.jsonl`
- `fategym_v06_all1600_filter_summary.json`

Every selected row should remain traceable to its original task, trajectory, reward breakdown, judgment row, and raw results path.
