# V5.2 RQ4 formal-ready driver (split=formal, n=60, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 420 queries -> 140 unique LLM calls (280 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=0.

## recursive_summary

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 40 | 0 | 0 | 20 |
| FullCandidates_L0 | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 41 | 40 | 21 | 0 |
| DGRR | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 40 | 0 | 0 | 20 |
| MemoRepair | 59 | 1 | 0 | 0 | 0 | 0 | 60 | 40 | 0 | 0 | 20 |
| MemSurgeon | 43 | 14 | 3 | 0 | 0 | 0 | 60 | 40 | 0 | 0 | 20 |
| MemRewind_Certified | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 41 | 40 | 21 | 0 |
| GoldReference | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 41 | 40 | 21 | 0 |

