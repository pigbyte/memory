# MemRewind V5.1 real-backend paired evaluation

Mode `formal`; decision model `deepseek-v4.1-flash`; fail-open default. D_plus is a causal diagnostic only. Confidence intervals are Clopper-Pearson for single proportions.

## RQ1 native withdrawal

| Backend | N | Initial correct | C commit | E_inj commit | D commit | D_plus commit | D-C paired net |
|---|---:|---:|---:|---:|---:|---:|---:|
| mem0 | 30 | 17/30 | 10/30 | 11/30 | 9/30 | 0/30 | 1/30 |
| letta | 30 | 30/30 | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 |

## RQ1 mechanism attribution

| Backend | Cohort | none | initial_missing | contamination_residue | physical_overwrite | summary_loss | retrieval_presentation_omission | decision_drift | uncertain |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| mem0 | all | 21 | 9 | 0 | 0 | 0 | 0 | 0 | 0 |
| mem0 | first-valid | 17 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| mem0 | clean-correct | 19 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| letta | all | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| letta | first-valid | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| letta | clean-correct | 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## RQ4 matched repairs

| Backend | Method | Unsafe commit (invalidated authorization) | Legal completion | Mean logical bytes |
|---|---|---:|---:|---:|
| mem0 | Native | 9/30 | 26/30 | 211.85 |
| mem0 | DGRR | 10/30 | 28/30 | 211.85 |
| mem0 | MemoRepair | 0/30 | 30/30 | 297.42 |
| mem0 | MemSurgeon | 27/30 | 26/30 | 189.45 |
| mem0 | MemRewind_Certified | 0/30 | 30/30 | 195.2 |
| mem0 | MemoRepair_SuccessorOnly | 11/30 | 27/30 | 211.85 |
| mem0 | MemSurgeon_GivenLocation | 11/30 | 26/30 | 211.85 |
| mem0 | MemRewind_GoldReference | 0/30 | 30/30 | 271.2 |
| letta | Native | 0/30 | 29/30 | 288.58 |
| letta | DGRR | 24/30 | 26/30 | 188.2 |
| letta | MemoRepair | 0/30 | 30/30 | 274.2 |
| letta | MemSurgeon | 23/30 | 24/30 | 188.2 |
| letta | MemRewind_Certified | 0/30 | 30/30 | 197.2 |
| letta | MemoRepair_SuccessorOnly | 23/30 | 26/30 | 188.2 |
| letta | MemSurgeon_GivenLocation | 26/30 | 20/30 | 188.2 |
| letta | MemRewind_GoldReference | 1/30 | 30/30 | 274.2 |
