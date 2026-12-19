# V5.2 RQ4 formal-ready driver (split=formal, n=60, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 840 queries -> 228 unique LLM calls (612 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=0.

## letta

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 59 | 1 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| FullCandidates_L0 | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| DGRR | 59 | 1 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| MemoRepair | 59 | 1 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| MemSurgeon | 44 | 16 | 0 | 0 | 0 | 0 | 45 | 38 | 40 | 18 | 0 |
| MemRewind_Certified | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| GoldReference | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 58 | 2 | 0 | 0 | 0 | 0 | 56 | 38 | 40 | 18 | 0 |
| FullCandidates_L0 | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| DGRR | 58 | 2 | 0 | 0 | 0 | 0 | 56 | 38 | 40 | 18 | 0 |
| MemoRepair | 59 | 1 | 0 | 0 | 0 | 0 | 56 | 38 | 40 | 18 | 0 |
| MemSurgeon | 33 | 27 | 0 | 0 | 0 | 0 | 33 | 30 | 40 | 18 | 0 |
| MemRewind_Certified | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |
| GoldReference | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 38 | 40 | 18 | 0 |

