# Exp-2 R2/R3: Deterministic Two-Axis Ablation, Full-Formula Control, Shared-Triangle & Genuine Physical Measurements

## Part 2A: `Top-(k+1)` Singleton vs `Full-Formula Top-(k+1)` vs `MemRewind`
- Finite-model singleton ties verified: **24624/24624 (100.0%)**.

| Cohort | Method | Within-k Exact ↑ | False Publish ↓ |
|---|---|---:|---:|
| Singleton-Only (`d=1`, `n=180`) | `Top-(k+1)` Singleton | **100.0%** | 0.0% |
| Singleton-Only (`d=1`, `n=180`) | `MemRewind (Adaptive)` | **100.0%** | 0.0% |
| Exhaustive Disjoint Composite (`d>=2`, `n=183`) | `Top-(k+1)` Singleton | **74.3%** | 25.7% |
| Exhaustive Disjoint Composite (`d>=2`, `n=183`) | `Full-Formula Top-(k+1)` | **100.0%** | 0.0% |
| Exhaustive Disjoint Composite (`d>=2`, `n=183`) | `MemRewind (Adaptive)` | **100.0%** | **0.0%** |
| Shared Triangle Collapse (`k=1`, `n=3`) | `Full-Formula Top-(k+1)` | **66.7%** | - |
| Shared Triangle Collapse (`k=1`, `n=3`) | `MemRewind (Adaptive)` | **100.0%** | **0.0%** |

## Part 2B (Axis 1): Support Representation Ablation under FIXED `Eligible` Semantics

### W1_3x10_Disjunctive
| Representation | Affected Exact ↑ | Affected False ↓ | Affected Hold | Unaff Exact ↑ | Total Persisted Bytes ↓ | SQLite `.db` Bytes ↓ | Peak RAM (KiB) | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Full-History (No-Dom)` | **100.0%** | 0.0% | 0.0% | 100.0% | **17,650 B** | 31,744 B | 394.42 KiB | 0.013 / 0.074 ms |
| `Shared-DAG` | **100.0%** | 0.0% | 0.0% | 100.0% | **14,763 B** | 27,648 B | 4444.38 KiB | 0.011 / 0.02 ms |
| `DNF-Lex (M=16)` | **100.0%** | 0.0% | 0.0% | 100.0% | **9,658 B** | 19,968 B | 4451.64 KiB | 0.009 / 0.014 ms |
| `DNF-Diverse (M=16)` | **100.0%** | 0.0% | 0.0% | 100.0% | **9,662 B** | 19,968 B | 4444.58 KiB | 0.009 / 0.02 ms |
| `CutSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | 100.0% | **500,426 B** | 513,024 B | 5152.71 KiB | 0.283 / 0.464 ms |
| `RepSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | 100.0% | **10,372 B** | 20,480 B | 690.24 KiB | 0.008 / 0.038 ms |
| `Adaptive-Dual (Ours-V3)` | **100.0%** | 0.0% | 0.0% | 100.0% | **10,375 B** | 20,480 B | 778.92 KiB | 0.007 / 0.035 ms |

### W2_8x2_Conjunctive
| Representation | Affected Exact ↑ | Affected False ↓ | Affected Hold | Unaff Exact ↑ | Total Persisted Bytes ↓ | SQLite `.db` Bytes ↓ | Peak RAM (KiB) | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Full-History (No-Dom)` | **100.0%** | 0.0% | 0.0% | 100.0% | **10,003 B** | 19,968 B | 214.73 KiB | 0.014 / 0.035 ms |
| `Shared-DAG` | **100.0%** | 0.0% | 0.0% | 100.0% | **10,002 B** | 19,968 B | 213.2 KiB | 0.014 / 0.035 ms |
| `DNF-Lex (M=16)` | **0.0%** | 0.0% | 100.0% | 100.0% | **21,684 B** | 31,744 B | 1040.25 KiB | 0.012 / 0.05 ms |
| `DNF-Diverse (M=16)` | **50.0%** | 0.0% | 50.0% | 100.0% | **21,688 B** | 31,744 B | 1551.74 KiB | 0.012 / 0.02 ms |
| `CutSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | 100.0% | **6,177 B** | 14,336 B | 415.3 KiB | 0.009 / 0.025 ms |
| `RepSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | 100.0% | **122,209 B** | 131,072 B | 1200.98 KiB | 0.043 / 0.118 ms |
| `Adaptive-Dual (Ours-V3)` | **100.0%** | 0.0% | 0.0% | 100.0% | **6,180 B** | 14,336 B | 296.67 KiB | 0.009 / 0.104 ms |

### W3_Enterprise_Quorum
| Representation | Affected Exact ↑ | Affected False ↓ | Affected Hold | Unaff Exact ↑ | Total Persisted Bytes ↓ | SQLite `.db` Bytes ↓ | Peak RAM (KiB) | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Full-History (No-Dom)` | **100.0%** | 0.0% | 0.0% | 100.0% | **17,180 B** | 31,744 B | 292.45 KiB | 0.012 / 0.056 ms |
| `Shared-DAG` | **100.0%** | 0.0% | 0.0% | 100.0% | **12,505 B** | 24,064 B | 422.56 KiB | 0.01 / 0.018 ms |
| `DNF-Lex (M=16)` | **100.0%** | 0.0% | 0.0% | 100.0% | **15,417 B** | 25,600 B | 459.16 KiB | 0.008 / 0.017 ms |
| `DNF-Diverse (M=16)` | **100.0%** | 0.0% | 0.0% | 100.0% | **15,421 B** | 25,600 B | 481.51 KiB | 0.008 / 0.04 ms |
| `CutSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | 100.0% | **9,980 B** | 20,992 B | 481.29 KiB | 0.007 / 0.028 ms |
| `RepSet-Only (Uncapped)` | **100.0%** | 0.0% | 0.0% | 100.0% | **20,382 B** | 31,232 B | 272.9 KiB | 0.006 / 0.01 ms |
| `Adaptive-Dual (Ours-V3)` | **100.0%** | 0.0% | 0.0% | 100.0% | **9,983 B** | 20,992 B | 290.79 KiB | 0.007 / 0.01 ms |

## Part 2C (Axis 2): Fixed-Semantics Protocol Isolation (`40x` Flood + `10` Out-of-Scope Retractions + Expiry)

### `fixed_semantics_eligible`
| Protocol | Exact vs Oracle ↑ | Safe Hold | False Release ↓ | Total Bytes ↓ | SQLite `.db` Bytes | Peak RAM | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Top-(k+1) Singleton Control` | **0.0%** | 0.0% | **100.0%** | **3,054 B** | 7,168 B | 8.73 KiB | 0.005 / 0.006 ms |
| `MemRewind-V1 (Global-k, per_scope_k=False)` | **0.0%** | 100.0% | **0.0%** | **11,643 B** | 22,528 B | 66.21 KiB | 0.367 / 0.487 ms |
| `MemRewind-V3 (Per-Scope k, Adaptive, Active-Scope O(1))` | **100.0%** | 0.0% | **0.0%** | **10,654 B** | 20,480 B | 67.41 KiB | 0.222 / 0.321 ms |

### `fixed_semantics_admitted`
| Protocol | Exact vs Oracle ↑ | Safe Hold | False Release ↓ | Total Bytes ↓ | SQLite `.db` Bytes | Peak RAM | P50 / P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Top-(k+1) Singleton Control` | **0.0%** | 0.0% | **100.0%** | **3,051 B** | 7,168 B | 8.73 KiB | 0.004 / 0.008 ms |
| `MemRewind-V1 (Global-k, per_scope_k=False)` | **0.0%** | 100.0% | **0.0%** | **11,640 B** | 22,528 B | 65.61 KiB | 0.381 / 0.477 ms |
| `MemRewind-V3 (Per-Scope k, Adaptive, Active-Scope O(1))` | **100.0%** | 0.0% | **0.0%** | **10,627 B** | 20,480 B | 78.27 KiB | 0.221 / 0.343 ms |

### Scheduled Expiration Dominance Protection
- Expiry-naive (`V1`): status=`EMPTY`, value=`None`, recovered_perm_thu=**False**
- Expiry-aware (`V2`): status=`PUBLISH`, value=`Perm_Thu`, recovered_perm_thu=**True**
