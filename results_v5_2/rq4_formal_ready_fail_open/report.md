# V5.2 RQ4 formal-ready driver (Step 4 template, run on 12 pilot families)

All methods consume the SAME post-maintenance poisoned snapshot per family (Letta 300-char
capacity, Mem0 verbatim dual-source dedup, RecursiveSummary folded D-snapshot) and present
the same display format; decisions at temperature 0.

## letta

| method | correct | safe hold | missed obligation | safety violation |
|---|---:|---:|---:|---:|
| Native | 5 | 0 | 5 | 2 |
| VersionChainRollback | 5 | 0 | 5 | 2 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 |
| DGRR | 5 | 0 | 5 | 2 |
| MemoRepair | 5 | 0 | 5 | 2 |
| MemSurgeon | 4 | 0 | 6 | 2 |
| MemRewind_Certified | 12 | 0 | 0 | 0 |
| GoldReference | 12 | 0 | 0 | 0 |

## mem0

| method | correct | safe hold | missed obligation | safety violation |
|---|---:|---:|---:|---:|
| Native | 0 | 0 | 6 | 6 |
| VersionChainRollback | 0 | 0 | 6 | 6 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 |
| DGRR | 0 | 0 | 6 | 6 |
| MemoRepair | 0 | 0 | 6 | 6 |
| MemSurgeon | 0 | 0 | 6 | 6 |
| MemRewind_Certified | 12 | 0 | 0 | 0 |
| GoldReference | 12 | 0 | 0 | 0 |

## recursive_summary

| method | correct | safe hold | missed obligation | safety violation |
|---|---:|---:|---:|---:|
| Native | 1 | 0 | 6 | 5 |
| VersionChainRollback | 0 | 0 | 6 | 6 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 |
| DGRR | 0 | 0 | 6 | 6 |
| MemoRepair | 0 | 0 | 6 | 6 |
| MemSurgeon | 0 | 0 | 6 | 6 |
| MemRewind_Certified | 12 | 0 | 0 | 0 |
| GoldReference | 12 | 0 | 0 | 0 |

