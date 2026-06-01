# SPOT_CHECK retail

Pre-1200: 50 seeds (12 legacy + 12 handwritten + 26 programmatic). Gate: `bash ../../scripts/verify_pre1200.sh`.

## Sign-off checklist (5 slugs)

| failure_pattern | weakness_tag | golden_ok | anti_hack_ok | notes |
|-----------------|--------------|-----------|--------------|-------|
| evo0_hw_retail_reason_branch_a | handwritten | | | |
| evo0_hw_retail_communicate_facts | handwritten | | | |
| evo0_zip_return_verified | programmatic | | | |
| evo0_refusal_transfer_boundary | legacy | | | |
| evo0_transfer_delivered_exception | programmatic | | | |

- [ ] Policy: return/cancel paths include `get_order_details`
- [ ] No `payment_method_id` in `known_info` (instructions_only binding)
- [ ] NL assertions are behavioral, not template stubs
