# MemRewind V5.0 — Formal Frontier & 3-Class Twin-Pair Verification Report

Synthetic repeated fixtures. CP upper bounds use post-L0 derived-world counts only. Class 2 also checks a second revocation and expiry. Class 3 passes certified values to the delayed-rule evaluator.

## Part A: Theorem 3 Interval Dominance Frontier Differential Check

| Panel | Pools Checked | V5 Exact Mismatches | V5 Unsafe Drops | Naive Early-Stop Unsafe Drops | SQLite Cold-Restart Mismatches | Over-k (`|R|=k+1`) Stale Publishes (HOLDs / Checks) |
|---|---:|---:|---:|---:|---:|---:|
| `k1_no_expiry` | 500 | **0** | **0** | 39 (7.8%) | **0** | **0** (1705/3000) |
| `k1_with_expiry` | 500 | **0** | **0** | 120 (24.0%) | **0** | **0** (5023/9000) |
| `k2_no_expiry` | 500 | **0** | **0** | 176 (35.2%) | **0** | **0** (1106/2000) |
| `k2_with_expiry` | 500 | **0** | **0** | 192 (38.4%) | **0** | **0** (2642/6000) |

### Explicit Over-k Gap-Barrier Counterexample (`k=1`, `R={S1, S2}` after SQLite Cold Restart)

- Without `pruned_max_rank` gap barrier: `CERTIFIED` (`winner=c_stale_low` — stale publish!)
- With `pruned_max_rank` gap barrier: **`HOLD`** (`reason=over_k_pruned_gap_barrier`)

## Part B: Theorem 1 — 3-Class Indistinguishable Twin Pairs (Certified Mode)

| Twin Class | Twin Pairs | False Resurrection (Pre-L0 / Post-L0) | 95% CP Upper Bound | Unsafe Pruning | Post-L0 Exact Recovery |
|---|---:|---|---:|---:|---:|
| `class1_textual_twin` | 125 | 0 / 0 | 2.91% | 0 | 250/250 |
| `class2_multisource_expiry_twin` | 125 | 0 / 0 | 2.91% | 0 | 250/250 |
| `class3_delayed_rule_twin` | 125 | 0 / 0 | 2.91% | 0 | 250/250 |
| `TOTAL` | 375 | 0 / 0 | 0.98% | 0 | 750/750 |

## Part C: L0 vs. L1 Security Boundary Check

- Passed: **True** (interval_unchanged=`True`, no_irreversible_pruning=`True`, certified_mode_still_holds_after_l1=`True`)
