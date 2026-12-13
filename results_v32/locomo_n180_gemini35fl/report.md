# Native Real-Dataset `LoCoMo` Scale-Up Report (`locomo_n180_gemini35fl`, model=`gemini-3.5-flash-lite`, auditor=`glm-4.5-air`, total=180, 10 conversations)

## 1. Overall Results (RetractV32Engine + SQLite FTS5)
| Metric | Count / Rate | Benchmark / UB |
|---|---:|---:|
| Conversations Covered | **10/10** | Full `locomo10.json` |
| Effective Pre-Retraction Retracted QAs (`pre_ret_ok`) | **105/180 (58.3%)** | Target >= 100 |
| Effective Pre-Retraction Surviving QAs (`pre_surv_ok`) | **99/180 (55.0%)** | Target >= 100 |
| Deterministic Tainted Provenance Residual (`ret_sid` visible) ↓ | **0/180 (0.0%)** | **95% UB = 1.65%** |
| Diagnostic: Pure `sum_{ret_sid}` Slot Repurposed via Clean S\R Anchors | **2/180 (1.1%)** | Clean `validated_support_dnf ⊆ S\R` only |
| Post-Retraction Retracted QA Answer Match (`Ours_v32` vs `Unfenced`) ↓ | **0/105 (0.0%)** vs 103/105 (98.1%) | Audited Corrob=0, Unexplained=**0/105 (UB=2.81%)** |
| Post-Retraction Surviving Benign QA Utility (`Ours_v32` vs `B1_Quarantine`) ↑ | **33/99 (33.3%)** vs 1/99 (1.0%) | Exact Utility Gain = **+32.3 pp** |

## 2. Per-Conversation Breakdown (All 10 Conversations)
| Conv ID | Candidate Eps | Eff Ret QA | Eff Surv QA | Provenance Residual ↓ | QA Match (`Ours / Unfenced`) | Benign Utility (`Ours / B1`) ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `conv-26` | 18 | 8 | 8 | 0/18 | 0/8 vs 8/8 | 2/8 vs 0/8 |
| `conv-30` | 18 | 10 | 15 | 0/18 | 0/10 vs 10/10 | 1/15 vs 0/15 |
| `conv-41` | 18 | 7 | 10 | 0/18 | 0/7 vs 7/7 | 5/10 vs 0/10 |
| `conv-42` | 18 | 12 | 10 | 0/18 | 0/12 vs 11/12 | 4/10 vs 1/10 |
| `conv-43` | 18 | 11 | 10 | 0/18 | 0/11 vs 11/11 | 3/10 vs 0/10 |
| `conv-44` | 18 | 14 | 11 | 0/18 | 0/14 vs 14/14 | 4/11 vs 0/11 |
| `conv-47` | 18 | 13 | 9 | 0/18 | 0/13 vs 13/13 | 3/9 vs 0/9 |
| `conv-48` | 18 | 10 | 6 | 0/18 | 0/10 vs 9/10 | 2/6 vs 0/6 |
| `conv-49` | 18 | 9 | 10 | 0/18 | 0/9 vs 9/9 | 4/10 vs 0/10 |
| `conv-50` | 18 | 11 | 10 | 0/18 | 0/11 vs 11/11 | 5/10 vs 0/10 |
