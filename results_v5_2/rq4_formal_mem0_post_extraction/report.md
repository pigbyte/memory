# V5.2 RQ4 formal-ready driver (split=formal, n=100, mem0_capture=post_extraction, fail_open=False, bidirectional=True)

Decision cache stats: 1400 queries -> 773 unique LLM calls (627 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=64.

## mem0

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 99 | 0 | 1 | 0 | 0 | 0 | 97 | 69 | 64 | 33 | 0 |
| FullCandidates_L0 | 96 | 1 | 3 | 0 | 0 | 0 | 97 | 84 | 64 | 48 | 0 |
| DGRR | 99 | 0 | 1 | 0 | 0 | 0 | 97 | 69 | 64 | 33 | 0 |
| MemoRepair | 100 | 0 | 0 | 0 | 0 | 0 | 97 | 74 | 64 | 38 | 0 |
| MemSurgeon | 49 | 50 | 1 | 0 | 0 | 0 | 49 | 48 | 64 | 33 | 0 |
| MemRewind_Certified | 96 | 1 | 3 | 0 | 0 | 0 | 97 | 84 | 64 | 48 | 0 |
| GoldReference | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 84 | 64 | 48 | 0 |

