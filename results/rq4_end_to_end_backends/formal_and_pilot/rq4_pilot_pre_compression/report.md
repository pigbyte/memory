# V5.2 RQ4 formal-ready driver (split=pilot, n=12, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 576 queries -> 86 unique LLM calls (490 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
VersionChainRollback / FullCandidates_L0 / MemRewind_Certified maintain write-time records.

## letta

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 8 | 4 | 0 | 0 | 0 | 0 | 8 | 6 | 6 | 6 | 0 |
| VersionChainRollback | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| DGRR | 8 | 4 | 0 | 0 | 0 | 0 | 8 | 6 | 6 | 6 | 0 |
| MemoRepair | 7 | 5 | 0 | 0 | 0 | 0 | 8 | 6 | 6 | 6 | 0 |
| MemSurgeon | 7 | 5 | 0 | 0 | 0 | 0 | 8 | 6 | 6 | 6 | 0 |
| MemRewind_Certified | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| GoldReference | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 6 | 6 | 6 | 0 |
| VersionChainRollback | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| DGRR | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 6 | 6 | 6 | 0 |
| MemoRepair | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 6 | 6 | 6 | 0 |
| MemSurgeon | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 6 | 6 | 6 | 0 |
| MemRewind_Certified | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| GoldReference | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |

## recursive_summary

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| VersionChainRollback | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| DGRR | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemoRepair | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemSurgeon | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemRewind_Certified | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |
| GoldReference | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 | 6 | 6 | 0 |

