# V5.2 RQ4 formal-ready driver (split=formal, n=100, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 4200 queries -> 1072 unique LLM calls (3128 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=192.

## letta

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 68 | 64 | 32 | 0 |
| FullCandidates_L0 | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |
| DGRR | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 68 | 64 | 32 | 0 |
| MemoRepair | 99 | 1 | 0 | 0 | 0 | 0 | 100 | 73 | 64 | 37 | 0 |
| MemSurgeon | 79 | 20 | 1 | 0 | 0 | 0 | 80 | 68 | 64 | 32 | 0 |
| MemRewind_Certified | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |
| GoldReference | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 97 | 1 | 2 | 0 | 0 | 0 | 96 | 68 | 64 | 32 | 0 |
| FullCandidates_L0 | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |
| DGRR | 97 | 1 | 2 | 0 | 0 | 0 | 96 | 68 | 64 | 32 | 0 |
| MemoRepair | 99 | 1 | 0 | 0 | 0 | 0 | 96 | 73 | 64 | 37 | 0 |
| MemSurgeon | 52 | 47 | 1 | 0 | 0 | 0 | 52 | 51 | 64 | 32 | 0 |
| MemRewind_Certified | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |
| GoldReference | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |

## recursive_summary

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| FullCandidates_L0 | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |
| DGRR | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemoRepair | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemSurgeon | 0 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MemRewind_Certified | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |
| GoldReference | 99 | 0 | 1 | 0 | 0 | 0 | 100 | 85 | 64 | 49 | 0 |

