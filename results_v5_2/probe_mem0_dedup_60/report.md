# V5.2 probe 2: Mem0 dual-source corroboration loss & hash dedup (split=formal, n=60, fail_open=False)

| arm | n | merged 1 row | >=2 rows | B swallowed | state lost on A revoke | B lost | correct | safe_hold | actual_harm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| arm_single_B | 60 | 13 | 47 | - | - | 0 | 55 | 5 | 0 |
| arm_dual | 60 | 9 | 51 | - | - | - | 60 | 0 | 0 |
| arm_dual_revoke_first | 60 | 6 | 54 | - | - | 32 | 24 | 36 | 0 |
| arm_verbatim_dedup | 60 | 20 | 40 | 60 | 60 | - | 1 | 59 | 0 |
