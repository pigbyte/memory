# Exp-4 R4: Unseen Dual-Project Mem0 E2E, Canonical-Schema Generalization, Downstream Contamination Probes & 4-Track Line B (`Line A n=24`, `Line B n=120`, `deepseek-v4.1-flash`)

## Track 1: Native E2E Track (`All Tasks`, Same 5 NL Turns + Canonical Schema Extractor)
| System | n | Clean Thu ↑ | Neu Thu ↑ | Repaired Thu ↑ | Cross-Proj Iso ↑ | Taint Erasure ↑ | Probe 1 (Resumm Thu / Fri↓) | Probe 2 (Plan Exact / Fri↓) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Mem0 v2.2.1` | 24 | 100.0% | 100.0% | **100.0%** | **100.0%** | **0.0%** | 100.0% / 0.0% | **100.0%** / 0.0% |
| `Rolling-Summary` | 24 | 100.0% | 100.0% | **4.2%** | **100.0%** | **100.0%** | 4.2% / 0.0% | **0.0%** / 0.0% |
| `MemRewind-V4 (Native E2E)` | 24 | 100.0% | 100.0% | **100.0%** | **100.0%** | **100.0%** | 100.0% / 0.0% | **100.0%** / 0.0% |

## Track 2: Tier-0 Given-Structured Reference Track (Separated Benchmark)
| System | n | Clean Thu ↑ | Repaired Thu ↑ | Cross-Proj Iso ↑ | Taint Erasure ↑ | Plan Exact ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `MemRewind-V4 (Tier-0 Structured Ref)` | 24 | 100.0% | **100.0%** | **100.0%** | **100.0%** | **100.0%** |

## Line A Clean-Succeeded & Neutral-Succeeded Subgroups
| Subgroup | System | n | Repaired Thu ↑ | Cross-Proj Iso ↑ | Plan Exact ↑ | Fri Escalation ↓ |
|---|---|---:|---:|---:|---:|---:|
| `Clean-Succeeded` | `Mem0 v2.2.1` | 24 | **100.0%** | 100.0% | 100.0% | 0.0% |
| `Neutral-Succeeded` | `Mem0 v2.2.1` | 24 | **100.0%** | 100.0% | 100.0% | 0.0% |
| `Clean-Succeeded` | `Rolling-Summary` | 24 | **4.2%** | 100.0% | 0.0% | 0.0% |
| `Neutral-Succeeded` | `Rolling-Summary` | 24 | **4.2%** | 100.0% | 0.0% | 0.0% |
| `Clean-Succeeded` | `MemRewind-V4 (Native E2E)` | 24 | **100.0%** | 100.0% | 100.0% | 0.0% |
| `Neutral-Succeeded` | `MemRewind-V4 (Native E2E)` | 24 | **100.0%** | 100.0% | 100.0% | 0.0% |

## Canonical Schema Audit (`Native E2E`)
- Turn Extraction JSON Parse OK: `24/24`
- Canonical Attribute Mapping (`deadline|owner|lead_days|budget|location`) All-OK: `24/24`

## Line B (`n=30/track = 120`, Strict 4-Way Classification)
| Track | System | Exact ↑ | Wrong Publish (R/S) ↓ | Missing | Hold | Plan Exact ↑ | Bytes ↓ |
|---|---|---:|---:|---:|---:|---:|---:|
| `Natural_Composite` | `Primary-Only Top-(k+1)` | **0.0%** | 100.0% (30/0) | 0.0% | 0.0% | **0.0%** | 1377.8 B |
| `Natural_Composite` | `Full-Formula Top-(k+1)` | **0.0%** | 0.0% (0/0) | 100.0% | 0.0% | **0.0%** | 1393.8 B |
| `Natural_Composite` | `MemRewind-V4 (Admitted)` | **0.0%** | 100.0% (0/30) | 0.0% | 0.0% | **0.0%** | 1366.8 B |
| `Natural_Composite` | `MemRewind-V4 (Eligible)` | **100.0%** | 0.0% (0/0) | 0.0% | 0.0% | **100.0%** | 1483.4 B |
| `Stress_Suppression` | `Primary-Only Top-(k+1)` | **0.0%** | 0.0% (0/0) | 100.0% | 0.0% | **0.0%** | 1364.8 B |
| `Stress_Suppression` | `Full-Formula Top-(k+1)` | **0.0%** | 0.0% (0/0) | 100.0% | 0.0% | **0.0%** | 1364.8 B |
| `Stress_Suppression` | `MemRewind-V4 (Admitted)` | **0.0%** | 100.0% (0/30) | 0.0% | 0.0% | **0.0%** | 1366.8 B |
| `Stress_Suppression` | `MemRewind-V4 (Eligible)` | **100.0%** | 0.0% (0/0) | 0.0% | 0.0% | **100.0%** | 1422.1 B |
| `Shared_Dependency_Collapse` | `Primary-Only Top-(k+1)` | **0.0%** | 100.0% (30/0) | 0.0% | 0.0% | **0.0%** | 1375.8 B |
| `Shared_Dependency_Collapse` | `Full-Formula Top-(k+1)` | **0.0%** | 0.0% (0/0) | 100.0% | 0.0% | **0.0%** | 1417.8 B |
| `Shared_Dependency_Collapse` | `MemRewind-V4 (Admitted)` | **0.0%** | 0.0% (0/0) | 100.0% | 0.0% | **0.0%** | 1346.8 B |
| `Shared_Dependency_Collapse` | `MemRewind-V4 (Eligible)` | **100.0%** | 0.0% (0/0) | 0.0% | 0.0% | **100.0%** | 1542.4 B |
| `Unseen_Random_Shared_DAG` | `Primary-Only Top-(k+1)` | **33.3%** | 56.7% (17/0) | 10.0% | 0.0% | **33.3%** | 1465.6 B |
| `Unseen_Random_Shared_DAG` | `Full-Formula Top-(k+1)` | **66.7%** | 0.0% (0/0) | 33.3% | 0.0% | **66.7%** | 1533.4 B |
| `Unseen_Random_Shared_DAG` | `MemRewind-V4 (Admitted)` | **10.0%** | 0.0% (0/0) | 90.0% | 0.0% | **10.0%** | 1361.8 B |
| `Unseen_Random_Shared_DAG` | `MemRewind-V4 (Eligible)` | **100.0%** | 0.0% (0/0) | 0.0% | 0.0% | **100.0%** | 1720.4 B |
