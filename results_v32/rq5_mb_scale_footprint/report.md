# RQ5 MB-Scale Raw Conversation Footprint Audit on Frozen `RetractV32Engine` (0.5–10.0 MB, 0 LLM Calls)

## Workload A: Bounded Active Tasks (10 Projects / 20 Rules) + MB-Scale Real LoCoMo Chatter & Overwrites
| Raw Dialogue | Turns | Naive All-Facts-CoW | Frozen `v3.2` Persisted | `% of Raw` (`× Smaller`) | SQLite Disk (w/ FTS5) | Breakdown (`slots / rules / slow / cow+anc / gap`) | Retract Latency | Correct? |
|---:|---:|---:|---:|---:|---:|---|---:|:---:|
| **512.2 KB** | 3,716 | 138.7 KB | **41.0 KB** | **7.998%** (**12.5×**) | 52.0 KB (10.152%) | 16.0 KB / 11.2 KB / 4.0 KB / 8.9 KB / 2B | 26.95 ms | PASS |
| **1.00 MB** | 7,403 | 264.6 KB | **41.5 KB** | **4.049%** (**24.7×**) | 52.0 KB (5.078%) | 16.0 KB / 11.2 KB / 4.2 KB / 8.9 KB / 271B | 25.67 ms | PASS |
| **2.00 MB** | 14,895 | 520.7 KB | **41.4 KB** | **2.021%** (**49.5×**) | 52.0 KB (2.539%) | 16.0 KB / 11.2 KB / 4.1 KB / 8.9 KB / 271B | 25.93 ms | PASS |
| **5.00 MB** | 37,150 | 1.25 MB | **41.7 KB** | **0.815%** (**122.8×**) | 52.0 KB (1.016%) | 16.0 KB / 11.2 KB / 4.2 KB / 9.2 KB / 271B | 26.14 ms | PASS |
| **10.00 MB** | 74,229 | 2.49 MB | **41.5 KB** | **0.405%** (**246.8×**) | 52.0 KB (0.508%) | 16.0 KB / 11.2 KB / 4.1 KB / 9.0 KB / 281B | 26.61 ms | PASS |

## Workload B: Multi-Month Linearly Accumulating Tasks & Summaries WITHOUT GC (Honest Unbounded Stress Test)
*(1 new project / 2 rules per ~50 KB raw text + 1 kept summary block per ~10 KB raw text; ZERO task retirement / GC)*
| Raw Dialogue | Cumul. Rules / Summaries | Frozen `v3.2` Persisted (As-Is) | `% of Raw` (`× Smaller`) | SQLite Disk (w/ FTS5) | Breakdown (`slots / rules / slow / cow+anc`) | Retract Latency | Correct? |
|---:|---:|---:|---:|---:|---|---:|:---:|
| **512.2 KB** | 20 / 51 | **52.5 KB** | **10.25%** (**9.8×**) | 60.0 KB (11.71%) | 13.0 KB / 11.1 KB / 18.2 KB / 9.3 KB | 31.91 ms | PASS |
| **1.00 MB** | 40 / 102 | **104.5 KB** | **10.21%** (**9.8×**) | 112.0 KB (10.94%) | 26.4 KB / 22.2 KB / 36.4 KB / 17.8 KB | 40.89 ms | PASS |
| **2.00 MB** | 80 / 203 | **208.2 KB** | **10.17%** (**9.8×**) | 216.0 KB (10.55%) | 53.1 KB / 44.5 KB / 72.5 KB / 34.7 KB | 64.21 ms | PASS |
| **5.00 MB** | 200 / 508 | **520.6 KB** | **10.17%** (**9.8×**) | 524.0 KB (10.23%) | 133.4 KB / 111.3 KB / 182.1 KB / 85.7 KB | 129.85 ms | PASS |
| **10.00 MB** | 400 / 1016 | **1.00 MB** | **10.04%** (**10.0×**) | 1.00 MB (10.0%) | 267.5 KB / 222.9 KB / 363.7 KB / 158.1 KB | 276.73 ms | PASS |

## Workload B-NoQuote: Same Unbounded Multi-Month Stream, Dropping Redundant Slot `quote` (`quote=None`)
| Raw Dialogue | Cumul. Rules / Summaries | Persisted (`quote=None`) | `% of Raw` (`× Smaller`) | SQLite Disk (w/ FTS5) | `anchors` Bytes | Retract Latency | Correct? |
|---:|---:|---:|---:|---:|---:|---:|:---:|
| **512.2 KB** | 20 / 51 | **46.5 KB** | **9.07%** (**11.0×**) | 56.0 KB (10.93%) | 2.9 KB | 28.94 ms | PASS |
| **1.00 MB** | 40 / 102 | **92.8 KB** | **9.06%** (**11.0×**) | 100.0 KB (9.77%) | 5.8 KB | 39.57 ms | PASS |
| **2.00 MB** | 80 / 203 | **185.0 KB** | **9.03%** (**11.1×**) | 192.0 KB (9.37%) | 11.3 KB | 68.3 ms | PASS |
| **5.00 MB** | 200 / 508 | **463.2 KB** | **9.05%** (**11.1×**) | 464.0 KB (9.06%) | 28.0 KB | 123.12 ms | PASS |
| **10.00 MB** | 400 / 1016 | **926.7 KB** | **9.05%** (**11.1×**) | 920.0 KB (8.98%) | 56.1 KB | 217.01 ms | PASS |
