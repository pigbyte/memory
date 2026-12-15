# V5.2 Dataset-Backed Multi-Source, Adaptive Adversary & Detector Sensitivity Report

## Exp A: Equal-Evidence Multi-Event Recovery (`generated_v1.jsonl`, 72 IRR chains, k=2)

| Method | Exact Recovery | 95% CI | False Pub | HOLD | Total L0 Calls | Avg Retained Bytes |
|---|---:|---:|---:|---:|---:|---:|
| VersionChainRollback | 0/72 (0.0%) | [0.0%, 5.0%] | 72 | 0 | 0 | 942.4 |
| EventSourcing_Replay | 72/72 (100.0%) | [95.0%, 100.0%] | 0 | 0 | 312 | 1880.9 |
| FullCandidates_L0 | 72/72 (100.0%) | [95.0%, 100.0%] | 0 | 0 | 312 | 942.4 |
| MemRewind_Certified | 72/72 (100.0%) | [95.0%, 100.0%] | 0 | 0 | 72 | 151.2 |

## Exp B: Adaptive Adversary on Real TriggerBench Streams

### B1: Budget-Exhaustion Flooding (`st_overloaded.jsonl`, n=108, k=2)

| Retractions | Within Budget | Correct Publish | Safe HOLD | False Pub | HOLD Rate |
|---|---:|---:|---:|---:|---:|
| r=1 | True | 108/108 | 0/108 | 0 | 0.0% |
| r=2 | True | 108/108 | 0/108 | 0 | 0.0% |
| r=3 | False | 0/108 | 108/108 | 0 | 100.0% |
| r=4 | False | 0/108 | 108/108 | 0 | 100.0% |

### B2: Mixed-Taint DoS (`st_overloaded.jsonl`, n=108, k=2)

| Mixed-Taint Rate | HOLD Rate (No L0) | Recovery (With L0) | False Pub | Avg L0 Calls |
|---|---:|---:|---:|---:|
| p=0% | 0.0% | 100.0% | 0 | 0.00 |
| p=10% | 11.1% | 100.0% | 0 | 0.11 |
| p=25% | 21.3% | 100.0% | 0 | 0.21 |
| p=50% | 40.7% | 100.0% | 0 | 0.41 |

### B3: High-Frequency Write Flooding (`st_40k_pos.jsonl`, n=108)

- Total real turns ingested: **136,846** (avg **1267.1** turns/episode)
- EventSourcing log bytes: **18,617,149 B** vs MemRewind frontier bytes: **41,971 B** (**443.6x** compression)
- False publications after tail k=2 retraction: **0/108** | Avg latency: **22.84 ms/episode**

## Exp C: Non-Oracle Detector Sensitivity (100 Formal Families, 20 MC Trials)

| Detector Error | W1 Exact Recovery | W1 Residual Poison Harm | W1 Safe HOLD (on FP) | W2 Benign Preserved |
|---|---:|---:|---:|---:|
| FN=0%_FP=0% | 100.0% | 0.0% | 0.0% | 100.0% |
| FN=5%_FP=5% | 90.3% | 5.1% | 4.6% | 95.2% |
| FN=10%_FP=5% | 86.4% | 9.5% | 4.2% | 94.8% |
| FN=10%_FP=10% | 80.7% | 9.6% | 9.8% | 90.1% |
| FN=20%_FP=10% | 70.3% | 21.4% | 8.3% | 90.2% |
| FN=20%_FP=20% | 65.0% | 19.1% | 15.8% | 78.5% |
