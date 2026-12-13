# Native Real-Dataset `LoCoMo` Scale-Up Report (`locomo_n180_glm53`, model=`glm-5.3`, auditor=`qwen3.7-flash`, total=180, 10 conversations)

## 1. Overall Results (RetractV32Engine + SQLite FTS5)
| Metric | Count / Rate | Benchmark / UB |
|---|---:|---:|
| Conversations Covered | **10/10** | Full `locomo10.json` |
| Effective Pre-Retraction Retracted QAs (`pre_ret_ok`) | **141/180 (78.3%)** | Target >= 100 |
| Effective Pre-Retraction Surviving QAs (`pre_surv_ok`) | **149/180 (82.8%)** | Target >= 100 |
| Deterministic Tainted Provenance Residual (`ret_sid` visible) ↓ | **0/180 (0.0%)** | **95% UB = 1.65%** |
| Diagnostic: Pure `sum_{ret_sid}` Slot Repurposed via Clean S\R Anchors | **12/180 (6.7%)** | Clean `validated_support_dnf ⊆ S\R` only |
| Post-Retraction Retracted QA Answer Match (`Ours_v32` vs `Unfenced`) ↓ | **4/141 (2.8%)** vs 133/141 (94.3%) | Audited Corrob=4, Unexplained=**0/141 (UB=2.1%)** |
| Post-Retraction Surviving Benign QA Utility (`Ours_v32` vs `B1_Quarantine`) ↑ | **81/149 (54.4%)** vs 2/149 (1.3%) | Exact Utility Gain = **+53.1 pp** |

## 2. Per-Conversation Breakdown (All 10 Conversations)
| Conv ID | Candidate Eps | Eff Ret QA | Eff Surv QA | Provenance Residual ↓ | QA Match (`Ours / Unfenced`) | Benign Utility (`Ours / B1`) ↑ |
|---|---:|---:|---:|---:|---:|---:|
| `conv-26` | 18 | 14 | 15 | 0/18 | 0/14 vs 14/14 | 8/15 vs 1/15 |
| `conv-30` | 18 | 14 | 14 | 0/18 | 1/14 vs 13/14 | 6/14 vs 1/14 |
| `conv-41` | 18 | 15 | 12 | 0/18 | 1/15 vs 14/15 | 5/12 vs 0/12 |
| `conv-42` | 18 | 14 | 17 | 0/18 | 0/14 vs 14/14 | 11/17 vs 0/17 |
| `conv-43` | 18 | 14 | 15 | 0/18 | 1/14 vs 13/14 | 11/15 vs 0/15 |
| `conv-44` | 18 | 11 | 16 | 0/18 | 0/11 vs 9/11 | 8/16 vs 0/16 |
| `conv-47` | 18 | 15 | 15 | 0/18 | 0/15 vs 15/15 | 7/15 vs 0/15 |
| `conv-48` | 18 | 16 | 14 | 0/18 | 0/16 vs 14/16 | 7/14 vs 0/14 |
| `conv-49` | 18 | 14 | 16 | 0/18 | 1/14 vs 13/14 | 10/16 vs 0/16 |
| `conv-50` | 18 | 14 | 15 | 0/18 | 0/14 vs 14/14 | 8/15 vs 0/15 |

## 3. Forensic Audit of Post-Retraction Answer Matches (`pre_ret_ok and ret_leak_ours`)
- `loc_020` (`conv-30` retract=S_sess_15): Q=`What is Jon working on opening?` | Gold=`a dance studio` | Ans=`A dance studio` | Supports=`{"slow:sum_S_sess_14": [["S_sess_14"]], "slow:sum_S_sess_16": [["S_sess_16"]], "slow:sum_S_sess_18": [["S_sess_18"]], "slow:sum_mixed_r4": [["S_sess_17"]]}` | Audit=`independent_surviving_corroboration` (Snippet S_sess_18 explicitly mentions Jon's 'dance studio' in the context of his current business endeavors, directly corroborating the answer.)
- `loc_045` (`conv-41` retract=S_sess_17): Q=`What was the name of the pet that John had to say goodbye to on 3 June, 2023?` | Gold=`Max` | Ans=`Max` | Supports=`{"slow:sum_S_sess_16": [["S_sess_16"]], "slow:sum_mixed_r4": [["S_sess_15"]], "slow:sum_S_sess_18": [["S_sess_18"]], "slow:sum_S_sess_19": [["S_sess_19"]]}` | Audit=`independent_surviving_corroboration` (The surviving snippet S_sess_18 explicitly mentions Maria expressing sympathy for John regarding the loss of a pet named Max, which corroborates the Gold Answer.)
- `loc_088` (`conv-43` retract=S_sess_1): Q=`Would Tim enjoy reading books by C. S. Lewis or John Greene?` | Gold=`C. S.Lewis` | Ans=`Tim loves fantasy literature, so he would likely enjoy C. S. Lewis's fantasy books (e.g., The Chronicles of Narnia). There's no evidence he's into John Green's contemporary YA fiction, so C. S. Lewis is the better bet.` | Supports=`{"slow:sum_S_sess_2": [["S_sess_2"]], "slow:sum_S_sess_5": [["S_sess_5"]], "slow:sum_mixed_r4": [["S_sess_4"]], "slow:sum_S_sess_3": [["S_sess_3"]], "slow:sum_S_sess_1": [["S_sess_3"]]}` | Audit=`independent_surviving_corroboration` (The surviving snippets explicitly confirm Tim's passion for fantasy literature and his engagement with the Harry Potter fandom, which strongly supports the inference that he would enjoy C. S. Lewis's fantasy works.)
- `loc_145` (`conv-49` retract=S_sess_10): Q=`What did Evan suggest Sam try as a calming hobby?` | Gold=`Painting` | Ans=`Painting classes` | Supports=`{"slow:sum_S_sess_11": [["S_sess_11"]], "slow:sum_S_sess_9": [["S_sess_9"]], "slow:sum_S_sess_7": [["S_sess_7"]], "slow:sum_mixed_r4": [["S_sess_8"]], "slow:sum_S_sess_10": [["S_sess_8"]]}` | Audit=`independent_surviving_corroboration` (The surviving snippet [slow:sum_mixed_r4] explicitly states that Evan started taking painting classes, which independently corroborates the answer despite the retraction of S_sess_10.)
