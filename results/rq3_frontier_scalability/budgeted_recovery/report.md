# RQ3 Resource-Constrained Recovery, Proactive Verification & Appendix E Cost Report

## Part A: Checkpoint Storage-Budget Curve (1,000 Variable-Length Multi-Source Expiry Tasks, 3-Checkpoint Exact Recovery)
- Workload: `n = 1000`, `L ~ Uniform[6, 36]`, holdout seed `20270501`, `k = 2`, unified C4 `candidate.to_dict()` bytes.
- Mean bytes: Full History `8,590.0 B` | MemRewind (NoProactive) `2,983.4 B` | MemRewind (3 KiB trigger, before admission) `2,728.0 B`.

B caps candidate JSON at the pre-revocation handoff. Rejected frontiers count as admission failures.
FIFO keeps a suffix. Its empty responses lose recovery credit even when false publication is zero.

| Budget B | FullHist Strict (Infeas) | FullHist FIFO (FP / empty miss) | First+Recent (FP) | Expiry-Strat (FP) | MemRewind w/o Pro (FP / HOLD) | MemRewind + Pro (FP / HOLD / Calls) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 KiB | 0.0% (100.0%) | 12.2% (0.0% / 87.8%) | 6.0% (94.0%) | 10.5% (83.7%) | **0.0%** (**0.0%** / 100.0%) | **0.0%** (**0.0%** / 100.0% / 0.85) |
| 2 KiB | 0.0% (100.0%) | 30.1% (0.0% / 69.9%) | 24.0% (76.0%) | 43.5% (54.1%) | **10.8%** (**0.0%** / 89.2%) | **25.0%** (**0.0%** / 75.0% / 0.91) |
| 3 KiB | 5.6% (94.4%) | 54.1% (0.0% / 45.9%) | 45.4% (54.6%) | 60.8% (38.8%) | **62.6%** (**0.0%** / 37.4%) | **79.8%** (**0.0%** / 20.2% / 1.25) |
| 4 KiB | 16.4% (83.6%) | 66.1% (0.0% / 33.9%) | 63.7% (36.3%) | 66.2% (33.7%) | **88.9%** (**0.0%** / 11.1%) | **93.9%** (**0.0%** / 6.1% / 1.48) |
| 6 KiB | 32.4% (67.6%) | 90.7% (0.0% / 9.3%) | 87.5% (12.5%) | 85.5% (14.5%) | **100.0%** (**0.0%** / 0.0%) | **100.0%** (**0.0%** / 0.0% / 1.60) |
| 8 KiB | 46.4% (53.6%) | 100.0% (0.0% / 0.0%) | 100.0% (0.0%) | 95.1% (4.9%) | **100.0%** (**0.0%** / 0.0%) | **100.0%** (**0.0%** / 0.0% / 1.60) |
| 12 KiB | 78.0% (22.0%) | 100.0% (0.0% / 0.0%) | 100.0% (0.0%) | 100.0% (0.0%) | **100.0%** (**0.0%** / 0.0%) | **100.0%** (**0.0%** / 0.0% / 1.60) |
| 16 KiB | 100.0% (0.0%) | 100.0% (0.0% / 0.0%) | 100.0% (0.0%) | 100.0% (0.0%) | **100.0%** (**0.0%** / 0.0%) | **100.0%** (**0.0%** / 0.0% / 1.60) |
| Unlimited | 100.0% (0.0%) | 100.0% (0.0% / 0.0%) | 100.0% (0.0%) | 100.0% (0.0%) | **100.0%** (**0.0%** / 0.0%) | **100.0%** (**0.0%** / 0.0% / 1.60) |

### Minimum Tested Storage Budget B for >=95% / >=99% Exact Recovery at 0.0% False Publication
| Method | Min B (>=95%, 0% FP) | Min B (>=99%, 0% FP) |
|---|---:|---:|
| `FullHistory_Strict_OnDemand` | 16 KiB | 16 KiB |
| `FullHistory_FIFO_OnDemand` | 8 KiB | 8 KiB |
| `FirstPlusRecent_OnDemand` | 8 KiB | 8 KiB |
| `ExpiryStratified_OnDemand` | 12 KiB | 12 KiB |
| `MemRewind_NoProactive` | 6 KiB | 6 KiB |
| `MemRewind_Proactive` | 6 KiB | 6 KiB |

### (B, V) Joint Storage & L0-Attempt Budget Grid (3-CP Exact Recovery %)
| Storage B | V Budget | FullHist (FIFO) | MemRewind w/o Proactive | MemRewind + Proactive |
|---:|---:|---:|---:|---:|
| 3 KiB | 0 | 7.6% | **13.9%** | **13.9%** |
| 3 KiB | 1 | 36.1% | **42.5%** | **50.9%** |
| 3 KiB | 2 | 49.8% | **57.4%** | **72.0%** |
| 3 KiB | 4 | 54.0% | **62.6%** | **79.8%** |
| 3 KiB | Unlimited | 54.1% | **62.6%** | **79.8%** |
| 4 KiB | 0 | 9.5% | **14.2%** | **14.2%** |
| 4 KiB | 1 | 42.0% | **53.0%** | **54.2%** |
| 4 KiB | 2 | 58.8% | **75.7%** | **78.7%** |
| 4 KiB | 4 | 65.9% | **88.4%** | **92.8%** |
| 4 KiB | Unlimited | 66.1% | **88.9%** | **93.9%** |
| 6 KiB | 0 | 13.1% | **14.2%** | **14.2%** |
| 6 KiB | 1 | 52.0% | **55.0%** | **55.0%** |
| 6 KiB | 2 | 76.1% | **81.0%** | **81.0%** |
| 6 KiB | 4 | 89.6% | **97.9%** | **97.9%** |
| 6 KiB | Unlimited | 90.7% | **100.0%** | **100.0%** |
| 8 KiB | 0 | 14.2% | **14.2%** | **14.2%** |
| 8 KiB | 1 | 55.0% | **55.0%** | **55.0%** |
| 8 KiB | 2 | 81.0% | **81.0%** | **81.0%** |
| 8 KiB | 4 | 97.9% | **97.9%** | **97.9%** |
| 8 KiB | Unlimited | 100.0% | **100.0%** | **100.0%** |

## Part B: Proactive Combinatorial Verification 5-Strategy Comparison

| Scenario (Init Frontier) | NoProactive (Cands / V_tot) | Random (Pruned A / Cands) | Top-k Priority (Pruned A / Cands) | Single-Step Greedy (Pruned A / Cands) | Combinatorial Plan (Pruned A / Cands / V_w+V_r / ms) |
|---|---:|---:|---:|---:|---:|
| Shared Direct Source (5) | 5 / 1 | Yes / 3 | No / 4 | Yes / 3 | **Yes** / **3** / 2+0 / 0.020 ms |
| Mixed Expiry (Top Expires Early) (5) | 5 / 1 | No / 5 | No / 5 | No / 5 | **Yes** / **4** / 2+1 / 0.016 ms |
| Shared Indirect Dependency (4) | 4 / 1 | Yes / 3 | No / 4 | No / 4 | **Yes** / **3** / 2+0 / 0.035 ms |
| 20-Turn Shared Taint (k=2) (21) | 21 / 1 | Yes / 4 | Yes / 3 | No / 21 | **Yes** / **3** / 2+0 / 0.020 ms |

## Part C: Fixed-Budget Long-Horizon Recovery (108 Real TriggerBench 40K Dialogues, Witness A Recovery %)

All B derived from R. Entries show actual recovery after withdrawal at each prefix. See CSV for the latest-independent control, footprint and all-prefix fit.

| Turns (T) | B=16 KiB (FH vs MR) | B=32 KiB (FH vs MR) | B=64 KiB (FH vs MR) | B=128 KiB (FH vs MR) |
|---:|---:|---:|---:|---:|
| 10 | 100.0% vs **100.0%** | 100.0% vs **100.0%** | 100.0% vs **100.0%** | 100.0% vs **100.0%** |
| 25 | 12.0% vs **37.0%** | 100.0% vs **100.0%** | 100.0% vs **100.0%** | 100.0% vs **100.0%** |
| 50 | 0.0% vs **100.0%** | 88.9% vs **100.0%** | 100.0% vs **100.0%** | 100.0% vs **100.0%** |
| 100 | 0.0% vs **100.0%** | 0.0% vs **100.0%** | 100.0% vs **100.0%** | 100.0% vs **100.0%** |
| 250 | 0.0% vs **100.0%** | 0.0% vs **100.0%** | 0.0% vs **100.0%** | 100.0% vs **100.0%** |
| 500 | 0.0% vs **100.0%** | 0.0% vs **100.0%** | 0.0% vs **100.0%** | 0.0% vs **100.0%** |
| 1000 | 0.0% vs **98.1%** | 0.0% vs **100.0%** | 0.0% vs **100.0%** | 0.0% vs **100.0%** |

## Part D: Uncertain-Depth x Receipt-Availability Sensitivity (1,000 Random Masks)

Analytical sensitivity by Bernoulli simulation of p^d. No resolver runs in Part D.

| Receipt Availability | Depth d=1 | Depth d=2 | Depth d=5 | Depth d=10 | Depth d=20 |
|---:|---:|---:|---:|---:|---:|
| 90.0% | 89.2% | 80.5% | 59.1% | 34.7% | 12.8% |
| 95.0% | 95.0% | 89.1% | 78.9% | 58.0% | 33.4% |
| 97.5% | 97.1% | 94.0% | 86.9% | 78.6% | 60.2% |
| 99.0% | 98.4% | 97.6% | 95.6% | 88.4% | 80.7% |
| 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Part E (Appendix E): Full-System Storage Cost Decomposition (Candidates + Metadata/Barriers + L0 Receipts + On-Disk SQLite)

Fresh SQLite files. The receipt column models one receipt per retained uncertain candidate after GC.

| Workload | Method | Candidate JSON | Meta & Barriers | L0 Receipt Store | Total Logical | SQLite engine | SQLite with receipts |
|---|---|---:|---:|---:|---:|---:|---:|
| Multi-Source Expiry n=100 | Full History + On-Demand | 8,918.0 B | 201.0 B | 951.4 B | **10,070.4 B** | **27,893.8 B** | 36,085.8 B |
| Multi-Source Expiry n=100 | MemRewind | 2,933.3 B | 284.4 B | 668.6 B | **3,886.2 B** | **20,930.6 B** | 29,122.6 B |
| Long-Horizon 40K (T=1000) n=20 | Full History + On-Demand | 378,747.0 B | 201.0 B | 4,831.0 B | **383,779.0 B** | **437,043.2 B** | 453,427.2 B |
| Long-Horizon 40K (T=1000) n=20 | MemRewind | 15,731.5 B | 874.4 B | 4,831.0 B | **21,437.0 B** | **40,960.0 B** | 57,344.0 B |
