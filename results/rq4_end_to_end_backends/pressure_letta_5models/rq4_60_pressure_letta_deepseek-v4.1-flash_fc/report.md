# V5.2 RQ4 formal-ready driver (split=formal, n=60, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 840 queries -> 346 unique LLM calls (494 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=40.

## letta

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 34 | 22 | 2 | 1 | 1 | 0 | 40 | 33 | 40 | 19 | 0 |
| FullCandidates_L0 | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 52 | 40 | 32 | 0 |
| DGRR | 34 | 22 | 2 | 1 | 1 | 0 | 40 | 33 | 40 | 19 | 0 |
| MemoRepair | 35 | 22 | 2 | 1 | 0 | 0 | 40 | 35 | 40 | 21 | 0 |
| MemSurgeon | 34 | 24 | 0 | 1 | 1 | 0 | 37 | 33 | 40 | 19 | 0 |
| MemRewind_Certified | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 52 | 40 | 32 | 0 |
| GoldReference | 60 | 0 | 0 | 0 | 0 | 0 | 60 | 52 | 40 | 32 | 0 |

