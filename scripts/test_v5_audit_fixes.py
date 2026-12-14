#!/usr/bin/env python3
"""MemRewind V5.1 — Regression tests for V5 audit findings (expiry domain, Theorem 2
shared-dependency boundary, and worst-case linear frontier without L0)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from retract_v4.uncertainty import (
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
    compute_interval_dominance_frontier,
    resolve_under_interval,
)

KEY = ("case", "value")


def make_cand(idx: int, required, optional=(), expiry=None) -> UncertainCandidate:
    s = required[0]
    must = frozenset(required)
    return UncertainCandidate(
        cand_id=s,
        entity=KEY[0],
        attr=KEY[1],
        value=s,
        priority=100 - idx,
        seq=idx,
        interval=ProvenanceInterval(
            source_id=s,
            must_deps=must,
            may_deps=must.union(optional),
            expires_at=expiry,
        ),
    )


class TestV5AuditFixes(unittest.TestCase):
    def test_custom_future_time_points_always_merges_candidate_expiry(self) -> None:
        """Even when caller passes future_time_points=[0], candidates expiring at t=1
        must not cause permanent fallback C to be pruned."""
        for pts in (None, [0], [0, 1]):
            mgr = UncertainSlotManager(k_order=1, mode="certified")
            for i, cid in enumerate("ABC"):
                mgr.add_candidate(make_cand(i, [cid], expiry=1 if i < 2 else None))
            mgr.prune_slot(KEY, future_time_points=pts)
            mgr.advance_clock(1)
            res = mgr.resolve(KEY)
            self.assertEqual(res.status, "CERTIFIED", f"Failed for pts={pts}")
            self.assertIsNotNone(res.winner)
            self.assertEqual(res.winner.cand_id, "C", f"Failed for pts={pts}")

    def test_theorem2_shared_dependency_vs_single_source_top(self) -> None:
        """When top candidate depends on {A, X} and B depends on {B, X}, all 3 must be kept
        under k=1; when top candidate depends ONLY on single source {A}, frontier collapses to 2."""
        shared_pool = [
            make_cand(0, ["A", "X"]),
            make_cand(1, ["B", "X"]),
            make_cand(2, ["C"]),
        ]
        f_shared = compute_interval_dominance_frontier(shared_pool, k=1)
        self.assertEqual([c.cand_id for c in f_shared], ["A", "B", "C"])
        self.assertEqual(resolve_under_interval(f_shared, {"X"}).winner.cand_id, "C")

        single_pool = [
            make_cand(0, ["A"]),
            make_cand(1, ["B"]),
            make_cand(2, ["C"]),
        ]
        f_single = compute_interval_dominance_frontier(single_pool, k=1)
        self.assertEqual([c.cand_id for c in f_single], ["A", "B"])

    def test_worst_case_linear_frontier_without_l0(self) -> None:
        """Documents the exact verification-storage trade-off: without L0 receipts,
        n uncertain candidates sharing suspect R require retaining n+1 frontier items."""
        for n in (8, 64, 256):
            pool = [make_cand(0, ["R"])] + [make_cand(i, [str(i)], ["R"]) for i in range(1, n + 1)]
            f = compute_interval_dominance_frontier(pool, k=1)
            self.assertEqual(len(f), n + 1)


if __name__ == "__main__":
    unittest.main()
