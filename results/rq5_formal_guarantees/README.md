# RQ5 Results: Formal Guarantees, Cold-Restart & Over-k Barrier

- `twins_and_frontier/` — 2,000-pool Theorem 3 exhaustive frontier checks, 32,000 SQLite cold-restart queries (`0` mismatches), 20,000 over-k (`|R|=k+1`) checks (`0` stale publications), and 375 indistinguishable twin pairs (`0/750` tainted leakage).
- `hold_breakdown/` — **Why the engine paused on the 20,000 over-budget probes** (`experiments/rq5_formal_guarantees/run_rq6_hold_breakdown.py`, re-runs the frozen Part-A check with read-only audits): `5,345` CERTIFIED (winner outranks the pruning watermark), `4,179` EMPTY, `10,476` HOLD = `2,565` `over_k_pruned_gap_barrier` + `7,911` first uncertain candidate awaiting L0; bounded hitting-set frontier ≡ explicit enumeration on `2,000/2,000` pools; `0` stale publishes.
- `regression_audit/` — V4/V5 frozen regression manifests (`regression_27eb2b1/`, `reconciliation.json`).
- `pilot_v5/` — V5 pilot sanity logs.
