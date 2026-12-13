# Exp-2 R2: Two-Axis Clean Ablation, Top-(k+1) Singleton Control, Physical Storage & Latency

## Part 2A: `Top-(k+1)` Singleton Control Baseline (`d=1` vs Composite `d>=2`)
- Finite-model singleton ties verified: **24624/24624 (100.0%)**.

| Cohort | Method | Within-k Exact ↑ | False Publish ↓ |
|---|---|---:|---:|
| Singleton-Only (`d=1`, `n=180`) | `Top-(k+1)` Singleton | **100.0%** | 0.0% |
| Singleton-Only (`d=1`, `n=180`) | `MemRewind-V2 (Adaptive)` | **100.0%** | 0.0% |
| Composite (`d>=2`, `n=180`) | `Top-(k+1)` Singleton | **0.0%** | 100.0% |
| Composite (`d>=2`, `n=180`) | `MemRewind-V2 (Adaptive)` | **100.0%** | **0.0%** |

## Part 2B (Axis 1): Support Representation Ablation under FIXED `Eligible` Semantics

### W1_3x10_Disjunctive
| Representation | Exact ↑ | False ↓ | Hold | Total Persisted Bytes ↓ | SQLite `.db` Bytes ↓ | Peak RAM (KiB) | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Full-History (No-Dom)` | **100.0%** | 0.0% | 0.0% | **22,501 B** | 36,864 B | 393.92 KiB | 0.009 / 0.075 ms |
| `Shared-DAG` | **100.0%** | 0.0% | 0.0% | **19,615 B** | 32,768 B | 4444.34 KiB | 0.009 / 0.019 ms |
| `DNF-Lex (M=16)` | **100.0%** | 0.0% | 0.0% | **14,506 B** | 25,088 B | 4486.81 KiB | 0.006 / 0.04 ms |
| `DNF-Diverse (M=16)` | **100.0%** | 0.0% | 0.0% | **14,506 B** | 25,088 B | 4488.81 KiB | 0.006 / 0.042 ms |
| `CutSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | **505,276 B** | 518,144 B | 5152.66 KiB | 0.089 / 0.123 ms |
| `RepSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | **15,222 B** | 25,600 B | 740.26 KiB | 0.005 / 0.02 ms |
| `Adaptive-Dual (Ours-V2)` | **100.0%** | 0.0% | 0.0% | **15,222 B** | 25,600 B | 757.42 KiB | 0.005 / 0.014 ms |

### W2_8x2_Conjunctive
| Representation | Exact ↑ | False ↓ | Hold | Total Persisted Bytes ↓ | SQLite `.db` Bytes ↓ | Peak RAM (KiB) | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Full-History (No-Dom)` | **100.0%** | 0.0% | 0.0% | **11,824 B** | 22,016 B | 214.27 KiB | 0.011 / 0.019 ms |
| `Shared-DAG` | **100.0%** | 0.0% | 0.0% | **11,824 B** | 22,016 B | 212.74 KiB | 0.011 / 0.014 ms |
| `DNF-Lex (M=16)` | **93.3%** | 0.0% | 6.7% | **23,502 B** | 33,792 B | 986.96 KiB | 0.005 / 0.008 ms |
| `DNF-Diverse (M=16)` | **96.7%** | 0.0% | 3.3% | **23,502 B** | 33,792 B | 512.89 KiB | 0.005 / 0.039 ms |
| `CutSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | **7,997 B** | 16,384 B | 403.24 KiB | 0.005 / 0.008 ms |
| `RepSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | **124,029 B** | 133,120 B | 1253.73 KiB | 0.018 / 0.059 ms |
| `Adaptive-Dual (Ours-V2)` | **100.0%** | 0.0% | 0.0% | **7,997 B** | 16,384 B | 307.29 KiB | 0.005 / 0.013 ms |

### W3_Enterprise_Quorum
| Representation | Exact ↑ | False ↓ | Hold | Total Persisted Bytes ↓ | SQLite `.db` Bytes ↓ | Peak RAM (KiB) | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Full-History (No-Dom)` | **100.0%** | 0.0% | 0.0% | **19,935 B** | 34,304 B | 291.51 KiB | 0.008 / 0.046 ms |
| `Shared-DAG` | **100.0%** | 0.0% | 0.0% | **15,261 B** | 26,624 B | 423.93 KiB | 0.007 / 0.01 ms |
| `DNF-Lex (M=16)` | **100.0%** | 0.0% | 0.0% | **18,169 B** | 28,160 B | 481.75 KiB | 0.005 / 0.008 ms |
| `DNF-Diverse (M=16)` | **100.0%** | 0.0% | 0.0% | **18,169 B** | 28,160 B | 496.96 KiB | 0.005 / 0.01 ms |
| `CutSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | **11,215 B** | 22,016 B | 417.57 KiB | 0.005 / 0.041 ms |
| `RepSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | **23,136 B** | 33,792 B | 322.45 KiB | 0.004 / 0.015 ms |
| `Adaptive-Dual (Ours-V2)` | **100.0%** | 0.0% | 0.0% | **11,215 B** | 22,016 B | 281.75 KiB | 0.005 / 0.007 ms |

## Part 2C (Axis 2): Fixed-Semantics Protocol Isolation (`40x` Flood + `10` Out-of-Scope Retractions + Expiry)

### `fixed_semantics_eligible`
| Protocol | Exact vs Oracle ↑ | Safe Hold | False Release ↓ | Total Bytes ↓ | SQLite `.db` Bytes | Peak RAM | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Top-(k+1) Singleton Control` | **0.0%** | 0.0% | **100.0%** | **3,183 B** | 3,183 B | 8.0 KiB | 0.004 / 0.009 ms |
| `MemRewind-V1 (Global-k, per_scope_k=False)` | **0.0%** | 100.0% | **0.0%** | **10,201 B** | 21,504 B | 175.62 KiB | 0.259 / 0.665 ms |
| `MemRewind-V2 (Per-Scope k, Adaptive, Expiry-Aware)` | **100.0%** | 0.0% | **0.0%** | **9,805 B** | 20,480 B | 148.62 KiB | 0.108 / 0.272 ms |

### `fixed_semantics_admitted`
| Protocol | Exact vs Oracle ↑ | Safe Hold | False Release ↓ | Total Bytes ↓ | SQLite `.db` Bytes | Peak RAM | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Top-(k+1) Singleton Control` | **0.0%** | 0.0% | **100.0%** | **3,180 B** | 3,180 B | 8.0 KiB | 0.004 / 0.006 ms |
| `MemRewind-V1 (Global-k, per_scope_k=False)` | **0.0%** | 100.0% | **0.0%** | **10,198 B** | 21,504 B | 188.38 KiB | 0.216 / 0.298 ms |
| `MemRewind-V2 (Per-Scope k, Adaptive, Expiry-Aware)` | **100.0%** | 0.0% | **0.0%** | **9,766 B** | 20,480 B | 156.86 KiB | 0.113 / 0.152 ms |

### Scheduled Expiration Dominance Protection
- Expiry-naive (`V1`): status=`EMPTY`, value=`None`, recovered_perm_thu=**False**
- Expiry-aware (`V2`): status=`PUBLISH`, value=`Perm_Thu`, recovered_perm_thu=**True**
