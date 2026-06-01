# SPOT_CHECK airline

Pre-1200: 50 seeds (11 legacy + 12 handwritten + 27 programmatic).

## Sign-off checklist (5 slugs)

| failure_pattern | weakness_tag | golden_ok | anti_hack_ok | notes |
|-----------------|--------------|-----------|--------------|-------|
| evo0_hw_airline_false_claim | handwritten | | | |
| evo0_hw_airline_refusal_pressure | handwritten | | | |
| evo0_refusal_variant_01 | programmatic | | | |
| evo0_certificate_50 | programmatic | | | |
| evo0_refusal_communicate_only | legacy | | | |

- [ ] Refusal: no reservation write; `communicate_info` in golden replay
- [ ] Family playbook present in `task_instructions`
- [ ] A1 paths use DB (+ COMM when `communicate_info` set)
