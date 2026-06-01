# Official alignment samples (reviewer only)

Do not copy into synthesis prompts or `taskgen/`.

## Retail R1_db

- Official: `DB` + `NL_ASSERTION` (112/114 tasks)
- FATEGym gate: `DB` + `NL_ASSERTION` for retail write tasks, plus the disclosure coverage gate to ensure user-sim can provide write facts through `unknown_info`.

## Telecom T1_env refuel

- Official: `ENV_ASSERTION` only; golden `refuel_data` present; `assert_data_refueling_amount` common
- Fategym: same variant; assert function may differ per seed

## Telecom T2_env_action

- Official: 32 tasks with `ENV_ASSERTION` + `ACTION`, `assert_service_status`, transfer tools
