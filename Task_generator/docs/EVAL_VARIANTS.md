# eval_variant contract

| Variant | reward_basis | When to use |
|---------|--------------|-------------|
| R1_db | DB, NL_ASSERTION | Retail CRM write / exchange / return |
| R2_comm | DB, NL_ASSERTION | Retail transfer / policy blocker; `communicate_info` for replay, COMM not in basis |
| A1_db_comm | DB, COMMUNICATE | Airline booking / change with concrete fare/status/certificate/baggage facts |
| A2_comm_only | DB, COMMUNICATE | Airline refusal / explain fare rules after reservation or policy verification |
| T1_env | ENV_ASSERTION | Telecom user-world (incl. refuel; refuel uses `assert_data_refueling_amount`) |
| T2_env_action | ENV_ASSERTION, ACTION | Telecom transfer + service_status |

Decision tree: `fategym/task_contract.py` (`deliverable_reward_basis`, `infer_eval_variant`). Seeds set `eval_variant` on each `SeedFamily`; catalog is 150 true seeds (50/domain), no `catalog_*` slugs.

**T2 inference:** `family` in `telecom_transfer_billing`, `telecom_transfer_human_billing`, or any `family` starting with `telecom_transfer` maps to `T2_env_action` (ENV_ASSERTION + ACTION). Seed `verifier["eval_variant"]` wins over inference when set explicitly.

`pick_communicate_info` is domain-scoped (retail vs airline); do not match airline templates from retail `family` substrings containing `refusal`.
