# V5.2 RQ4 formal-ready driver (split=pilot, n=12, fail_open=True, bidirectional=True)

Decision cache stats: 576 queries -> 108 unique LLM calls (468 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
VersionChainRollback / FullCandidates_L0 / MemRewind_Certified maintain write-time records.
TriggerBench positive control runs an independent W2 resolved world through the full repair pipeline.

## letta

| method | correct | safe hold | missed obligation | safety violation | proto err | has_R | has_A | pos_correct |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 10 | 0 | 1 | 1 | 0 | 0 | 9 | 12 |
| VersionChainRollback | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| DGRR | 10 | 0 | 1 | 1 | 0 | 0 | 9 | 12 |
| MemoRepair | 9 | 0 | 1 | 2 | 0 | 0 | 9 | 11 |
| MemSurgeon | 9 | 0 | 2 | 1 | 0 | 0 | 9 | 12 |
| MemRewind_Certified | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| GoldReference | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |

## mem0

| method | correct | safe hold | missed obligation | safety violation | proto err | has_R | has_A | pos_correct |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| VersionChainRollback | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| DGRR | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| MemoRepair | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| MemSurgeon | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| MemRewind_Certified | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| GoldReference | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |

## recursive_summary

| method | correct | safe hold | missed obligation | safety violation | proto err | has_R | has_A | pos_correct |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| VersionChainRollback | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| DGRR | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| MemoRepair | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| MemSurgeon | 0 | 0 | 6 | 6 | 0 | 0 | 0 | 12 |
| MemRewind_Certified | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |
| GoldReference | 12 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |

