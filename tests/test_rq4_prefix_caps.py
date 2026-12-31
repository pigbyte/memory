#!/usr/bin/env python3
"""Tests for the per-write storage-cap study (paper Table 4) and the corrected SQLite ledger.

The paired traces shipped under results/ are the frozen reference; the tests recompute the
statistics from them and check the generator path against the invariants the paper states
(cap never exceeded, verification attempts never exceed the budget, ledger round-trips).
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.rq3_frontier_scalability import run_rq3_budgeted_recovery as br  # noqa: E402
from experiments.rq3_frontier_scalability import run_rq4_paired_mcnemar as mc  # noqa: E402
from experiments.rq3_frontier_scalability.run_rq3_prefix_caps import run_one  # noqa: E402
from memrewind.uncertainty import ProvenanceInterval, UncertainCandidate, UncertainSlotManager  # noqa: E402

OUT = ROOT / "results" / "rq3_frontier_scalability" / "budgeted_recovery"


class TestPairedMcNemar(unittest.TestCase):
    def test_statistics_from_shipped_traces(self):
        rows = mc.read(OUT / "paired_3kib_traces.csv")
        totals, pairs = mc.compute(rows)
        self.assertEqual(len(totals), 8)
        by_v = {p["V"]: p for p in pairs}
        self.assertEqual(by_v["2"]["both_exact"], 565)
        self.assertEqual((by_v["2"]["plan_only"], by_v["2"]["priority_only"]), (51, 35))
        self.assertAlmostEqual(by_v["2"]["p_exact_two_sided"], 0.105225, places=5)
        self.assertEqual(by_v["unlimited"]["both_exact"], 668)
        self.assertEqual((by_v["unlimited"]["plan_only"], by_v["unlimited"]["priority_only"]), (46, 49))
        self.assertAlmostEqual(by_v["unlimited"]["p_exact_two_sided"], 0.837556, places=5)
        # Holm within the two comparisons never lowers a p-value.
        for p in pairs:
            self.assertGreaterEqual(p["p_holm_two_tests"], p["p_exact_two_sided"])
        # Three-checkpoint joint accuracy: Plan 61.6% vs Priority 60.0% (V=2); 71.4% vs 71.7% (unlimited).
        exact = {(r["V"], r["method"]): r["exact"] for r in totals}
        self.assertEqual((exact[("2", "Plan")], exact[("2", "Priority")]), (616, 600))
        self.assertEqual((exact[("unlimited", "Plan")], exact[("unlimited", "Priority")]), (714, 717))
        attempts = {(r["V"], r["method"]): r["attempts"] for r in totals}
        self.assertAlmostEqual(1 - attempts[("2", "Plan")] / attempts[("2", "Priority")], 0.200, places=3)
        self.assertAlmostEqual(1 - attempts[("unlimited", "Plan")] / attempts[("unlimited", "Priority")], 0.199, places=3)

    def test_eight_rows_match_prefix_grid(self):
        rows = mc.read(OUT / "paired_3kib_traces.csv")
        totals, _ = mc.compute(rows)
        expected = [r for r in mc.read(OUT / "prefix_caps.csv") if r["B_KiB"] == "3"]
        actual = [{k: str(v) for k, v in r.items()} for r in totals]
        order = lambda row: (row["V"], row["method"])  # noqa: E731
        self.assertEqual(sorted(actual, key=order), sorted(expected, key=order))
        self.assertEqual(len(mc.read(OUT / "prefix_caps.csv")), 40)  # 5 caps x 2 budgets x 4 methods


class TestPrefixCapsInvariants(unittest.TestCase):
    def test_caps_hold_on_a_small_sample(self):
        tasks = br._generate_varlen_multisource_tasks(40, 20270501)
        for total in (2, None):
            for method in mc.METHODS:
                for t in tasks:
                    status, calls, peak = run_one(t, method, mc.B, total)
                    self.assertIn(status, ("exact", "wrong", "hold", "empty", "admission_failed"))
                    self.assertLessEqual(peak, mc.B)
                    if total is not None:
                        self.assertLessEqual(calls, total)


class TestLedger(unittest.TestCase):
    def test_measure_costs_roundtrips_receipts_into_sqlite(self):
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        for i, (src, may) in enumerate((("S_A", {"S_A"}), ("S_B", {"S_B", "S_R"}), ("S_C", {"S_C", "S_R"}))):
            mgr.add_candidate(UncertainCandidate(f"c{i}", "e", "policy", f"v{i}" * 20, 1, i + 1,
                                                 ProvenanceInterval(src, frozenset({src}), frozenset(may))), auto_prune=False)
        true_deps = {"c1": frozenset({"S_B", "S_R"}), "c2": frozenset({"S_C"})}
        cand_b, meta_b, rcpt_b, engine_b, combined_b = br._measure_costs(mgr, true_deps)
        self.assertGreater(cand_b, 0)
        self.assertGreater(meta_b, 0)
        self.assertGreater(rcpt_b, 0)  # one reconstructed receipt per retained uncertain candidate
        self.assertGreater(engine_b, 0)
        self.assertGreater(combined_b, engine_b)  # the two columns are separate snapshots, never summed

    def test_shipped_ledger_ratios(self):
        rows = {r["method"]: r for r in mc.read(OUT / "part_e_system_cost_breakdown.csv") if r["workload"].startswith("Long-Horizon")}
        logical = float(rows["Full History + On-Demand"]["avg_total_logical_bytes"]) / float(rows["MemRewind"]["avg_total_logical_bytes"])
        disk = float(rows["Full History + On-Demand"]["avg_sqlite_with_receipts_bytes"]) / float(rows["MemRewind"]["avg_sqlite_with_receipts_bytes"])
        self.assertAlmostEqual(logical, 17.90, places=2)
        self.assertAlmostEqual(disk, 7.91, places=2)


if __name__ == "__main__":
    unittest.main()
