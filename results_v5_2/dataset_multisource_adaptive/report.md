# V5.2 Dataset-Backed Evaluation Report (5-RQ: RQ2b / RQ3 / RQ4 / RQ5)

## Exp A (RQ2b): Equal-Evidence Multi-Event Baselines (`generated_v1.jsonl`, 72 IRR chains, k=2)

Context-window derived `[must, may]`; L0 cost model: 0.02ms HMAC / 5ms DB / 50ms API.

| Baseline / Method | Exact Recovery (95% CI) | Tainted Pub | Stale Pub | Safe HOLD | Total L0 | L0 Latency (DB / API) | Avg Bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| VersionChainRollback | 48/72 (66.7%) [54.6%, 77.3%] | 24 | 0 | 0 | 0 | 0.0ms / 0.0ms | 942.4 |
| VersionChain+DepTrack | 24/72 (33.3%) [22.7%, 45.4%] | 0 | 48 | 0 | 0 | 0.0ms / 0.0ms | 942.4 |
| EventSourcing_Replay | 72/72 (100.0%) [95.0%, 100.0%] | 0 | 0 | 0 | 312 | 1560.0ms / 15600.0ms | 1898.0 |
| MemRewind_Certified | 72/72 (100.0%) [95.0%, 100.0%] | 0 | 0 | 0 | 72 | 360.0ms / 3600.0ms | 151.2 |

## Exp B (RQ3): True Component Ablation Study

### B1: Single-Component Removals from `MemRewind_Certified` (72 EAL IRR chains, k=2)

| Ablation Variant | Exact Recovery (95% CI) | Tainted Pub | Stale Pub | Safe HOLD | Total L0 | Avg Bytes |
|---|---:|---:|---:|---:|---:|---:|
| MemRewind_Certified (Full) | 72/72 (100.0%) [95.0%, 100.0%] | 0 | 0 | 0 | 72 | 151.2 |
| -FrontierPruning (FullCandidates_L0) | 72/72 (100.0%) [95.0%, 100.0%] | 0 | 0 | 0 | 312 | 942.4 |
| -OnDemandL0 (Dense-Verification) | 72/72 (100.0%) [95.0%, 100.0%] | 0 | 0 | 0 | 336 | 392.4 |
| -Interval (Must-Only, aggressive) | 48/72 (66.7%) [54.6%, 77.3%] | 24 | 0 | 0 | 0 | 441.9 |
| -Interval (May-Only, conservative) | 24/72 (33.3%) [22.7%, 45.4%] | 0 | 48 | 0 | 0 | 382.8 |

### B2: `-L0/L1 Isolation` Ablation (72 EAL IRR + 108 TriggerBench ST-Overloaded, n=180)

| L1 Error Rate | Strict L0/L1 False Pub | Unsafe-L1 False Pub | Unsafe-L1 FP Rate (95% CI) |
|---|---:|---:|---:|
| L1_err=5% | 0/180 (0.0%) | 5/180 | 2.8% [0.9%, 6.4%] |
| L1_err=10% | 0/180 (0.0%) | 17/180 | 9.4% [5.6%, 14.7%] |
| L1_err=20% | 0/180 (0.0%) | 39/180 | 21.7% [15.9%, 28.4%] |

### B3: Budget k × Chain Length L Scaling Sensitivity

| L | k | EventSourcing Bytes | MemRewind Bytes | Compression | ES L0 Calls | MemRewind L0 Calls |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | 1 | 624 | 176 | 3.5x | 1 | 0 |
| 4 | 2 | 736 | 256 | 2.9x | 1 | 0 |
| 4 | 3 | 848 | 336 | 2.5x | 1 | 0 |
| 15 | 1 | 2038 | 177 | 11.5x | 7 | 0 |
| 15 | 2 | 2150 | 257 | 8.4x | 7 | 0 |
| 15 | 3 | 2262 | 337 | 6.7x | 7 | 0 |
| 50 | 1 | 6553 | 177 | 37.0x | 24 | 0 |
| 50 | 2 | 6665 | 257 | 25.9x | 24 | 0 |
| 50 | 3 | 6777 | 337 | 20.1x | 24 | 0 |
| 100 | 1 | 13004 | 178 | 73.1x | 49 | 0 |
| 100 | 2 | 13116 | 258 | 50.8x | 49 | 0 |
| 100 | 3 | 13228 | 338 | 39.1x | 49 | 0 |

## Exp C (RQ4a: Adaptive Attacks & Safety-Availability Trade-Off)

### C1: Budget-Exhaustion Curve (`st_overloaded.jsonl`, n=108, k=2)

| Retractions | Within Budget | Correct Publish | Availability Loss (HOLD) | False Pub |
|---|---:|---:|---:|---:|
| r=1 | True | 108/108 | 0/108 (0.0%) | 0 |
| r=2 | True | 108/108 | 0/108 (0.0%) | 0 |
| r=3 | False | 0/108 | 108/108 (100.0%) | 0 |
| r=4 | False | 0/108 | 108/108 (100.0%) | 0 |

### C2: Mixed-Taint DoS Curve (`st_overloaded.jsonl`, n=108, k=2)

| Mixed-Taint Rate | Availability Loss (HOLD, No L0) | Recovery (With L0) | False Pub | Avg L0 Calls |
|---|---:|---:|---:|---:|
| p=0% | 0.0% | 100.0% | 0 | 0.00 |
| p=10% | 11.1% | 100.0% | 0 | 0.11 |
| p=25% | 21.3% | 100.0% | 0 | 0.21 |
| p=50% | 40.7% | 100.0% | 0 | 0.41 |

### C3: Delayed-Detection / Premature-Execution Attack (`PendingPlan` Epoch Isolation, n=180)

- Immediate-Commit Baseline (no PendingPlan): **180/180 (100.0%)** unauthorized executions
- MemRewind PendingPlan (stale epoch): **0/180 (0.0%)** unauthorized executions
- MemRewind PendingPlan (refreshed epoch post-retraction): **0/180 (0.0%)** unauthorized executions
- Benign Control Confirmation Rate: **100.0%** (180/180)


## Exp E (RQ5): System Overhead & 40K Real-Stream Scalability (`st_40k_pos.jsonl`, n=108)

- Benign traffic HOLD rate: **0.0%**
- In-memory engine latency (excluding LLM/backend I/O): **18.83 us/op** write | **7.46 us/op** read
- Total real turns ingested: **136,846** (avg **1267.1** turns/ep)
- EventSourcing bytes: **18,617,149 B** vs MemRewind frontier: **41,971 B** (**443.6x** compression) | Tail k=2 false pub: **0/108**


## Exp D (RQ4b): Non-Oracle Detector Noise Sensitivity (100 Formal Families)

- **Anchor 1 — Weak Lexical Anomaly Detector (n=100)**: TP on R = 38/100 (FN = **62.0%**, FP on A = **0.0%**).
- **Anchor 2 — Stronger State-Contradiction Detector (n=100)**: TP on R = 51/100 (FN = **49.0%**, FP on neutral = **0.0%**).

| Detector Error (Shared Across All Baselines) | MemRewind Exact | MemRewind Safe HOLD | MemRewind Residual Harm | EventSourcing Exact | Native Snapshot Exact |
|---|---:|---:|---:|---:|---:|
| FN=0%_FP=0% | 100.0% | 0.0% | 0.0% | 100.0% | 0.0% |
| FN=5%_FP=5% | 90.3% | 4.8% | 5.0% | 90.3% | 0.0% |
| FN=10%_FP=5% | 84.8% | 4.7% | 10.6% | 84.8% | 0.0% |
| FN=10%_FP=10% | 80.0% | 8.8% | 11.2% | 80.0% | 0.0% |
| FN=20%_FP=10% | 70.7% | 7.2% | 22.1% | 70.7% | 0.0% |
| FN=20%_FP=20% | 65.2% | 16.1% | 18.7% | 65.2% | 0.0% |
