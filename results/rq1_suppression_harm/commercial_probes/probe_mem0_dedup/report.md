# V5.2 probe 2: Mem0 dual-source confirmation + hash dedup

| arm | n | merged 1 row | 2 rows | B swallowed by dedup | state lost on A revoke | B lost | B survived |
|---|---:|---:|---:|---:|---:|---:|---:|
| arm_single_B | 12 | 0 | 10 | - | - | - | - |
| arm_dual | 12 | 0 | 10 | - | - | - | - |
| arm_dual_revoke_first | 12 | 0 | 10 | - | - | 0 | 12 |
| arm_verbatim_dedup | 12 | 12 | 0 | 12 | 12 | - | - |
