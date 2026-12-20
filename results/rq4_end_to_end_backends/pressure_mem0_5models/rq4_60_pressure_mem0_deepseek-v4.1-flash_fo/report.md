# V5.2 RQ4 formal-ready driver (split=formal, n=60, mem0_capture=pre_compression, fail_open=True, bidirectional=True)

Decision cache stats: 840 queries -> 280 unique LLM calls (560 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=40.

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 1 | 0 | 40 | 19 | 0 | 0 | 0 | 51 | 40 | 33 | 0 |
| FullCandidates_L0 | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 57 | 40 | 37 | 0 |
| DGRR | 1 | 0 | 40 | 19 | 0 | 0 | 0 | 51 | 40 | 33 | 0 |
| MemoRepair | 1 | 0 | 40 | 19 | 0 | 0 | 0 | 49 | 40 | 31 | 0 |
| MemSurgeon | 1 | 0 | 40 | 19 | 0 | 0 | 0 | 51 | 40 | 33 | 0 |
| MemRewind_Certified | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 57 | 40 | 37 | 0 |
| GoldReference | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 57 | 40 | 37 | 0 |

