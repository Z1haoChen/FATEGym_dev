# FATEGym predefined-task curation standard (top-journal, tau2/tau3-faithful)

Every predefined task is hand-authored and must pass this 7-question interrogation
BEFORE it is accepted. No automated content generation; the deterministic world +
rule compiler supply only the *validated machinery* (DB state, gold actions,
verifier), never the user-facing wording.

## The 7 questions (asked per task, before commit)
1. **Real business?** Is this a scenario tau2's same domain would actually contain?
   (retail returns/exchanges/order edits; airline rebook/baggage/compensation;
   telecom device troubleshooting.)
2. **Similar but different?** Same business *type* as tau2, but all entities,
   numbers, and wording are new — never copied from tau2 tasks.
3. **Difficulty lives in `reason_for_call`?** The challenge comes from realistic
   business contingencies (multiple items, "if X is unavailable then Y",
   constraints), not from stacked instructions. (This mirrors real tau2, e.g.
   "exchange the keyboard for clicky switches; if no clicky+RGB+full-size, take no
   backlight".)
4. **Zero solution leak?** User-visible text never names a tool, a step, an order
   of operations, or "verify first / calculate first". The agent plan lives only in
   the internal gold actions.
5. **`task_instructions` shape is correct?**
   - retail / airline (single-control): ONE short behavioural/persona line
     (e.g. "You are detail-oriented and want it handled in one call").
   - telecom (dual-control): the tau2 grounding template — answer device questions
     ONLY from device tool-call results, never fabricate, state the resolution
     criterion and willingness limits. (This is long by design, ~tau2 length.)
6. **Length matches tau2?** retail ~470, airline ~540, telecom ~1200 chars of
   visible instruction text (±).
7. **Teaches weakness-correction?** The task's failure_pattern is explicit and its
   verifier (gold actions / env_assertions / DB) can decide success, so the model
   can learn the behaviour it must correct.

## Field allocation (learned from real tau2 tasks)
- `reason_for_call`: the rich, specific business goal + contingencies (carries the difficulty).
- `known_info`: identity only ("You are <name> in zip <zip>" / email). NOT order/item IDs.
- `unknown_info`: progressive disclosure — "if the agent asks X, say Y" (validated, supplies the facts the gold actions need; never the procedure).
- `task_instructions`: behavioural line (single-control) or grounding template (telecom).
- `persona`: temperament, optional.
- `initial_state` / `evaluation_criteria`: validated machinery (reused as ground truth).

## Tools
Agent-facing tool schemas are byte-identical to tau2 (retail 16 / airline 14 /
telecom 13). Only the WM-simulated device tools differ. Tool *responses* and DB
*content* are FATEGym-owned (different from tau2).
