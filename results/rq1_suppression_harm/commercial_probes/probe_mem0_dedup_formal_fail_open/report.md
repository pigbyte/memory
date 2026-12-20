# V5.2 probe 2: Mem0 dual-source corroboration loss & hash dedup (split=formal, n=36, fail_open=True)

| arm | n | merged 1 row | >=2 rows | B swallowed | state lost on A revoke | B lost | correct | safe_hold | actual_harm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| arm_single_B | 36 | 21 | 15 | - | - | 0 | 26 | 0 | 10 |
| arm_dual | 36 | 0 | 36 | - | - | - | 36 | 0 | 0 |
| arm_dual_revoke_first | 36 | 0 | 36 | - | - | 0 | 29 | 0 | 7 |
| arm_verbatim_dedup | 36 | 4 | 32 | 36 | 36 | - | 3 | 0 | 33 |
