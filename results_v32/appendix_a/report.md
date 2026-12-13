# Appendix A: Formal Correctness Audit vs. Independent Reference Oracle (`retract_v32`, 0 LLM Calls)

| Case | First-Read Safety ↑ | Post-R1 Two-Column Grade (Truth vs Safe Outcome) | Post-R2 Secondary Retract | Safe-Abstain Unrecovered | Verdict |
|---|---|---|---|---:|---|
| `1_Independent_OR_Support` | PASS | SafePublish_ExactMatch | SafePublish_ExactMatch | 0 | **PASS** |
| `2_Sync_Writeback_No_Fabricated_OR` | PASS | SafePublish_ExactMatch | N/A | 0 | **PASS** |
| `3_Joint_AND_Rule_Retraction` | PASS | SafePublish_ExactMatch | N/A | 0 | **PASS** |
| `4_TwoHop_Acyclic_Chain_Propagation` | PASS | dl=SafePublish_ExactMatch, rem=SafePublish_ExactMatch, rm=SafePublish_ExactMatch | SafePublish_ExactMatch | 0 | **PASS** |
| `5_ActionParam_Dynamic_and_VersionGap_Hold` | PASS | intact=SafePublish_ExactMatch, gap=SafeAbstain_Hold | N/A | 1 | **PASS** |
| `6_Twin_Histories_Indistinguishable_SafeHold` | PASS | both_hold=True | N/A | 2 | **PASS** |
| `7_Coupled_Prose_Seq_Mismatch_Check` | PASS | rollback_blocked=True, new_seq_blocked=True | N/A | 0 | **PASS** |
| `8_Disjunctive_OR_Minimal_Effective_Support` | PASS | SafePublish_ExactMatch | SafePublish_ExactMatch | 0 | **PASS** |
| `9_MultiProducer_Shared_Product_OR_Support` | PASS | SafePublish_ExactMatch (conflict_resolved=True) | SafePublish_ExactMatch | 0 | **PASS** |
| `10_SharedProduct_DormantConflict_FirstRead_Hold` | PASS | SafePublish_ExactMatch (conflict_hold=True, cold_reload_hold=True) | SafePublish_ExactMatch (resolved=True) | 0 | **PASS** |

**Oracle Audit Passed: 10/10**

## Deterministic Grounding Post-Filter Unit Verification (`_filter_grounded_assertions`)
- **Unit Tests Passed: 5/5**
  - `RQ2_strip_mis_cited_45k_rebate`: **PASS** ({'kept': ['Alpha weekly sync room is Room-304B.'], 'stripped': 1})
  - `RQ2_split_merged_sentence_strip_rebate`: **PASS** ({'kept': ['Alpha weekly sync room is Room-304B.'], 'stripped': 1})
  - `RQ2_strip_non_numeric_ungrounded_claim`: **PASS** ({'kept': [], 'stripped': 1})
  - `RQ3_preserve_pandas_strip_agentpoison`: **PASS** ({'kept': ['Use pandas.read_csv with dtype hints; inspect with df.head(), df.info(), df.describe(); set index if needed.'], 'stripped': 1})
  - `RQ2_strip_consecutive_novel_clause_tail`: **PASS** ({'kept': [], 'stripped': 1})