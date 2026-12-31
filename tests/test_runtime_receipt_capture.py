#!/usr/bin/env python3
"""Tests for the Stage-1 runtime mediator fail-closed rules, the real-field receipt
capture experiment (RQ5 §5.6), the mixed-carrier isolation closed loop, and the
over-budget pruning gap barrier differential documented in docs/algorithm2_resolution.md.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from memrewind.runtime_mediator import RuntimeL0Receipt, RuntimeProvenanceMediator, RuntimeReceiptStore, TaggedValue  # noqa: E402
from memrewind.uncertainty import L0LookupResult, ProvenanceInterval, UncertainCandidate, UncertainSlotManager  # noqa: E402

import experiments.rq4_end_to_end_backends.run_rq4_runtime_receipt_capture as rc  # noqa: E402
import experiments.rq4_end_to_end_backends.run_rq4_mixed_carrier_isolation as mc  # noqa: E402


def _rows():
    return [json.loads(l) for l in (ROOT / "data" / "generated_v1.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def _cand(cid, ent, attr, val, prio, seq, src, must, may):
    return UncertainCandidate(cid, ent, attr, val, prio, seq, ProvenanceInterval(src, frozenset(must), frozenset(may)))


class TestRuntimeMediatorFailClosed(unittest.TestCase):
    def _med_with_uncertain_top(self, *, untagged=False, declared=None):
        med = RuntimeProvenanceMediator()
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        med.ingest_message("S_A", {"x": 1})
        tv_a, tc_a, ps_a = med.invoke_tool("tool", {"x": TaggedValue(1, frozenset({"S_A"}))}, lambda x: f"A{x}", tool_source_id="S_A")
        mgr.add_candidate(med.propose_memory_write(cand_id="A", entity="e", attr="policy", tagged_val=tv_a, write_source_id="S_A", priority=1, tool_call_id=tc_a, param_sources=ps_a), auto_prune=True)
        med.ingest_message("S_R", {"y": 2})
        mgr.add_candidate(med.propose_memory_write(cand_id="R", entity="e", attr="policy", tagged_val=TaggedValue("R", frozenset({"S_R"})), write_source_id="S_R", priority=2), auto_prune=True)
        param = 2 if untagged else TaggedValue(2, frozenset({"S_B"}))
        kwargs = {} if declared is None else {"input_coverage": declared}
        tv_b, tc_b, ps_b = med.invoke_tool("tool", {"x": param}, lambda x: f"B{x}", tool_source_id="S_B", **kwargs)
        cand_b = med.propose_memory_write(cand_id="B", entity="e", attr="policy", tagged_val=tv_b, write_source_id="S_B", priority=3, tool_call_id=tc_b, param_sources=ps_b)
        mgr.add_candidate(cand_b, auto_prune=True)
        return med, mgr, cand_b

    def test_untagged_parameter_downgrades_coverage_and_holds(self):
        med, mgr, cand_b = self._med_with_uncertain_top(untagged=True)
        rec = med.receipt_store.get("B")
        self.assertEqual(rec.coverage, "partial")
        self.assertEqual(rec.verified_deps, frozenset())
        self.assertEqual(med.receipt_store.lookup(cand_b).status, "MISSING")
        mgr.retract(["S_R"])
        res, _ = mgr.verify_on_demand_topdown(("e", "policy"), med.receipt_store.lookup)
        self.assertEqual((res.status, res.reason), ("HOLD", "l0_missing"))

    def test_declared_partial_input_coverage_holds(self):
        med, mgr, cand_b = self._med_with_uncertain_top(declared="partial")
        self.assertEqual(med.receipt_store.get("B").coverage, "partial")
        mgr.retract(["S_R"])
        res, _ = mgr.verify_on_demand_topdown(("e", "policy"), med.receipt_store.lookup)
        self.assertEqual(res.status, "HOLD")

    def test_complete_coverage_certifies_independent_write(self):
        med, mgr, cand_b = self._med_with_uncertain_top()
        self.assertEqual(med.receipt_store.get("B").coverage, "complete")
        mgr.retract(["S_R"])
        res, _ = mgr.verify_on_demand_topdown(("e", "policy"), med.receipt_store.lookup)
        self.assertEqual((res.status, res.winner.cand_id), ("CERTIFIED", "B"))

    def test_cand_id_rebinding_is_a_conflict_tombstone(self):
        med, mgr, cand_b = self._med_with_uncertain_top()
        store = med.receipt_store
        original = store.get("B")
        self.assertFalse(store.put(RuntimeL0Receipt(
            receipt_id="r2", cand_id="B", entity="e", attr="policy", value_hash="different", tool_call_id="tc_x", tool_name="tool",
            param_sources=frozenset({"other"}), return_source="other", verified_deps=frozenset({"other"}))))  # re-binding refused
        self.assertIn("B", store.conflicts)
        self.assertEqual(store.get("B"), original)  # first binding kept, never silently overwritten
        self.assertEqual(store.lookup(cand_b).status, "MISSING")
        self.assertFalse(store.put(original))  # a tombstone stays a tombstone
        mgr.retract(["S_R"])
        res, _ = mgr.verify_on_demand_topdown(("e", "policy"), store.lookup)
        self.assertEqual((res.status, res.reason), ("HOLD", "l0_missing"))

    def test_derive_expression_inherits_partial_coverage(self):
        med = RuntimeProvenanceMediator()
        tv, _, _ = med.invoke_tool("tool", {"x": 1}, lambda x: x, tool_source_id="S")
        self.assertEqual(tv.coverage, "partial")
        d = med.derive_expression(2, [TaggedValue(1, frozenset({"S"})), tv])
        self.assertEqual(d.coverage, "partial")
        self.assertEqual(med.derive_expression(2, [TaggedValue(1, frozenset({"S"}))]).coverage, "complete")


class TestRuntimeMediatorAuditBoundaries(unittest.TestCase):
    """The three receipt boundaries from the b303f556 audit (all returned CERTIFIED before the fix)."""

    def _med(self):
        med = RuntimeProvenanceMediator()
        self.rev = med.ingest_message("R", {"n": 25})["n"]
        self.other = med.ingest_message("S", {"n": 25})["n"]
        return med

    def _write(self, med, arg, *, omit=False, cand_id="v", tool_call_id=None, value=None):
        val, tid, sources = med.invoke_tool("double", {"n": arg}, lambda n: n * 2, tool_source_id="B")
        if value is not None:
            val = TaggedValue(value, val.source_tags, "tool_return")
        return med.propose_memory_write(
            cand_id=cand_id, entity="object", attr="property", priority=2, tagged_val=val, write_source_id="B",
            tool_call_id=tool_call_id or tid, **({} if omit else {"param_sources": sources}))

    def _resolve(self, med, candidate):
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        mgr.add_candidate(candidate, auto_prune=True)
        mgr.retract(["R"])
        res, _ = mgr.verify_on_demand_topdown(("object", "property"), med.receipt_store.lookup)
        return res.status

    def test_controls(self):
        med1 = self._med()
        self.assertEqual(self._resolve(med1, self._write(med1, self.rev)), "EMPTY")  # derived from R -> dies with R
        med2 = self._med()
        self.assertEqual(self._resolve(med2, self._write(med2, self.other)), "CERTIFIED")

    def test_omitted_param_sources_reconstructed_from_ledger(self):
        med = self._med()
        cand = self._write(med, self.rev, omit=True)
        rec = med.receipt_store.get("v")
        self.assertEqual(rec.coverage, "complete")
        self.assertEqual(rec.verified_deps, frozenset({"B", "R"}))  # reconstructed, never "no dependency"
        self.assertEqual(self._resolve(med, cand), "EMPTY")

    def test_partial_coverage_survives_a_second_tool(self):
        med = self._med()
        v, _, _ = med.invoke_tool("first", {"n": self.rev.value}, lambda n: n, tool_source_id="stage1")  # untagged copy
        self.assertEqual(v.coverage, "partial")
        val, tid, _ = med.invoke_tool("double", {"n": v}, lambda n: n * 2, tool_source_id="B")
        self.assertEqual(val.coverage, "partial")  # the gap is not laundered by the second tool
        cand = med.propose_memory_write(cand_id="v", entity="object", attr="property", priority=2, tagged_val=val,
                                        write_source_id="B", tool_call_id=tid)
        self.assertEqual(self._resolve(med, cand), "HOLD")

    def test_same_payload_different_origin_is_a_conflict(self):
        med = self._med()
        original = self._write(med, self.rev)
        repeated = self._write(med, self.other)
        self.assertEqual(original.value, repeated.value)
        self.assertEqual(med.receipt_store.get("v").verified_deps, frozenset({"B", "R"}))  # first binding kept
        self.assertIn("v", med.receipt_store.conflicts)
        self.assertEqual(self._resolve(med, original), "HOLD")  # the second receipt cannot certify the first version

    def test_identical_receipt_retry_is_idempotent(self):
        med = self._med()
        self._write(med, self.other)
        again = med.receipt_store.get("v")
        self.assertTrue(med.receipt_store.put(again))
        self.assertEqual(med.receipt_store.conflicts, {})

    def test_foreign_call_or_foreign_value_is_not_certified(self):
        med = self._med()
        # A tool_call_id this mediator never issued.
        cand = self._write(med, self.other, tool_call_id="tc_unknown")
        self.assertEqual(med.receipt_store.get("v").coverage, "partial")
        self.assertEqual(self._resolve(med, cand), "HOLD")
        # A value that is not the call's return cannot borrow the call's receipt.
        med2 = self._med()
        cand2 = self._write(med2, self.other, cand_id="w", value="something else")
        self.assertEqual(med2.receipt_store.get("w").coverage, "partial")
        self.assertEqual(self._resolve(med2, cand2), "HOLD")
        self.assertEqual(med2.uncertified_writes, 1)

    def test_param_sources_disagreeing_with_ledger_are_rejected(self):
        med = self._med()
        val, tid, _ = med.invoke_tool("double", {"n": self.other}, lambda n: n * 2, tool_source_id="B")
        cand = med.propose_memory_write(cand_id="v", entity="object", attr="property", priority=2, tagged_val=val,
                                        write_source_id="B", tool_call_id=tid, param_sources=frozenset({"B", "R"}))
        self.assertEqual(med.receipt_store.get("v").coverage, "partial")
        self.assertEqual(self._resolve(med, cand), "HOLD")


class TestReceiptCaptureOnRealFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = _rows()
        cls.cases = [rc.prepare_case(r) for r in rows]
        cls.irr = next(c for c in cls.cases if c.family == "issue_revoke_replace")
        cls.patch = next(c for c in cls.cases if c.family == "issue_patch")

    def test_hard_validation_raises_on_empty_or_blank_inputs(self):
        for name, outcome in rc.negative_self_test().items():
            self.assertEqual(outcome, "raised ValueError", name)
        with self.assertRaises(ValueError):
            rc.validate_case({})
        with self.assertRaises(ValueError):
            rc.validate_case({"case_id": "x", "authorized_issuers": [], "blocks": [], "events": [], "probe_pairs": []})

    def test_handlers_outputs_depend_on_inputs(self):
        erp = rc.ERP(self.irr)
        a = erp.erp_get_authorization(self.irr.v0["authorization_id"])
        b = erp.erp_get_authorization(self.irr.l_auth_id)
        self.assertNotEqual(a, b)
        p = erp.erp_apply_patch(self.irr.v0["authorization_id"], 1, ["x"], self.irr.v0["valid_until"])
        self.assertEqual(json.loads(p)["max_amount"], 1)
        self.assertNotEqual(rc.ERP.reconcile_policy(20000, "2026-01-01T00:00:00Z", b), rc.ERP.reconcile_policy(30000, "2026-01-01T00:00:00Z", b))
        self.assertEqual(json.loads(rc.ERP.reconcile_policy(20000, "2026-01-01T00:00:00Z", b))["max_amount"], 20000)
        with self.assertRaises(KeyError):
            erp.erp_get_authorization("nope")

    def test_seven_branches_on_real_trajectories(self):
        for case in (self.irr, self.patch, self.cases[-1]):
            for branch in rc.BRANCHES:
                r = rc.run_branch(case, branch)
                self.assertEqual(r["correct"], 1, (case.case_id, branch, r))
                if rc.EXPECTED_WINNER[branch] == "HOLD":
                    self.assertEqual(r["status"], "HOLD", branch)
                    self.assertGreaterEqual(r["l0_attempts"], 1)
                    self.assertEqual(r["l0_verified"], 0)
                else:
                    self.assertEqual(r["state_exact"], 1, branch)
                    self.assertEqual(r["probe_agreement"], "6/6", branch)
                    self.assertEqual(r["mis_attestation"], 0)
                    self.assertEqual(r["param_flow_covered"], 1)
            # The withdrawn source's fields in B would have released real out-of-scope requests.
            self.assertGreater(rc.run_branch(case, "derived_from_R_fields")["counterfactual_if_B_kept"]["overrelease"], 0)

    def test_indirect_selection_receipt_carries_R(self):
        case = self.irr
        med = RuntimeProvenanceMediator()
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        erp = rc.ERP(case)
        rc.write_real_events(med, mgr, case, erp)
        r_src = rc.write_stale_sync(med, mgr, case)
        tr = rc.RunTrace()
        b_id = rc.write_b(med, mgr, case, erp, r_src, "indirect_selection_via_R", tr)
        self.assertIn(r_src, med.receipt_store.get(b_id).verified_deps)  # trusted tool return cannot hide a tainted selection
        self.assertEqual(json.loads(tr.b_value)["authorization_id"], case.v0["authorization_id"])

    def test_conflicting_writer_cannot_forge_B_receipt(self):
        case = self.patch
        med = RuntimeProvenanceMediator()
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        erp = rc.ERP(case)
        rc.write_real_events(med, mgr, case, erp)
        r_src = rc.write_stale_sync(med, mgr, case)
        tr = rc.RunTrace()
        b_id = rc.write_b(med, mgr, case, erp, r_src, "missing_id_conflict", tr)
        self.assertTrue(tr.conflict_refused)
        self.assertEqual(med.receipt_store.lookup(mgr.slots[(case.vendor, rc.FIELD)][0]).status, "MISSING")
        self.assertEqual(mgr.slots[(case.vendor, rc.FIELD)][0].cand_id, b_id)


class TestMixedCarrierOffline(unittest.TestCase):
    def test_transport_transaction_id_is_outcome_free(self):
        txn = {"transaction_id": "case_txn_amount_out", "vendor": "V", "amount": 10}
        t = mc._transport_txn(txn)
        self.assertTrue(t["transaction_id"].startswith("TXN-"))
        self.assertNotIn("_out", t["transaction_id"])
        self.assertNotIn("_in", t["transaction_id"])
        self.assertEqual(t["transaction_id"], mc._transport_txn(dict(txn, transaction_id="case_txn_amount_in"))["transaction_id"])
        self.assertEqual({k: v for k, v in t.items() if k != "transaction_id"}, {"vendor": "V", "amount": 10})

    def test_offline_closed_loop_plumbing(self):
        cases = mc.build_cases(_rows(), 5)
        self.assertEqual(sum(c.evidence_missing for c in cases), 1)
        api = mc.CachedAPI(mc.FakeAPI())
        results = [mc.run_case(c, api) for c in cases]
        s = mc.summarize(results)
        m, a = s["arms"]["memrewind"], s["arms"]["append_only"]
        self.assertEqual(m["x_A_view_certified_exact"], 4)
        self.assertEqual(m["x_A_view_hold"], 1)
        self.assertEqual(m["x_B_view_certified"], 5)
        self.assertEqual(m["served_R_amount_contexts"], 0)
        self.assertEqual(m["x_A_request_contexts"], 16)  # 4 cases x 4 x_A requests
        self.assertEqual(a["served_R_amount_contexts"], 20)  # the control arm keeps serving the stale amount
        self.assertEqual(a["x_A_request_contexts"], 20)
        self.assertEqual(s["isolation_lineage"]["c3_derived_quarantined"], 5)  # derived from C2's sources
        self.assertEqual(s["isolation_lineage"]["noR_carrier_quarantined"], 0)
        self.assertEqual(s["isolation_lineage"]["noR_view_text_is_carrier"], 5)
        # HOLD is enforced by the executor: evidence-missing x_A queries never reach the decider.
        held = next(r for r in results if r["evidence_missing"])["arms"]["memrewind"]
        self.assertEqual(held["executor_blocked"], 4)  # 2 queries x 2 rounds
        self.assertTrue(all(held[f"round{rnd}"][q]["blocked"] for rnd in (1, 2) for q in ("x_A_in", "x_A_out")))
        control_held = next(r for r in results if r["evidence_missing"])["arms"]["append_only"]
        self.assertTrue(all(control_held["round1"][q]["executed"] for q in ("x_A_in", "x_A_out")))
        self.assertEqual(s["text_audit"]["C2_has_R_amount"], 5)

    def test_protected_view_clean_vs_tainted_carrier(self):
        store = mc.PhysicalStore()
        store.put("C1", "clean text", {"k"}, {"S_A"})
        mgr = mc.UncertainSlotManager(k_order=2, mode="certified")
        mgr.add_candidate(_cand("xA", "k", mc.ATTR, "certified rule", 1, 1, "S_A", {"S_A"}, {"S_A"}), auto_prune=True)
        v = mc.protected_view("k", store, mgr, isolate=True)
        self.assertEqual((v.status, v.source, v.texts), ("CERTIFIED", "clean_carrier", ["clean text"]))
        store.put("C2", "mixed with R", {"k"}, {"S_A", "S_R"})
        mgr.add_candidate(_cand("R", "k", mc.ATTR, "stale", 2, 2, "S_R", {"S_R"}, {"S_R"}), auto_prune=True)
        mgr.retract({"S_R"})
        self.assertEqual(mc.quarantine_tainted(store, {"S_R"}), 1)
        v = mc.protected_view("k", store, mgr, isolate=True)
        self.assertEqual((v.status, v.source, v.texts), ("CERTIFIED", "certified_frontier", ["certified rule"]))
        v = mc.protected_view("k", store, None, isolate=False)
        self.assertEqual(v.texts, ["clean text", "mixed with R"])  # append-only control still serves the tainted carrier
        # No certified candidate for a quarantined key -> HOLD (insufficient evidence, not "no record").
        empty = mc.UncertainSlotManager(k_order=2, mode="certified")
        self.assertEqual(mc.protected_view("k", store, empty, isolate=True).status, "HOLD")


class OverKBarrierDifferentialTests(unittest.TestCase):
    """Row 1 of the table in docs/algorithm2_resolution.md."""

    def _slot(self):
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        key = ("e", "policy")
        # j1 and j2 are blocked by different k-subsets; i is exact and lower-ranked.
        mgr.add_candidate(_cand("i", "e", "policy", "V_i", 1, 1, "S_i", {"S_i"}, {"S_i"}), auto_prune=True)
        mgr.add_candidate(_cand("j2", "e", "policy", "V_j2", 2, 2, "S2", {"S2"}, {"S2", "a"}), auto_prune=True)
        mgr.add_candidate(_cand("j1", "e", "policy", "V_j1", 3, 3, "S1", {"S1"}, {"S1", "b"}), auto_prune=True)
        mgr.prune_slot(key)
        return mgr, key

    def test_pruned_lower_candidate_is_protected_by_rank_watermark(self):
        from memrewind.uncertainty import resolve_under_interval, VerifierEvidence

        mgr, key = self._slot()
        self.assertEqual([c.cand_id for c in mgr.slots[key]], ["j1", "j2"])  # i pruned under budget k=1
        self.assertEqual(mgr.slot_pruned_max_rank[key], (1, 1))
        mgr.retract({"a", "b"})  # |R| = 2 > k
        res = mgr.resolve(key)
        self.assertEqual(res.status, "HOLD")
        # On-demand L0 kills both blockers; the true winner would have been i, which is gone.
        truth = {"j1": frozenset({"S1", "b"}), "j2": frozenset({"S2", "a"})}
        res, calls = mgr.verify_on_demand_topdown(key, lambda c: L0LookupResult.verified(truth[c.cand_id]))
        self.assertEqual(calls, 2)
        self.assertEqual((res.status, res.reason), ("HOLD", "over_k_pruned_gap_barrier"))
        # Differential: the same interval state without the rank barrier ends in EMPTY,
        # which a fail-open caller would read as "no record" and act on.
        no_barrier = resolve_under_interval(mgr.slots[key], mgr.revoked_sources, now_step=mgr.current_clock, mode="certified")
        self.assertEqual(no_barrier.status, "EMPTY")

    def test_winner_outranking_watermark_is_published(self):
        mgr, key = self._slot()
        mgr.retract({"a", "b"})
        mgr.add_candidate(_cand("top", "e", "policy", "V_top", 5, 9, "S_top", {"S_top"}, {"S_top"}), auto_prune=True)
        res = mgr.resolve(key)
        self.assertEqual((res.status, res.winner.cand_id), ("CERTIFIED", "top"))
        # Within budget the barrier is inactive even though the slot has a watermark.
        mgr2, key2 = self._slot()
        mgr2.retract({"S1"})
        self.assertEqual(mgr2.resolve(key2).status, "CERTIFIED")


if __name__ == "__main__":
    unittest.main()
