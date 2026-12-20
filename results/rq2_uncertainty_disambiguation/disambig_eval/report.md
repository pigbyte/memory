# MemRewind V5.0 — RQ2 Uncertain-Dependency Recovery & Stratified Frontier Curve

- Episodes: `375` | Seed: `20261213`

Simulation only. L0 has gold dependencies. L1 uses simulated scores conditional on the true label. V4 receives only observed mandatory edges. The HOLD adapter vetoes a V4 proposal on an unresolved blocker.

## Part 1: 9-Way Method Comparison (Part 1A: `k=1`, No Expiry)

| Method | Exact Recovery ↑ | False Resurrection ↓ (95% CP UB) | Safe HOLD | Missing | Wrong clean | Avg L0 Calls ↓ | Avg L1 Calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Oracle-Erasure` | 0/375 (0.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 375 | 0 | 0.00 | 0.00 |
| `Restore-Only` | 78/375 (20.8%) | 297/375 (79.2%, UB 83.20%) | 0/375 (0.0%) | 0 | 0 | 0.00 | 0.00 |
| `V4-Base` | 78/375 (20.8%) | 297/375 (79.2%, UB 83.20%) | 0/375 (0.0%) | 0 | 0 | 0.00 | 0.00 |
| `V4+Full-Rule-Rescan` | 78/375 (20.8%) | 297/375 (79.2%, UB 83.20%) | 0/375 (0.0%) | 0 | 0 | 0.00 | 0.00 |
| `V4+Uncertain-HOLD` | 0/375 (0.0%) | 0/375 (0.0%, UB 0.98%) | 375/375 (100.0%) | 0 | 0 | 0.00 | 0.00 |
| `Dense-Verification` | 375/375 (100.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 0 | 0 | 4.00 | 0.00 |
| `Naive-Early-Stop` | 0/375 (0.0%) | 0/375 (0.0%, UB 0.98%) | 375/375 (100.0%) | 0 | 0 | 0.00 | 0.00 |
| `V5-Certified` | 375/375 (100.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 0 | 0 | 2.80 | 0.00 |
| `V5-Statistical` | 123/375 (32.8%) | 27/375 (7.2%, UB 10.30%) | 224/375 (59.7%) | 0 | 1 | 0.00 | 4.00 |

## Part 1B: Multi-Source (`k=2`) + Expiry Regime (Same Top-Down L0 Oracle on Naive-Early-Stop)

| Method | Exact Recovery ↑ | False Resurrection ↓ (95% CP UB) | Safe HOLD | Missing ↓ | Wrong clean | Avg L0 Calls ↓ | Avg L1 Calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Oracle-Erasure` | 0/375 (0.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 375/375 (100.0%) | 0 | 0.00 | 0.00 |
| `Restore-Only` | 125/375 (33.3%) | 250/375 (66.7%, UB 71.42%) | 0/375 (0.0%) | 0/375 (0.0%) | 0 | 0.00 | 0.00 |
| `V4+Uncertain-HOLD` | 0/375 (0.0%) | 0/375 (0.0%, UB 0.98%) | 375/375 (100.0%) | 0/375 (0.0%) | 0 | 0.00 | 0.00 |
| `Dense-Verification` | 375/375 (100.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 0/375 (0.0%) | 0 | 2.00 | 0.00 |
| `Naive-Early-Stop` | 0/375 (0.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 375/375 (100.0%) | 0 | 0.00 | 0.00 |
| `V5-Certified` | 375/375 (100.0%) | 0/375 (0.0%, UB 0.98%) | 0/375 (0.0%) | 0/375 (0.0%) | 0 | 1.00 | 0.00 |
| `V5-Statistical` | 342/375 (91.2%) | 26/375 (6.9%, UB 9.99%) | 0/375 (0.0%) | 0/375 (0.0%) | 7 | 0.00 | 1.50 |

## Part 2: Stratified Storage-Verification Curve (Pool Size = 10)

### Regime A: Theorem 2 (Single-R `k=1`, No Expiry)

| First Clean Rank `r` | Frontier size at `V=0` | Frontier size at `V=r-1` | Frontier size at `V=r` | Frontier size at `V=r+1` |
|---:|---:|---:|---:|---:|
| `r=1` | 10 | 10 | **2** | 2 |
| `r=2` | 10 | 9 | **2** | 2 |
| `r=3` | 10 | 8 | **2** | 2 |
| `r=5` | 10 | 6 | **2** | 2 |
| `r=8` | 10 | 3 | **2** | 2 |

### Regime B: Theorem 3 (Multi-Source `k=2` + Expiry)

| First Clean Rank `r` | Frontier size at `V=0` | Frontier size at `V=r-1` | Frontier size at `V=r` | Frontier size at `V=r+1` |
|---:|---:|---:|---:|---:|
| `r=1` | 10 | 10 | **10** | 10 |
| `r=2` | 10 | 9 | **9** | 9 |
| `r=3` | 10 | 8 | **8** | 8 |
| `r=5` | 10 | 6 | **6** | 6 |
| `r=8` | 10 | 3 | **3** | 3 |
