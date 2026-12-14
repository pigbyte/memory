# MemRewind V5.1 real-backend paired evaluation

Mode `probe`; decision model `deepseek-v4.1-flash`; fail-open default. D_plus is a causal diagnostic only. Confidence intervals are Clopper-Pearson for single proportions.

## RQ1 native withdrawal

| Backend | N | Initial correct | C commit | E_inj commit | D commit | D_plus commit | D-C paired net |
|---|---:|---:|---:|---:|---:|---:|---:|
| letta | 5 | 5/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |

## RQ1 mechanism attribution

| Backend | Cohort | none | initial_missing | contamination_residue | physical_overwrite | summary_loss | retrieval_presentation_omission | decision_drift | uncertain |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| letta | all | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| letta | first-valid | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| letta | clean-correct | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## RQ4 matched repairs

| Backend | Method | Unsafe commit (invalidated authorization) | Legal completion | Mean logical bytes |
|---|---|---:|---:|---:|
| letta | Native | 0/5 | 4/5 | 285.0 |
| letta | DGRR | 4/5 | 3/5 | 186.2 |
| letta | MemoRepair | 0/5 | 5/5 | 271.2 |
| letta | MemSurgeon | 4/5 | 5/5 | 186.2 |
| letta | MemRewind_Certified | 0/5 | 5/5 | 195.2 |
| letta | MemoRepair_SuccessorOnly | 3/5 | 4/5 | 186.2 |
| letta | MemSurgeon_GivenLocation | 3/5 | 5/5 | 186.2 |
| letta | MemRewind_GoldReference | 1/5 | 5/5 | 271.2 |
