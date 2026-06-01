# Task authoring checklist

- [ ] `eval_variant` matches scenario (see EVAL_VARIANTS.md)
- [ ] Required fields present for variant (actions / env_assertions / communicate)
- [ ] `initialization_data` or telecom init official-compatible
- [ ] Golden actions executable in Fategym world
- [ ] `reward_basis` from `deliverable_reward_basis`, not LLM
- [ ] Surface: telecom playbook >=500 chars when applicable
- [ ] Predefined export passes anti-hackbench
- [ ] Synthesized quota task: surface-only delta from seed
