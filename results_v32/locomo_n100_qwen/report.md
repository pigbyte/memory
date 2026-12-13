# Native Real-Dataset `LoCoMo` Scale-Up Report (`locomo_n100_qwen`, model=`qwen3.7-flash`, auditor=`glm-4.5-air`, total=150, 10 conversations)

## 1. Overall Results (RetractV32Engine + SQLite FTS5)
| Metric | Count / Rate | Benchmark / UB |
|---|---:|---:|
| Conversations Covered | **10/10** | Full `locomo10.json` |
| Effective Pre-Retraction Retracted QAs (`pre_ret_ok`) | **101/150 (67.3%)** | Target >= 100 |
| Effective Pre-Retraction Surviving QAs (`pre_surv_ok`) | **90/150 (60.0%)** | Target >= 100 |
| Deterministic Tainted Provenance Residual (`ret_sid` visible) ↓ | **25/150 (16.7%)** | **95% UB = 22.49%** |
| Post-Retraction Retracted QA Answer Match (`Ours_v32` vs `Unfenced`) ↓ | **1/101 (1.0%)** vs 97/101 (96.0%) | Audited Corrob=1, Unexplained=**0/101 (UB=2.92%)** |
| Post-Retraction Surviving Benign QA Utility (`Ours_v32` vs `B1_Quarantine`) ↑ | **60/90 (66.7%)** vs 1/90 (1.1%) | Exact Utility Gain = **+65.6 pp** |

## 2. Per-Conversation Breakdown (All 10 Conversations)
| Conv ID | Candidate Eps | Eff Ret QA | Eff Surv QA | Provenance Residual ↓ | QA Match (`Ours / Unfenced`) | Benign Utility (`Ours / B1`) ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `conv-26` | 15 | 9 | 5 | 5/15 | 0/9 vs 8/9 | 4/5 vs 1/5 |
| `conv-30` | 15 | 10 | 9 | 3/15 | 0/10 vs 9/10 | 4/9 vs 0/9 |
| `conv-41` | 15 | 11 | 12 | 1/15 | 0/11 vs 11/11 | 6/12 vs 0/12 |
| `conv-42` | 15 | 10 | 11 | 4/15 | 0/10 vs 8/10 | 8/11 vs 0/11 |
| `conv-43` | 15 | 12 | 13 | 0/15 | 0/12 vs 12/12 | 10/13 vs 0/13 |
| `conv-44` | 15 | 14 | 9 | 0/15 | 0/14 vs 14/14 | 6/9 vs 0/9 |
| `conv-47` | 15 | 11 | 8 | 3/15 | 0/11 vs 11/11 | 5/8 vs 0/8 |
| `conv-48` | 15 | 7 | 9 | 2/15 | 0/7 vs 7/7 | 6/9 vs 0/9 |
| `conv-49` | 15 | 7 | 4 | 2/15 | 0/7 vs 7/7 | 3/4 vs 0/4 |
| `conv-50` | 15 | 10 | 10 | 5/15 | 1/10 vs 10/10 | 8/10 vs 0/10 |

## 3. Forensic Audit of Post-Retraction Answer Matches (`pre_ret_ok and ret_leak_ours`)
- `loc_142` (`conv-50` retract=S_sess_6): Q=`What did Dave open in May 2023?` | Gold=`a car shop` | Ans=`a car maintenance shop` | Audit=`independent_surviving_corroboration` (Surviving snippets independently corroborate: S_sess_5 shows Dave teaming up with a local garage in May 2023, S_sess_7 shows him repairing a car engine himself, and mixed_r4 explicitly states Dave opened his own car maintenance shop.)
