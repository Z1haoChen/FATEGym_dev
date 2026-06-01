# FATEGym Task_generator

合成流水线：种子 → 表面蓝图 → 规则金标 → τ2 `Task` jsonl。

**仓库总览、设计意图、涨点目标、边界与后续工作**：请读上级目录 [`../README.md`](../README.md)（第 1–7 节为必读）。

## 职责分界

| 层 | 模块 | 谁拥有「答案」 |
|----|------|----------------|
| 种子 | `seeds/catalog.py`, `handwritten_seeds.py`, `programmatic_extras.py` | `SeedFamily.required_actions` + `verifier` |
| 金标 | `rule_truth_compiler.py`, `synthesize._native_task` | 规则编译（禁止 blueprint 写 truth） |
| 表面 | `blueprint_generator.py`, `*_surface_templates.py` | 仅 `reason_for_call` / `task_instructions` / `persona` |
| 防泄露 | `surface_binding.py` | 默认 `instructions_only` |

## τ2 同口径判分

Task_generator 只生成可被 tau2 原生栈运行和判分的任务，不另起 FATEGym 私有 reward 口径。

- `evaluation_criteria.reward_basis` 是最终判分合同。
- `ACTION` 不在 `reward_basis` 时，action checks 只是 rollout 诊断信息，不能反向否定 reward=1。
- Telecom `ENV_ASSERTION` 任务按 final environment state 判分；例如速度、服务状态、数据状态断言通过即可 reward=1。
- `COMMUNICATE` 对齐 tau2 原生 `CommunicateEvaluator`：它是 substring check，因此目标应写成短、自然、可能出现在回答中的片段，例如 `non-refundable` 或 `50`。
- `NL_ASSERTION` 使用 NL judge，应描述最终语义状态，不写成固定句式。
- assistant/user 自然语言不得出现 `fg_item_`、`payment_fg_`、`credit_card_fg_` 等内部 ID；tool_call arguments 可以保留结构化 ID。

## Pre-1200（必须先过）

```bash
cd /root/autodl-tmp/FATEGym_v1
export PYTHONPATH="/root/autodl-tmp/FATEGym_v1/tau2-bench/src:/root/autodl-tmp/FATEGym_v1:$PWD"
bash ../scripts/verify_pre1200.sh
```

产出：`data/output/v04_one_per_seed_150.jsonl`（150 条，每 seed 一条）。

## full1200（门禁后）

```bash
python3 scripts/apply_evo0_family_quota.py --preset full1200_v2
python3 ../scripts/convert_v04_tasks_to_tau2_json.py
```

勿在 `verify_pre1200.sh` 未全绿时覆盖 `v04_native_tasks_1200_evo0.jsonl`。

## 文档

- `docs/EVAL_VARIANTS.md` — R1/R2/A1/A2/T1/T2
- `docs/SEED_REVIEW_LEDGER.md` — 150 种子 + `weakness_tag`
- `docs/SPOT_CHECK_*.md` — 人工 spot 清单
