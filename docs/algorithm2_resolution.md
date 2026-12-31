# Algorithm 2 — Slot Resolution and the Over-budget Pruning Gap Barrier (as implemented)

This note pins the paper's **Algorithm 2** to the code that every frozen result was produced with
(`memrewind/uncertainty.py::resolve_under_interval` and `UncertainSlotManager.resolve`,
commit lineage `4fca7d1f`). The paper draft describes the over-budget protection as a check that
runs only *when the rank scan is exhausted* and consults the *maximum expiry time* of pruned
candidates. The implementation differs in two ways and the paper must adopt the implemented
semantics (pseudocode below):

1. The barrier is evaluated on **every** terminal outcome — `CERTIFIED`, `STATISTICAL_PROVISIONAL`,
   `HOLD`, and `EMPTY` — not only when the scan finds no alive candidate.
2. The barrier compares **ranks**, not expiry times: a slot remembers the highest
   `(priority, seq)` among candidates that were still possibly alive (`U = 1`) yet pruned by
   Theorem 3 under the write-time budget (`slot_pruned_max_rank`). Under an over-budget
   revocation (`|eff_rev| > k`) any published winner or first blocker whose rank does not
   strictly exceed that watermark is downgraded to `HOLD(over_k_pruned_gap_barrier)`.

Expiry plays no role in the barrier; it only enters `eval_bounds` (a candidate that has expired
at the query time has `U = 0`).

## Pseudocode (mirrors `uncertainty.py`)

```text
resolve(slot):
    eff_rev ← slot_consumed_rev[slot] ∪ (revoked_sources ∩ slot scope)      # bounded to k+1 entries
    over_k  ← |eff_rev| > k
    return resolve_under_interval(candidates, revoked_sources, now,
                                  mode, over_k_budget = over_k,
                                  pruned_max_rank = slot_pruned_max_rank[slot])

resolve_under_interval(cands, rev, now, mode, over_k_budget, pruned_max_rank):
    blocking ← []; first_certified_fallback ← ⊥
    for c in rank_desc(cands):                     # (priority, seq) descending
        (L, U) ← c.interval.eval_bounds(rev, now)  # (0,0) if expired; U from must_deps, L from may_deps
        if U = 0: continue                         # certainly dead
        if L = 1:
            if blocking = ∅: return gap_barrier(CERTIFIED winner=c)
            first_certified_fallback ← c; break
        blocking.append(c)                          # uncertain (0, 1): may survive
    if blocking = ∅: return gap_barrier(EMPTY)
    if mode = certified: return gap_barrier(HOLD blockers=blocking, first_blocker = blocking[0])
    … statistical mode: cumulative L1 risk bound; every provisional outcome passes through gap_barrier …

    gap_barrier(res, first_blocker):
        if ¬over_k_budget ∨ pruned_max_rank = ⊥: return res
        if res ∈ {CERTIFIED, STATISTICAL_PROVISIONAL}:
            if res.winner.rank > pruned_max_rank: return res      # winner provably outranks the gap
            return HOLD(over_k_pruned_gap_barrier)
        if res = EMPTY: return HOLD(over_k_pruned_gap_barrier)     # a pruned candidate may be the true winner
        if res = HOLD ∧ first_blocker.rank > pruned_max_rank: return res   # normal uncertainty HOLD
        return HOLD(over_k_pruned_gap_barrier)
```

`slot_pruned_max_rank` is written only by `prune_slot`, and only for candidates with `U = 1`
that Theorem 3 removed; it is persisted across SQLite cold restart in `meta.slot_barriers`.

## Why the rank watermark and not "scan exhausted + max expiry"

Theorem 3 guarantees exactness only for `|R| ≤ k`. Under `|R| = k + 1` a candidate that was
pruned under budget `k` can become the true winner: a lower-ranked candidate `i` is pruned when,
for every `|R| ≤ k` where `i` is possibly alive, *some* higher candidate is guaranteed alive —
but different `k`-subsets can be blocked by *different* higher candidates. Once all of those
higher candidates are killed (directly, or after on-demand L0 verification tightens their
intervals), the scan ends with `EMPTY` although `i` would have been the correct answer.

| Check | Scan exhausted? | Max expiry consulted? | Publishes | Implemented barrier |
|---|---|---|---|---|
| `i` pruned; higher blockers die after L0 under `|R| = k+1` | yes | irrelevant (no expiry) | `EMPTY` → a fail-open caller reads "no record" | `HOLD(over_k_pruned_gap_barrier)` |
| Over-budget revocation; a stale lower candidate survives | no | irrelevant | `CERTIFIED(stale)` | `HOLD` because winner rank ≤ watermark |
| Over-budget revocation; winner outranks every pruned candidate | no | irrelevant | `CERTIFIED` | `CERTIFIED` (passes) |

An expiry-based check cannot distinguish these cases because none of the candidates expire; the
information needed is *which rank was dropped*, which is exactly the watermark. The cost is
conservatism: an over-budget revocation HOLDs whenever anything at or above the published rank
was ever pruned, even if the pruned candidate is provably dead. This is the documented
trade-off — zero stale publications under over-budget revocations (`0/20,000` in RQ6) in
exchange for availability loss on those requests only.

`tests/test_runtime_receipt_capture.py::OverKBarrierDifferentialTests` constructs the first row
and asserts the differential; `tests/test_integration.py::test_over_k_pruned_gap_barrier_cold_restart`
covers the second row across a SQLite cold restart.

## Where RQ6 exercises it (offline regression)

- `experiments/rq3_frontier_scalability/run_rq3_dataset_ablation_adaptive.py` — C1 budget
  exhaustion (`r = 1..4`, `k = 2`): 0 stale publications, 100 % safe HOLD beyond budget.
- `experiments/rq5_formal_guarantees/verify_evidence.py` — 20,000 over-budget checks
  (`10,476` HOLD, `0` stale publishes) and 32,000 cold-restart queries with barrier persistence.
- `experiments/rq5_formal_guarantees/run_rq6_hold_breakdown.py` — attributes the `10,476` HOLDs:
  `2,565` are the watermark barrier (`over_k_pruned_gap_barrier`), `7,911` are ordinary uncertainty
  HOLDs on the first uncertain candidate; `5,345` resolutions are CERTIFIED (winner outranks the
  watermark) and `4,179` are EMPTY. The paper must not credit all pauses to the barrier.
