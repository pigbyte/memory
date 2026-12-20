# V5.2 RQ4 formal-ready driver (split=formal, n=100, mem0_capture=pre_compression, fail_open=False, bidirectional=True)

Decision cache stats: 700 queries -> 236 unique LLM calls (464 cache hits).

Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;
FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).
W2 snapshot provenance: real_backend=0, controlled_mechanism=0.

## recursive_summary

| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | w2_L_res | w2_evid | w2_empty |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 36 | 0 | 0 | 0 |
| FullCandidates_L0 | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 89 | 64 | 53 | 0 |
| DGRR | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 36 | 0 | 0 | 0 |
| MemoRepair | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 36 | 0 | 0 | 0 |
| MemSurgeon | 79 | 7 | 14 | 0 | 0 | 0 | 100 | 36 | 0 | 0 | 0 |
| MemRewind_Certified | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 89 | 64 | 53 | 0 |
| GoldReference | 100 | 0 | 0 | 0 | 0 | 0 | 100 | 89 | 64 | 53 | 0 |

