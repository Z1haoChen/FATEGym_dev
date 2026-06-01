# FATEGym vs hybrid — gap matrix (引导 / 表达 / 注册)

**Hybrid reference:** `user_simulator` + `llm_agent` + official `policy.md` + native env/tools + `evaluate_simulation`.  
**Legacy FATEGYM track:** `llm_runner` + `SyntheticWorld` + `relevant_policies` + `tau2_reward` + `db_adapters`.

---

## A. 必须与 hybrid 对齐（你列的三项 + 跑通路径）

| # | 不一致点 | 现状 | 必要性 | FATEGym_v1 做法 |
|---|----------|------|--------|-----------------|
| A1 | **Agent system prompt** | Rollout 默认多 `ROLLOUT_STABILITY_INSTRUCTION`；export 又改回无 enhanced | **必须** | 只用 `llm_agent` 的 `AGENT_INSTRUCTION` + 官方 `policy.md`；禁止 enhanced；export=推理=同一 prompt |
| A2 | **Policy 来源** | `description.relevant_policies`（合成短文） | **必须** | `environment.py` 读 `data/tau2/domains/<domain>/policy.md`（与 hybrid 相同文件） |
| A3 | **User simulator** | 自写 `_user_simulator_system_prompt` + telecom 启发式代点工具 | **必须** | 仅 `UserSimulator` + `simulation_guidelines[_tools].md` + `task.user_scenario.persona` |
| A4 | **User 首句 / 表达** | `visible_projection` 长文本 + 合成 binding 写在 user content | **必须（分布）** | `user_scenario.instructions` 按官方 task 风格重写；去掉 rollout 专用「答案泄露式」首句 |
| A5 | **Runner** | 手写半双工循环 `llm_runner` | **必须** | `Orchestrator` + `build_text_orchestrator`（与 hybrid 同） |
| A6 | **Tool 执行** | `SyntheticWorld.call` | **必须** | 注册域内 `*Tools` toolkit；`set_state` → `tools.update_db(initialization_data.agent_data)` |
| A7 | **DB 评分** | `final_state` → adapter → hash | **必须** | `evaluate_simulation` → `EnvironmentEvaluator` 在**同一 env 实例**上取 hash |
| A8 | **NL 评分** | `nl_judge` Qwen | **必须（retail）** | `NLAssertionsEvaluator` + 官方 `nl_assertions` 字段 |
| A9 | **终止 / token** | 已对齐 `###STOP###` 等 | 已对齐 | 保持 orchestrator 路径即可 |
| A10 | **LLM 配置** | agent 8013 OK；user qwen3.6-plus OK | **必须** | 与 hybrid 相同 model名 / temperature（agent 0.3, user 0.5 见 log） |

---

## B. 建议对齐（涨点 / 可比性）

| # | 不一致点 | 必要性 | 做法 |
|---|----------|--------|------|
| B1 | **Task ID / 题分布** | 建议 | 注册 `fategym-*` task set；保留官方 task set 做 A/B |
| B2 | **Tool 返回文本** | 建议 | Toolkit 方法返回值与官方一致（结构/字段名），不只 hash 相同 |
| B3 | **Telecom user tools** | 建议 | 用官方 `TelecomUserTools`，去掉 `_next_visible_user_tool` 脚本 |
| B4 | **strict-runtime patches** | 建议 | hybrid 用了 `modeleva/.../stricteva/runtime` PYTHONPATH；v1 需同等 patch 或合入 |
| B5 | **max_steps / max_errors** | 建议 | hybrid: 200 / 10；legacy rollout 仅 max_steps |
| B6 | **Quality gate** | 可选 | 仅 **SFT 筛选用**；bench 评分只用 `evaluate_simulation` |
| B7 | **SFT 行字段** | 建议 | 从 `SimulationRun` 导出 OpenAI messages；`training_prompt=tau2_official` |

---

## C. 可不做或延后

| # | 不一致点 | 原因 |
|---|----------|------|
| C1 | 合并 1200 题进单一大 `db.json` |  per-task `initialization_data` 已被 tau2 `set_state` 支持 |
| C2 | 继续维护 `llm_runner` 双轨 | v1 目标是用 orchestrator 取代 |
| C3 | `tau2_reward.pass_report` 作为主指标 | v1 以 `evaluate_simulation` 为准 |
| C4 | 合成 `relevant_policies` 字段 | 官方 policy 替代后删除 |
| C5 | 立即替换官方 `airline`/`retail`/`telecom` 注册名 | 先 `fategym-*` 并行，避免破坏官方 baseline |

---

## D. 仍会与 hybrid 不同（接受或二期）

| 点 | 说明 |
|----|------|
| **题面实体** | `fgiso_*` / `#FG*` vs 官方 `#W*` / `HAT*` — ID 不同，能力同构即可 |
| **Train 数据量** | hybrid 跑官方 114/… 题；我们 1206 合成 — 分布不同 |
| **Agent checkpoint** | hybrid 用 `tau2_fategym950_success117x2_20260524_full`；训练前后需统一 |

---

## E. 「直接注册」技术要点（非 adapter）

原生注册需要 **实现 tau2 的 Environment + ToolKitBase**，不是 wrapper：

```
registry.register_domain(fategym_retail_get_environment, "fategym-retail")
registry.register_tasks(fategym_retail_get_tasks, "fategym-retail", get_task_splits=...)
```

`get_environment()` 必须返回：

- `policy` = 读官方 `policy.md`
- `tools` = `FategymRetailTools(db)` 继承/包装 `RetailTools`，实现 `update_db` 将 Fategym `agent_data` 编译为 `RetailDB`
- `user_tools` = 官方 `TelecomUserTools`（telecom 域）

`get_tasks()` 返回 `list[Task]`，每条含：

- `user_scenario`（persona + instructions，给 **UserSimulator**）
- `initial_state.initialization_data`（Fategym seed）
- `evaluation_criteria`（与 v04 相同）

**验收：** 单题 `tau2 run` → `Reward` 与 legacy `tau2_reward` 在 oracle 轨迹上 **一致**（然后才开 LLM rollout）。

---

## F. 当前 legacy rollout 怎么办

- `/root/autodl-tmp/FATEGYM_tau2bench/.../v04_evo0_1206_halfduplex_tau2pass` 可继续跑完作 SFT 原料（协议近似）。
- **hybrid 级训练/评测** 应在 `FATEGym_v1` 跑通后再收集；否则引导/表达仍偏离。
