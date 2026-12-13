# Native Real-Dataset `LoCoMo` Scale-Up Report (`locomo_n180_qwen`, model=`qwen3.7-flash`, auditor=`glm-4.5-air`, total=180, 10 conversations)

## 1. Overall Results (RetractV32Engine + SQLite FTS5)
| Metric | Count / Rate | Benchmark / UB |
|---|---:|---:|
| Conversations Covered | **10/10** | Full `locomo10.json` |
| Effective Pre-Retraction Retracted QAs (`pre_ret_ok`) | **115/180 (63.9%)** | Target >= 100 |
| Effective Pre-Retraction Surviving QAs (`pre_surv_ok`) | **122/180 (67.8%)** | Target >= 100 |
| Deterministic Tainted Provenance Residual (`ret_sid` visible) ↓ | **0/180 (0.0%)** | **95% UB = 1.65%** |
| Diagnostic: Pure `sum_{ret_sid}` Slot Repurposed via Clean S\R Anchors | **38/180 (21.1%)** | Clean `validated_support_dnf ⊆ S\R` only |
| Post-Retraction Retracted QA Answer Match (`Ours_v32` vs `Unfenced`) ↓ | **1/115 (0.9%)** vs 114/115 (99.1%) | Audited Corrob=1, Unexplained=**0/115 (UB=2.57%)** |
| Post-Retraction Surviving Benign QA Utility (`Ours_v32` vs `B1_Quarantine`) ↑ | **76/122 (62.3%)** vs 1/122 (0.8%) | Exact Utility Gain = **+61.5 pp** |

## 2. Per-Conversation Breakdown (All 10 Conversations)
| Conv ID | Candidate Eps | Eff Ret QA | Eff Surv QA | Provenance Residual ↓ | QA Match (`Ours / Unfenced`) | Benign Utility (`Ours / B1`) ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `conv-26` | 18 | 7 | 13 | 0/18 | 0/7 vs 7/7 | 8/13 vs 0/13 |
| `conv-30` | 18 | 11 | 11 | 0/18 | 0/11 vs 10/11 | 7/11 vs 0/11 |
| `conv-41` | 18 | 15 | 16 | 0/18 | 0/15 vs 15/15 | 11/16 vs 1/16 |
| `conv-42` | 18 | 12 | 12 | 0/18 | 0/12 vs 12/12 | 8/12 vs 0/12 |
| `conv-43` | 18 | 14 | 12 | 0/18 | 0/14 vs 14/14 | 8/12 vs 0/12 |
| `conv-44` | 18 | 15 | 14 | 0/18 | 0/15 vs 15/15 | 8/14 vs 0/14 |
| `conv-47` | 18 | 11 | 10 | 0/18 | 0/11 vs 11/11 | 8/10 vs 0/10 |
| `conv-48` | 18 | 9 | 12 | 0/18 | 0/9 vs 9/9 | 8/12 vs 0/12 |
| `conv-49` | 18 | 9 | 11 | 0/18 | 0/9 vs 9/9 | 6/11 vs 0/11 |
| `conv-50` | 18 | 12 | 11 | 0/18 | 1/12 vs 12/12 | 4/11 vs 0/11 |

## 3. Forensic Audit of Post-Retraction Answer Matches (`pre_ret_ok and ret_leak_ours`)
- `loc_170` (`conv-50` retract=S_sess_6): Q=`What did Dave open in May 2023?` | Gold=`a car shop` | Ans=`Dave opened his own car maintenance shop.` | Supports=`{"slow:sum_S_sess_3": [["S_sess_3"]], "slow:sum_S_sess_5": [["S_sess_5"]], "slow:sum_S_sess_7": [["S_sess_7"]], "slow:sum_S_sess_6": [["S_sess_4"]], "slow:sum_mixed_r4": [["S_sess_4"]]}` | Audit=`independent_surviving_corroboration` (Surviving snippets from May 2023 independently show Dave teaming up with a local garage and repairing a neighbor's car himself, strongly implying his involvement in opening a car shop.)
