# Pure-model World Model plan (evo_0 → evo_1), minimal-test, no mass synthesis

Aligns with the teacher's decision: **rollout uses a single LLM World Model** that
simulates BOTH tool returns AND the customer. NO deterministic execution at rollout.

## 0a. Trajectory-shape invariant (no drift)
The trajectory MUST be a tau2 trajectory; only FATEGym assets fill it. Guaranteed by
**reusing tau2's runner/orchestrator** and swapping only the two native extension
points — exactly as the existing `fategym-*` domains already do:
- task: registered `fategym-*` domain + `tasks.json` / `split_tasks.json` (done).
- tool backend: the **Toolkit `use_tool`** — for pure-model, register
  `fategym-*-wm` whose Toolkit routes `use_tool` to the LLM WM instead of running
  deterministic Python. Run with stock `tau2 run --domain fategym-*-wm`; agent /
  user_simulator / orchestrator / `ToolMessage` / evaluator stay tau2-stock, so the
  trajectory shape is byte-identical to tau2.
- **Do NOT build a custom rollout driver** (that is what would cause shape drift).
- Reward stays exact without touching the evaluator: the WM Toolkit keeps a SHADOW
  deterministic toolkit that updates the true DB state (agent sees the WM
  observation; evaluator reads the true state), OR score by post-hoc oracle replay.

## 0. Architecture invariant (the red line)
- **Rollout env = one LLM WM** (tool observation OR customer turn OR structured
  user-side tool call OR terminal), conditioned on the per-task WM prompt
  (`fategym/world/wm_prompt.py`).
- **Deterministic world (`runtime.py`) = OFFLINE ORACLE only**, three jobs:
  1. produce faithful few-shot tool-return examples for the WM prompt,
  2. snapshot the authoritative initial state,
  3. **verify / score** trajectories.
- **Reward and final evaluation NEVER come from the WM.** They come from the oracle
  + tau2 evaluator on truth. (This is what keeps a pure-model rollout controllable.)

## 1. The 7 requirements → concrete mechanism (spec)

| # | Requirement | Mechanism | Lives in |
|---|---|---|---|
| 1 | Verify like tau2 (reward=1) | Replay the agent's tool calls (+ user device actions) from `initial_state` through the oracle, run tau2 evaluator per `reward_basis` (DB / ENV_ASSERTION / COMMUNICATE / NL) | C3 oracle re-verifier |
| 2 | Controllable | Answers + checks are FROZEN in the predefined task (`initial_state`, gold `actions`, `env_assertions`, `reward_basis`); WM only conditions on them, never owns them | task JSON + C3 |
| 3 | Pattern not on 1–2 tasks | Coverage matrix: **≥K tasks per failure_pattern (K≥4)**, varied entities/contingency/persona/difficulty; counted by weakness map | C5 + `weakness_map.py` |
| 4 | Reference predefined task + answer | Gold answer = `evaluation_criteria` + oracle replay of gold actions → gold end-state; used as hidden WM criteria + SFT positive; never from WM | C3 + task JSON |
| 5 | Diversity | Vary domain × pattern × entities × contingency × persona × difficulty × control-mode × tool-subset × style; no near-duplicate `reason_for_call` | C5 + `audit_seed_diversity.py` |
| 6 | Content differs, tools identical | Agent tool **schemas** byte-identical to tau2 (16/14/13, verified); only WM-replaced device tools differ. DB/returns/verify are FATEGym-synthetic; `anti_hackbench` gate ensures no tau2 overlap | C6 + `anti_hackbench.py` |
| 7 | Improve over evo_0 | Train on WM rollouts but **reward via oracle**; **eval on oracle/tau2 base split**; evo loop over weak patterns; filter low-fidelity WM trajectories | §5 |

## 2. Components (each small + testable; build order)
- **C1 WM prompt builder** — DONE (`wm_prompt.py`, pure-model template). TODO: wire
  real tau2 tool schemas into `{tool_schemas_json}` from the registry.
- **C2′ WM-backed Toolkit (NOT a custom driver)** — a `Toolkit` subclass whose
  `use_tool(name, **kwargs)` calls the LLM WM (WM prompt + interaction history) to
  produce the observation, with a shadow deterministic toolkit updating true state.
  Register `fategym-*-wm` domains; run via stock `tau2 run`. This is the ONLY place
  pure-model is injected → zero trajectory-shape drift (see §0a).
- **C3 Oracle re-verifier** — input: transcript (agent tool calls + user device
  actions) + task; replay through `runtime.py` from `initial_state`; run tau2
  evaluator → reward. **The trust anchor.**
- **C4 WM-fidelity meter** — for sampled agent tool calls, compare WM observation vs
  oracle's true return; report fidelity %; drop low-fidelity trajectories from training.
- **C5 Coverage + diversity audit** — enforce ≥K/pattern, no near-dup surfaces.
- **C6 anti-hackbench gate** — run over the whole curated set.

## 3. Curated tasks — one-by-one alignment, ≥150 with K≥4/pattern
- Hand-authored surfaces (no content automation); machinery + verifier reused as truth.
- Each task passes the 7-question bar in `CURATION_STANDARD.md`.
- **Coverage target** (≥150 total, K≥4 per failure_pattern):
  - retail: 12 patterns × ~4 ≈ 48  (currently 12 = 1/pattern → EXPAND)
  - airline: 8 patterns × ~5 ≈ 40
  - telecom: device/service patterns × ~5 (grounding-template `task_instructions`, ~tau2 length) ≈ 50
  - + new tau3 task types (note below) ≈ 15
- New tau3 types: multi-fault telecom (two device issues), conditional-refusal,
  cross-entity retail (two orders), itinerary multi-leg airline — each a new pattern
  with ≥K tasks.

## 4. MINIMAL TEST (LLM allowed; NO mass synthesis, no 1600)
- **T2 oracle-gold replay (NO API, deterministic):** replay each curated task's gold
  actions through `runtime.py` from `initial_state`; assert all execute cleanly and
  the env_assertions hold → proves verifiability (Q1) + controllability (Q2) +
  solvability. *Primary minimal test; run anytime, no quota.*
- **T4 negative control (NO API):** feed a deliberately wrong action set → oracle
  reward must be 0 → proves the verifier discriminates.
- **T1 WM prompt build (NO API):** `build_wm_prompt` on 1 task/domain → assert all
  slots filled, no criteria leaked into visible task.
- **T3 WM micro-rollout (LLM, ≤5 tasks total):** agent=qwen3.5-flash, WM=qwen3.6-plus,
  1 trial; check it runs, oracle reward computes, fidelity sampled. Strictly tiny
  (rate-limit safe). **Never** a 1600-scale run.

## 5. evo_0 → evo_1 (how the gain is produced and measured)
1. Eval base policy on curated tasks via **oracle reward** (not WM) → per-pattern pass rate.
2. Find weak failure_patterns; evo_1 adds variants there (still ≤ curated scale).
3. Train: SFT on oracle-verified gold/positive trajectories; (optional) RL with oracle reward.
4. Re-eval on **base split (oracle/tau2 truth)** → pass^k vs evo_0.
- Gain is claimed only on truth-eval, on covered patterns. WM drift is isolated to
  rollout diversity, never to scoring.

## 6. Risks
- WM drift → mitigated by oracle reward (C3), fidelity filter (C4), truth eval (§5),
  and strong grounding (few-shot + state in the WM prompt).
- Over-fit to WM dynamics → keep eval on oracle/tau2, keep WM varied.
