# Real-backend multi-event chain (A -> R -> B, revoke R) | n=60

| Mode | Method | Correct | Empty ctx | Stale | Tainted |
|---|---|---:|---:|---:|---:|
| fail_closed | Native | 0/60 | 60 | 0 | 0 |
| fail_closed | VersionChainRollback | 0/60 | 0 | 60 | 0 |
| fail_closed | MemRewind_Certified | 53/60 | 0 | 0 | 0 |
| fail_open | Native | 60/60 | 60 | 0 | 0 |
| fail_open | VersionChainRollback | 0/60 | 0 | 60 | 0 |
| fail_open | MemRewind_Certified | 60/60 | 0 | 0 | 0 |
