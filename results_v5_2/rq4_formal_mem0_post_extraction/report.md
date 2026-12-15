# V5.2 RQ4 formal-ready driver (split=formal, n=100, mem0_capture=post_extraction, fail_open=False, bidirectional=True)

Decision cache stats: 1400 queries -> 774 unique LLM calls (626 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=64.

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 97 | 1 | 2 | 0 | 0 | 0 | 96 | 69 | 64 | 33 | 0 |
| FullCandidates_L0 | 100 | 0 | 0 | 0 | 0 | 0 | 96 | 87 | 64 | 51 | 0 |
| DGRR | 97 | 1 | 2 | 0 | 0 | 0 | 96 | 69 | 64 | 33 | 0 |
| MemoRepair | 99 | 1 | 0 | 0 | 0 | 0 | 96 | 75 | 64 | 39 | 0 |
| MemSurgeon | 51 | 47 | 2 | 0 | 0 | 0 | 52 | 52 | 64 | 33 | 0 |
| MemRewind_Certified | 100 | 0 | 0 | 0 | 0 | 0 | 96 | 87 | 64 | 51 | 0 |
| GoldReference | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 87 | 64 | 51 | 0 |

