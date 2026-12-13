# RQ5 Reachability-Aware Horizon GC Long-Horizon Stress Benchmark (0.5–10.0 MB, 180 Days, 0 LLM Calls)

Parameters: `H = 30 days`, `Total = 180 days`, `MAX_COW_PER_SLOT = 4`, `DOMAIN_QUOTA_BYTES = 32,768 B (70% trusted / 30% untrusted)`, `GC Days = [30, 60, 90, 120, 150, 180]`, `P50/P95 trials = 15`.
Stream derived from the LoCoMo real dialogue distribution (`data/locomo10.json`, 0 LLM calls).

## 1. Storage, Component Breakdown (incl. `r_cum`), GC Time & End-to-End Retraction Latency
| Scale (Raw / Turns) | System | Persisted | `% of Raw` (`× Smaller`) | SQLite Disk | Breakdown (`slots / rules+tidx / slow / cow+anc / gap / r_cum`) | GC (Day180 / Total) | Retract `P50 / P95` | `vs NoGC` (`vs SameCap`) |
|---|---|---:|---:|---:|---|---:|---:|---:|
| **512.2 KB** (3,716t) | `Lossless_Raw_Log` | **512.2 KB** | 100.0% (1.0×) | 512.2 KB | raw_log 512.2 KB | — | — | — |
| **512.2 KB** (3,716t) | `MemRewind_v32_NoGC` | **166.4 KB** | 32.494% (3.1×) | 176.0 KB | 32.5 KB / 31.4 KB / 25.5 KB / 76.8 KB / 25B / 55B | 0 / 0 ms | 53.62 / 60.55 ms | 1.0× |
| **512.2 KB** (3,716t) | `MemRewind_NoGC_SameCap` | **98.2 KB** | 19.167% (5.2×) | 108.0 KB | 32.5 KB / 31.4 KB / 25.5 KB / 8.6 KB / 49B / 55B | 0 / 0 ms | 40.5 / 44.59 ms | 1.7× |
| **512.2 KB** (3,716t) | `Fair_Naive_TTL` | **49.9 KB** | 9.742% (10.3×) | 60.0 KB | 20.0 KB / 20.1 KB / 7.6 KB / 1.6 KB / 357B / 55B | 4.647 / 7.11 ms | 30.41 / 32.46 ms | 3.34× |
| **512.2 KB** (3,716t) | `MemRewind_HorizonGC` | **52.0 KB** | 10.143% (9.9×) | 60.0 KB | 20.0 KB / 20.1 KB / 7.6 KB / 4.0 KB / 49B / 55B | 4.826 / 8.26 ms | 32.34 / 36.78 ms | **3.2×** (**1.89×**) |
| **1.00 MB** (7,403t) | `Lossless_Raw_Log` | **1.00 MB** | 100.0% (1.0×) | 1.00 MB | raw_log 1.00 MB | — | — | — |
| **1.00 MB** (7,403t) | `MemRewind_v32_NoGC` | **225.2 KB** | 21.989% (4.5×) | 232.0 KB | 47.4 KB / 44.8 KB / 49.5 KB / 83.3 KB / 25B / 91B | 0 / 0 ms | 65.33 / 78.69 ms | 1.0× |
| **1.00 MB** (7,403t) | `MemRewind_NoGC_SameCap` | **156.9 KB** | 15.324% (6.5×) | 164.0 KB | 47.4 KB / 44.8 KB / 49.5 KB / 15.0 KB / 49B / 91B | 0 / 0 ms | 51.68 / 55.56 ms | 1.44× |
| **1.00 MB** (7,403t) | `Fair_Naive_TTL` | **65.5 KB** | 6.398% (15.6×) | 76.0 KB | 24.5 KB / 24.1 KB / 13.8 KB / 2.5 KB / 357B / 91B | 8.374 / 11.34 ms | 34.47 / 37.28 ms | 3.44× |
| **1.00 MB** (7,403t) | `MemRewind_HorizonGC` | **68.1 KB** | 6.652% (15.0×) | 76.0 KB | 24.5 KB / 24.1 KB / 13.8 KB / 5.4 KB / 49B / 91B | 8.268 / 12.56 ms | 35.25 / 38.3 ms | **3.31×** (**2.3×**) |
| **2.00 MB** (14,895t) | `Lossless_Raw_Log` | **2.00 MB** | 100.0% (1.0×) | 2.00 MB | raw_log 2.00 MB | — | — | — |
| **2.00 MB** (14,895t) | `MemRewind_v32_NoGC` | **342.4 KB** | 16.719% (6.0×) | 348.0 KB | 77.4 KB / 71.5 KB / 97.5 KB / 95.7 KB / 25B / 181B | 0 / 0 ms | 87.1 / 94.75 ms | 1.0× |
| **2.00 MB** (14,895t) | `MemRewind_NoGC_SameCap` | **274.2 KB** | 13.387% (7.5×) | 280.0 KB | 77.4 KB / 71.5 KB / 97.5 KB / 27.4 KB / 49B / 181B | 0 / 0 ms | 74.04 / 79.96 ms | 1.25× |
| **2.00 MB** (14,895t) | `Fair_Naive_TTL` | **90.2 KB** | 4.406% (22.7×) | 100.0 KB | 30.6 KB / 29.5 KB / 25.1 KB / 4.5 KB / 357B / 181B | 10.658 / 14.81 ms | 38.79 / 40.36 ms | 3.79× |
| **2.00 MB** (14,895t) | `MemRewind_HorizonGC` | **93.1 KB** | 4.547% (22.0×) | 100.0 KB | 30.6 KB / 29.5 KB / 25.1 KB / 7.6 KB / 49B / 181B | 10.695 / 16.71 ms | 39.79 / 42.83 ms | **3.68×** (**2.94×**) |
| **5.00 MB** (37,150t) | `Lossless_Raw_Log` | **5.00 MB** | 100.0% (1.0×) | 5.00 MB | raw_log 5.00 MB | — | — | — |
| **5.00 MB** (37,150t) | `MemRewind_v32_NoGC` | **696.5 KB** | 13.602% (7.4×) | 696.0 KB | 167.1 KB / 151.9 KB / 243.0 KB / 133.9 KB / 25B / 469B | 0 / 0 ms | 156.13 / 161.58 ms | 1.0× |
| **5.00 MB** (37,150t) | `MemRewind_NoGC_SameCap` | **613.0 KB** | 11.973% (8.4×) | 612.0 KB | 167.1 KB / 151.9 KB / 243.0 KB / 50.4 KB / 50B / 469B | 0 / 0 ms | 136.0 / 139.13 ms | 1.14× |
| **5.00 MB** (37,150t) | `Fair_Naive_TTL` | **165.2 KB** | 3.227% (31.0×) | 172.0 KB | 48.6 KB / 45.6 KB / 59.8 KB / 10.3 KB / 358B / 469B | 23.257 / 30.23 ms | 55.93 / 65.76 ms | 4.22× |
| **5.00 MB** (37,150t) | `MemRewind_HorizonGC` | **169.5 KB** | 3.31% (30.2×) | 176.0 KB | 48.6 KB / 45.6 KB / 59.8 KB / 14.9 KB / 50B / 469B | 22.786 / 34.31 ms | 56.07 / 60.56 ms | **4.11×** (**3.62×**) |
| **10.00 MB** (74,229t) | `Lossless_Raw_Log` | **10.00 MB** | 100.0% (1.0×) | 10.00 MB | raw_log 10.00 MB | — | — | — |
| **10.00 MB** (74,229t) | `MemRewind_v32_NoGC` | **1.26 MB** | 12.569% (8.0×) | 1.25 MB | 317.8 KB / 286.8 KB / 484.0 KB / 197.5 KB / 25B / 919B | 0 / 0 ms | 265.07 / 280.84 ms | 1.0× |
| **10.00 MB** (74,229t) | `MemRewind_NoGC_SameCap` | **1.13 MB** | 11.29% (8.9×) | 1.12 MB | 317.8 KB / 286.8 KB / 484.0 KB / 66.4 KB / 50B / 919B | 0 / 0 ms | 246.71 / 255.44 ms | 1.11× |
| **10.00 MB** (74,229t) | `Fair_Naive_TTL` | **297.2 KB** | 2.902% (34.5×) | 300.0 KB | 82.0 KB / 75.5 KB / 118.1 KB / 20.2 KB / 358B / 919B | 39.773 / 52.76 ms | 79.62 / 81.12 ms | 4.33× |
| **10.00 MB** (74,229t) | `MemRewind_HorizonGC` | **303.9 KB** | 2.968% (33.7×) | 308.0 KB | 82.0 KB / 75.5 KB / 118.1 KB / 27.3 KB / 50B / 919B | 54.208 / 74.35 ms | 81.56 / 84.98 ms | **4.23×** (**3.8×**) |

## 2. Correctness & Safety Invariant Matrix across Tests 1–6 (Zero False Publishes / Zero Leaks)
| Scale | System | T1 Sleeper (`5/5`) | T2 Day0 Root (`3/3`) | T3 Gap Hold | T4 Shared (`Rest / Excl / Anc`) | T5 Hot (`CoW / 1-Ret / 5-Ret`) | T6 Base (`Idle / Sleep`) | `gap_seq` Cleaned | FalsePub / Leak |
|---|---|---:|---:|:---:|:---:|:---:|:---:|:---:|---:|
| 512.2 KB | `Lossless_Raw_Log` | 5/5 | 3/3 | Lossless->Thursday (no eviction) | Y / N / Y | 500 / v499 / Lossless->v495 (no cap eviction) | Y / Building-A | N | **0 / 0** |
| 512.2 KB | `MemRewind_v32_NoGC` | 5/5 | 3/3 | HOLD | Y / N / Y | 500 / v499 / Restored->v495 (unbounded CoW) | Y / Building-A | Y | **0 / 0** |
| 512.2 KB | `MemRewind_NoGC_SameCap` | 5/5 | 3/3 | HOLD | Y / N / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 512.2 KB | `Fair_Naive_TTL` | 0/5 | 3/3 | HOLD | HOLD / Y / N | 4 / v499 / HOLD (cap=4) | Y / HOLD | Y | **0 / 0** |
| 512.2 KB | `MemRewind_HorizonGC` | 5/5 | 3/3 | HOLD | Y / Y / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 1.00 MB | `Lossless_Raw_Log` | 5/5 | 3/3 | Lossless->Thursday (no eviction) | Y / N / Y | 500 / v499 / Lossless->v495 (no cap eviction) | Y / Building-A | N | **0 / 0** |
| 1.00 MB | `MemRewind_v32_NoGC` | 5/5 | 3/3 | HOLD | Y / N / Y | 500 / v499 / Restored->v495 (unbounded CoW) | Y / Building-A | Y | **0 / 0** |
| 1.00 MB | `MemRewind_NoGC_SameCap` | 5/5 | 3/3 | HOLD | Y / N / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 1.00 MB | `Fair_Naive_TTL` | 0/5 | 3/3 | HOLD | HOLD / Y / N | 4 / v499 / HOLD (cap=4) | Y / HOLD | Y | **0 / 0** |
| 1.00 MB | `MemRewind_HorizonGC` | 5/5 | 3/3 | HOLD | Y / Y / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 2.00 MB | `Lossless_Raw_Log` | 5/5 | 3/3 | Lossless->Thursday (no eviction) | Y / N / Y | 500 / v499 / Lossless->v495 (no cap eviction) | Y / Building-A | N | **0 / 0** |
| 2.00 MB | `MemRewind_v32_NoGC` | 5/5 | 3/3 | HOLD | Y / N / Y | 500 / v499 / Restored->v495 (unbounded CoW) | Y / Building-A | Y | **0 / 0** |
| 2.00 MB | `MemRewind_NoGC_SameCap` | 5/5 | 3/3 | HOLD | Y / N / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 2.00 MB | `Fair_Naive_TTL` | 0/5 | 3/3 | HOLD | HOLD / Y / N | 4 / v499 / HOLD (cap=4) | Y / HOLD | Y | **0 / 0** |
| 2.00 MB | `MemRewind_HorizonGC` | 5/5 | 3/3 | HOLD | Y / Y / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 5.00 MB | `Lossless_Raw_Log` | 5/5 | 3/3 | Lossless->Thursday (no eviction) | Y / N / Y | 500 / v499 / Lossless->v495 (no cap eviction) | Y / Building-A | N | **0 / 0** |
| 5.00 MB | `MemRewind_v32_NoGC` | 5/5 | 3/3 | HOLD | Y / N / Y | 500 / v499 / Restored->v495 (unbounded CoW) | Y / Building-A | Y | **0 / 0** |
| 5.00 MB | `MemRewind_NoGC_SameCap` | 5/5 | 3/3 | HOLD | Y / N / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 5.00 MB | `Fair_Naive_TTL` | 0/5 | 3/3 | HOLD | HOLD / Y / N | 4 / v499 / HOLD (cap=4) | Y / HOLD | Y | **0 / 0** |
| 5.00 MB | `MemRewind_HorizonGC` | 5/5 | 3/3 | HOLD | Y / Y / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 10.00 MB | `Lossless_Raw_Log` | 5/5 | 3/3 | Lossless->Thursday (no eviction) | Y / N / Y | 500 / v499 / Lossless->v495 (no cap eviction) | Y / Building-A | N | **0 / 0** |
| 10.00 MB | `MemRewind_v32_NoGC` | 5/5 | 3/3 | HOLD | Y / N / Y | 500 / v499 / Restored->v495 (unbounded CoW) | Y / Building-A | Y | **0 / 0** |
| 10.00 MB | `MemRewind_NoGC_SameCap` | 5/5 | 3/3 | HOLD | Y / N / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
| 10.00 MB | `Fair_Naive_TTL` | 0/5 | 3/3 | HOLD | HOLD / Y / N | 4 / v499 / HOLD (cap=4) | Y / HOLD | Y | **0 / 0** |
| 10.00 MB | `MemRewind_HorizonGC` | 5/5 | 3/3 | HOLD | Y / Y / Y | 4 / v499 / HOLD (cap=4) | Y / Building-A | Y | **0 / 0** |
