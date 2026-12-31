# RQ6 — Over-budget probes: status and pause attribution

- Source: frozen Part-A frontier check re-run with read-only audits (`n_pools=500` per panel, seed `20261213`, panels `k1_no_expiry, k1_with_expiry, k2_no_expiry, k2_with_expiry`).
- Theorem-3 frontier, explicit enumeration vs. bounded hitting set: **2000 matched / 0 mismatched** pools.

| Outcome under |R| = k+1 | Count | Share |
|---|---:|---:|
| CERTIFIED (winner outranks the pruning watermark) | 5,345 | 26.7% |
| EMPTY | 4,179 | 20.9% |
| HOLD — total | 10,476 | 52.4% |
| ├ over-k pruning gap barrier (rank watermark) | 2,565 | 12.8% |
| └ first uncertain candidate awaits L0 verification | 7,911 | 39.6% |
| stale publishes | 0 | — |

Per panel (frozen counters reproduced):

| Panel | pools | restart queries | over-k checks | HOLD | stale | naive early-stop unsafe |
|---|---:|---:|---:|---:|---:|---:|
| k1_no_expiry | 500 | 2,500 | 3,000 | 1,705 | 0 | 7.8% |
| k1_with_expiry | 500 | 7,500 | 9,000 | 5,023 | 0 | 24.0% |
| k2_no_expiry | 500 | 5,500 | 2,000 | 1,106 | 0 | 35.2% |
| k2_with_expiry | 500 | 16,500 | 6,000 | 2,642 | 0 | 38.4% |

Reading: the watermark barrier accounts for the pauses where a candidate at or above the published rank had been pruned; the remaining pauses are ordinary uncertainty HOLDs that a receipt would resolve. Neither count is a count of prevented attacks.
