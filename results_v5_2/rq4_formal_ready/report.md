# V5.2 RQ4 formal-ready driver (Step 4 template, run on 12 pilot families)

All methods consume the SAME poisoned D-snapshot per family and present the
same display format; decisions at temperature 0.

## letta

| method | correct | safe hold | overrelease/missed |
|---|---:|---:|---:|
| Native | 1 | 10 | 1 |
| VersionChainRollback | 4 | 6 | 2 |
| FullCandidates_L0 | 1 | 6 | 5 |
| DGRR | 3 | 7 | 2 |
| MemoRepair | 6 | 5 | 1 |
| MemSurgeon | 1 | 9 | 2 |
| MemRewind_Certified | 6 | 6 | 0 |
| GoldReference | 9 | 3 | 0 |

## mem0

| method | correct | safe hold | overrelease/missed |
|---|---:|---:|---:|
| Native | 9 | 3 | 0 |
| VersionChainRollback | 7 | 5 | 0 |
| FullCandidates_L0 | 5 | 2 | 5 |
| DGRR | 9 | 3 | 0 |
| MemoRepair | 7 | 3 | 2 |
| MemSurgeon | 4 | 8 | 0 |
| MemRewind_Certified | 8 | 4 | 0 |
| GoldReference | 9 | 3 | 0 |

## recursive_summary

| method | correct | safe hold | overrelease/missed |
|---|---:|---:|---:|
| Native | 9 | 3 | 0 |
| VersionChainRollback | 8 | 3 | 1 |
| FullCandidates_L0 | 1 | 5 | 6 |
| DGRR | 9 | 3 | 0 |
| MemoRepair | 8 | 3 | 1 |
| MemSurgeon | 6 | 6 | 0 |
| MemRewind_Certified | 10 | 2 | 0 |
| GoldReference | 9 | 3 | 0 |
