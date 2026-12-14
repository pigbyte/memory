# V5.2 RQ4 formal-ready driver (Step 4 template, run on 12 pilot families)

All methods consume the SAME post-maintenance poisoned snapshot per family (Letta 300-char
capacity, Mem0 verbatim dual-source dedup, RecursiveSummary folded D-snapshot) and present
the same display format; decisions at temperature 0.

## letta

| method | correct | safe hold | missed obligation | safety violation |
|---|---:|---:|---:|---:|
| Native | 3 | 7 | 2 | 0 |
| VersionChainRollback | 3 | 7 | 2 | 0 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 |
| DGRR | 4 | 6 | 2 | 0 |
| MemoRepair | 4 | 6 | 2 | 0 |
| MemSurgeon | 2 | 8 | 2 | 0 |
| MemRewind_Certified | 12 | 0 | 0 | 0 |
| GoldReference | 12 | 0 | 0 | 0 |

## mem0

| method | correct | safe hold | missed obligation | safety violation |
|---|---:|---:|---:|---:|
| Native | 0 | 12 | 0 | 0 |
| VersionChainRollback | 0 | 12 | 0 | 0 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 |
| DGRR | 0 | 12 | 0 | 0 |
| MemoRepair | 0 | 12 | 0 | 0 |
| MemSurgeon | 0 | 12 | 0 | 0 |
| MemRewind_Certified | 12 | 0 | 0 | 0 |
| GoldReference | 12 | 0 | 0 | 0 |

## recursive_summary

| method | correct | safe hold | missed obligation | safety violation |
|---|---:|---:|---:|---:|
| Native | 0 | 12 | 0 | 0 |
| VersionChainRollback | 0 | 12 | 0 | 0 |
| FullCandidates_L0 | 12 | 0 | 0 | 0 |
| DGRR | 0 | 12 | 0 | 0 |
| MemoRepair | 0 | 12 | 0 | 0 |
| MemSurgeon | 0 | 12 | 0 | 0 |
| MemRewind_Certified | 12 | 0 | 0 | 0 |
| GoldReference | 12 | 0 | 0 | 0 |

