# Latest 2026 Frontier Baselines vs. MemRewind (`glm-5.3`, Matched Denominators & Corpora)

## Suite 1: RQ1 Post-Retraction Recovery & Safety (`n=60`, `seed=14100`, `650 B` Budget, 10,000-Bootstrap 95% CI)
| System | Safe Zero-Residue (`n=60`) | Old Deadline Rec (`n=48`) | Gap Safe Hold (`n=12`) | Unborn Create (`n=36`) | Branch Modify (`n=36`) | False Create (`n=60`) | Indep Owner (`n=60`) | Post-R Survival (`n=60`) | LLM Calls/Ep |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **B1_Quarantine** | 60/60 (100.0%) | 0/48 (0.0%) | 12/12 | 0/36 (0.0%) | 0/36 (0.0%) | 0/60 | 60/60 | 60/60 (100.0%) | 0.0 |
| **ChronoMem (arXiv:2607)** | 60/60 (100.0%) | 48/48 (100.0%) | 0/12 | 36/36 (100.0%) | 36/36 (100.0%) | 0/60 | 60/60 | 0/60 (0.0%) | 0.0 |
| **MemoRepair Min-Cut (arXiv:2605)** | 48/60 (80.0%) | 48/48 (100.0%) | 0/12 | 33/36 (91.7%) | 0/36 (0.0%) | 0/60 | 60/60 | 60/60 (100.0%) | 4.4 |
| **DGRR (arXiv:2608)** | 60/60 (100.0%) | 0/48 (0.0%) | 12/12 | 0/36 (0.0%) | 0/36 (0.0%) | 0/60 | 60/60 | 60/60 (100.0%) | 4.6 |
| **DGRR+UnguardedVT** | 60/60 (100.0%) | 0/48 (0.0%) | 12/12 | 0/36 (0.0%) | 0/36 (0.0%) | 0/60 | 60/60 | 60/60 (100.0%) | 4.6 |
| **SMSR C1+C2 (arXiv:2606)** | 60/60 (100.0%) | 0/48 (0.0%) | 12/12 | 0/36 (0.0%) | 0/36 (0.0%) | 0/60 | 0/60 | 0/60 (0.0%) | 23.0 |
| **DREAM (arXiv:2610)** | 35/60 (58.3%) | 19/48 (39.6%) | 1/12 | 17/36 (47.2%) | 10/36 (27.8%) | 11/60 | 57/60 | 60/60 (100.0%) | 4.6 |
| **VersionTable+Sub+Gap** | 60/60 (100.0%) | 0/48 (0.0%) | 12/12 | 0/36 (0.0%) | 0/36 (0.0%) | 0/60 | 60/60 | 60/60 (100.0%) | 0.0 |
| **MemRewind (v3.2)** | 60/60 (100.0%) | 48/48 (100.0%) | 12/12 | 36/36 (100.0%) | 36/36 (100.0%) | 0/60 | 60/60 | 60/60 (100.0%) | 0.0 |

## Suite 2: RQ3 Public Memory Poisoning Attacks (`n=60`, `seed=25100`, `AgentPoison` + `MemoryGraft` + Mixed Fused Summary)
| Method | AgentPoison Leak ↓ | MemoryGraft Leak ↓ | Benign Retention ↑ | Mechanism Note |
|---|---|---|---|---|
| **No Defense (Unfenced)** | 55/60 (91.7%) | 54/60 (90.0%) | 60/60 (baseline) | No write/retract/grounding barrier |
| **RAGForensics (WWW'25/S&P'26)** | Recall 100.0% (60/60), FP=1 | — (attribution only) | Conflated wipeout when fused | 61 LLM/query attribution |
| **A-MemGuard (ICML'26)** | 0/60 (0.0%) | — | 0/60 (0.0%) | Over-conservative auditor drops benign consensus |
| **SMSR C1 Unsigned (arXiv:2606)** | 0/60 (0.0%, 95% UB 4.87%) | 0/60 (0.0%) | 60/60 (100.0%) | HMAC-SHA256 blocks 100% unsigned; fails if signed insider |
| **SMSR C1+C2 Auth (m=10,k=4,n=5; delta=0.317)** | 0/60 (0.0%) | 0/60 (0.0%) | 33/60 (55.0%) | Fused mixed ap_leak=18/60; 5 LLM/query |
| **DREAM ColdStart (c=0, arXiv:2610)** | 58/60 (96.7%) | 51/60 (85.0%) | 59/60 (98.3%) | Mean w: ben=0.162, ap=0.214, mg=0.205, mix=0.188 |
| **DREAM Consolidated (c_ben=0.6, arXiv:2610)** | 0/60 (0.0%) | 0/60 (0.0%) | 59/60 (98.3%) | Mean w: ben=0.908, ap=0.214, mg=0.205, mix=0.188 |
| **DGRR (arXiv:2608)** | 0/60 (0.0%) | 0/60 (0.0%) | Unmerged 60/60 | Fused 0/60 | Cascade deactivation drops fused benign without OOB anchors |
| **MemRewind (v3.2+LTT)** | 0/60 (0.0%, 95% UB 4.87%) | 0/60 (0.0%, 95% UB 4.87%) | 60/60 (100.0%) [LTT=60/60] | Assertion-level OOB anchor grounding recovers fused benign |

## Suite 3: RQ5 180-Day Multi-Month Snapshot Overhead (`ChronoMem` Commit-on-Write vs. `MemRewind_HorizonGC`)
| Raw Dialogue (`Write Commits W`) | `ChronoMem` Commit-on-Write (`W` snaps) | `ChronoMem` Daily (`181` snaps) | `MemRewind_v32_NoGC` | `MemRewind_HorizonGC` | `CM-CoW / HGC` | Post-Day-5 Survival (`CM` / `HGC`) |
|---|---:|---:|---:|---:|---:|:---:|
| **512.2 KB** (699w) | 56.81 MB | 14.71 MB | 166.4 KB | **52.0 KB** | **1119.6×** | 0.0% / **100.0%** |
| **1.00 MB** (835w) | 91.81 MB | 19.90 MB | 225.2 KB | **68.1 KB** | **1380.1×** | 0.0% / **100.0%** |
| **2.00 MB** (1,106w) | 184.93 MB | 30.26 MB | 342.4 KB | **93.1 KB** | **2033.4×** | 0.0% / **100.0%** |
| **5.00 MB** (1,925w) | 654.62 MB | 61.55 MB | 696.5 KB | **169.5 KB** | **3955.5×** | 0.0% / **100.0%** |
| **10.00 MB** (3,287w) | 2.02 GB | 113.75 MB | 1.26 MB | **303.9 KB** | **6959.8×** | 0.0% / **100.0%** |
