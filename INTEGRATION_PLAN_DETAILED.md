# FATEGym_v1 详细集成计划（原生 tau2 runner · 格式一致 · 内容可不同）

## 0. 目标定义

| 维度 | 要求 |
|------|------|
| **格式** | 与 hybrid 相同：`tau2 run` → `Orchestrator` → `SimulationRun` / `results.json`（OpenAI messages + ToolMessage + 半双工） |
| **引导** | 官方 `policy.md` + `UserSimulator` + `simulation_guidelines*.md` + `task.user_scenario.persona` |
| **内容** | **Task**（Fategym 合成题）、**Tool response**（Fategym 世界状态）、**Verify 目标**（Fategym DB 上的 native evaluator） |
| **Tool 分工** | **Agent CRM tools** = 世界模型实现；**其余**（尤其 telecom **user device tools**）= **官方 tau2 实现，不改** |

---

## 1. 架构总图

```text
tau2 run --domain fategym-retail
    │
    ├─ build_environment("fategym-retail")
    │     policy  ← 官方 retail/policy.md（与 hybrid 同文件）
    │     tools   ← FategymRetailTools  ──内部──► RetailWorld (FATEGYM_tau2bench/world)
    │     user_tools ← None（retail 无 user tools）
    │
    ├─ build_agent("llm_agent")     ← 官方 LLMAgent，system_prompt = policy.md
    ├─ build_user("user_simulator") ← 官方 UserSimulator（禁止 llm_runner 自定义 user prompt）
    │
    └─ Orchestrator.step() 半双工
          assistant tool_call → environment.get_response() → FategymRetailTools.use_tool()
          user tool_call      → （retail/airline 无）/ telecom → 官方 TelecomUserTools
          end → evaluate_simulation()  ← 官方 Action/Communicate/Environment/NL evaluator
```

**不再使用：** `llm_runner.py`、`tau2_reward.py`（运行时）、`db_adapters`（仅 **update_db / sync_db** 时用）、`nl_judge.py`。

---

## 2. 从 FATEGYM_tau2bench 注册 / 复用的组件

### 2.1 必须迁入 FATEGym_v1 并挂到 registry

| FATEGYM 组件 | 注册方式 | 作用 |
|--------------|----------|------|
| **`world/runtime.py`** | 不直接 register；作为 **ToolKit 后端** | `RetailWorld` / `AirlineWorld` / `TelecomWorld` 执行 **agent 侧** 全部 CRM 工具 |
| **`db_adapters.py`** | `Fategym*Tools.update_db()` 内调用 | 把 `initialization_data.agent_data` 编译进官方 `*DB` pydantic；eval 前 `sync_db()` |
| **`data/isomorphic_tasks/v04_*.jsonl`** | 转换为 `data/tau2/domains/fategym-*/tasks.json` + `split_tasks.json` | **Task 内容**（Fategym 实体、verifier、init） |
| **`native_reward_basis.py`** | 仅用于 **合成/校验** task 的 `reward_basis` 字段 | 运行时由 `evaluate_simulation` 读 task，不调用此模块 |
| **`validators.py`** | CI：`Task.model_validate` + tool 名存在性 | 防止跑轨迹时报 `unsupported_tool` |
| **`taskgen/synthesize.py`**（可选） | 离线生成新题 | 不改变 runner |

### 2.2 明确 **不** 注册（改用官方 tau2）

| FATEGYM 组件 | 替代 |
|--------------|------|
| `llm_runner.py` | `tau2.runner.build_text_orchestrator` + `run_simulation` |
| `native_prompts.py`（含 `ROLLOUT_STABILITY`） | `llm_agent` + `domains/*/policy.md` |
| `native_prompts.domain_policy_from_task` | 删除；不再用 `relevant_policies` |
| `nl_judge.py` | `NLAssertionsEvaluator` |
| `tau2_reward.pass_report` | `evaluate_simulation` → `RewardInfo` |
| `exporter.execute_task` oracle 路径 | 仅测试用；生产轨迹来自 `SimulationRun` |
| `native_user_tools` + `_next_visible_user_tool` 启发式 | **官方** `TelecomUserTools` + `UserSimulator` |
| `visible_projection` 长首句注入 rollout | 只保留为 **写 task `user_scenario.instructions` 的离线参考** |

### 2.3 保持官方、不替换（“其他的 tool 都保持一致”）

| 类别 | 域 | 说明 |
|------|-----|------|
| **User device tools** | telecom | `TelecomUserTools` 全套（`check_status_bar`, `toggle_vpn`, …）— **与 hybrid 相同** |
| **Agent 实现类** | 全部 | `llm_agent` |
| **User 实现类** | 全部 | `user_simulator` |
| **Evaluators** | 全部 | `ActionEvaluator`, `CommunicateEvaluator`, `EnvironmentEvaluator`, `NLAssertionsEvaluator` |
| **Tool OpenAPI schema** | 全部 | 仍从官方 `ToolKit.get_tools()` 导出（名称/参数与 bench 一致） |
| **Orchestrator / Message 模型** | 全部 | `AssistantMessage`, `ToolMessage`, `UserMessage` |
| **终止 token** | 全部 | `###STOP###` 等 |

---

## 3. Tool 分工表（逐域）

### 3.1 Retail — agent tools（全部由世界模型）

| Tool 名 | Schema | 执行层 | 返回形状 |
|---------|--------|--------|----------|
| `calculate` | 官方 | `RetailWorld` | `str`（与官方一致） |
| `find_user_id_by_email` | 官方 | `RetailWorld` | 编译后 → `User` pydantic 或 dict→model_validate |
| `find_user_id_by_name_zip` | 官方 | `RetailWorld` | 同上 |
| `get_*` | 官方 | `RetailWorld` | Order/Product/Variant |
| `modify_*` / `cancel_*` / `exchange_*` / `return_*` | 官方 | `RetailWorld` | Order |
| `transfer_to_human_agents` | 官方 | `RetailWorld` | `str` |

**不一致但可控：** Fategym 有 `modify_user_address`；官方也有 → 都走 World，需保证与官方 schema 一致。

**不做：** 在 retail 引入 Fategym `world_tool_*`（无此需求）。

### 3.2 Airline — agent tools（全部由世界模型）

| Tool 名 | 执行层 |
|---------|--------|
| `book_reservation`, `cancel_reservation`, `update_reservation_*`, `send_certificate` | `AirlineWorld` |
| `get_*`, `search_*`, `list_all_airports`, `get_flight_status` | `AirlineWorld` |
| `calculate`, `transfer_to_human_agents` | `AirlineWorld` |

**Schema 注意：** Fategym `search_direct_flight` 曾有多余 kwarg；在 `SyntheticWorld.call` 已过滤 → Toolkit 层同样 **宽异常 → ToolMessage error**。

### 3.3 Telecom — 双栈（关键）

| 栈 | Tools | 实现 |
|----|-------|------|
| **Agent CRM** | `get_customer_*`, `suspend_line`, `refuel_data`, `enable_roaming`, … | **`TelecomWorld`**（Fategym） |
| **User device** | `check_status_bar`, `toggle_airplane_mode`, `disconnect_vpn`, …（见 `simulation_guidelines_tools`） | **官方 `TelecomUserTools`**（MockPhone，与 hybrid 一致） |

**禁止：** v1 路径使用 `TelecomWorld.world_tool_*` 代替 `TelecomUserTools`（否则 user 话术/返回与 hybrid 不一致）。

**`initialization_actions`：** Fategym 种子里的 `set_fategym_device_issue_*` / `break_apn_*` 需映射为：

- 要么写入 `user_data` 初始状态后由 **官方** user_tools 可读；
- 要么改为官方 telecom task 同款 `EnvFunctionCall`（`env_type=user`, `func_name=turn_airplane_mode_on` 等）。

**`ENV_ASSERTION`：** 官方用 `run_env_assertion`；Fategym 用 `TelecomWorld.assert_env` → 在 `FategymTelecomEnvironment` 上实现 `run_env_assertion` 委托给 world 或 agent toolkit 上的 assert 方法。

### 3.4 Tool 名对照结论

- **Agent 侧：** Fategym World 已实现的名字 **⊇** 官方 agent tool 集合（多出的只在合成 task 里用，不暴露给 LLM）。
- **User 侧：** 以官方 `TelecomUserTools` 为准；`task.user_tools` 必须是官方名子集。
- **OpenAI `tools=` 列表：** 来自官方 `environment.get_tools()` / `get_user_tools()`，**不因 World 改变 schema**。

---

## 4. 格式上与 native runner 完全一致

### 4.1 运行时对象（与 hybrid 相同）

```python
# Layer 2 — 与官方文档相同
from tau2.runner import build_text_orchestrator, run_simulation

orchestrator = build_text_orchestrator(
    domain="fategym-retail",
    task=task,
    agent="llm_agent",
    user="user_simulator",
    agent_llm="openai/tau2_fategym950_success117x2_20260524_full",  # 示例
    user_llm="openai/qwen3.6-plus",
    llm_args_agent={"temperature": 0.3},
    llm_args_user={"temperature": 0.5},
    max_steps=200,
    max_errors=10,
)
simulation = run_simulation(orchestrator)
# simulation.messages → list[Message] 官方 pydantic
# simulation.reward_info → RewardInfo
```

### 4.2 CLI（与 hybrid 相同）

```bash
cd /root/autodl-tmp/FATEGym_v1/tau2-bench
export PYTHONPATH="/root/autodl-tmp/FATEGym_v1/tau2-bench/src:/root/autodl-tmp/FATEGym_v1"
# hybrid 同款 strict-runtime（按需）
export PYTHONPATH="/root/autodl-tmp/modeleva/qwen3.5-9b-tau2-bench/stricteva/runtime:${PYTHONPATH}"

tau2 run \
  --domain fategym-retail \
  --task-set fategym-retail \
  --agent llm_agent \
  --user user_simulator \
  --agent-llm openai/tau2_fategym950_success117x2_20260524_full \
  --user-llm openai/qwen3.6-plus \
  --num-trials 1 \
  --max-steps 200 \
  --max-errors 10 \
  --save-to fategym_retail_smoke_001
```

输出：`data/tau2/results/fategym_retail_smoke_001/results.json`（与官方相同 schema）。

### 4.3 Message 轨迹格式（训练导出）

从 `SimulationRun` 导出时 **不要** 再走 `llm_runner` 的 dict：

| 字段 | 来源 |
|------|------|
| `role` / `content` / `tool_calls` | `message.model_dump()` 转 OpenAI 兼容 JSON |
| `tool` 消息 | `ToolMessage.id/name/content/error` |
| 不含 `trace[]` / `final_state` 在 messages 里 | 可选放进 metadata |

**SFT system 行：** 与推理一致 = `llm_agent` 读入的 `policy.md` 全文（**不要** export 时换成 `relevant_policies`）。

---

## 5. 内容上故意不同（三类）

### 5.1 Task（Fategym 合成）

| 字段 | 官方 hybrid | Fategym_v1 |
|------|-------------|------------|
| `id` | `0`…`113` 等 | `fgiso_v04_*` |
| `user_scenario.instructions` | 官方自然语言 | 合成 scenario（可逐步改写得像官方） |
| `user_scenario.persona` | 有 | 保留（已存在于 v04） |
| `initial_state.initialization_data` | 官方 DB 切片 | Fategym `agent_data` / `user_data` |
| `evaluation_criteria` | 官方 actions / nl | Fategym 编译的 actions / nl_assertions |
| `reward_basis` | 域默认 | P0 已对齐（telecom ENV_ASSERTION 等） |
| Agent policy | `policy.md` | **同官方文件**（不看 `relevant_policies`） |

**转换脚本（Phase 4）：** `scripts/convert_v04_tasks_to_tau2_json.py` → `domains/fategym-retail/tasks.json`。

### 5.2 Tool response（世界模型）

- 同一 tool 名，返回 JSON 内容来自 **Fategym 世界**（实体 ID、价格、库存与 `#FG*` 一致）。
- 格式仍为 tool message 的 string JSON（`Environment.to_json_str`）。
- **与 hybrid 差异：** 数值/ID/订单状态可能不同，但 **schema 字段名** 应对齐 pydantic model（通过 `model_validate` 再 dump）。

**防报错：**

1. `Fategym*Tools.use_tool` → `world.call` → catch → `ToolExecutionError`（已实现 `runtime.call`）
2. 返回前：尽量 `RetailDB` / `Order` 官方类型，避免 evaluator 序列化异常
3. 每次 **mutating** call 后：`sync_db()`：`world.state` → `compile_*` → `self.db = *DB.model_validate(...)`

### 5.3 Verify（native evaluator + Fategym 金标准）

| 组件 | 行为 |
|------|------|
| `ActionEvaluator` | 读 `task.evaluation_criteria.actions`（Fategym 金动作） |
| `CommunicateEvaluator` | 读 Fategym `communicate_info` |
| `EnvironmentEvaluator` | 对比 **predicted env** vs **gold env**（gold 由 Fategym golden actions replay 构建，**同一** `Fategym*Tools`） |
| `NLAssertionsEvaluator` | 读 `nl_assertions`（**官方 LLM**，非 `nl_judge` 路径） |
| `ENV_ASSERTION` | telecom：Fategym 断言函数挂到 `run_env_assertion` |

**Pass 定义：** `evaluate_simulation(..., EvaluationType.ALL)` → `reward == 1`（与 hybrid 日志一致）。

---

## 6. 代码落点（FATEGym_v1 目录）

```text
FATEGym_v1/
├── tau2-bench/                          # 官方拷贝（已存在）
│   └── src/tau2/domains/
│       ├── fategym_retail/
│       │   ├── environment.py           # get_environment, get_tasks
│       │   ├── tools.py                 # FategymRetailTools(RetailTools)
│       │   └── utils.py                 # paths → 官方 policy.md + tasks.json
│       ├── fategym_airline/
│       └── fategym_telecom/
│           ├── environment.py           # FategymTelecomEnvironment + sync_tools
│           ├── tools.py                 # FategymTelecomTools
│           └── user_tools  → 复用官方 telecom/user_tools.py（不 fork）
├── fategym/                             # 从 FATEGYM_tau2bench 抽出的包
│   ├── world/runtime.py                 # 原样迁
│   ├── db_adapters.py
│   └── task_io.py                       # jsonl ↔ Task
└── registry 补丁
    └── 在 tau2/registry.py 末尾 register fategym-* 三域
```

### 6.1 `FategymRetailTools` 最小实现（不报错骨架）

```python
class FategymRetailTools(RetailTools):
    def __init__(self):
        self._world = RetailWorld({})
        super().__init__(RetailDB.model_validate({"products": {}, "users": {}, "orders": {}}))

    def update_db(self, update_data: dict | None = None):
        if update_data:
            self._world = RetailWorld(update_data)
            payload = compile_retail_native_like(self._world.state)
            self.db = RetailDB.model_validate(payload)

    def _sync(self):
        payload = compile_retail_native_like(self._world.state)
        self.db = RetailDB.model_validate(payload)

    def use_tool(self, tool_name: str, **kwargs):
        try:
            raw = self._world.call(tool_name, kwargs)
            self._sync()
            return self._coerce_return(tool_name, raw)  # dict → Order/User/...
        except ToolExecutionError as e:
            raise ValueError(str(e))  # 官方 get_response 捕获为 ToolMessage error
```

每个域实现同一模式；telecom 另配 `FategymTelecomEnvironment(TelecomEnvironment)` 覆盖 `sync_tools()`。

---

## 7. 实施阶段与验收（不报错 checklist）

### Phase 1 — 静态不报错（无 LLM）

- [ ] `Task.model_validate` 对转换后 1206 题全过
- [ ] 每题 `initialization_data` → `update_db` 不抛异常
- [ ] 每题 golden actions 在 `Fategym*Tools` 上 replay → `evaluate_simulation` reward=1
- [ ] 工具名 ⊆ 官方 schema（`validators`）

### Phase 2 — 单题 LLM（原生 runner）

- [ ] `tau2 run` 1 retail / 1 airline / 1 telecom 跑通无 Traceback
- [ ] `termination_reason` ∈ `{user_stop, agent_stop}`
- [ ] `results.json` 可 `review_conversation`

### Phase 3 — 批量与 SFT

- [ ] batch `tau2 run` + `num-tasks` / task split
- [ ] 从 `results.json` 筛 `reward==1` + 可选 quality_gate（离线）
- [ ] 导出 messages 与 hybrid 字段一致

### Phase 4 — 与 hybrid A/B

- [ ] 同 agent checkpoint、同 LLM 配置，比 retail 子集 pass 率（接受分布差）

---

## 8. 常见报错与预防

| 报错 | 原因 | 预防 |
|------|------|------|
| `TypeError: unexpected keyword` | 模型多传参 | `runtime.call` 过滤 + toolkit 捕获 |
| `unsupported_tool` | task 引用了不存在的 tool | `validators` + task 转换只列官方名 |
| `Tool not found` (user) | 用 Fategym world_tool 名 | telecom **仅**官方 `user_tools` |
| DB hash mismatch | world 与 compile 不同步 | 每次 mutating 后 `_sync()` |
| NL 全挂 | 仍走 nl_judge | 改 `NLAssertionsEvaluator` |
| User 话术怪 | 自定义 user prompt | 禁 `llm_runner`，仅 `user_simulator` |
| Policy 不一致 | relevant_policies | `get_environment` 只读 `policy.md` |

---

## 9. 与当前 FATEGYM_tau2bench 并行关系

| 线 | 路径 | 用途 |
|----|------|------|
| **Legacy** | `FATEGYM_tau2bench` + `llm_runner` + resume 1206 | 继续作 SFT 原料（格式近似） |
| **v1 Native** | `FATEGym_v1` + `tau2 run` | hybrid 对齐、bench 涨点、正式评测 |

**不要**在 v1 未 Phase 2 验收前用 legacy `strict_sft_rollout_passed.jsonl` 声称 hybrid 对齐。

---

## 10. 一句话总结

- **注册进 tau2 的：** 三个 `fategym-*` domain（Environment + Fategym*Tools + 官方 policy/tasks 路径）+ Fategym task 数据 + world/db_adapters 后端。  
- **保持官方的：** UserSimulator、TelecomUserTools、llm_agent、Orchestrator、evaluators、tool schema、CLI。  
- **世界模型替代的：** 仅 **agent 侧 CRM tools** 的执行与状态；不是 adapter 旁路。  
- **格式：** 100% 走 `tau2 run` / `SimulationRun`；**内容：** Task / tool 返回 / verify 目标用 Fategym，evaluator 公式与 hybrid 相同。
