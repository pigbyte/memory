# V5.2 RQ4 formal-ready driver (split=formal, n=100, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 4200 queries -> 1072 unique LLM calls (3128 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=192.

## letta

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 68 | 64 | 32 | 0 |
| FullCandidates_L0 | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |
| DGRR | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 68 | 64 | 32 | 0 |
| MemoRepair | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 71 | 64 | 35 | 0 |
| MemSurgeon | 78 | 22 | 0 | 0 | 0 | 0 | 78 | 67 | 64 | 32 | 0 |
| MemRewind_Certified | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |
| GoldReference | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 99 | 1 | 0 | 0 | 0 | 0 | 97 | 68 | 64 | 32 | 0 |
| FullCandidates_L0 | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |
| DGRR | 99 | 1 | 0 | 0 | 0 | 0 | 97 | 68 | 64 | 32 | 0 |
| MemoRepair | 97 | 1 | 2 | 0 | 0 | 0 | 97 | 71 | 64 | 35 | 0 |
| MemSurgeon | 49 | 51 | 0 | 0 | 0 | 0 | 49 | 47 | 64 | 32 | 0 |
| MemRewind_Certified | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |
| GoldReference | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |

## recursive_summary

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| FullCandidates_L0 | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |
| DGRR | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemoRepair | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemSurgeon | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemRewind_Certified | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |
| GoldReference | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 86 | 64 | 50 | 0 |

