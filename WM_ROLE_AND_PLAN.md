# FATEGym × tau3-bench: World Model role, leakage fix, and the gain plan

Status: living doc. Targets **tau3-bench** (the multilingual extension of τ²-bench;
core mechanics are τ²'s: dual-control telecom, single-control retail/airline).

---

## 1. Three roles — and what the World Model actually is

Earlier work conflated the *user-text generator* with the *world model*. They are
different roles:

| Role | Who | Owns | In this repo |
|---|---|---|---|
| **Agent (policy)** | model being trained | tool calls + dialogue | tau2 `llm_agent` |
| **User simulator** | LLM playing the customer | the customer's goal + known facts only | `user_scenario.instructions` → `UserConstructor` |
| **World Model / environment** | tool returns + env state + completion judgement | the three teacher inputs below | `fategym/world/runtime.py` (deterministic) **and** `fategym/world/wm_prompt.py` (LWM package) |

**The WM owns the teacher's three inputs:** (a) tool schemas + return examples,
(b) task-completion criteria, (c) environment-state description. The
customer-text generator (`_llm_surface_blueprint`) is **not** the WM.

FATEGym's edge: the deterministic world is a **ground-truth oracle**. It is not the
LWM itself — it *grounds* the LWM's prompt (real return examples) and acts as a
**verifier** for WM/agent outputs.

---

## 2. tau3 / dual-control: the gain thesis

Verified in-repo: **telecom is the only dual-control domain** (it has
`domains/telecom/user_tools.py`; the customer operates device tools on shared
state). retail/airline are single-control. This matches Sierra's τ² design (paper:
*Evaluating Conversational Agents in a Dual-Control Environment*). tau3 also ships a
**Gymnasium interface** (`AgentGymEnv`/`UserGymEnv`) + **train/test splits**.

**Highest-confidence path to gains (no "guarantee" — but de-risked and measurable):**

1. **In-distribution training** via the official gym on the **`train` split**;
   evaluate on **`base`** split → comparable, legitimate pass^k gains.
2. **Spend synthesis budget on dual-control (telecom)** — the largest, least
   saturated headroom. Over-sample its failure patterns (customer doesn't act /
   acts wrong / acts then agent doesn't verify / multi-step coordination breaks).
3. **Verified rewards from the deterministic world** — clean SFT positives + RL
   reward with no hacking.

De-risk: strict train/test isolation; report pass^k on official `base`; run
ablations (leak vs no-leak, dual-control boost vs none).

The WM matters most exactly here: dual-control means the environment is rewritten by
**both** parties, so state↔action consistency (the gold LWM record's core principle)
is hardest and most valuable — and our deterministic world satisfies it for free.

---

## 3. Problems fixed (implemented in this change)

### Old problems
- **P1 — Solution leakage in the user channel (highest impact on transfer).**
  The user simulator was being told the *agent's* procedure ("after calculating the
  price difference", "do not approve until the agent has checked the balance",
  "accept a compliant alternative rather than forcing the wrong write", "let the
  agent check the line before changing settings"). In dual-control this is doubly
  harmful (it hands over the skill being tested).
  - **Fixed** in `Task_generator/fategym_taskgen/surface_binding.py` (stripped the
    procedural tails from the three `instruction_additions`; kept the legitimate
    tau2-style progressive disclosure `unknown_additions` = "if asked, say X"; kept
    and clearly labelled the conversation-*pacing* suffix as protocol, not a hint).
  - **Fixed** in `Task_generator/fategym_taskgen/blueprint_generator.py`
    (`_native_like_context`): the retail/airline/telecom option menus rewritten to
    **caller-posture only** — they no longer name which tool/check/order the agent
    should use.
- **P2 — `_llm_surface_blueprint` was Chinese, jargon-laden, and mis-framed as WM.**
  - **Fixed** in `Task_generator/scripts/generate_surface_blueprints_parallel.py`:
    rewritten to English, de-jargoned (no "isomorphic"/"wording"/"weakness profile"),
    and `task_instructions` is now explicitly constrained to **customer behaviour
    only** (must not describe the agent's procedure, tools, or order of operations).

### New (tau3) problems
- **N1 — single vs dual control not modelled.**
  - **Fixed** in `synthesize.py` `_manifest_for_task`: added `control_mode`
    (`single`/`dual`) and renamed `world_model_tools` → `user_side_tools`
    (`world_model_tools` kept as a deprecated alias for back-compat).

### New WM asset (the teacher's named deliverable)
- `fategym/world/wm_prompt.py` — a **tau2-native Tool World Model package** that
  *borrows the spirit* of the reference LWM record (identity + I/O contract
  `(history)+action→next state`; five principles Format/Factuality/Consistency/
  Realism/Quality) **without copying its format**:
  - outputs the **raw tau2 tool return** (no `{"observation": ...}` wrapper);
  - **single/dual-control domain adapters** (telecom adapter spells out shared-state
    effects of customer device actions);
  - `tool_return_examples()` — replays gold actions through the **deterministic
    world** to produce ground-truth (action→return) few-shot examples;
  - `render_completion_reference()` — renders structured `evaluation_criteria`
    (agent actions / customer device actions / env_assertions / communicate_info /
    nl_assertions / reward_basis) into an NL checklist;
  - `build_wm_context(task)` — assembles the full per-task package = teacher's
    (a)+(b)+(c). Validated on a real `fategym-telecom` dual-control task.

---

## 4. Remaining work (designed, not yet implemented)

- **Phase 3 — dual-control controllable synthesis.** Add telecom seed families that
  target dual-control failure patterns (customer omits/mis-performs a device step;
  agent fails to re-verify via `env_assertions`; multi-turn coordination). Grade
  purely via `env_assertions` (deterministic-world-checkable). This is where the
  synthesis budget should go for tau3 gains.
- **Phase 5 — gym training + eval loop.** Wire training to the official
  `AgentGymEnv` (normal mode, `train` split), use the gym's reward; evaluate pass^k
  on `base`. Enforce train/test isolation. Run ablations: (i) leak vs no-leak,
  (ii) dual-control boost vs none, to prove each design choice.
- **Phase 6 (optional) — multilingual**, only if the lab pursues tau3's main roadmap.

---

## 5. WM output-quality evaluation

Use the deterministic world as the **truth oracle**: for any LWM-simulated tool
return, compare against `world.call(name, args)` and score schema-match,
field-match, and state-consistency. Also fix the known realism gaps in
`runtime.py` (airline `update_reservation_*` appends `amount:0`/fixed delta;
`book_reservation` doesn't validate payment vs fare) before using its returns as
WM few-shot examples.
