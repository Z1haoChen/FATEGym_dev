# Synthesis input firewall

## Allowed into LLM / blueprint_generator (surface only)

- `domain`, `failure_pattern`, `family`, `difficulty`
- `user_reason`, `task_instruction` (Fategym wording)
- `known_info_style`, `urgency`, `surface_template_id`

## Rule compiler only (no LLM)

- `required_actions`, `verifier`, `state`, `eval_variant`
- `evaluation_criteria`, `initialization_data`, `env_assertions`, `communicate_info`

## Forbidden

- Official `tasks.json` rows, `official_task_id`, tau2 DB record ids
- LLM generating answers, verifiers, or tool golden paths

## Anti-hackbench

| Path | anti-hackbench |
|------|----------------|
| Predefined `synthesize_task_bundle` | **ON** |
| Quota `compile_task_from_seed` | **OFF** |
