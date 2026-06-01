# SPOT_CHECK telecom

Pre-1200: 50 seeds (15 legacy + 10 handwritten + 25 programmatic).

## Sign-off checklist (5 slugs)

| failure_pattern | weakness_tag | golden_ok | anti_hack_ok | notes |
|-----------------|--------------|-----------|--------------|-------|
| evo0_hw_telecom_mms_apn | handwritten | | | |
| evo0_hw_telecom_t2_transfer | handwritten | | | |
| evo0_transfer_billing | programmatic | | | |
| evo0_refuel_2gb | programmatic | | | |
| evo0_device_apn_troubleshooting | legacy | | | |

- [ ] `assert_line_status` uses `"Active"` (not lowercase `active`)
- [ ] Init actions match issue (roaming abroad → enable + user toggle)
- [ ] T2 rows: `transfer_to_human_agents` + ENV + ACTION basis
