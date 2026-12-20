# MemRewind v4 Phase 2 Formal Verification Report (0 LLM Calls)

| Suite | Scope / Sample | Exact Match vs FullHistoryOracle ↑ | False Publish / Security Violation ↓ |
|---|---|---:|---:|
| Exhaustive Small-World (`k=1,2`, `Admitted` + `Eligible`) | 8910 states | **8910/8910 (100.0%)** | **0** |
| Randomized Multi-Source (`k=1,2,3`, `|R_cum| <= k`) | 2000 traces / 19995 checks | **19995/19995 (100.0%)** | **0** |
| Over-`k` Degeneration (`|R_cum| > k`) | 19345 checks | 14697 exact + 4648 Safe Hold | **0/19345 (0.0%)** |
| Shared DAG (`8` OR-pairs) & Diversity (`M_max=2`) | 25 DAG nodes vs 256 DNF clauses | Div Hold: **0/16** vs Lex `7/16` | **0 false releases** |
| `Fix-3` Stop-on-`U` + 5 Non-Revival Boundaries + Zero-CoW Delta | Unit matrix | **100% Passed** | **0** |
| Finite-Model Ref Checker (`multisource_verify`) | 1,772,928 static + 24,624 Top-(k+1) + 12 Skew-Bollobás + 6196 interleaved | **1,772,928/1,772,928 (100.0%)** | **0** (2444 over-k Hold) |
| Engine `support_mode=dag` (2000 traces) | 6000 within-k + 3890 over-k | **6000/6000 (100.0%)** | Over-k Hold: 502, False: **0** |
| Engine `support_mode=rep` (2000 traces) | 6000 within-k + 3890 over-k | **6000/6000 (100.0%)** | Over-k Hold: 1872, False: **0** |
| Engine `support_mode=cut` (2000 traces) | 6000 within-k + 3890 over-k | **6000/6000 (100.0%)** | Over-k Hold: 1631, False: **0** |
| Engine `support_mode=adaptive` (2000 traces) | 6000 within-k + 3890 over-k | **6000/6000 (100.0%)** | Over-k Hold: 1664, False: **0** |
| R2 Safety Regressions (`gap_rank`, Scheduled+Unscheduled Expiry, Per-Scope `k=10` Noise) | Counterexample + TTL + Isolation | **gap_rank=True, sched_exp=True, unsched_loss=True, per_scope_k=True** | **0** |
| Adaptive Dual Compression (`3x10` vs `8x2`, `k=3`) | Dual extreme DAGs (200 queries) | `3x10` -> `rep` (3 rec); `8x2` -> `cut` (8 cuts) | **0** mismatches |
| R3 Core Extensions (`DeltaOp` DAG+Expiry+Stack+Intervene, `cut` `a∨b` Hold, `O(1)` 10k Active-Scope, SQLite Cold-Restart) | 4-mode differential + 10k writes + `.db` reload | **delta_full=True, cut_or_hold=True, scope_o1=True, sqlite_cold=True** | **0** |
| R4 Cold-Restart & Corroboration O(1) (`CE` + 200 random SQLite restarts + 1k corroborations) | 800 within-k + 800 over-k + 1k corr | **passed=True** (within-k mismatch=0, CE mismatch=0) | **0** (over-k false=0, CE over-k false=0) |
