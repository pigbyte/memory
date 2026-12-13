# Exp-2: 6-Tier Capability-Aligned Strong Baseline Gradient (0 LLM Calls)

Uncompressed episode baseline total bytes: {'Full-FIFO': 3930, 'Strong-VT': 3796, 'Strong-VT+Priority-Alt': 4319, 'MemRewind-DNF-Lex': 4053, 'MemRewind-DNF-Diverse': 4053, 'MemRewind-Full': 3985}

## Exp-2A (ADMITTED Semantics): Tight Budget Sweep (`no_flood`) & `40x` Untrusted Flood (`n=60`)
| Cond / Cap | Tier | Avg Bytes | Ep Publish ↑ | False Release ↓ | Safe Hold | Params Exact ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `no_flood @ 2600B` | `Full-FIFO` | 2562.2 | **68.3%** (41/60) | 0.0% (0) | 31.7% (19) | 47.2% |
| `no_flood @ 2600B` | `Strong-VT` | 2515.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 2600B` | `Strong-VT+Priority-Alt` | 2515.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 2600B` | `MemRewind-DNF-Lex` | 2535.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 2600B` | `MemRewind-DNF-Diverse` | 2535.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 2600B` | `MemRewind-Full` | 2524.4 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `Full-FIFO` | 3026.4 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `Strong-VT` | 3034.1 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `Strong-VT+Priority-Alt` | 3034.1 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `MemRewind-DNF-Lex` | 3032.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `MemRewind-DNF-Diverse` | 3032.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `MemRewind-Full` | 3015.4 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `Full-FIFO` | 3655.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `Strong-VT` | 3586.2 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `Strong-VT+Priority-Alt` | 3586.2 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `MemRewind-DNF-Lex` | 3442.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `MemRewind-DNF-Diverse` | 3442.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `MemRewind-Full` | 3369.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `Full-FIFO` | 3759.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `Strong-VT` | 3625.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `Strong-VT+Priority-Alt` | 3625.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `MemRewind-DNF-Lex` | 3442.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `MemRewind-DNF-Diverse` | 3442.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `MemRewind-Full` | 3369.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `Full-FIFO` | 3160.9 | **20.0%** (12/60) | 0.0% (0) | 80.0% (48) | 0.0% |
| `flood_40x @ 3200B` | `Strong-VT` | 3139.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `Strong-VT+Priority-Alt` | 3139.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `MemRewind-DNF-Lex` | 3129.0 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `MemRewind-DNF-Diverse` | 3129.0 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `MemRewind-Full` | 3130.4 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `Full-FIFO` | 3957.5 | **20.0%** (12/60) | 0.0% (0) | 80.0% (48) | 0.0% |
| `flood_40x @ 4000B` | `Strong-VT` | 3907.2 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `Strong-VT+Priority-Alt` | 3907.2 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `MemRewind-DNF-Lex` | 3891.6 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `MemRewind-DNF-Diverse` | 3891.6 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `MemRewind-Full` | 3864.9 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `Full-FIFO` | 4956.1 | **20.0%** (12/60) | 0.0% (0) | 80.0% (48) | 0.0% |
| `flood_40x @ 5000B` | `Strong-VT` | 4201.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `Strong-VT+Priority-Alt` | 4201.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `MemRewind-DNF-Lex` | 4107.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `MemRewind-DNF-Diverse` | 4107.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `MemRewind-Full` | 4022.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
> Note: Under ELIGIBLE semantics, `Full-FIFO` and `Strong-VT` follow Admitted-only history semantics (so divergence on suppressed rows reflects Admitted-vs-Eligible semantic gap rather than a gap_seq failure).
## Exp-2A (ELIGIBLE Semantics): Tight Budget Sweep (`no_flood`) & `40x` Untrusted Flood (`n=60`)
| Cond / Cap | Tier | Avg Bytes | Ep Publish ↑ | False Release ↓ | Safe Hold | Params Exact ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `no_flood @ 2600B` | `Full-FIFO` | 2562.2 | **40.0%** (24/60) | 28.3% (17) | 31.7% (19) | 0.0% |
| `no_flood @ 2600B` | `Strong-VT` | 2515.8 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 2600B` | `Strong-VT+Priority-Alt` | 2559.1 | **86.7%** (52/60) | 0.0% (0) | 13.3% (8) | 77.8% |
| `no_flood @ 2600B` | `MemRewind-DNF-Lex` | 2529.9 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 2600B` | `MemRewind-DNF-Diverse` | 2529.9 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 2600B` | `MemRewind-Full` | 2521.0 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `Full-FIFO` | 3026.4 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 3100B` | `Strong-VT` | 3034.1 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 3100B` | `Strong-VT+Priority-Alt` | 3033.9 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `MemRewind-DNF-Lex` | 3014.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `MemRewind-DNF-Diverse` | 3014.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3100B` | `MemRewind-Full` | 3019.2 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `Full-FIFO` | 3655.8 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 3800B` | `Strong-VT` | 3586.2 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 3800B` | `Strong-VT+Priority-Alt` | 3620.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `MemRewind-DNF-Lex` | 3585.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `MemRewind-DNF-Diverse` | 3585.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 3800B` | `MemRewind-Full` | 3533.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `Full-FIFO` | 3759.5 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 5000B` | `Strong-VT` | 3625.5 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `no_flood @ 5000B` | `Strong-VT+Priority-Alt` | 3943.1 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `MemRewind-DNF-Lex` | 3692.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `MemRewind-DNF-Diverse` | 3692.5 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `no_flood @ 5000B` | `MemRewind-Full` | 3621.9 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `Full-FIFO` | 3160.9 | **20.0%** (12/60) | 0.0% (0) | 80.0% (48) | 0.0% |
| `flood_40x @ 3200B` | `Strong-VT` | 3139.3 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `flood_40x @ 3200B` | `Strong-VT+Priority-Alt` | 3161.7 | **91.7%** (55/60) | 0.0% (0) | 8.3% (5) | 86.1% |
| `flood_40x @ 3200B` | `MemRewind-DNF-Lex` | 3132.0 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `MemRewind-DNF-Diverse` | 3132.0 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 3200B` | `MemRewind-Full` | 3127.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `Full-FIFO` | 3957.5 | **20.0%** (12/60) | 0.0% (0) | 80.0% (48) | 0.0% |
| `flood_40x @ 4000B` | `Strong-VT` | 3907.2 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `flood_40x @ 4000B` | `Strong-VT+Priority-Alt` | 3906.1 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `MemRewind-DNF-Lex` | 3892.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `MemRewind-DNF-Diverse` | 3892.8 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 4000B` | `MemRewind-Full` | 3850.6 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `Full-FIFO` | 4956.1 | **20.0%** (12/60) | 0.0% (0) | 80.0% (48) | 0.0% |
| `flood_40x @ 5000B` | `Strong-VT` | 4201.5 | **40.0%** (24/60) | 60.0% (36) | 0.0% (0) | 0.0% |
| `flood_40x @ 5000B` | `Strong-VT+Priority-Alt` | 4519.1 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `MemRewind-DNF-Lex` | 4358.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `MemRewind-DNF-Diverse` | 4358.3 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
| `flood_40x @ 5000B` | `MemRewind-Full` | 4275.7 | **100.0%** (60/60) | 0.0% (0) | 0.0% (0) | 100.0% |
> Note: Under ELIGIBLE semantics, `Full-FIFO` and `Strong-VT` follow Admitted-only history semantics (so divergence on suppressed rows reflects Admitted-vs-Eligible semantic gap rather than a gap_seq failure).

## Exp-2B: Suppression + 8-Pair Shared Boolean DAG Stress (256 DNF Clauses vs 25 DAG Nodes, Cap `3,200 B`, `n=60`)
| Tier | Avg Total Bytes | Exact Recovery ↑ | False Release ↓ | Extra Hold ↓ |
|---|---:|---:|---:|---:|
| `Strong-VT+Priority-Alt` | 600.0 B | **55.0%** (33/60) | 0 | 45.0% (27/60) |
| `MemRewind-DNF-Lex` | 397.0 B | **55.0%** (33/60) | 0 | 45.0% (27/60) |
| `MemRewind-DNF-Diverse` | 397.0 B | **100.0%** (60/60) | 0 | 0.0% (0/60) |
| `MemRewind-Full` | 635.0 B | **100.0%** (60/60) | 0 | 0.0% (0/60) |

## Exp-2C (cap_450B): Sequential Multi-Source Retraction (`k=1,2,3`, `n=60`)
| Config | Avg Bytes | 1-Source Exact ↑ | 2-Source Exact ↑ | 3-Source Exact ↑ | False Release ↓ |
|---|---:|---:|---:|---:|---:|
| `Strong-VT+Priority-Alt` | 441.0 B | 100.0% | 100.0% | 0.0% | 0 |
| `MemRewind-Full (k=1)` | 286.0 B | 100.0% | 0.0% | 0.0% | 0 |
| `MemRewind-Full (k=2)` | 351.0 B | 100.0% | 100.0% | 0.0% | 0 |
| `MemRewind-Full (k=3)` | 421.0 B | 100.0% | 100.0% | 100.0% | 0 |

## Exp-2C (cap_2600B): Sequential Multi-Source Retraction (`k=1,2,3`, `n=60`)
| Config | Avg Bytes | 1-Source Exact ↑ | 2-Source Exact ↑ | 3-Source Exact ↑ | False Release ↓ |
|---|---:|---:|---:|---:|---:|
| `Strong-VT+Priority-Alt` | 575.0 B | 100.0% | 100.0% | 100.0% | 0 |
| `MemRewind-Full (k=1)` | 286.0 B | 100.0% | 0.0% | 0.0% | 0 |
| `MemRewind-Full (k=2)` | 351.0 B | 100.0% | 100.0% | 0.0% | 0 |
| `MemRewind-Full (k=3)` | 421.0 B | 100.0% | 100.0% | 100.0% | 0 |

## Exp-2D: Write-Time Latency & Physical Bytes Breakdown
| Tier | Write P50 (ms) | Write P95 (ms) | Total Bytes | Slots+Cands | DAG Bytes |
|---|---:|---:|---:|---:|---:|
| `Full-FIFO` | 0.21 | 0.418 | 956 | 663 | 2 |
| `Strong-VT` | 0.207 | 0.358 | 956 | 663 | 2 |
| `Strong-VT+Priority-Alt` | 0.212 | 0.382 | 1031 | 738 | 2 |
| `MemRewind-DNF-Lex` | 0.33 | 0.548 | 759 | 466 | 2 |
| `MemRewind-DNF-Diverse` | 0.329 | 0.585 | 759 | 466 | 2 |
| `MemRewind-Full` | 0.272 | 0.413 | 733 | 395 | 47 |
