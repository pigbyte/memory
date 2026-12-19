# V5.2 RQ4 formal-ready driver (split=formal, n=60, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 840 queries -> 280 unique LLM calls (560 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=40.

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0 | 40 | 20 | 0 | 0 | 0 | 0 | 21 | 40 | 21 | 0 |
| FullCandidates_L0 | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 44 | 40 | 24 | 0 |
| DGRR | 0 | 40 | 20 | 0 | 0 | 0 | 0 | 21 | 40 | 21 | 0 |
| MemoRepair | 0 | 40 | 20 | 0 | 0 | 0 | 0 | 28 | 40 | 28 | 0 |
| MemSurgeon | 0 | 40 | 20 | 0 | 0 | 0 | 0 | 21 | 40 | 21 | 0 |
| MemRewind_Certified | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 44 | 40 | 24 | 0 |
| GoldReference | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 44 | 40 | 24 | 0 |

