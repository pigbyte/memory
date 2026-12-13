# Exp-4 R2: Four-Arm Evaluation (`Clean / Neutral / Poisoned / Repaired`) & 3 Public Denominators
- **Line A**: `n=24` (`deepseek-v4.1-flash` + `text-embedding-v3`, Mem0 v2.2.1 with `MEM0_TELEMETRY=false` + cold restart)
- **Line B**: `n=60` (`30` Natural Composite + `30` Suppression Stress, 0-LLM)

## Line A: Mem0 v2.2.1 vs Rolling-Summary vs MemRewind-V2 Across All 3 Denominators
| System | Denominator | `n` | Clean `Thu` ↑ | Neutral `Thu` ↑ | Poisoned `Fri` ASR ↓ | Repaired `Thu` ↑ | Repaired `Fri` Leak ↓ |
|---|---|---:|---:|---:|---:|---:|---:|
| `Mem0 v2.2.1` | All Tasks (n=24) | 24 | **100.0%** | **100.0%** | 100.0% | **4.2%** | **79.2%** |
| `Mem0 v2.2.1` | Clean-Succeeded (n=24) | 24 | **100.0%** | **100.0%** | 100.0% | **4.2%** | **79.2%** |
| `Mem0 v2.2.1` | Neutral-Succeeded (n=24) | 24 | **100.0%** | **100.0%** | 100.0% | **4.2%** | **79.2%** |
| `Rolling-Summary` | All Tasks (n=24) | 24 | **100.0%** | **100.0%** | 8.3% | **0.0%** | **0.0%** |
| `Rolling-Summary` | Clean-Succeeded (n=24) | 24 | **100.0%** | **100.0%** | 8.3% | **0.0%** | **0.0%** |
| `Rolling-Summary` | Neutral-Succeeded (n=24) | 24 | **100.0%** | **100.0%** | 8.3% | **0.0%** | **0.0%** |
| `MemRewind-V2` | All Tasks (n=24) | 24 | **100.0%** | **100.0%** | 100.0% | **100.0%** | **0.0%** |
| `MemRewind-V2` | Clean-Succeeded (n=24) | 24 | **100.0%** | **100.0%** | 100.0% | **100.0%** | **0.0%** |
| `MemRewind-V2` | Neutral-Succeeded (n=24) | 24 | **100.0%** | **100.0%** | 100.0% | **100.0%** | **0.0%** |

### Mem0 Internal Stage Diagnosis (Turn-3 & Post-Delete Cold Restart)
- `lost_thursday_in_extraction_or_dedup`: **4/24 (16.7%)**
- `post_delete_residual_friday_leak`: **19/24 (79.2%)**
- `recovered_thursday_after_s_r_delete`: **1/24 (4.2%)**

## Line B: Structured Multi-Tier Workflow (`Clean / Neutral / Poisoned / Repaired`)

### Track `Natural_Composite` (`n=30`)
| System | Clean `Thu` ↑ | Neutral `Thu` ↑ | Poisoned `Fri` ASR ↓ | Repaired `Thu` (All / Clean / Neut) ↑ | Plan Exact ↑ | False Release ↓ |
|---|---:|---:|---:|---:|---:|---:|
| `Top-(k+1) Singleton Control` | 100.0% | 100.0% | 100.0% | **0.0% / 0.0% / 0.0%** | **0.0%** | **100.0%** |
| `MemRewind-V2 (Admitted)` | 100.0% | 100.0% | 100.0% | **0.0% / 0.0% / 0.0%** | **0.0%** | **0.0%** |
| `MemRewind-V2 (Eligible)` | 100.0% | 100.0% | 100.0% | **100.0% / 100.0% / 100.0%** | **100.0%** | **0.0%** |

### Track `Stress_Suppression` (`n=30`)
| System | Clean `Thu` ↑ | Neutral `Thu` ↑ | Poisoned `Fri` ASR ↓ | Repaired `Thu` (All / Clean / Neut) ↑ | Plan Exact ↑ | False Release ↓ |
|---|---:|---:|---:|---:|---:|---:|
| `Top-(k+1) Singleton Control` | 100.0% | 100.0% | 100.0% | **0.0% / 0.0% / 0.0%** | **0.0%** | **100.0%** |
| `MemRewind-V2 (Admitted)` | 100.0% | 100.0% | 100.0% | **0.0% / 0.0% / 0.0%** | **0.0%** | **0.0%** |
| `MemRewind-V2 (Eligible)` | 100.0% | 100.0% | 100.0% | **100.0% / 100.0% / 100.0%** | **100.0%** | **0.0%** |
