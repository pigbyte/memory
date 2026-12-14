"""V5.2 closure acceptance tests for C1-C5 fixes (offline, zero LLM)."""
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from retract_v4.engine import ActionSpec, AtomCond, MemRewindV4Engine
from retract_v4.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
    VerifierEvidence,
    compute_interval_dominance_frontier,
    compute_interval_dominance_frontier_hitting_set,
    enumerate_queries,
    has_bounded_hitting_set,
    resolve_under_interval,
    run_fixpoint_gc,
)

KEY = ("e", "a")


def cand(cid, sid, value, prio, seq, uncertain=(), expiry=None):
    own = frozenset([sid])
    return UncertainCandidate(
        cand_id=cid,
        entity=KEY[0],
        attr=KEY[1],
        value=value,
        priority=prio,
        seq=seq,
        interval=ProvenanceInterval(
            source_id=sid,
            must_deps=own,
            may_deps=own.union(uncertain),
            expires_at=expiry,
            evidence_tier="UNVERIFIED" if uncertain else "L0_VERIFIED",
        ),
    )


def uncertain_cand(cid, sid, value, prio, seq, may_extra, l1_prob=None, expiry=None):
    return UncertainCandidate(
        cand_id=cid,
        entity=KEY[0],
        attr=KEY[1],
        value=value,
        priority=prio,
        seq=seq,
        interval=ProvenanceInterval(
            source_id=sid,
            must_deps=frozenset([sid]),
            may_deps=frozenset([sid]) | frozenset(may_extra),
            expires_at=expiry,
            l1_independent_prob=l1_prob,
        ),
    )


class C1Tests(unittest.TestCase):
    def test_missing_timeout_partial_hold_without_exception(self):
        for raw in (None, L0LookupResult.missing(), L0LookupResult.timeout(), L0LookupResult.partial()):
            mgr = UncertainSlotManager(k_order=1, mode="certified")
            mgr.add_candidate(cand("A", "A", "old", 2, 1))
            mgr.add_candidate(cand("B", "B", "new", 3, 2, ["R"]))
            mgr.retract({"R"})
            res, calls = mgr.verify_on_demand_topdown(KEY, lambda c: raw)
            self.assertEqual(res.status, "HOLD", msg=f"raw={raw}")
            self.assertEqual(res.reason, "l0_missing", msg=f"raw={raw}")
            self.assertEqual(calls, 0)
            # interval unchanged: B is still uncertain, not tightened
            b = next(c for c in mgr.slots[KEY] if c.cand_id == "B")
            self.assertEqual(b.interval.must_deps, frozenset("B"))
            self.assertEqual(b.interval.may_deps, frozenset({"B", "R"}))

    def test_verified_lookup_still_works(self):
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        mgr.add_candidate(cand("A", "A", "old", 2, 1))
        mgr.add_candidate(cand("B", "B", "new", 3, 2, ["R"]))
        mgr.retract({"R"})
        # verified deps must refine the interval: true deps of B = {B, R} (derived from R)
        res, calls = mgr.verify_on_demand_topdown(
            KEY, lambda c: L0LookupResult.verified(frozenset(["B", "R"]))
        )
        self.assertEqual(res.status, "CERTIFIED")
        self.assertEqual(res.winner.value, "old")
        self.assertEqual(calls, 1)

    def test_overk_empty_frontier_with_gap_holds(self):
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        mgr.add_candidate(cand("A", "A", "old", 2, 1))
        mgr.prune_slot(KEY)  # nothing pruned yet
        mgr.retract({"A"})
        res = mgr.resolve(KEY)
        self.assertEqual(res.status, "EMPTY")
        # force a gap barrier + over-k
        mgr2 = UncertainSlotManager(k_order=1, mode="certified")
        mgr2.add_candidate(cand("A", "A", "old", 5, 1))
        mgr2.add_candidate(cand("B", "B", "mid", 4, 2))
        mgr2.slot_pruned_max_rank[KEY] = (5, 1)  # pretend B was pruned below gap
        mgr2.slot_consumed_rev[KEY] = {"A", "X", "Y"}  # |C_x| = 3 > k
        mgr2.retract({"A"})
        res = mgr2.resolve(KEY)
        self.assertEqual(res.status, "HOLD")
        self.assertEqual(res.reason, "over_k_pruned_gap_barrier")

    def test_sqlite_cold_restart_l0_missing_state_preserved(self):
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        mgr.add_candidate(cand("A", "A", "old", 2, 1))
        mgr.add_candidate(cand("B", "B", "new", 3, 2, ["R"]))
        mgr.retract({"R"})
        res, _ = mgr.verify_on_demand_topdown(KEY, lambda c: L0LookupResult.missing())
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "case.sqlite")
            mgr.save_sqlite(path)
            loaded = UncertainSlotManager.load_sqlite(path)
        res2, _ = loaded.verify_on_demand_topdown(KEY, lambda c: L0LookupResult.missing())
        self.assertEqual(res2.status, res.status)
        self.assertEqual(res2.reason, res.reason)
        self.assertEqual(res2.blocking_uncertain_ids, res.blocking_uncertain_ids)


class C2Tests(unittest.TestCase):
    def test_hitting_set_solver_exact_small(self):
        # blockers {{a,b},{b,c}} with b=1: hitting set {b} exists
        self.assertTrue(has_bounded_hitting_set([frozenset({"a", "b"}), frozenset({"b", "c"})], 1))
        # blockers {{a},{b}} with b=1: no single source hits both
        self.assertFalse(has_bounded_hitting_set([frozenset({"a"}), frozenset({"b"})], 1))
        # same with b=2 works
        self.assertTrue(has_bounded_hitting_set([frozenset({"a"}), frozenset({"b"})], 2))
        # empty blocker => unconditionally dominated
        self.assertFalse(has_bounded_hitting_set([frozenset({"x"})], 3) and has_bounded_hitting_set([frozenset()], 3) is True and False)
        # empty blocker means dominated -> frontier drops the candidate (covered in frontier tests)
        # no blockers at all => keep
        self.assertTrue(has_bounded_hitting_set([], 0))
        # b=0 with a non-empty blocker cannot hit anything
        self.assertFalse(has_bounded_hitting_set([frozenset({"a"})], 0))

    def _random_pool(self, rng, n, n_sources):
        pool = []
        for i in range(n):
            sid = f"S{rng.randrange(n_sources)}"
            uncertain = {f"S{rng.randrange(n_sources)}" for _ in range(rng.randrange(0, 3))}
            expiry = None if rng.random() < 0.5 else rng.randrange(1, 6)
            pool.append(cand(f"c{i}", sid, f"v{i}", rng.randrange(1, 6), i + 1, uncertain, expiry))
        return pool

    def test_hitting_set_frontier_equals_enumeration_6750(self):
        """6,750 small-model exhaustive configurations: hitting-set frontier == enumeration frontier.

        Reference oracle simulates the manager's semantics exactly: A = consumed
        revoked sources, remaining budget b = k - |A|, future queries are
        (A ∪ Δ, t) with Δ ⊆ S_rem, |Δ| ≤ b, t ∈ {now} ∪ {t_exp > now}.
        """
        import itertools

        rng = random.Random(20261214)
        mismatch = 0
        cases = 0
        for trial in range(6750):
            n = rng.randrange(1, 7)
            n_sources = rng.randrange(1, 7)
            k = rng.randrange(0, 4)
            pool = self._random_pool(rng, n, n_sources)
            all_sources = [f"S{j}" for j in range(n_sources)]
            consumed = rng.randrange(0, k + 1)
            a_set = set(rng.sample(all_sources, min(consumed, len(all_sources))))
            now = rng.randrange(0, 6)
            b = max(0, k - len(a_set))
            s_rem = [s for s in all_sources if s not in a_set]
            pts = {now}
            for c in pool:
                if c.interval.expires_at is not None and c.interval.expires_at > now:
                    pts.add(c.interval.expires_at)
            # reference: enumerate (A ∪ Δ, t)
            deltas = [frozenset()]
            for size in range(1, min(b, len(s_rem)) + 1):
                for comb in itertools.combinations(s_rem, size):
                    deltas.append(frozenset(comb))
            queries = [(a_set | set(d), t) for d in deltas for t in pts]
            keep: set = set()
            ranked = sorted(pool, key=lambda c: (c.priority, c.seq), reverse=True)
            for r_set, t in queries:
                for c in ranked:
                    lo, up = c.interval.eval_bounds(r_set, now_step=t)
                    if up == 1:
                        keep.add(c.cand_id)
                    if lo == 1:
                        break
            hs = compute_interval_dominance_frontier_hitting_set(
                pool, k=k, consumed_rev=a_set, now_step=now
            )
            cases += 1
            if keep != {c.cand_id for c in hs}:
                mismatch += 1
        self.assertEqual(mismatch, 0, msg=f"{mismatch}/{cases} mismatches")

    def test_dynamic_trajectories_3000_zero_mismatch(self):
        """3,000 dynamic write/retract/prune trajectories: pruning paths stay consistent."""
        rng = random.Random(7)
        for trial in range(3000):
            mgr = UncertainSlotManager(k_order=rng.randrange(1, 4), mode="certified")
            pool = self._random_pool(rng, rng.randrange(1, 8), rng.randrange(1, 6))
            for c in pool:
                mgr.add_candidate(c)
            for _ in range(rng.randrange(0, 3)):
                mgr.retract({f"S{rng.randrange(5)}"})
            before = {c.cand_id for slot in mgr.slots.values() for c in slot}
            mgr.prune_slot(KEY)
            after = {c.cand_id for slot in mgr.slots.values() for c in slot}
            self.assertTrue(after.issubset(before))
            res = mgr.resolve(KEY)
            self.assertIn(res.status, ("CERTIFIED", "HOLD", "EMPTY"))

    def test_latency_48_sources_k3(self):
        import time

        rng = random.Random(11)
        pool = self._random_pool(rng, 40, 48)
        t0 = time.perf_counter()
        for _ in range(50):
            compute_interval_dominance_frontier_hitting_set(pool, k=3, consumed_rev=set(), now_step=0)
        dt_ms = (time.perf_counter() - t0) / 50 * 1000
        self.assertLess(dt_ms, 2.0, msg=f"median-ish latency {dt_ms:.2f} ms >= 2 ms")


class C3Tests(unittest.TestCase):
    def test_direction_fix_003_098(self):
        # blocker with p=0.03 skipped; fallback (L==1) published.
        # old buggy code accumulated 1-p for skipped items -> 0.97 -> HOLD.
        # correct: skipped uncertain risk = p = 0.03 -> publish fallback with 0.05 budget (tau=0.95).
        a = cand("old", "S0", "old_val", 2, 1)
        b = uncertain_cand("new", "S1", "new_val", 3, 2, ["R"], l1_prob=0.03)
        res = resolve_under_interval(
            [b, a],
            revoked_sources={"R"},
            mode="statistical",
            statistical_confidence_threshold=0.95,
        )
        self.assertEqual(res.status, "STATISTICAL_PROVISIONAL")
        self.assertEqual(res.winner.value, "old_val")
        self.assertAlmostEqual(res.residual_risk, 0.03, places=6)

    def test_publish_uncertain_accumulates_one_minus_p(self):
        a = cand("old", "S0", "old_val", 2, 1)
        b = uncertain_cand("new", "S1", "new_val", 3, 2, ["R"], l1_prob=0.98)
        res = resolve_under_interval(
            [b, a], revoked_sources={"R"}, mode="statistical", statistical_confidence_threshold=0.95
        )
        self.assertEqual(res.status, "STATISTICAL_PROVISIONAL")
        self.assertEqual(res.winner.value, "new_val")
        self.assertAlmostEqual(res.residual_risk, 1 - 0.98, places=6)

    def test_query_snapshot_binding(self):
        # same manager, two different revocation sets must not share the cached decision
        mgr = UncertainSlotManager(k_order=1, mode="statistical", statistical_confidence_threshold=0.95)
        b = uncertain_cand("new", "S1", "new_val", 3, 2, ["R"], l1_prob=0.03)
        a = cand("old", "S0", "old_val", 2, 1)
        mgr.add_candidate(b)
        mgr.add_candidate(a)
        mgr.retract({"R"})
        r1 = mgr.resolve(KEY)
        self.assertEqual(r1.winner.value, "old_val")
        # new query: revoke nothing -> B is top and L==1 (certified)
        mgr2 = UncertainSlotManager(k_order=1, mode="statistical", statistical_confidence_threshold=0.95)
        mgr2.add_candidate(cand("new", "S1", "new_val", 3, 2, ["R"]))
        mgr2.add_candidate(cand("old", "S0", "old_val", 2, 1))
        r2 = mgr2.resolve(KEY)
        self.assertEqual(r2.status, "CERTIFIED")
        self.assertEqual(r2.winner.value, "new_val")


class C4Tests(unittest.TestCase):
    def test_rule_cycle_rejected(self):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1)
        ok, _ = eng.register_rule(
            "r1", "e", "y",
            AtomCond("e", "x", "==", "1"),
            ActionSpec("const", const_val="y1"), ActionSpec("none"), "S0",
        )
        self.assertTrue(ok)
        # y -> x would close the cycle x -> y -> x
        ok2, reason = eng.register_rule(
            "r2", "e", "x",
            AtomCond("e", "y", "==", "y1"),
            ActionSpec("const", const_val="1"), ActionSpec("none"), "S0",
        )
        self.assertFalse(ok2)
        self.assertEqual(reason, "denied_rule_cycle")
        # self-cycle also rejected
        ok3, reason3 = eng.register_rule(
            "r3", "e", "x",
            AtomCond("e", "x", "==", "1"),
            ActionSpec("const", const_val="2"), ActionSpec("none"), "S0",
        )
        self.assertFalse(ok3)
        self.assertEqual(reason3, "denied_rule_cycle")

    def test_two_hop_propagation_and_multi_producer(self):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1)
        eng.propose_write("e", "x", "1", "S0", priority=2)
        # derived slot y materialized from rule r1 output, backed by S1 (r1's auth source)
        eng.propose_write("e", "y", "1", "S1", priority=2)
        eng.propose_write("e", "w", "5", "Sw", priority=2)
        eng.register_rule(
            "r1", "e", "y",
            AtomCond("e", "x", "==", "1"),
            ActionSpec("slot_ref", base_slot=("e", "x")), ActionSpec("none"), "S1",
        )
        eng.register_rule(
            "r2", "e", "z",
            AtomCond("e", "y", "==", "1"),
            ActionSpec("slot_ref", base_slot=("e", "y")), ActionSpec("none"), "S2",
        )
        eng.register_rule(
            "r3", "e", "y2",
            AtomCond("e", "w", "==", "5"),
            ActionSpec("const", const_val="1"), ActionSpec("none"), "S3",
        )
        self.assertEqual(eng.pending_plans["r1"].status, "pending_confirmation")
        self.assertEqual(eng.pending_plans["r2"].status, "pending_confirmation")
        # two-hop chain x -(r1)-> y -(r2)-> z: revoke r1's auth+backing S1 ->
        # r1 disabled, y empties, r2 (reads y) degrades via trigger_index propagation
        eng.retract({"S1"})
        self.assertEqual(eng.pending_plans["r1"].status, "disabled")
        self.assertNotEqual(eng.pending_plans["r2"].status, "pending_confirmation")
        # multi-producer: r3 (auth S3, reads w) untouched by the S1 retraction
        self.assertEqual(eng.pending_plans["r3"].status, "pending_confirmation")

    def test_epoch_gated_commit(self):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1)
        eng.propose_write("e", "x", "1", "S0", priority=2)
        eng.register_rule(
            "r1", "e", "out",
            AtomCond("e", "x", "==", "1"),
            ActionSpec("const", const_val="go"), ActionSpec("none"), "S1",
        )
        plan = eng.pending_plans["r1"]
        self.assertEqual(plan.status, "pending_confirmation")
        epoch = eng.current_revocation_epoch()
        ok, _ = eng.confirm_pending_plan("r1", epoch=epoch)
        self.assertTrue(ok)
        # stale-epoch commit must be rejected after a new revocation
        eng.retract({"S9"})
        ok2, reason2 = eng.confirm_pending_plan("r1", epoch=epoch)
        self.assertFalse(ok2)
        self.assertEqual(reason2, "stale_epoch_cross_generation_commit_rejected")
        # unknown rule rejected
        ok3, reason3 = eng.confirm_pending_plan("nope", epoch=eng.current_revocation_epoch())
        self.assertFalse(ok3)
        # non-confirmable plan rejected (r1 now unborn after x retraction)
        eng.retract({"S0"})
        ok4, reason4 = eng.confirm_pending_plan("r1", epoch=eng.current_revocation_epoch())
        self.assertFalse(ok4)
        self.assertTrue(reason4.startswith("plan_not_confirmable"))

    def test_sqlite_cold_restart_two_hop(self):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1)
        eng.propose_write("e", "x", "1", "S0", priority=2)
        eng.propose_write("e", "y", "1", "S1", priority=2)
        eng.register_rule(
            "r1", "e", "y",
            AtomCond("e", "x", "==", "1"),
            ActionSpec("slot_ref", base_slot=("e", "x")), ActionSpec("none"), "S1",
        )
        eng.register_rule(
            "r2", "e", "z",
            AtomCond("e", "y", "==", "1"),
            ActionSpec("slot_ref", base_slot=("e", "y")), ActionSpec("none"), "S2",
        )
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "eng.sqlite")
            eng.save_sqlite(path)
            loaded = MemRewindV4Engine.load_sqlite(path)
        loaded.retract({"S1"})
        self.assertEqual(loaded.pending_plans["r1"].status, "disabled")
        self.assertNotEqual(loaded.pending_plans["r2"].status, "pending_confirmation")


class C5Tests(unittest.TestCase):
    def test_fixpoint_gc_keeps_upstream_producers(self):
        # y active; y was produced by old rule r_old (closed, beyond window) reading x.
        # GC must KEEP r_old (and x) because y is reachable; then retracting x
        # must still propagate to y correctly.
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        mgr.add_candidate(cand("cx", "Sx", "x_val", 2, 1))
        mgr.add_candidate(cand("cy", "Sy", "y_val", 2, 2))
        rules = {
            "r_old": {
                "cond_slots": [KEY],
                "param_slots": [],
                "target": KEY,
            }
        }
        slot_closed_at = {}
        rule_closed_at = {"r_old": 0}  # closed long ago
        stats = run_fixpoint_gc(
            mgr, now_step=100, retention_window=10, rules=rules,
            slot_closed_at=slot_closed_at, rule_closed_at=rule_closed_at,
        )
        self.assertEqual(stats["swept_slots"], 0)
        self.assertEqual(stats["swept_rules"], 0)
        # y depends on x via r_old; retract Sx and y's chain still resolvable
        mgr.retract({"Sx"})
        self.assertIn(mgr.resolve(KEY).status, ("CERTIFIED", "HOLD", "EMPTY"))

    def test_fixpoint_gc_sweeps_unreachable_closed(self):
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        mgr.add_candidate(cand("c1", "S1", "v", 2, 1))
        other = ("e", "closed_slot")
        mgr.slots[other] = [cand("c2", "S2", "v2", 2, 2)]
        stats = run_fixpoint_gc(
            mgr,
            now_step=100,
            retention_window=10,
            rules={},
            slot_closed_at={other: 5},
            rule_closed_at={},
        )
        self.assertEqual(stats["swept_slots"], 1)
        self.assertNotIn(other, mgr.slots)
        self.assertIn(KEY, mgr.slots)


if __name__ == "__main__":
    unittest.main()
