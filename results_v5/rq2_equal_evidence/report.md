# MemRewind V5.1 — Streamlined 4-Row RQ2 Main Table & Cross-Process Storage Audit

- Workload: `1000` tasks | Multi-source `k=2`, 2 revocations + expiry (`t=0 -> 1 -> 2`) | Seed: `20261214`

## Table 1: Streamlined 4-Row RQ2 Main Comparison

| Method | Exact ↑ | False Resurrection ↓ | Missing | HOLD | On-Demand L0 Calls |
|---|---:|---:|---:|---:|---:|
| `Single-Record + Oracle Invalidation` | **168**/1000 | 0 | 832 | 0 | N/A |
| `V4 Eligible Adaptive (known deps)` | **805**/1000 | 195 | 0 | 0 | N/A |
| `Full-Candidates + On-Demand L0` | **1000**/1000 | 0 | 0 | 0 | 411 |
| `V5 Certified` | **1000**/1000 | 0 | 0 | 0 | 411 |

## Table 2: Pre-Revocation Storage & True Mid-Execution Cross-Process SQLite Reload

- **Candidate count**: `12,000` -> **`8,318`** (**-30.68%**)
- **Serialized JSON payload**: `4,083,160 B` -> **`2,832,059 B`** (**-30.64%**)
- **SQLite disk footprint**: `4,698,112 B` -> **`4,026,368 B`** (**-14.30%**)
- **Cross-process reload (step 1 in parent -> SQLite -> step 2 in fresh subprocess)**: Full=`1000/1000`, V5=`1000/1000` (identical L0 probe ID sequence, `411` calls; V5 FR 95% CP UB `0.37%`); Naive Early-Stop counterexample=`546/1000` (`454` missing).
