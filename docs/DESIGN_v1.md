# FATEGym_v1

> **一句话**：用 **evo_0 弱点** 合成 τ2 形态的 **Task + 轨迹**，在 **官方 τ2 题集** 上做 A/B 涨点；**不替代**官方 `retail` / `airline` / `telecom` benchmark。

---

## 1. 从 0 开始：设计意图

### 1.1 终极目的（North Star）

| 目标 | 说明 |
|------|------|
| **涨点对象** | 官方 τ2 hybrid 栈（`Orchestrator` + `UserSimulator` + `policy.md` + `evaluate_simulation`）在 **官方 task set** 上的成功率 |
| **训练燃料** | 由 evo_0 暴露的 **agent 弱点**（政策误用、漏查、错误 COMM、设备诊断链断裂等）驱动的 **合成题 + 金标轨迹** |
| **评测分离** | `fategym-retail` / `fategym-airline` / `fategym-telecom` 与官方域 **并行注册**，用于合成数据 rollout；官方域保留做 baseline |

### 1.2 允许的三件套差异（涨点所需）

| 组件 | 与官方 τ2 的关系 |
|------|------------------|
| **Task 文案** | `user_scenario` / `task_instructions` / persona 可为 Fategym 世界（`#FG*` 实体） |
| **Tool response** | CRM/线路等 **世界模型** 返回 Fategym 合成 DB；**工具 API 名**与 hybrid 一致 |
| **Verify 金标** | `evaluation_criteria`（actions / env_assertions / communicate_info / reward_basis）由 **规则编译**，可对齐官方断言种类 |

### 1.3 必须保持一致的边界（不可跨越）

| 边界 | 原因 |
|------|------|
| **不合并进官方 task set** | 合成分布 ≠ 官方题分布；合并会污染 bench 定义与论文对比 |
| **不用 `llm_runner` / `SyntheticWorld` 做主路径** | 与 hybrid 评分链不一致，无法和官方 A/B 对齐 |
| **不在 `known_info` 写答案** | `payment_method_id`、`gb_amount` 等写入 user 可见面 = **泄露**，轨迹学背答案而非工具链 |
| **不为 golden 通过而删断言** | 只修枚举/金标路径/init，不削弱 `assert_line_status` 等 |
| **Gate 未绿不覆盖 `v04_native_tasks_1200_evo0.jsonl`** | 避免脏 1206 条进入 SFT |
| **Quota 合成须过 anti-hack** | 不得复制官方 τ2 原题字面/隐藏答案 |

### 1.4 工具层：什么一致、什么不同

```
官方 τ2 Tool API 名（retail/airline/telecom assistant tools）
        │
        ├── CRM 写读类：API 名一致，底层 DB = Fategym #FG 世界
        │
        └── Telecom 设备类：API 名一致，执行走 UserTools 世界模型（非官方 db.json 单表）
```

除 **世界模型支撑的 user/device 状态** 外，assistant 侧工具签名与 hybrid 一致。

---

## 2. 演进史：怎么一步一步走到现在

```mermaid
flowchart TB
  subgraph p0 [Phase 0 仓库就位]
    A1[拷贝 tau2-bench]
    A2[llm_runner 遗留轨]
  end
  subgraph p1 [Phase 1 对齐意识]
    B1[GAP_MATRIX A1-A10]
    B2[目标: Orchestrator 路径]
  end
  subgraph p2 [Phase 2 150 真种子]
    C1[去 catalog_ 克隆]
    C2[50/域 failure_pattern]
    C3[programmatic 链 + legacy]
  end
  subgraph p3 [Phase 3 Pre-1200 修复]
    D1[Telecom ENV 金标对齐]
    D2[Retail 政策链 + 语义 NL]
    D3[surface instructions_only]
    D4[手写弱点种子 34 条]
    D5[verify_pre1200.sh]
  end
  subgraph p4 [Phase 4 待做]
    E1[full1200 重生 + golden]
    E2[LLM rollout + 官方 A/B]
  end
  p0 --> p1 --> p2 --> p3 --> p4
```

| 阶段 | 发生了什么 | 关键调整 |
|------|------------|----------|
| **0. 分叉** | 从 `FATEGYM_tau2bench` 迁到 `FATEGym_v1`，vendor `tau2-bench` | 明确「hybrid 对齐」为 v1 主轨 |
| **1. 契约** | `task_contract.py` 统一 R1/R2/A1/A2/T1/T2 `reward_basis` | 消灭 retail COMM 进 basis、airline 空 COMM 等 |
| **2. 种子** | 150 真种子（曾 111+39 programmatic）；去掉 `catalog_*` slug | 1 seed = 1 `failure_pattern`，quota 按 slug 展开 |
| **3. 表面/泄露** | `surface_binding_mode=instructions_only` 默认 | 绑定提示进 `task_instructions`，不进 `known_info` |
| **4. 金标** | Telecom `LineStatus` → `"Active"`；init/user/agent/assert 逐行对齐 | `golden_per_seed` **150/150** |
| **5. 弱点内容** | 每域 10–12 条 **手写** 种子替换部分 programmatic | `weakness_tag` 进 ledger |
| **6. 范围收缩** | **先 Pre-1200 gate，后 full1200** | 避免未验逻辑灌满 1206 条 |

**中间曾走的弯路（已纠正或标记）**

- 用 `catalog_*` 扩种子 → 已废除，改为 programmatic 唯一工具链表。
- 全量 1200 golden 在 telecom ENV 未修前跑过 → **失败**（见下文「已知风险」）。
- `send_payment` 族金标与 manifest 不一致 → 1200 产物中仍有 **陈旧行**；150-seed 门禁用 `hw_telecom_payment_request` 等已校验版本。

---

## 3. 整体流程（你现在该怎么用本仓库）

```
evo_0 弱点标签 / 失败模式
        │
        ▼
┌───────────────────┐
│ 150 SeedFamily    │  legacy + handwritten + programmatic
│ catalog.py        │
└─────────┬─────────┘
          │ deterministic_surface_blueprint (仅表面)
          ▼
┌───────────────────┐
│ compile_task_     │  rule_truth_compiler + instructions_only binding
│ from_seed         │
└─────────┬─────────┘
          │
    ┌─────┴─────┐
    ▼           ▼
 Pre-1200     full1200_v2 (门禁后)
 gate         apply_evo0_family_quota
    │           │
    ▼           ▼
 150 jsonl    ~1206 jsonl
    │           │
    └─────┬─────┘
          ▼
 convert_v04_tasks_to_tau2_json.py
          ▼
 fategym-*/tasks.json
          ▼
 tau2 run (Orchestrator + UserSimulator + policy.md)
          ▼
 evaluate_simulation → reward==1 轨迹 → SFT
          ▼
 官方 retail/airline/telecom A/B（涨点是否生效）
```

**本地应先跑通的路径（非 1200）**

```bash
export PYTHONPATH="/root/autodl-tmp/FATEGym_v1/tau2-bench/src:/root/autodl-tmp/FATEGym_v1:/root/autodl-tmp/FATEGym_v1/Task_generator"
bash /root/autodl-tmp/FATEGym_v1/scripts/verify_pre1200.sh
# 无 LLM 端点时：
SKIP_FATEGYM_SMOKE=1 bash /root/autodl-tmp/FATEGym_v1/scripts/verify_pre1200.sh
```

---

## 4. 三域分工（Domain）

| 域 | 弱点侧重 | eval_variant | 金标要点 | 注册名 |
|----|----------|--------------|----------|--------|
| **Retail** | 政策顺序（先认证/查单再写）、transfer blocker、支付绑定 | R1_db / R2_comm | DB + NL_ASSERTION；COMM **不进** basis | `fategym-retail` |
| **Airline** | 不可改签拒绝、解释型 COMM、预订/行李/证书链 | A1_db_comm / A2_comm_only | refusal 无 PNR write | `fategym-airline` |
| **Telecom** | 设备 init、user 步、refuel GB、T2 转人工 | T1_env / T2_env_action | ENV_ASSERTION（+ ACTION for T2） | `fategym-telecom` |

**150 种子构成（当前）**

| Domain | Legacy | Handwritten | Programmatic | 合计 |
|--------|--------|-------------|--------------|------|
| Retail | 12 | 12 | 26 | 50 |
| Airline | 11 | 12 | 27 | 50 |
| Telecom | 15 | 10 | 25 | 50 |

代码入口：`Task_generator/fategym_taskgen/seeds/catalog.py`，弱点手写：`handwritten_seeds.py`。

---

## 5. 顶刊制作人视角：当前 Task 质量是否满足「涨点合成」？

### 5.1 已达标（Pre-1200 门禁内）

| 维度 | 状态 | 证据 |
|------|------|------|
| **逻辑自洽** | 通过 | `golden_per_seed.py` 150/150；pytest 58/58 |
| **防泄露** | 通过 | `instructions_only`；无 `payment_method_id` 进 `known_info` |
| **防抄题** | 通过 | `batch_anti_hack_seeds.py` 150/150 |
| **政策链** | 通过 | return/cancel 必含 `get_order_details` |
| **链多样性** | 通过 | 每域同一工具链重复 ≤2 |
| **契约** | 通过 | R1/R2/A1/A2/T1/T2 与 `DELIVERABLE_TASK_CONTRACT.md` 一致 |

### 5.2 未达标或仅部分达标（影响涨点效果）

| 维度 | 现状 | 对涨点的影响 | 建议目标 |
|------|------|--------------|----------|
| **题面长度/密度** | Retail 表面约 **141–584** 字（中位 **206**）；Airline **187–360**（中位 **282**）；Telecom **211–380**（中位 **283**） | 官方 telecom 族模板常 **400–600+** 字（含 if-then、结案条件）；当前偏 **短**，UserSimulator 可执行约束不足，弱点压力不够 | Telecom 族模板扩至 400–600 字；Retail/Airline 高 quota slug 各 **3 套** reason 变体 |
| **NL 训练信号** | 已去掉 `"Golden path completed for {slug}"`；仍有部分泛化句 | NL_ASSERTION 区分度影响 retail SFT 质量 | 每族 1 条 **可判定** NL（与金标工具链绑定） |
| **Airline playbooks** | 已有按 `family` 的 if-then，但 **~15 族** 仍落 generic | refusal/改签场景 user 行为不够丰富 | 每 refusal 变体绑定 **施压→接受** 剧本 |
| **轨迹规模** | Pre-1200 仅验 **金标 replay**；无 mass LLM rollout | 涨点要看 **Orchestrator 分布** 是否覆盖弱点 | Gate 通过后：每域 smoke rollout → 再 full1200 |
| **官方 A/B** | 未在本 README 流程中自动跑 | 终极验证缺失 | 固定 checkpoint + 官方 task set 对比报告 |
| **full1200 产物** | 磁盘上 **可能仍是修前生成的 jsonl** | golden 全量曾 **telecom ENV 失败** | Gate 绿后 **重生** full1200，再 `run_golden_eval_native` |

### 5.3 结论（是否满足要求）

- **作为「替代 τ2 官方题」**：从不满足，也 **不应满足**（设计如此）。
- **作为「弱点增广 + 轨迹合成燃料」**：
  - **结构与金标**：Pre-1200 **已满足** 上架最低线（可编译、可 replay、契约一致）。
  - **内容与压力**：**部分满足** — 逻辑正确但 **题面偏短、telecom 剧本偏薄**，对涨点的 **边际贡献可能不足**，需 Phase「内容加厚」与 rollout 验证。
  - **规模**：150 条验质量；**1206 条需门禁后重生成**，不可用旧文件直接 SFT。

---

## 6. 已知风险（含后台任务失败说明）

若你曾跑过 **full1200 + convert + golden**（例如移除 `send_payment` 后的重生成），可能出现：

- `run_golden_eval_native.py` **exit 1**，telecom 子集 `ENV_ASSERTION: 0.0`
- 原因通常是 **旧 quota 产物** 与 **当前 150-seed 金标逻辑** 不一致（如 `evo0_send_payment` 金标仍是 `enable_roaming` 而非 `send_payment_request`）

**处理**：先 `verify_pre1200.sh` 全绿，再执行：

```bash
cd Task_generator && python3 scripts/apply_evo0_family_quota.py --preset full1200_v2
python3 ../scripts/convert_v04_tasks_to_tau2_json.py
python3 ../scripts/run_golden_eval_native.py --use-converted
```

---

## 7. 现在做了什么 / 还差什么

### 7.0 当前主线判断（2026-05）

当前主线是明确且合理的：FATEGym 不是替代官方 tau2bench，而是在 **tau2bench 同一套 reward / trajectory / tool 口径** 下扩展合成任务，用来验证 agent gym 资产是否可以被公平、可解释地判分。当前阶段的目标已经从“提高 agent pass rate”收敛为：

- **tau2 same-rubric**：`reward_basis` 是最终判分口径；tau2 reward 判过即过。
- **debug 与 reward 分离**：UI 里的 action checks 只有在 `ACTION` 属于 `reward_basis` 时才参与最终分；否则只是诊断信息。例如 telecom `ENV_ASSERTION` 任务中，最终环境断言通过即可 reward=1，未命中的 user action check 不应反向否定通过结果。
- **hard de-pollution**：防止 hidden fields、internal IDs、verifier/gold/task metadata 进入 assistant/user 自然语言；这不是后期 SFT 质量筛选，而是 tau2-style trajectory 的基本卫生要求。
- **agent error 不阻塞资产推进**：agent 漏写、漏 COMM、提前停属于 rollout probe 结果；只有 task/gold/reward/tool/surface/export 与 tau2 口径不一致时才停止扩大测试。

从高质量 agent gym 制作人的角度看，当前已完成工作足以支持继续推进到 120-task coverage。Tiny15 初始暴露的两个高危点已经完成第一轮修复：reward=1 assistant 自然语言内部 ID 泄漏已通过 export sanitizer 清零；airline cancel-window COMM 已改成 tau2 原生 `CommunicateEvaluator` 能判的短片段 `non-refundable`。修复后 re-export 结果为 10 条 reward=1、5 条 reward=0、clean reject=0，accepted rows 覆盖三域。

### 7.1 已完成（Pre-1200）

- [x] 150 真种子，零 `catalog_*`
- [x] `fategym-*` 注册 + convert 路径
- [x] 契约 R1/R2/A1/A2/T1/T2 + T2 `telecom_transfer*`
- [x] Telecom 金标 ENV、Retail 政策链、语义 NL
- [x] `surface_binding_mode=instructions_only`
- [x] 34 条手写弱点种子 + ledger `weakness_tag`
- [x] `verify_pre1200.sh` + `golden_per_seed` / `compile_validate_150` / `batch_anti_hack_seeds`
- [x] Quota 路径 `apply_anti_hackbench=True` 过滤
- [x] Naturalized 150 static/golden gate：quality risk=0；golden/native sanity 150/150。
- [x] qwen3.6-plus p1 UI Tiny15：15/15 完成；post-fix re-export 为 10 条 reward=1，5 条 reward=0，clean reject=0。
- [x] 并行诊断已归因：当前机器上 p20/p10/p5/p2 失败属于 `provider_runtime/infra` 或 runner typo，不进入正式 gate。

### 7.2 当前高危项（120 前先修）

| 优先级 | 工作项 | 产出/验收 |
|--------|--------|-----------|
| **P0** | Tiny15 reward taxonomy | 已产出 `Task_generator/data/output/tiny15_tau2_same_rubric_ledger.json` |
| **P0** | 修 reward=1 自然语言内部 ID 泄漏 | 已通过 post-fix clean export：`assistant_natural_language_internal_ids=0`，tool_call arguments 保留结构化 ID |
| **P0** | README/ledger 明确 reward_basis 口径 | 已说明 ENV-only telecom 的 action miss 是 diagnostic；`ACTION` 不在 reward_basis 时不影响 final reward |
| **P0** | COMM/NL 高危复核 | COMM 对齐 tau2 substring evaluator；cancel-window target 改为 `non-refundable` 后通过 |
| **P1** | Opening / instruction closure 自然化 | 已减少 “policy-compliant”、“exact eligible action”、“correct resolution more than quick shortcut” 等 benchmark/operator 口吻 |
| **P1** | Tiny15 最小回归 | post-fix re-export clean reject=0；reward=0 均可按 tau2 口径解释为 agent miss |

### 7.3 120-task coverage 路线

120 不是 SFT 筛选，也不是 pass-rate 优化；它是 tau2 same-rubric coverage run，用来验证更多 family / failure pattern / reward_basis 在实际 agent-user rollout 中是否自洽。

推进顺序：

1. 完成 Tiny15 人工 taxonomy。
2. 修 P0 高危项：internal ID 泄漏、COMM substring target、reward-critical gold/tool 错配。
3. 重跑 Tiny15 或至少重跑被修复影响的任务，确认 hard de-pollution 和 reward_basis 说明闭环。
4. 生成 120 selection：40 retail、40 airline、40 telecom；family 优先去重，覆盖 `DB`、`COMMUNICATE`、`NL_ASSERTION`、`ENV_ASSERTION`、`ACTION` 组合。
5. 使用 `PARALLEL_TASKS=1`、`STREAM_TAU2_UI=1`、全角色 `dashscope/qwen3.6-plus` 跑 120。
6. 对 120 结果做 taxonomy：只因严重非模型问题停止；agent miss 不阻塞进入 Serial150。

120 通过标准：

- `gold_or_tool_contract_issue=0`。
- 严重 `reward_design_review=0`；少量分散 COMM/NL case 必须能人工解释。
- reward=1 的 assistant/user natural content 无内部 ID、hidden fields、verifier/gold/task metadata。
- 非模型问题不集中在同一 domain/family。

### 7.4 还能怎么更贴合涨点目标

1. **弱点→种子映射表**：从 evo_0 失败日志自动生成 `weakness_tag` 权重，quota 向高失败族倾斜（而非均匀 50 slug）。
2. **Hard-negative 轨迹**：同一 seed 表面变体 + 金标不变，专杀「背答案」模型。
3. **COMM 短语库**：与 `CommunicateEvaluator` 字面一致的可复用模板（airline refusal / retail transfer）。
4. **只收 tau2-clean 轨迹接口产物**：本仓库只保证 trajectory shape 与 hard de-pollution；后期 SFT 主观质量筛选由其他仓库负责。
5. **冻结 hybrid 配置**：agent/user model、temperature、max_steps 写入 `scripts/run_fategym_smoke.sh` 旁 README，A/B 可复现。

---

## 8. 仓库布局与文档索引

| 路径 | 作用 |
|------|------|
| `Task_generator/` | 种子、合成、gate 脚本 |
| `fategym/` | 契约、`golden.py`、paths |
| `data/tau2/domains/fategym-*/` | 转换后的 `tasks.json` |
| `tau2-bench/` | τ2 运行时 + 注册 |
| `scripts/verify_pre1200.sh` | **上线前必跑** |
| [GAP_MATRIX.md](GAP_MATRIX.md) | 与 hybrid 差异矩阵 |
| [DELIVERABLE_TASK_CONTRACT.md](DELIVERABLE_TASK_CONTRACT.md) | 断言与 reward_basis |
| `Task_generator/docs/EVAL_VARIANTS.md` | T1/T2 推断规则 |
| `Task_generator/docs/SEED_REVIEW_LEDGER.md` | 150 种子台账 |
| `Task_generator/docs/SPOT_CHECK_*.md` | 人工 spot 5 slug/域 |

---

## 9. 常用命令（速查）

```bash
cd /root/autodl-tmp/FATEGym_v1/Task_generator
export PYTHONPATH="/root/autodl-tmp/FATEGym_v1/tau2-bench/src:/root/autodl-tmp/FATEGym_v1:$PWD"

python3 scripts/golden_per_seed.py
python3 scripts/compile_validate_150.py
python3 ../scripts/convert_v04_tasks_to_tau2_json.py
# 默认输入：data/output/v04_one_per_seed_150.jsonl（见 fategym/paths.py）

# 门禁通过后再做：
python3 scripts/apply_evo0_family_quota.py --preset full1200_v2
```

### 9.1 tau2 same-rubric rollout

```bash
cd /root/autodl-tmp/FATEGym_v1
export PYTHONPATH="/root/autodl-tmp/FATEGym_v1/tau2-bench/src:/root/autodl-tmp/FATEGym_v1:/root/autodl-tmp/FATEGym_v1/Task_generator"

# Tiny15 selection / 120 selection:
python3 scripts/select_fategym_rollout_tasks.py \
  --input Task_generator/data/output/v04_one_per_seed_150.jsonl \
  --mode tiny-smoke \
  --output Task_generator/data/output/tiny_smoke_selection.json \
  --prefix fategym_tiny_smoke_qwen

python3 scripts/select_fategym_rollout_tasks.py \
  --input Task_generator/data/output/v04_one_per_seed_150.jsonl \
  --mode full1200-stratified \
  --output Task_generator/data/output/coverage120_selection.json \
  --prefix fategym_coverage120_qwen

# Run with native tau2 UI/streaming.
AGENT_LLM=dashscope/qwen3.6-plus \
USER_LLM=dashscope/qwen3.6-plus \
TAU2_LLM_NL_ASSERTIONS=dashscope/qwen3.6-plus \
RECOMPUTE_REWARD=1 \
RUN_CLEAN_GATE=1 \
STREAM_TAU2_UI=1 \
ASSET_SOURCE=v04_predefined150_naturalized \
PARALLEL_TASKS=1 \
PARALLEL_DEGRADE_REASON=local_0_5cpu_2gb_provider_runtime_infra \
bash scripts/run_fategym_selected_qwen.sh
```

---

## 10. Phase 状态一览

| 阶段 | 状态 |
|------|------|
| 150 种子 + 契约 + 注册 | **Done** |
| Static/golden same-rubric gate | **Done**（150 quality risk=0；golden/native sanity 150/150） |
| Tiny15 qwen3.6-plus p1 UI rollout | **Done**（9 reward=1，6 reward=0；需完成 taxonomy） |
| Hard de-pollution / README 口径说明 | **In progress** |
| 120-task same-rubric coverage | **Next after P0 fixes** |
| Serial150 | **Todo after 120** |
| full1200 重生 + 全量 golden | **Todo after Serial150** |
| 官方 task set A/B | **Later** |

人工签收：`Task_generator/docs/SPOT_CHECK_{retail,airline,telecom}.md`（每域 5 个 slug）。
