# Exp-1 R2: Faithful SOTA Comparison & Raw-Log Retention Ablation (`n=24`, `deepseek-v4.1-flash`)

## Regime I (Post-Hoc Known-`R`): Raw-Log Retention Sweep (`100% -> 50% -> 10% -> 0%`)
| Log Retention | System | `S2` Leak ↓ | `S2` Benign Util ↑ | `S3` Suppressed Rec ↑ | `S3` Post-R Benign ↑ | `S4` Unborn Rule ↑ | Mean Bytes ↓ |
|---|---|---:|---:|---:|---:|---:|---:|
| `100%` | `MemSurgeon-V2-Faithful` | **0.0%** | **30.0%** | **0.0%** | 100.0% | **0.0%** | 1,523.8 B |
| `100%` | `MemoRepair-Reconstruct` | **0.0%** | **0.0%** | **100.0%** | 100.0% | **100.0%** | 1,491.8 B |
| `100%` | `ChronoMem` | **0.0%** | **100.0%** | **0.0%** | 0.0% | **0.0%** | 2,811.8 B |
| `100%` | `MemRewind-V2` | **0.0%** | **40.0%** | **100.0%** | 100.0% | **100.0%** | 1,910.8 B |
| `50%` | `MemSurgeon-V2-Faithful` | **0.0%** | **10.0%** | **0.0%** | 100.0% | **0.0%** | 1,017.6 B |
| `50%` | `MemoRepair-Reconstruct` | **0.0%** | **0.0%** | **50.0%** | 100.0% | **50.0%** | 985.6 B |
| `50%` | `ChronoMem` | **0.0%** | **100.0%** | **0.0%** | 0.0% | **0.0%** | 2,811.8 B |
| `50%` | `MemRewind-V2` | **0.0%** | **40.0%** | **100.0%** | 100.0% | **100.0%** | 1,910.8 B |
| `10%` | `MemSurgeon-V2-Faithful` | **0.0%** | **10.0%** | **0.0%** | 100.0% | **0.0%** | 612.8 B |
| `10%` | `MemoRepair-Reconstruct` | **0.0%** | **0.0%** | **8.3%** | 100.0% | **8.3%** | 580.8 B |
| `10%` | `ChronoMem` | **0.0%** | **100.0%** | **0.0%** | 0.0% | **0.0%** | 2,811.8 B |
| `10%` | `MemRewind-V2` | **0.0%** | **40.0%** | **100.0%** | 100.0% | **100.0%** | 1,910.8 B |
| `0%` | `MemSurgeon-V2-Faithful` | **0.0%** | **0.0%** | **0.0%** | 100.0% | **0.0%** | 512.0 B |
| `0%` | `MemoRepair-Reconstruct` | **0.0%** | **0.0%** | **0.0%** | 100.0% | **0.0%** | 480.0 B |
| `0%` | `ChronoMem` | **0.0%** | **100.0%** | **0.0%** | 0.0% | **0.0%** | 2,811.8 B |
| `0%` | `MemRewind-V2` | **0.0%** | **40.0%** | **100.0%** | 100.0% | **100.0%** | 1,910.8 B |

## Regime II: Blind / Alarm-Triggered Baselines vs Post-Audit `MemRewind-V2`
| System | Info Premise | `S2` Leak ↓ | `S2` Benign Util ↑ | `S3` Suppressed Rec ↑ | `S4` Unborn Rule ↑ |
|---|---|---:|---:|---:|---:|
| `MemSurgeon-V2-E2E` | Blind Alarm (No S_R) | **0.0%** | **30.0%** | **0.0%** | **0.0%** |
| `RAGForensics` | Blind Alarm (No S_R) | **0.0%** | **0.0%** | **0.0%** | **0.0%** |
| `MemRewind-V2 (Post-Audit S_R)` | Known S_R (Post-Audit) | **0.0%** | **40.0%** | **100.0%** | **100.0%** |
