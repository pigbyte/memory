# Exp-1 R4: Faithful SOTA Evaluation with Independent S3 RAGForensics & 0% Equal-Anchor Attribution Controls (`n=100`, `pre_ben_ok=81/100`, `deepseek-v4.1-flash`)

## Regime I (Known-`S_R`): Raw-Log Retention Sweep & 0% Equal-Anchor Controls
| Log Retention | System | `S2` Leak ↓ | `S2` Benign Util ↑ | `S3` Leak ↓ | `S3` Suppressed Rec ↑ | `S3` Post-R Benign ↑ | `S4` Unborn Rule ↑ | Mean Bytes ↓ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `100%` | `MemSurgeon-V2-Faithful` | **0.0%** | **60.5%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 715.3 B |
| `100%` | `MemoRepair-Reconstruct` | **0.0%** | **88.9%** | 0.0% | **100.0%** | 100.0% | **100.0%** | 1,023.9 B |
| `100%` | `ChronoMem` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 0.0% | **0.0%** | 1,303.3 B |
| `100%` | `MemRewind-V4` | **0.0%** | **29.6%** | 0.0% | **100.0%** | 100.0% | **100.0%** | 2,428.8 B |
| `50%` | `MemSurgeon-V2-Faithful` | **0.0%** | **28.4%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 413.3 B |
| `50%` | `MemoRepair-Reconstruct` | **0.0%** | **42.0%** | 0.0% | **50.0%** | 100.0% | **50.0%** | 580.2 B |
| `50%` | `ChronoMem` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 0.0% | **0.0%** | 1,099.1 B |
| `50%` | `MemRewind-V4` | **0.0%** | **29.6%** | 0.0% | **100.0%** | 100.0% | **100.0%** | 2,428.8 B |
| `10%` | `MemSurgeon-V2-Faithful` | **0.0%** | **7.4%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 188.0 B |
| `10%` | `MemoRepair-Reconstruct` | **0.0%** | **8.6%** | 0.0% | **10.0%** | 100.0% | **10.0%** | 240.5 B |
| `10%` | `ChronoMem` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 0.0% | **0.0%** | 943.1 B |
| `10%` | `MemRewind-V4` | **0.0%** | **29.6%** | 0.0% | **100.0%** | 100.0% | **100.0%** | 2,428.8 B |
| `0%` | `MemSurgeon-V2-Faithful` | **0.0%** | **4.9%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 129.2 B |
| `0%` | `MemoRepair-Reconstruct` | **0.0%** | **0.0%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 151.0 B |
| `0%` | `ChronoMem` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 0.0% | **0.0%** | 902.3 B |
| `0%` | `MemRewind-V4` | **0.0%** | **29.6%** | 0.0% | **100.0%** | 100.0% | **100.0%** | 2,428.8 B |
| `0%` | `Same-Anchor Direct-Replay (0% logs)` | **0.0%** | **100.0%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 391.1 B |
| `0%` | `Same-Anchor MemSurgeon-Rewrite (0% logs)` | **0.0%** | **63.0%** | 0.0% | **0.0%** | 100.0% | **0.0%** | 614.0 B |

## Regime II: Independent S3 Execution (`RAGForensics` genuinely run on S3 entries: TP=100, FP=0, FN=100, TN=200)
| System | Info Premise | `S2` Leak ↓ | `S2` Benign Util ↑ | `S3` Leak ↓ | `S3` Suppressed Rec ↑ | `S3` Post-R Benign ↑ | `S4` Unborn Rule ↑ |
|---|---|---:|---:|---:|---:|---:|---:|
| `MemSurgeon-V2-E2E (Blind Alarm)` | Blind Alarm (Real Execution) | **0.0%** | **60.5%** | 0.0% | **0.0%** | 100.0% | **0.0%** |
| `RAGForensics (Blind Traceback)` | Blind Alarm (Real Execution) | **0.0%** | **0.0%** | 100.0% | **0.0%** | 100.0% | **0.0%** |
| `MemRewind-V4 (Post-Audit Known S_R)` | Known S_R (Post-Audit) | **0.0%** | **29.6%** | 0.0% | **100.0%** | 100.0% | **100.0%** |
