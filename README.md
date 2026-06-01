<div align="center">

# 🏋️ FATEGym · `dev`

**Failure-pattern Agent Task Engine** — controllable synthesis of agent tasks, golden trajectories & world-model assets, scored under the **native τ²-bench rubric**.

弱点驱动的可控 **任务 + 金标轨迹** 合成引擎 —— 在 **官方 τ²-bench 同一套 reward / trajectory / tool 口径** 下扩展评测,**不替代**官方 benchmark。

<br>

![status](https://img.shields.io/badge/status-active%20dev-orange)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![domains](https://img.shields.io/badge/domains-retail%20·%20airline%20·%20telecom-success)
![rubric](https://img.shields.io/badge/rubric-%CF%84²--same-9cf)

</div>

---

> **一句话**:用 **evo_0 暴露的 agent 弱点** 合成 τ² 形态的 **Task + 金标轨迹**,在官方 τ² 评分链(`Orchestrator` + `UserSimulator` + `policy.md` + `evaluate_simulation`)上做合成数据 rollout 与 A/B —— **绝不合并进官方题集**。

这是 **开发仓库(`FATEGym_dev`)**,只包含我们自己创作的资产:**任务生成器、预定义任务集、质检/契约工具、金标编译与导出脚本**。上游 benchmark(τ²-bench 等)与大体量 SFT 数据 **不在本仓库**,需按下文单独获取。

> 📦 主/聚合仓库(占位):[`Z1haoChen/FATEGym`](https://github.com/Z1haoChen/FATEGym) — 后续承载完整的多 benchmark FATEGym。

---

## ✨ 核心理念

| 原则 | 说明 |
|------|------|
| **同口径 (τ² same-rubric)** | `reward_basis` 是最终判分口径;τ² reward 判过即过。本仓库只保证 trajectory shape 与口径一致,不替换 env / reward / tool。 |
| **不污染官方题集** | `fategym-retail` / `fategym-airline` / `fategym-telecom` 与官方域 **并行注册**,仅用于合成数据 rollout;官方域保留做 baseline。 |
| **硬性防泄露** | hidden fields / internal IDs / verifier-gold-metadata **不得**进入 assistant/user 自然语言 —— 这是 τ²-style 轨迹的基本卫生,而非后期 SFT 筛选。 |
| **debug 与 reward 分离** | UI 里的 action checks 仅当 `ACTION` 属于 `reward_basis` 时才参与最终分,否则只是诊断信息。 |

---

## 🗂️ 仓库布局

```
FATEGym_dev/
├── fategym/                 # 核心库:契约 / golden / paths / world toolkit
│   ├── task_contract.py     #   R1/R2/A1/A2/T1/T2 reward_basis 统一契约
│   ├── golden.py            #   金标编译
│   └── world/               #   世界模型(World Model)资产
├── Task_generator/          # 任务合成主引擎
│   ├── fategym_taskgen/     #   种子目录 / 编译 / quota 展开
│   ├── seeds/               #   失败模式种子(legacy + handwritten + programmatic)
│   ├── scripts/             #   golden_per_seed / compile_validate / anti-hack 门禁
│   ├── docs/                #   EVAL_VARIANTS / SEED_REVIEW_LEDGER / SPOT_CHECK
│   └── data/output/         #   ★ 预定义任务集(v06_native_tasks_*.jsonl)+ 质检台账
├── quality_select/          # 质量筛选:judge cache / quality ledger / high-quality pool
├── scripts/                 # 审计、转换、rollout 驱动脚本
├── sft/                     # SFT 导出 / sharegpt 转换 / 数据校验(仅代码 + 小样本)
├── docs/
│   └── DESIGN_v1.md         # 完整设计与演进史(原详细 README)
├── DELIVERABLE_TASK_CONTRACT.md   # 断言与 reward_basis 规范
├── GAP_MATRIX.md                  # 与 hybrid τ² 的差异矩阵
├── CURATION_STANDARD.md           # 策展标准
└── sample_record_v138.json        # 单条轨迹样例
```

**不在本仓库(需单独获取):**

| 内容 | 为什么不在这里 | 如何获取 |
|------|----------------|----------|
| `tau2-bench/` 等上游 benchmark | 第三方 vendored 仓库,各自数 GB | 按下方 Quickstart 单独 clone |
| `data/sft/`(241M+ SFT jsonl) | 大体量训练数据 | 由 rollout 产生,或另行分发 |

---

## 🚀 Quickstart

### 1. 克隆本仓库

```bash
git clone git@github.com:Z1haoChen/FATEGym_dev.git
cd FATEGym_dev
```

### 2. 准备上游 τ²-bench(运行时依赖,不随本仓库分发)

任务合成与 same-rubric rollout 依赖官方 τ²-bench 运行时。请将其 clone 到仓库同级目录:

```bash
# 在 FATEGym_dev/ 内或同级目录
git clone https://github.com/sierra-research/tau2-bench.git tau2-bench
```

> 已被 `.gitignore` 忽略的目录名:`tau2-bench/`、`tau3-bench/`、`terminal-bench/`、`terminal-bench-2/`、`WebShop/`、`harbor/` —— 放在仓库内不会被误提交。

### 3. 环境与依赖

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -U pip
# 安装 τ²-bench 及其依赖
pip install -e ./tau2-bench

# 让 Python 找到三方源码 + 本仓库 + 任务生成器
export PYTHONPATH="$PWD/tau2-bench/src:$PWD:$PWD/Task_generator"
```

### 4. 验证金标与任务质量(无需 LLM)

```bash
cd Task_generator
python scripts/golden_per_seed.py        # 期望 150/150
python scripts/compile_validate_150.py   # 编译校验
python ../scripts/convert_v04_tasks_to_tau2_json.py   # 生成 fategym-*/tasks.json
```

### 5. τ² same-rubric rollout(需 LLM 端点,示例用 DashScope)

```bash
export PYTHONPATH="$PWD/tau2-bench/src:$PWD:$PWD/Task_generator"

AGENT_LLM=dashscope/qwen3.6-plus \
USER_LLM=dashscope/qwen3.6-plus \
TAU2_LLM_NL_ASSERTIONS=dashscope/qwen3.6-plus \
RECOMPUTE_REWARD=1 RUN_CLEAN_GATE=1 STREAM_TAU2_UI=1 \
PARALLEL_TASKS=1 \
bash scripts/run_fategym_selected_qwen.sh
```

> ⚠️ user-sim 与 agent **不要用同一个模型**,否则易触发回声/超时/reward=0。详见仓库记忆与 `docs/DESIGN_v1.md`。

---

## 🌐 三域分工

| 域 | 弱点侧重 | eval_variant | 金标要点 | 注册名 |
|----|----------|--------------|----------|--------|
| **Retail** | 政策顺序(先认证/查单再写)、transfer blocker、支付绑定 | R1_db / R2_comm | DB + NL_ASSERTION;COMM **不进** basis | `fategym-retail` |
| **Airline** | 不可改签拒绝、解释型 COMM、预订/行李/证书链 | A1_db_comm / A2_comm_only | refusal 无 PNR write | `fategym-airline` |
| **Telecom** | 设备 init、user 步、refuel GB、T2 转人工 | T1_env / T2_env_action | ENV_ASSERTION(+ ACTION for T2) | `fategym-telecom` |

**150 种子构成**:Retail 12+12+26 / Airline 11+12+27 / Telecom 15+10+25(Legacy + Handwritten + Programmatic)。

---

## 📦 预定义任务集

我们自造的、可直接消费的预定义任务位于 [`Task_generator/data/output/`](Task_generator/data/output/):

| 文件 | 内容 |
|------|------|
| `v06_native_tasks_1600_evo0.jsonl` | 1600 条 evo_0 弱点任务(最新批次) |
| `v06_native_tasks_1200_evo0.jsonl` | 1200 条版本 |
| `v04_one_per_seed_150.jsonl` | 150 真种子(每 seed 一条,门禁验证集) |
| `*_quality_gate.json` / `*_selection.json` | 质量门禁与筛选台账 |

> 1206 条全量产物须在门禁全绿后 **重生成**,不可直接拿旧文件做 SFT(见 `docs/DESIGN_v1.md` §6 已知风险)。

---

## 📚 文档索引

| 文档 | 作用 |
|------|------|
| [docs/DESIGN_v1.md](docs/DESIGN_v1.md) | 完整设计意图、演进史、流程图、风险与路线 |
| [DELIVERABLE_TASK_CONTRACT.md](DELIVERABLE_TASK_CONTRACT.md) | 断言种类与 `reward_basis` 规范 |
| [GAP_MATRIX.md](GAP_MATRIX.md) | 与官方 hybrid τ² 的差异矩阵(A1–A10) |
| [CURATION_STANDARD.md](CURATION_STANDARD.md) | 任务策展标准 |
| [INTEGRATION_PLAN_DETAILED.md](INTEGRATION_PLAN_DETAILED.md) | 集成实施计划 |
| `Task_generator/docs/EVAL_VARIANTS.md` | T1/T2 推断规则 |
| `Task_generator/docs/SPOT_CHECK_*.md` | 每域 5 slug 人工签收 |

---

## 🛣️ 路线图

- [x] 150 真种子 + R1/R2/A1/A2/T1/T2 契约 + `fategym-*` 注册
- [x] Static / golden same-rubric gate(150 quality risk=0,golden 150/150)
- [x] Tiny15 qwen3.6-plus UI rollout + 硬性防泄露 sanitizer
- [ ] 120-task same-rubric coverage(40/40/40,family 去重)
- [ ] Serial150
- [ ] full1200 重生 + 全量 golden
- [ ] 官方 retail/airline/telecom task set A/B

---

## ⚖️ 边界声明

本仓库**从不修改 benchmark 本体**(env / reward / instruction / valid actions / step limit / test set / metrics)。所有稳定性工程仅作用于 **agent + harness 层**(prompting、parsing、memory、并行/超时参数)。合成任务**不合并进官方题集**。

---

<div align="center">
<sub>FATEGym · dev — built for controllable, explainable agent-gym task synthesis.</sub>
</div>
