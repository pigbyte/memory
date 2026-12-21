# RQ3 Resource-Constrained Recovery & Proactive Verification Report

## Part A: Smooth Storage-Budget Curve (1,000 Variable-Length Multi-Source Expiry Tasks, 3-Checkpoint Exact Recovery)
- Workload: `n = 1000`, `L ~ Uniform[6, 36]`, holdout seed `20270501`, `k = 2`, unified C4 `candidate.to_dict()` bytes.
- Mean full-history size: `8,590.0 B` vs. MemRewind exact frontier: `2,983.4 B`.

| Budget B | FullHist (FIFO) 3-CP Exact (False Pub) | First+Recent 3-CP Exact (False Pub) | Expiry-Stratified 3-CP Exact (False Pub) | MemRewind 3-CP Exact (False Pub / Overflow HOLD) |
|---:|---:|---:|---:|---:|
| 1 KiB | 12.2% (0.0%) | 6.0% (94.0%) | 10.5% (83.7%) | **0.0%** (**0.0%** / 100.0%) |
| 2 KiB | 30.1% (0.0%) | 24.0% (76.0%) | 43.5% (54.1%) | **10.8%** (**0.0%** / 89.2%) |
| 3 KiB | 54.1% (0.0%) | 45.4% (54.6%) | 60.8% (38.8%) | **62.6%** (**0.0%** / 37.4%) |
| 4 KiB | 66.1% (0.0%) | 63.7% (36.3%) | 66.2% (33.7%) | **88.9%** (**0.0%** / 11.1%) |
| 6 KiB | 90.7% (0.0%) | 87.5% (12.5%) | 85.5% (14.5%) | **100.0%** (**0.0%** / 0.0%) |
| 8 KiB | 100.0% (0.0%) | 100.0% (0.0%) | 95.1% (4.9%) | **100.0%** (**0.0%** / 0.0%) |
| 12 KiB | 100.0% (0.0%) | 100.0% (0.0%) | 100.0% (0.0%) | **100.0%** (**0.0%** / 0.0%) |
| 16 KiB | 100.0% (0.0%) | 100.0% (0.0%) | 100.0% (0.0%) | **100.0%** (**0.0%** / 0.0%) |
| Unlimited | 100.0% (0.0%) | 100.0% (0.0%) | 100.0% (0.0%) | **100.0%** (**0.0%** / 0.0%) |

## Part B: Proactive Combinatorial Verification 5-Strategy Comparison

| Scenario (Init Frontier) | NoProactive (Cands / V_tot) | Random (Pruned A / Cands) | Top-k Priority (Pruned A / Cands) | Single-Step Greedy (Pruned A / Cands) | Combinatorial Plan (Pruned A / Cands / V_w+V_r / ms) |
|---|---:|---:|---:|---:|---:|
| Shared Direct Source (5) | 5 / 1 | Yes / 3 | No / 4 | No / 4 | **Yes** / **3** / 2+0 / 0.044 ms |
| Mixed Expiry (Top Expires Early) (5) | 5 / 1 | No / 5 | No / 5 | No / 5 | **Yes** / **4** / 2+1 / 0.022 ms |
| Shared Indirect Dependency (4) | 4 / 1 | Yes / 3 | No / 4 | No / 4 | **Yes** / **3** / 2+0 / 0.015 ms |
| 20-Turn Shared Taint (k=2) (21) | 21 / 1 | Yes / 4 | Yes / 3 | No / 21 | **Yes** / **3** / 2+0 / 0.023 ms |

## Part C: Fixed-Budget Long-Horizon Recovery (108 Real TriggerBench 40K Dialogues, Witness A Recovery %)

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

| Receipt Availability | Depth d=1 | Depth d=2 | Depth d=5 | Depth d=10 | Depth d=20 |
|---:|---:|---:|---:|---:|---:|
| 90.0% | 89.2% | 80.5% | 59.1% | 34.7% | 12.8% |
| 95.0% | 95.0% | 89.1% | 78.9% | 58.0% | 33.4% |
| 97.5% | 97.1% | 94.0% | 86.9% | 78.6% | 60.2% |
| 99.0% | 98.4% | 97.6% | 95.6% | 88.4% | 80.7% |
| 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
