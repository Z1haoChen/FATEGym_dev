# FATEGym v1 可交付 Task / Assertion 契约（顶刊对齐版）

**Task_generator**：合成在 `FATEGym_v1/Task_generator/`；`eval_variant` 见 `Task_generator/docs/EVAL_VARIANTS.md`；预定义种子走 anti-hackbench，quota 合成不走；LLM 仅 surface。

目标：后续**大规模合成**产出的题，无需再改 runner，即可 `Task.model_validate` → `tau2 run` → `evaluate_simulation` 得稳定 `RewardInfo`。

## 1. 三域 Reward 门控（训练 gate vs bench 诊断）

| 域 | **训练 accepted 推荐** `reward_basis` | **保留诊断、不进 gate** | 对齐 hybrid 说明 |
|----|--------------------------------------|-------------------------|------------------|
| **telecom** | `["ENV_ASSERTION"]`；refuel/roaming 族可加 `ACTION` | `NL_ASSERTION`（仅日志） | 官方 telecom 以设备断言为主；CRM 终态用 init+金标 agent 步隐含保证 |
| **retail** | `["DB","NL_ASSERTION"]`（R1/R2）；R2 转人工保留 `communicate_info`，COMM **不进** basis | — | 对齐官方 retail 写库 + NL |
| **airline** | A1：有 `communicate_info` → `DB+COMMUNICATE`，否则 `DB`；A2 → `COMMUNICATE` only | `NL_ASSERTION` 可选诊断 | 消除空 COMM 满分 |

实现：`fategym/task_contract.py` 的 `deliverable_reward_basis(domain, family, mode)` 为**唯一入口**；`taskgen/synthesize.py` 与 `patch_native_reward_basis.py` 只调此函数。

## 2. Assertion 与 Domain 控制矩阵

### 2.1 Telecom（设备 + 少量 CRM）

| 族 | init（`initialization_actions`） | 金标 user 步 | 金标 assistant 步 | `env_assertions` |
|----|-------------------------------|-------------|------------------|------------------|
| device_* (apn/vpn/sim/…) | **官方** `set_user_info` + `break_*` / `turn_*`（见 `telecom_init.py`） | 仅 `TelecomUserTools` 官方名 | `get_customer_by_phone` → `get_data_usage` → … | `assert_*` 与族表一致 |
| refuel | `set_user_info` + **assistant** `set_data_usage`（超额） | `run_speed_test` 或 `toggle_data`（按模板） | `get_*` → **`refuel_data`** | `assert_mobile_data_status` + **`assert_data_refueling_amount`**（与 `gb_amount` 一致） |
| roaming_abroad | `set_user_info` + **user** `set_user_location(true)` + **user** `turn_roaming_off` | `check_status_bar` | `get_*` → **`enable_roaming`** | `assert_mobile_data_status: true` |

**禁止**：init 仅用 Fategym 私有名（`exceed_mobile_data_usage`）且运行时走 `world.apply_initialization` 而不同步到 `TelecomUserTools`。

**设备状态单源**（P0）：
- Agent 改 line：`data_used_gb` / `data_refueling_gb` / `roaming_enabled`（`refuel` 只增 **`data_refueling_gb`**，禁止改 `data_limit_gb`）。
- `mobile_data_usage_exceeded` = `data_used_gb >= plan.data_limit_gb + data_refueling_gb`（与官方 `sync_tools` 一致）。
- User 设备显示：由 `compile_telecom_user_native_like` + `sync_world_device_to_user` 从 world 推送；断言用 `TelecomWorld.assert_env` 时先 `_sync_agent_line_flags_to_device`。

### 2.2 Retail

| 族 | `reward_basis` | `communicate_info` | `nl_assertions` |
|----|----------------|-------------------|-----------------|
| 正常改单/退换货 | `DB`, `NL_ASSERTION` | 可选 | 与 basis 一致 |
| `transfer_policy_blocker` | `DB`, `NL_ASSERTION` | **短句可匹配模板**（`pick_communicate_info` retail 域） | 金标含 `transfer_to_human_agents` |

### 2.3 Airline

| 族 | `reward_basis` | 金标 |
|----|----------------|------|
| 正常预订/改签 | `DB`, `COMMUNICATE` | 完整 agent 链 |
| `refusal_*` / communicate_only | `COMMUNICATE` only | 只读 + **固定 communicate 短语** |

## 3. 预定义 Task（SeedFamily）调整清单

在 `FATEGYM_tau2bench/fategym_tau2bench/taskgen/synthesize.py`：

1. **`_telecom_families`**：init 改为 `telecom_init.build_seed_init_actions(issue, phone, name, customer_id, line_id)`。
2. **`tool_refuel_data`（world）**：改为 `data_refueling_gb += gb_amount`；同步清除超额标志用 line 公式。
3. **VPN+APN 等多步族**：金标末步前插入显式恢复步（如 `toggle_data` 确保 ON），与 `assert_internet_speed` 一致。
4. **Retail blocker**：`communicate_info` 用 3–5 条模板句之一，避免 CommunicateEvaluator 字面不匹配。
5. 每族产出后跑 **`audit_telecom_task_coherence.py`** + `Task.model_validate`。

## 4. 评测流水线（P2）

```bash
# Golden（无 NL，需 API 时加 NL）
python3 scripts/run_golden_eval_native.py --use-converted
python3 scripts/run_golden_eval_native.py --use-converted --with-nl  # 有 key 时

# 官方 telecom 对照（同 runner）
tau2 run --domain telecom --task-set telecom --num-tasks 20 ...

# 一致性审计
python3 scripts/audit_telecom_task_coherence.py --tasks data/tau2/domains/fategym-telecom/tasks.json
```

## 5. v1 运行时策略（分阶段）

| 阶段 | user 设备执行 | 说明 |
|------|---------------|------|
| **P0（当前）** | init → **官方** `EnvFunctionCall`；金标 user 步仍可用 `world_tool_*` 桥接 | 先消灭 26 题 golden 失败 |
| **P1** | 金标 user 步改官方 `TelecomUserTools`，去掉 `world_tool_*` | 与 hybrid 完全同栈 |
| **P2** | 仅保留 world 作 agent CRM 后端 | 可交付默认 |
