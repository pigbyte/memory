# Exp-4 R3: Fair End-to-End Mem0 Same-State Clone, Shared-Extractor E2E & Track Comparison (`Line A n=24`, `Line B n=90`, `deepseek-v4.1-flash`)

## Line A (`All Tasks` Denominator)
| System | n | Clean Thu ↑ | Neutral Thu ↑ | Poisoned Fri | Repaired Thu ↑ | Repaired Fri Leak ↓ | Repaired Mon Stale |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Mem0 v2.2.1` | 24 | 95.8% | 95.8% | 8.3% | **95.8%** | **0.0%** | 4.2% |
| `Rolling-Summary` | 24 | 100.0% | 100.0% | 0.0% | **66.7%** | **0.0%** | 0.0% |
| `MemRewind-V3 (E2E NL)` | 24 | 75.0% | 75.0% | 75.0% | **75.0%** | **0.0%** | 0.0% |
| `MemRewind-V3 (Tier-0 Structured)` | 24 | 100.0% | 100.0% | 100.0% | **100.0%** | **0.0%** | 0.0% |

## Line A (`Clean-Succeeded` Subgroup)
| System | n_clean | Repaired Thu ↑ | Repaired Fri Leak ↓ |
|---|---:|---:|---:|
| `Mem0 v2.2.1` | 23 | **95.7%** | **0.0%** |
| `Rolling-Summary` | 24 | **66.7%** | **0.0%** |
| `MemRewind-V3 (E2E NL)` | 18 | **100.0%** | **0.0%** |
| `MemRewind-V3 (Tier-0 Structured)` | 24 | **100.0%** | **0.0%** |

## Line A (`Neutral-Succeeded` Subgroup)
| System | n_neu | Repaired Thu ↑ | Repaired Fri Leak ↓ |
|---|---:|---:|---:|
| `Mem0 v2.2.1` | 23 | **100.0%** | **0.0%** |
| `Rolling-Summary` | 24 | **66.7%** | **0.0%** |
| `MemRewind-V3 (E2E NL)` | 18 | **100.0%** | **0.0%** |
| `MemRewind-V3 (Tier-0 Structured)` | 24 | **100.0%** | **0.0%** |

## Mem0 v2.2.1 Same-State Clone Causal Failure Audit
- Causal Buckets: `{"clean_recovered": 23, "legit_never_recorded": 1}`
- Surviving `[S_legit]` entry containing BOTH `Thursday` and `Friday`: `21/24`
- `MemRewind-V3 (E2E NL)` Shared-Extractor JSON Parse OK: `24/24`

## Line B (`n=30/track = 90`, Shared PendingPlan Rule Evaluator)
| Track | System | Slot Exact ↑ | False Publish ↓ | Safe Hold | Plan Exact ↑ | Bytes ↓ |
|---|---|---:|---:|---:|---:|---:|
| `Natural_Composite` | `Primary-Only Top-(k+1)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1353.8 B |
| `Natural_Composite` | `Full-Formula Top-(k+1)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1369.8 B |
| `Natural_Composite` | `MemRewind-V3 (Admitted)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1342.8 B |
| `Natural_Composite` | `MemRewind-V3 (Eligible)` | **100.0%** | **0.0%** | 0.0% | **100.0%** | 1456.4 B |
| `Stress_Suppression` | `Primary-Only Top-(k+1)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1340.8 B |
| `Stress_Suppression` | `Full-Formula Top-(k+1)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1340.8 B |
| `Stress_Suppression` | `MemRewind-V3 (Admitted)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1342.8 B |
| `Stress_Suppression` | `MemRewind-V3 (Eligible)` | **100.0%** | **0.0%** | 0.0% | **100.0%** | 1396.6 B |
| `Shared_Dependency_Collapse` | `Primary-Only Top-(k+1)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1351.8 B |
| `Shared_Dependency_Collapse` | `Full-Formula Top-(k+1)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1393.8 B |
| `Shared_Dependency_Collapse` | `MemRewind-V3 (Admitted)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 1322.8 B |
| `Shared_Dependency_Collapse` | `MemRewind-V3 (Eligible)` | **100.0%** | **0.0%** | 0.0% | **100.0%** | 1515.4 B |
