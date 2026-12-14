# V5.2 P-Mem version-chain comparison + Proposition 1 optimality

Same workload as RQ2 equal-evidence: `1000` slots, k=2, expiry, seed `20261214`.

| Method | Exact | False resurrection | Missing | HOLD | Expired | Wrong clean | L0 calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single-Record + Oracle Invalidation | 168 | 0 | 832 | 0 | 0 | 0 | 0 |
| Version-Chain Rollback (P-Mem-style) | 279 | 211 | 0 | 0 | 510 | 0 | 0 |
| Full-Candidates + On-Demand L0 | 1000 | 0 | 0 | 0 | 0 | 0 | 411 |
| MemRewind V5.2 Certified | 1000 | 0 | 0 | 0 | 0 | 0 | 411 |

## Proposition 1 (instance-optimal verification)

Probe sets equal to the theoretical minimum P* on **1000/1000** tasks (100.00% exact match).
