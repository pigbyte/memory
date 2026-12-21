"""Regression tests for budget, outcome and runtime-receipt semantics."""
import copy
import json
import unittest
from pathlib import Path

from experiments.rq2_uncertainty_disambiguation.run_rq2_table2_holdout import run_rq2_table2
from experiments.rq3_frontier_scalability import run_rq3_budgeted_recovery as b
from experiments.rq3_frontier_scalability.run_rq3_prefix_caps import run_one
from experiments.rq4_end_to_end_backends.run_rq4_runtime_l0_mediator import (
    _load_eal_irr, run_runtime_mediator_eval,
)
from memrewind.runtime_mediator import RuntimeProvenanceMediator

ROOT = Path(__file__).resolve().parents[1]


class BudgetAudit(unittest.TestCase):
    def test_fifo_matches_suffix_and_exact_bytes(self):
        for t in b._generate_varlen_multisource_tasks(7):
            seq = t["cands"]
            seq[-1].value = "采购"
            for cap in (200, 501, 1024, 3072, 4096, 12000):
                selected = b._select_fifo_recent(seq, cap)
                expected = next(seq[i:] for i in range(len(seq)+1)
                                if b._canonical_candidate_bytes(seq[i:]) <= cap)
                self.assertEqual(selected, expected)

    def test_empty_response_is_counted(self):
        t = b._generate_varlen_multisource_tasks(1)[0]
        r = b._eval_three_checkpoints([], t["key"], t["true_deps"], t["r1"],
                                       t["r2"], t["t_query"], t["gold_ids"])
        self.assertTrue(r["empty_miss"])
        self.assertFalse(r["all3_ok"] or r["false_pub"] or r["hold"])

    def test_mr_overflow_in_denominator(self):
        report = run_rq2_table2(n_tasks=5, budget_kib=0.1)
        self.assertEqual(report["frontier_admission_failures"], 5)
        self.assertTrue(all(row["all3_exact_pct"] == 0 for row in report["table2_rows"]))

    def test_all_prefixes_and_calls(self):
        for t in b._generate_varlen_multisource_tasks(5):
            for method in ("FIFO", "Priority", "Passive", "Plan"):
                for v in (0, 1, 2):
                    outcome, calls, peak = run_one(t, method, 3072, v)
                    self.assertLessEqual(calls, v)
                    self.assertLessEqual(peak, 3072)
                    self.assertNotEqual(outcome, "wrong")
                self.assertEqual(run_one(t, method, 32768, None)[0], "exact")

    def test_long_control_changes_winner(self):
        ep = {"task_id": "X", "sample": {"turns": [{"text": "payload"}]*110}}
        hist = list(b._long_stream(ep))
        key = ("X", "target")
        self.assertEqual(b._long_replay(hist, key), ("c_0", 3))
        self.assertEqual(b._long_replay(hist, key, "c_108"), ("c_108", 1))
        self.assertEqual(b._long_replay(hist[1:], key), ("EMPTY", 3))
        self.assertFalse(hist[8].interval.is_exact)

    def test_database_includes_ledger(self):
        mgr = b.UncertainSlotManager(k_order=2)
        t = next(t for t in b._generate_varlen_multisource_tasks(10)
                 if any(not c.interval.is_exact for c in t["cands"]))
        for c in t["cands"]:
            mgr.add_candidate(c)
        _, _, receipts, engine, combined = b._measure_costs(mgr, t["true_deps"])
        self.assertGreater(receipts, 0)
        self.assertGreater(combined, engine)

    def test_committed_grids(self):
        data = json.loads((ROOT/"results/rq3_frontier_scalability/budgeted_recovery/results.json").read_text())
        a = data["part_a"]
        for row in a["joint_bv_grid"]:
            if row["V_budget"] == "Unlimited":
                same = next(r for r in a["curve"] if r["budget"] == row["budget"])
                for method in ("MemRewind_NoProactive", "MemRewind_Proactive"):
                    self.assertEqual(row[method+"_pct"], same[method+"_all3_pct"])
            if row["V_budget"] == "0":
                self.assertEqual(row["pro_write_attempts"], 0)
        self.assertIn("part_e", data)
        self.assertEqual(len(data["part_c"]["fixed_budget_long_horizon"]), 7)


class ReceiptAudit(unittest.TestCase):
    def test_runtime_filters_irr_and_counts_missing(self):
        tasks = _load_eal_irr(ROOT / "data/generated_v1.jsonl")
        self.assertEqual(len(tasks), 72)
        res = run_runtime_mediator_eval(tasks[:3])
        self.assertEqual([r["attempts"] for r in res["summary"]], [3]*3)
        self.assertEqual([r["avg_l0_calls"] for r in res["summary"]], [1., 1., 0.])
        self.assertTrue(all(row["correct"] for row in res["trials"]))
        self.assertEqual(res["trials"][0]["task_id"], tasks[0]["case_id"])

    def test_call_provenance_is_not_an_optional_hint(self):
        for supplied in (None, frozenset()):
            med = RuntimeProvenanceMediator()
            fields = med.ingest_message("R", {"limit": 5})
            result, cid, _ = med.invoke_tool("get", fields, lambda limit: limit, tool_source_id="B")
            cand = med.propose_memory_write(cand_id="C", entity="t", attr="limit", priority=1,
                                            tagged_val=result, tool_call_id=cid,
                                            write_source_id="B", param_sources=supplied)
            lookup = med.receipt_store.lookup(cand)
            if supplied is None:
                self.assertEqual(lookup.verified_deps, {"B", "R"})
            else:
                self.assertFalse(lookup.is_verified())
            changed = copy.deepcopy(cand)
            changed.value = "mutated"
            self.assertFalse(med.receipt_store.lookup(changed).is_verified())
