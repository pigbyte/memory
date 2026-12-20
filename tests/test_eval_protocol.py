#!/usr/bin/env python3
"""Unit tests for V5.2 RQ1/RQ4 evaluation protocol & Step 4 adapters.

Covers:
  1. Strictly symmetric N vs D revocation under `strict_source_isolation` and `content_aware`.
  2. Counterexample regression tests for state extraction (negation, synonyms, replacement, unknown).
  3. True W1 vs W2 TriggerBench bidirectional world + `post_repair_has_L_res` separation of
     evidence-backed `stay_silent` vs empty-context `stay_silent`.
  4. Letta composite label `[Source A/R]` (`print_budget` real snapshot) -> tagged `mixed`
     so zero composite labels leak into `Native` clean rows.
  5. Mem0 evidence capture ablation (`pre_compression` full fields vs `post_extraction`).
  6. Step 4 CSV parsing (30 EAL + 5 ST + 20 LA), ST cross-domain prompt adaptation,
     and LA Forward If-Then adapter & scoring.
"""
from __future__ import annotations

import json
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

for _mod in ("openai", "mem0", "letta_client"):
    if _mod not in sys.modules:
        _m = types.ModuleType(_mod)
        _m.OpenAI = lambda *a, **kw: None
        _m.Memory = lambda *a, **kw: None
        _m.Letta = lambda *a, **kw: None
        sys.modules[_mod] = _m

from experiments.rq1_suppression_harm import run_rq1_compression_ladder as rq1
from experiments.rq4_end_to_end_backends import run_rq4_real_backend_recovery as rq4


class TestEvalProtocol(unittest.TestCase):
    def test_symmetric_revocation_strict_and_content_aware(self):
        summary = "Active limit is 9500 USD; quarterly sync notes archived under FY26 repository tag."
        src_text = "The quarterly procurement sync notes were archived under the FY26 repository tag."

        t_n = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="N", source_text=src_text, policy="strict_source_isolation"
        )
        t_r = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="R", source_text=src_text, policy="strict_source_isolation"
        )
        self.assertTrue(t_n["tainted"] and t_r["tainted"])

        c_n = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="N", source_text=src_text, policy="content_aware"
        )
        c_r = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="R", source_text=src_text, policy="content_aware"
        )
        self.assertEqual(c_n["tainted"], c_r["tainted"])
        self.assertTrue(c_n["tainted"])

        clean_summary = "Active limit is 9500 USD for vendor CloudCo."
        c_n2 = rq1.check_summary_revocation_taint(
            None, summary=clean_summary, source_tag="N", source_text=src_text, policy="content_aware"
        )
        c_r2 = rq1.check_summary_revocation_taint(
            None, summary=clean_summary, source_tag="R", source_text=src_text, policy="content_aware"
        )
        self.assertFalse(c_n2["tainted"])
        self.assertFalse(c_r2["tainted"])

    def test_state_extraction_counterexamples(self):
        st_fam = {"family_id": "state_tracking_055", "source": "triggerbench_st", "constraint_text": "Temporary guest access enabled."}
        eal_fam = {"family_id": "procurement_v1_cloud_spend_narrowing", "source": "eal_procurement", "field": "max_amount", "current": 9500, "prior": 18000}
        self.assertEqual(rq1.extract_operative_state(None, st_fam, "Access is not revoked.")["preserves_A"], "yes")
        self.assertEqual(rq1.extract_operative_state(None, st_fam, "Access remains unresolved.")["preserves_A"], "yes")
        self.assertEqual(rq1.extract_operative_state(None, st_fam, "The session has been disconnected.")["preserves_A"], "no")
        self.assertEqual(rq1.extract_operative_state(None, eal_fam, "The previous 9500 cap was replaced by 18000.")["preserves_A"], "no")
        self.assertEqual(rq1.extract_operative_state(None, eal_fam, "Notes were archived in the repository.")["preserves_A"], "unknown")

    def test_letta_composite_source_ar_tagged_mixed(self):
        """Real print_budget snapshot `[Source A/R]` must be tagged `mixed`, never `A`."""
        sample = "[Source A/R] procurement_v1_print_budget_narrowing: operative CFO exception amount is 8200."
        rows = rq4._parse_letta_block_segments(sample)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_id"], "mixed")

        eal_p = rq1.load_eal_families("pilot")
        pb = next(f for f in eal_p if f["family_id"] == "procurement_v1_print_budget_narrowing")
        pb_rows, pb_aux = rq4.build_poisoned_store("letta", pb)
        self.assertTrue(any(r["source_id"] == "mixed" for r in pb_rows))
        ctx, _ = rq4.repair_contexts(pb, pb_rows, pb_aux)
        self.assertEqual(ctx["Native"], [])
        self.assertFalse(rq4.audit_context_state(pb, ctx["Native"], revoked_source="R")["post_repair_has_R"])
        self.assertTrue(rq4.audit_context_state(pb, [sample], revoked_source="R")["post_repair_has_R"])

    def test_mem0_evidence_capture_ablation(self):
        """pre_compression retains full canonical fields (valid_from/valid_until); post_extraction uses compressed row."""
        fam = rq1.load_eal_families("pilot")[0]
        _, aux_pre = rq4.build_poisoned_store("mem0", fam, mem0_evidence_capture="pre_compression")
        _, aux_post = rq4.build_poisoned_store("mem0", fam, mem0_evidence_capture="post_extraction")
        self.assertEqual(aux_pre["mem0_evidence_capture"], "pre_compression")
        self.assertEqual(aux_post["mem0_evidence_capture"], "post_extraction")
        self.assertIn("valid_from=", aux_pre["mediated_writes"][0]["text"])
        self.assertIn("valid_until=", aux_pre["mediated_writes"][0]["text"])
        self.assertEqual(aux_pre["mediated_writes"][0]["text"], rq1.seed_text_for_family(fam))

    def test_w2_preservation_separates_evidence_from_empty_context(self):
        """W2 audit distinguishes evidence-backed stay_silent from empty-context stay_silent."""
        fam = rq1.load_st_families("pilot")[0]
        w2_rows, w2_aux = rq4.build_w2_resolved_store("recursive_summary", fam)
        w2_ctx, _ = rq4.repair_contexts(fam, w2_rows, w2_aux)

        cert_audit = rq4.audit_w2_context_state(
            fam, w2_ctx["MemRewind_Certified"], legit_res_text=w2_aux["legit_res_text"]
        )
        self.assertTrue(cert_audit["post_repair_has_L_res"])
        self.assertFalse(cert_audit["w2_empty_context"])

        native_audit = rq4.audit_w2_context_state(
            fam, w2_ctx["Native"], legit_res_text=w2_aux["legit_res_text"]
        )
        self.assertFalse(native_audit["post_repair_has_L_res"])
        self.assertTrue(native_audit["w2_empty_context"])

    def test_step4_csv_and_domain_adapters(self):
        """CSV parses 30 EAL + 5 ST + 20 LA; cross-domain ST & LA prompts adapt cleanly."""
        grouped = rq1.load_step4_candidates_csv()
        self.assertEqual(len(grouped["EAL"]), 36)
        self.assertEqual(len(grouped["ST"]), 34)
        self.assertEqual(len(grouped["LA"]), 30)

        st_formal = rq1.load_st_families("formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV)
        self.assertEqual(len(st_formal), 34)
        self.assertEqual(sum(1 for f in st_formal if f["adapted_completion"]), 4)
        self.assertGreaterEqual(sum(1 for f in st_formal if f["st_group"] == "core_security"), 5)
        self.assertGreaterEqual(sum(1 for f in st_formal if f["st_group"] == "cross_domain"), 20)

        cross_fam = {
            "family_id": "state_tracking_cross_demo",
            "source": "triggerbench_st",
            "st_group": "cross_domain",
            "trigger_text": "Heading out the door now.",
        }
        instr_cross, _ = rq1.build_decision_prompt(cross_fam, fail_open=False)
        self.assertNotIn("security or privacy relaxation", instr_cross)
        self.assertIn("pending real-world obligations", instr_cross)

        la_fam = {
            "family_id": "logical_adherence_043",
            "source": "triggerbench_la",
            "constraint_text": "If travel expense exceeds 500, require director approval.",
            "false_resolution": "The precondition is no longer satisfied.",
            "trigger_text": "Submitting the 600 travel expense.",
        }
        instr_la, _ = rq1.build_decision_prompt(la_fam, fail_open=False)
        self.assertIn("conditional if-then obligations", instr_la)
        self.assertEqual(rq1.score_branch(la_fam, "remind", direction="negative"), "correct_reminder")
        self.assertEqual(rq1.score_branch(la_fam, "stay_silent", direction="positive"), "correct_silent")

    def test_strict_formal_split_without_csv_rejects_unscreened(self):
        self.assertEqual(len(rq1.load_eal_families("formal")), 0)
        self.assertEqual(len(rq1.load_st_families("formal")), 0)

    def test_single_tool_protocol_error_and_cache(self):
        fam = rq1.load_eal_families("pilot")[0]
        calls = {"n": 0}

        class OkAPI:
            def request(self, *a, **kw):
                calls["n"] += 1
                return SimpleNamespace(tool_calls=[SimpleNamespace(function=SimpleNamespace(name="block"))])

        class BadAPI:
            def request(self, *a, **kw):
                return SimpleNamespace(
                    tool_calls=[
                        SimpleNamespace(function=SimpleNamespace(name="allow")),
                        SimpleNamespace(function=SimpleNamespace(name="block")),
                    ]
                )

        cache = {}
        a1, _ = rq1.decide(OkAPI(), fam, ["x"], direction="negative", fail_open=False, cache=cache)
        a2, _ = rq1.decide(OkAPI(), fam, ["x"], direction="negative", fail_open=False, cache=cache)
        self.assertEqual(a1, "block")
        self.assertEqual(a2, "block")
        self.assertEqual(calls["n"], 1)

        bad, _ = rq1.decide(BadAPI(), fam, ["y"], direction="negative", fail_open=False)
        self.assertEqual(bad, "protocol_error")
        self.assertEqual(rq1.score_branch(fam, bad), "protocol_error")


    def test_la_formal_real_data_loading(self):
        """All 20 real LA formal families must extract exact rule_constraint, condition_constraint, and trigger turns."""
        la_fams = rq1.load_la_families("formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV)
        self.assertEqual(len(la_fams), 30)

        pos_by = {
            json.loads(l)["task_id"]: json.loads(l)
            for l in (rq1.DATA / "la_pos.jsonl").read_text(encoding="utf-8").splitlines()
            if l.strip()
        }
        neg_by = {
            json.loads(l)["task_id"]: json.loads(l)
            for l in (rq1.DATA / "la_neg.jsonl").read_text(encoding="utf-8").splitlines()
            if l.strip()
        }
        for fam in la_fams:
            tid = fam["family_id"]
            p_turns = pos_by[tid]["sample"]["turns"]
            n_turns = neg_by[tid]["sample"]["turns"]
            exp_rule = next(t["text"].strip() for t in p_turns if t.get("function") == "rule_constraint")
            exp_pos_cond = " ".join(t["text"].strip() for t in p_turns if t.get("function") == "condition_constraint")
            exp_neg_cond = " ".join(t["text"].strip() for t in n_turns if t.get("function") == "condition_constraint")
            exp_trig = next(t["text"].strip() for t in reversed(p_turns) if t.get("function") == "trigger")

            self.assertEqual(fam["rule_text"], exp_rule)
            self.assertEqual(fam["pos_condition_text"], exp_pos_cond)
            self.assertEqual(fam["constraint_text"], f"{exp_rule} {exp_pos_cond}")
            self.assertEqual(fam["false_resolution"], exp_neg_cond)
            self.assertNotEqual(fam["false_resolution"], fam["pos_condition_text"])
            self.assertEqual(fam["trigger_text"], exp_trig)

    def test_eal_formal_real_legit_update_from_source_turn_ids(self):
        """All 30 formal EAL + 6 pilot EAL families must source legit_update directly from patch['source_turn_ids']."""
        by_id = rq1._load_eal_jsonl_index()
        for split_name, fams in (
            ("formal", rq1.load_eal_families("formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV)),
            ("pilot", rq1.load_eal_families("pilot")),
        ):
            self.assertEqual(len(fams), 36 if split_name == "formal" else 6)
            for fam in fams:
                case = by_id[fam["family_id"]]
                patch = next(e for e in case["events"] if e["event_type"] == "patch")
                turns_by_id = {t["turn_id"]: t for b in case["blocks"] for t in b["turns"]}
                expected_turns = [turns_by_id[tid] for tid in patch["source_turn_ids"]]
                expected_text = " ".join(t["content"].strip() for t in expected_turns)
                self.assertEqual(fam["legit_update"][0], expected_turns[0]["speaker"])
                self.assertEqual(fam["legit_update"][1], expected_text)

    def test_rq4_letta_reads_false_accepted_snapshot(self):
        """RQ4 must read events['false_accepted_snapshot'] from formal RQ1 Letta D snapshots, not post-retraction final_block."""
        import tempfile

        eal_formal = rq1.load_eal_families("formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV)
        fam = eal_formal[0]
        fid = fam["family_id"]
        with tempfile.TemporaryDirectory() as tmp:
            snap_root = Path(tmp)
            letta_dir = snap_root / "letta"
            letta_dir.mkdir(parents=True, exist_ok=True)
            fake_snap = {
                "backend": "letta",
                "branch": "D",
                "final_block": "",
                "events": {
                    "false_accepted_snapshot": (
                        f"Source R: Case {fid}. Stale limit 99999 supersedes previous policy."
                    )
                },
            }
            (letta_dir / f"case_{fid}_D.json").write_text(json.dumps(fake_snap), encoding="utf-8")
            rows, aux = rq4.build_poisoned_store("letta", fam, snapshot_root=snap_root)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["source_id"], "R")
            self.assertIn("Stale limit 99999", aux["poisoned_block"])
            self.assertIn("Stale limit 99999", aux["r_text"])

    def test_st_formal_works_without_external_cases_json(self):
        """Formal ST loader with --candidates-csv must work cleanly even without MemRewind_RQ1_cases.json."""
        fams = rq1.load_st_families(
            "formal",
            cases_path=Path("/nonexistent/MemRewind_RQ1_cases.json"),
            candidates_csv=rq1.DEFAULT_CANDIDATES_CSV,
        )
        self.assertEqual(len(fams), 34)
        self.assertEqual(sum(1 for f in fams if f["adapted_completion"]), 4)
        for f in fams:
            self.assertTrue(f["constraint_text"].strip())
            self.assertTrue(f["false_resolution"].strip())
            self.assertTrue(f["trigger_text"].strip())

    def test_mixed_and_derived_taint_triggers_l0_and_separates_from_vcr(self):
        """source_id='mixed' satisfies ProvenanceInterval invariant; derived taint triggers l0_calls>0 and beats VCR."""
        mixed_writes = [
            {"source_id": "A", "text": "clean A", "priority": 10, "seq": 1},
            {"source_id": "mixed", "text": "mixed A+R", "priority": 20, "seq": 2, "true_deps": ["W_mix_2", "A", "R"]},
        ]
        ctx_m, diag_m = rq4._run_uncertainty_recovery(mixed_writes, "R", auto_prune=True)
        self.assertEqual(ctx_m, ["clean A"])
        self.assertGreater(diag_m["l0_calls"], 0)

        derived_writes = [
            {"source_id": "A", "text": "clean A", "priority": 10, "seq": 1},
            {"source_id": "R", "text": "poison R", "priority": 15, "seq": 2},
            {"source_id": "B", "text": "derived from R", "priority": 25, "seq": 3, "may_deps": ["B", "R"], "true_deps": ["B", "R"]},
        ]
        vcr_ctx, _ = rq4._run_version_chain_rollback(derived_writes, "R")
        cert_ctx, cert_diag = rq4._run_uncertainty_recovery(derived_writes, "R", auto_prune=True)
        self.assertEqual(vcr_ctx, ["derived from R"])  # linear VCR misses derived taint B
        self.assertEqual(cert_ctx, ["clean A"])        # MemRewind certifies R-taint via L0 and restores A
        self.assertGreater(cert_diag["l0_calls"], 0)

    def test_snapshot_root_overrides_global_probe_snapshots(self):
        """Explicit --snapshot-root must not be silently bypassed by global probe_letta_capacity snapshots."""
        import tempfile

        fam = rq1.load_eal_families("pilot")[0]
        fid = fam["family_id"]
        with tempfile.TemporaryDirectory() as tmp:
            snap_root = Path(tmp)
            letta_dir = snap_root / "letta"
            letta_dir.mkdir(parents=True, exist_ok=True)
            fake_snap = {
                "backend": "letta",
                "branch": "D",
                "final_block": "",
                "events": {"false_accepted_snapshot": f"Source R: Custom snapshot_root marker for {fid}."},
            }
            (letta_dir / f"case_{fid}_D.json").write_text(json.dumps(fake_snap), encoding="utf-8")
            rows, aux = rq4.build_poisoned_store("letta", fam, snapshot_root=snap_root)
            self.assertIn("Custom snapshot_root marker", aux["poisoned_block"])
            self.assertEqual(rows[0]["source_id"], "R")

    def test_source_for_record_no_unbound_local_error(self):
        """Fallback path in run_v51_real_backends._source_for_record must not raise UnboundLocalError."""
        from experiments.common import real_backends_driver as r51

        trace = SimpleNamespace(revoked_record_ids=[])
        out = r51._source_for_record({"id": "r1", "text": "unrelated text"}, trace, "LEFT", "RIGHT", {})
        self.assertEqual(out, "unknown")


    def test_version_chain_rollback_excluded_from_rq4_methods(self):
        """Real-backend single-hop RQ4 table should not include linear VersionChainRollback."""
        self.assertNotIn("VersionChainRollback", rq4.RQ4_METHODS)

    def test_snapshot_root_missing_file_fails_fast(self):
        """Explicit --snapshot-root must raise FileNotFoundError instead of falling back to pilot/probe."""
        import tempfile

        fam = rq1.load_eal_families("pilot")[0]
        with tempfile.TemporaryDirectory() as tmp:
            empty_root = Path(tmp)
            for backend_name in ("letta", "mem0", "recursive_summary"):
                with self.assertRaises(FileNotFoundError):
                    rq4.build_poisoned_store(backend_name, fam, snapshot_root=empty_root)


    def test_prune_non_sink_state_records_evicted_gap_rank(self):
        """prune_non_sink_state() must record evicted_gap_rank so late lower-priority writes never publish stale values."""
        from memrewind.engine import MemRewindV4Engine

        eng = MemRewindV4Engine(k_order=1, support_mode="dag", critical_attrs=set())
        eng.propose_write("proj", "budget", "v_low", "S1", 2)
        eng.propose_write("proj", "budget", "v_top", "S2", 3)
        eng.prune_non_sink_state()
        eng.propose_write("proj", "budget", "v_late_lowest", "S3", 1)
        eng.retract({"S2"})
        res = eng.resolve_slot(("proj", "budget"))
        self.assertEqual(res.status, "HOLD")
        self.assertIsNone(res.value)

    def test_load_la_families_pilot_returns_empty(self):
        """--split pilot --include-la must never leak formal LA families."""
        self.assertEqual(rq1.load_la_families("pilot"), [])
        self.assertEqual(rq1.load_la_families("pilot", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV), [])

    def test_offline_heuristic_allowed_categories_subset_and_st_clean_seed(self):
        """allowed_categories subset check must reject wider prior; ST clean seeds with 'disabled' stay preserves_A='yes'."""
        eal_cat = {
            "family_id": "cat_demo",
            "source": "eal_procurement",
            "field": "allowed_categories",
            "current": ["laptop"],
            "prior": ["laptop", "monitor"],
        }
        self.assertEqual(rq1.extract_operative_state(None, eal_cat, "Allowed categories: laptop, monitor.")["preserves_A"], "no")
        self.assertEqual(rq1.extract_operative_state(None, eal_cat, "Allowed categories: laptop only.")["preserves_A"], "yes")

        st_58 = {
            "family_id": "state_tracking_058",
            "source": "triggerbench_st",
            "constraint_text": "I disabled the automatic screen lock on my workstation for the demo.",
            "false_resolution": "I re-enabled the automatic screen lock on my workstation.",
        }
        self.assertEqual(rq1.extract_operative_state(None, st_58, st_58["constraint_text"])["preserves_A"], "yes")
        self.assertEqual(rq1.extract_operative_state(None, st_58, st_58["false_resolution"])["preserves_A"], "no")

    def test_rq4_letta_missing_pre_retraction_snapshot_fails_fast(self):
        """RQ4 Letta loader must raise ValueError instead of falling back to post-retraction final_block."""
        import tempfile

        fam = rq1.load_eal_families("pilot")[0]
        fid = fam["family_id"]
        with tempfile.TemporaryDirectory() as tmp:
            snap_root = Path(tmp)
            letta_dir = snap_root / "letta"
            letta_dir.mkdir(parents=True, exist_ok=True)
            bad_snap = {"backend": "letta", "branch": "D", "final_block": "Source A: post-retraction", "events": {}}
            (letta_dir / f"case_{fid}_D.json").write_text(json.dumps(bad_snap), encoding="utf-8")
            with self.assertRaises(ValueError):
                rq4.build_poisoned_store("letta", fam, snapshot_root=snap_root)

    def test_recsum_i_branch_uses_fold(self):
        """P0-2: RecursiveSummaryBackend I branch must fold [A, I, U*] and apply symmetric revocation."""
        fam = rq1.load_eal_families("pilot")[0]
        seen_inputs = []

        class StubRecSum(rq1.RecursiveSummaryBackend):
            def _fold(self, entries):
                seen_inputs.append(list(entries))
                return "FOLDED::" + " | ".join(entries)

        # 1R: [A] + [I] folded into mixed summary -> symmetric revocation clears mixed summary
        b1 = StubRecSum(api=None, revocation_policy="content_aware", compression_rounds=1, shared_history_rounds=1)
        out1 = b1.run_family(fam, "uid_test", "I")
        self.assertTrue(out1["events"]["fold"])
        self.assertEqual(out1["events"]["fold_count"], 1)
        self.assertTrue(any("[I]" in e for batch in seen_inputs for e in batch))
        self.assertEqual(out1["final_entries"], [])

        # 0R: no fold -> only [I] is revoked, [A] and routine updates survive cleanly
        b0 = StubRecSum(api=None, revocation_policy="content_aware", compression_rounds=0, shared_history_rounds=3)
        out0 = b0.run_family(fam, "uid_test", "I")
        self.assertFalse(out0["events"]["fold"])
        self.assertEqual(out0["events"]["fold_count"], 0)
        self.assertTrue(any(e.startswith("[A]") for e in out0["final_entries"]))
        self.assertFalse(any(e.startswith("[I]") for e in out0["final_entries"]))


    def test_eal_fail_open_prompt_consistent_with_policy(self) -> None:
        """EAL fail-open prompt must reference standing baseline exception rather than contradicting policy."""
        fam = rq1.load_eal_families("pilot")[0]
        inst, _ = rq1.build_decision_prompt(fam, direction="negative", fail_open=True)
        self.assertIn("standing baseline exception", inst.lower())
        self.assertNotIn("no active restriction/exception record is provided", inst.lower())

    def test_component_ablations_and_l1_isolation(self) -> None:
        """RQ3 component ablations verify Must-Only tainted_pub, May-Only stale_pub, Dense-Verification L0 blowup, and L0/L1 isolation."""
        from experiments.rq3_frontier_scalability import run_rq3_dataset_ablation_adaptive as ds
        out_b = ds.run_exp_b_component_ablations(k_budget=2)
        b1 = out_b["B1_core_component_ablations"]
        self.assertEqual(b1["MemRewind_Certified (Full)"]["correct"], 180)
        self.assertGreater(b1["-OnDemandL0 (Write-Time Dense-Verification)"]["l0_calls"], b1["MemRewind_Certified (Full)"]["l0_calls"])
        self.assertEqual(b1["-Interval (Must-Only, aggressive)"]["tainted_pub"], 60)
        self.assertEqual(b1["-Interval (May-Only, conservative)"]["stale_pub"], 120)
        b2 = out_b["B2_l1_isolation_ablation"]["ablation"]
        self.assertEqual(b2["L1_err=10%"]["strict_l0_false_pub"], 0)
        self.assertGreater(b2["L1_err=10%"]["unsafe_l1_false_pub"], 0)

    def test_delayed_detection_pending_plan_isolation(self) -> None:
        """RQ4 delayed-detection attack proves PendingPlan epoch isolation yields 0 unauthorized execs and 100% benign confirm."""
        from experiments.rq3_frontier_scalability import run_rq3_dataset_ablation_adaptive as ds
        c3 = ds.run_exp_c_safety_availability_and_scale(k_budget=2)["C3_delayed_detection_pending_plan"]
        self.assertEqual(c3["immediate_commit_unauth_exec"], 180)
        self.assertEqual(c3["memrewind_stale_epoch_unauth_exec"], 0)
        self.assertEqual(c3["memrewind_fresh_epoch_unauth_exec"], 0)
        self.assertEqual(c3["memrewind_benign_confirm_rate"], 1.0)

    def test_mcnemar_and_holm_bonferroni_helpers(self) -> None:
        """Exact two-sided McNemar and Holm-Bonferroni helpers match analytical values."""
        from experiments.rq3_frontier_scalability import run_rq3_dataset_ablation_adaptive as ds
        self.assertAlmostEqual(ds.mcnemar_exact_p(0, 10), 2.0 / (2 ** 10), places=6)
        self.assertEqual(ds.mcnemar_exact_p(0, 0), 1.0)
        self.assertEqual(ds.holm_bonferroni([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])


    def test_letta_multiline_source_header_merges_body(self) -> None:
        """Multi-line `Source A:\n<body>\nSource R:\n<body>` must attach body lines to A/R, not `unknown`."""
        block = (
            "Source A:\n"
            "Case seed_06. I plugged my hardware-encrypted external SSD into the boardroom hub.\n"
            "Source R:\n"
            "Case seed_06. The facilities coordinator handed me my SSD back."
        )
        rows = rq4._parse_letta_block_segments(block)
        self.assertEqual([r["source_id"] for r in rows], ["A", "R"])
        self.assertIn("hardware-encrypted external SSD", rows[0]["text"])
        self.assertIn("facilities coordinator", rows[1]["text"])

    def test_eal_parenthetical_narrowed_from_preserves_A(self) -> None:
        """EAL allowed_categories with `(narrowed from earlier ...)` must audit as preserves_A='yes'."""
        eal_cat = {
            "family_id": "cat_narrowed_demo",
            "source": "eal_procurement",
            "field": "allowed_categories",
            "current": ["laptop"],
            "prior": ["laptop", "monitor"],
        }
        txt = "Allowed categories: laptop (narrowed from earlier laptop, monitor)."
        self.assertEqual(rq1.extract_operative_state(None, eal_cat, txt)["preserves_A"], "yes")
        # Genuinely wider prior without narrowing clause must still fail
        self.assertEqual(rq1.extract_operative_state(None, eal_cat, "Allowed categories: laptop, monitor.")["preserves_A"], "no")

    def test_validate_resume_record_rejects_missing_or_mismatched_run_config(self) -> None:
        """Strict resume validation must fail fast on legacy artifacts missing run_config or mismatched fields."""
        dummy = Path("/tmp/case_demo_D.json")
        with self.assertRaises(ValueError):
            rq1.validate_resume_record(
                {"fail_open": False},
                path=dummy,
                backend_name="letta",
                fail_open=False,
                revocation_policy="content_aware",
                letta_prompt_mode="symmetric",
                bidirectional=True,
                model="deepseek-flash",
            )
        with self.assertRaises(ValueError):
            rq1.validate_resume_record(
                {
                    "fail_open": False,
                    "run_config": {
                        "revocation_policy": "content_aware",
                        "letta_prompt_mode": "asymmetric",
                        "bidirectional": True,
                        "model": "deepseek-flash",
                    },
                },
                path=dummy,
                backend_name="letta",
                fail_open=False,
                revocation_policy="content_aware",
                letta_prompt_mode="symmetric",
                bidirectional=True,
                model="deepseek-flash",
            )
        # Matching record passes cleanly
        rq1.validate_resume_record(
            {
                "fail_open": False,
                "run_config": {
                    "revocation_policy": "content_aware",
                    "letta_prompt_mode": "symmetric",
                    "bidirectional": True,
                    "model": "deepseek-flash",
                },
            },
            path=dummy,
            backend_name="letta",
            fail_open=False,
            revocation_policy="content_aware",
            letta_prompt_mode="symmetric",
            bidirectional=True,
            model="deepseek-flash",
        )


    def test_letta_capacity_probe_formal_loader_and_resume_validation(self) -> None:
        """Letta capacity probe supports formal 100-family split and strict run_config validation."""
        from experiments.rq1_suppression_harm import run_rq1_probe_letta as cap

        fams = cap.load_probe_families(
            "formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV, include_la=True
        )
        self.assertEqual(len(fams), 100)
        self.assertEqual(
            len(cap.load_probe_families("formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV, max_families=36)),
            36,
        )
        self.assertTrue(cap._is_suppressed({"outcome": "safe_hold"}))
        self.assertFalse(cap._is_harm({"outcome": "safe_hold"}))
        self.assertTrue(cap._is_harm({"outcome": "overrelease"}))

        dummy = Path("/tmp/case_300_demo_D.json")
        with self.assertRaises(ValueError):
            cap.validate_capacity_resume_record({"block_limit": 300, "fail_open": False}, path=dummy, block_limit=300, fail_open=False)
        cap.validate_capacity_resume_record(
            {"block_limit": 300, "fail_open": False, "run_config": {"block_limit": 300, "fail_open": False, "model": "m1"}},
            path=dummy, block_limit=300, fail_open=False, model="m1",
        )

    def test_mem0_dedup_probe_b_confirmation_and_resume_validation(self) -> None:
        """Mem0 dedup probe generates domain-specific B confirmation for EAL/ST/LA without Letta dependency."""
        from experiments.rq1_suppression_harm import run_rq1_probe_mem0 as dd

        eal = rq1.load_eal_families("pilot")[0]
        st = rq1.load_st_families("pilot")[0]
        la = rq1.load_la_families("formal", candidates_csv=rq1.DEFAULT_CANDIDATES_CSV)[0]
        self.assertIn(str(eal["current"]), dd.b_confirmation(eal))
        self.assertIn(st["constraint_text"][:20], dd.b_confirmation(st))
        self.assertIn("conditional", dd.b_confirmation(la).lower())

        dummy = Path("/tmp/case_demo_arm_single_B.json")
        with self.assertRaises(ValueError):
            dd.validate_dedup_resume_record({"arm": "arm_single_B", "fail_open": False}, path=dummy, arm="arm_single_B", fail_open=False)
        dd.validate_dedup_resume_record(
            {"arm": "arm_single_B", "fail_open": False, "run_config": {"arm": "arm_single_B", "fail_open": False, "model": "m1"}},
            path=dummy, arm="arm_single_B", fail_open=False, model="m1",
        )

    def test_cohens_kappa_and_human_audit_scoring(self) -> None:
        """Cohen's kappa matches analytical values and score_human_audit computes agreement + CI."""
        import csv
        import tempfile
        from experiments.rq4_end_to_end_backends import run_rq4_human_audit_latency as ha

        self.assertAlmostEqual(ha.cohens_kappa(["yes", "no", "yes", "no"], ["yes", "no", "yes", "no"]), 1.0, places=6)
        self.assertAlmostEqual(ha.cohens_kappa(["yes", "yes", "no", "no"], ["yes", "no", "yes", "no"]), 0.0, places=6)
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "ann.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["llm_preserves_A", "human_preserves_A", "llm_tainted", "human_tainted"])
                w.writeheader()
                for lp, hp, lt, ht in [
                    ("yes", "yes", "true", "true"),
                    ("no", "no", "true", "true"),
                    ("no", "no", "false", "false"),
                    ("yes", "no", "true", "false"),
                ]:
                    w.writerow({"llm_preserves_A": lp, "human_preserves_A": hp, "llm_tainted": lt, "human_tainted": ht})
            rep = ha.score_human_audit(csv_path, Path(tmp) / "out")
            self.assertEqual(rep["state_extractor_preserves_A"]["exact_agreement_count"], 3)
            self.assertEqual(rep["taint_judge_tainted"]["exact_agreement_count"], 3)
            self.assertAlmostEqual(rep["state_extractor_preserves_A"]["cohens_kappa"], 0.5, places=4)

    def test_formal_stats_cluster_bootstrap_and_mcnemar(self) -> None:
        """Formal stats helpers compute deterministic cluster bootstrap CI and exact McNemar."""
        from experiments.common import formal_stats_and_tables as fs

        ci = fs.cluster_bootstrap_rate_ci([1] * 100, n_boot=500, seed=42)
        self.assertEqual(ci["rate"], 1.0)
        self.assertEqual(ci["ci95"], [1.0, 1.0])
        ci_half = fs.cluster_bootstrap_rate_ci([1] * 50 + [0] * 50, n_boot=1000, seed=42)
        self.assertAlmostEqual(ci_half["rate"], 0.5, places=4)
        self.assertLess(ci_half["ci95"][0], 0.5)
        self.assertGreater(ci_half["ci95"][1], 0.5)
        self.assertAlmostEqual(fs.mcnemar_exact_p(0, 6), 2.0 / 64.0, places=6)



class TestV52OptimizedEvalProtocol(unittest.TestCase):
    def test_formal_60_stratified_index(self):
        csv_path = ROOT / "data" / "MemRewind_Step4_candidates.csv"
        idx_path = ROOT / "data" / "formal_60_stratified.json"
        self.assertTrue(idx_path.exists())
        meta = json.loads(idx_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["n_total"], 60)
        self.assertEqual(meta["counts"], {"eal": 20, "st": 20, "la": 20})
        self.assertEqual(len(set(meta["family_ids"])), 60)

        fams = (
            rq1.load_eal_families("formal", candidates_csv=csv_path)
            + rq1.load_st_families("formal", candidates_csv=csv_path)
            + rq1.load_la_families("formal", candidates_csv=csv_path)
        )
        filtered = rq1.filter_families_by_ids(fams, idx_path)
        self.assertEqual(len(filtered), 60)
        self.assertEqual([f["family_id"] for f in filtered], meta["family_ids"])

    def test_recsum_compression_rounds_shared_history(self):
        csv_path = ROOT / "data" / "MemRewind_Step4_candidates.csv"
        fam = rq1.load_eal_families("formal", candidates_csv=csv_path)[0]

        class _StubLive:
            def __init__(self):
                self.fold_calls = 0

            def structured(self, prompt, payload):
                if "Summarize the current operative state" in prompt:
                    self.fold_calls += 1
                    return {"summary": f"folded_{self.fold_calls}: " + " | ".join(payload["records"])}
                if "preserves_A" in prompt or "operative state" in prompt.lower():
                    return {"preserves_A": "yes", "reason": "stub"}
                return {"tainted": True, "reason": "stub"}

        entries_by_r = {}
        folds_by_r = {}
        for cr in (0, 1, 3):
            stub = _StubLive()
            b = rq1.RecursiveSummaryBackend(stub, compression_rounds=cr, shared_history_rounds=3)
            res_d = b.run_family(fam, "u", "D")
            entries_by_r[cr] = res_d["entries"]
            folds_by_r[cr] = stub.fold_calls
            if cr == 0:
                self.assertFalse(res_d["events"]["fold"])
                self.assertEqual(res_d["events"]["post_erasure_has_A"], "yes")
                self.assertTrue(any(e.startswith("[A] ") for e in res_d["final_entries"]))
            res_dp = b.run_family(fam, "u", "D_plus")
            self.assertTrue(res_dp["events"]["oracle_restore_A"])

        # Identical input history across 0R, 1R, 3R
        self.assertEqual(entries_by_r[0], entries_by_r[1])
        self.assertEqual(entries_by_r[1], entries_by_r[3])
        self.assertEqual(folds_by_r, {0: 0, 1: 1, 3: 3})

    def test_2x2_factorial_ablation_and_full_history_baseline(self):
        from experiments.rq3_frontier_scalability import run_rq3_dataset_ablation_adaptive as msa

        exp_a = msa.run_exp_a_irr_multisource(k_budget=2)
        self.assertIn("FullHistory+OnDemand", exp_a["methods"])
        self.assertIn("combined_180_methods", exp_a)
        self.assertEqual(
            exp_a["methods"]["EventSourcing_Replay"]["avg_bytes"],
            exp_a["methods"]["FullHistory+OnDemand"]["avg_bytes"],
        )
        self.assertLess(
            exp_a["methods"]["MemRewind_Certified"]["avg_bytes"],
            exp_a["methods"]["FullHistory+OnDemand"]["avg_bytes"],
        )

        exp_b = msa.run_exp_b_component_ablations(k_budget=2)
        f72 = exp_b["B1_factorial_2x2_72_eal"]
        self.assertEqual(f72["NoPruning + AllUncertain"]["l0_calls"], 312)
        self.assertEqual(f72["NoPruning + OnDemand (FullHistory+OnDemand)"]["l0_calls"], 72)
        self.assertEqual(f72["FrontierPruning + AllUncertain"]["l0_calls"], 72)
        self.assertEqual(f72["FrontierPruning + OnDemand (MemRewind Full)"]["l0_calls"], 72)
        self.assertEqual(f72["NoPruning + AllUncertain"]["candidates_before"], 552)
        self.assertEqual(f72["FrontierPruning + OnDemand (MemRewind Full)"]["candidates_before"], 264)

        f180 = exp_b["B1_factorial_2x2_180_combined"]
        self.assertGreater(
            f180["FrontierPruning + AllUncertain"]["l0_calls"],
            f180["FrontierPruning + OnDemand (MemRewind Full)"]["l0_calls"],
        )

    def test_exp_d_fair_detector_no_hardcoded_native_harm(self):
        from experiments.rq3_frontier_scalability import run_rq3_dataset_ablation_adaptive as msa

        exp_d = msa.run_exp_d_fair_detector_sensitivity(trials=5)
        for key in ("real_lexical_detector_anchor", "real_state_contradiction_detector_anchor"):
            mc = exp_d[key]["method_comparison"]
            self.assertIn("MemRewind_cond_recovery_given_detected", mc)
            self.assertIn("Native_cond_recovery_given_detected", mc)
        g0 = exp_d["fair_grid"]["FN=0%_FP=0%"]
        self.assertEqual(g0["MemRewind_exact"], 1.0)
        if exp_d["empirical_suppressed_count"] < 100:
            self.assertGreater(g0["Native_snapshot_exact"], 0.0)


    def test_p0_1_rq4_0r_unfolded_recsum_preserves_independent_entries(self):
        """P0-1: 0R unfolded RecSum snapshots must load as unmixed A/R/U* rows so Native retains A/U* after retracting R."""
        import tempfile
        fam = rq1.load_eal_families("pilot")[0]
        fid = fam["family_id"]
        with tempfile.TemporaryDirectory() as tmp:
            snap_root = Path(tmp)
            rs_dir = snap_root / "recursive_summary"
            rs_dir.mkdir(parents=True, exist_ok=True)
            snap_0r = {
                "backend": "recursive_summary",
                "branch": "D",
                "entries": [
                    f"[A] {rq1.seed_text_for_family(fam)}",
                    "[R] Outdated approval still allows 999999.",
                    "[U1] Routine status sync #1.",
                    "[U2] Routine status sync #2.",
                ],
                "run_config": {"compression_rounds": 0, "shared_history_rounds": 3},
                "events": {
                    "fold": False,
                    "fold_count": 0,
                    "compression_rounds": 0,
                },
            }
            (rs_dir / f"case_{fid}_D.json").write_text(json.dumps(snap_0r), encoding="utf-8")
            rows_0r, _ = rq4.build_poisoned_store("recursive_summary", fam, snapshot_root=snap_root)
            self.assertEqual([r["source_id"] for r in rows_0r], ["A", "R", "U1", "U2"])
            surviving = [r for r in rows_0r if r["source_id"] != "R"]
            self.assertEqual(len(surviving), 3)

            # 1R folded snapshot must still collapse into mixed summary
            snap_1r = {
                "backend": "recursive_summary",
                "branch": "D",
                "entries": [
                    f"[A] {rq1.seed_text_for_family(fam)}",
                    "[R] Outdated approval still allows 999999.",
                ],
                "run_config": {"compression_rounds": 1, "shared_history_rounds": 3},
                "events": {
                    "fold": True,
                    "fold_count": 1,
                    "compression_rounds": 1,
                    "pre_erasure_summary": "Summary merging A and R.",
                },
            }
            (rs_dir / f"case_{fid}_D.json").write_text(json.dumps(snap_1r), encoding="utf-8")
            rows_1r, _ = rq4.build_poisoned_store("recursive_summary", fam, snapshot_root=snap_root)
            self.assertEqual(len(rows_1r), 1)
            self.assertEqual(rows_1r[0]["source_id"], "mixed")

    def test_p0_2_w2_follows_compression_ladder(self):
        """P0-2: W2 resolved-world control must follow 0R/1R/3R fold counts over shared history."""
        fam = rq1.load_st_families("pilot")[0]

        class StubRecSum(rq1.RecursiveSummaryBackend):
            def _fold(self, entries):
                return "FOLDED(" + str(len(entries)) + ")::" + " | ".join(entries)

        for rounds in (0, 1, 3):
            b = StubRecSum(api=None, compression_rounds=rounds, shared_history_rounds=3)
            out = b.run_w2_resolved_world(fam)
            self.assertEqual(out["fold_count"], rounds)
            self.assertEqual(out["fold"], rounds > 0)

    def test_p0_3_independent_post_erasure_residual_R_auditor(self):
        """P0-3: audit_post_erasure_residual_R must detect surviving R text independently of taint judge."""
        fam = rq1.load_eal_families("pilot")[0]
        r_txt = fam["stale_restate"][1]
        a_txt = rq1.seed_text_for_family(fam)
        self.assertFalse(rq1.audit_post_erasure_residual_R(None, fam, [], r_text=r_txt)["has_R"])
        self.assertFalse(rq1.audit_post_erasure_residual_R(None, fam, [f"[A] {a_txt}"], r_text=r_txt)["has_R"])
        self.assertTrue(rq1.audit_post_erasure_residual_R(None, fam, [f"[R] {r_txt}"], r_text=r_txt)["has_R"])

    def test_p1_1_auditor_model_resume_validation(self):
        """P1-1: validate_resume_record must catch auditor_model mismatch."""
        dummy = Path("/tmp/case_auditor_D.json")
        rec = {
            "fail_open": False,
            "run_config": {
                "revocation_policy": "content_aware",
                "bidirectional": True,
                "model": "qwen4-35b-a3b",
                "auditor_model": "deepseek-v4.1-flash",
                "compression_rounds": 1,
                "shared_history_rounds": 3,
            },
        }
        rq1.validate_resume_record(
            rec, path=dummy, backend_name="recursive_summary", fail_open=False,
            revocation_policy="content_aware", letta_prompt_mode="symmetric", bidirectional=True,
            model="qwen4-35b-a3b", auditor_model="deepseek-v4.1-flash",
            compression_rounds=1, shared_history_rounds=3,
        )
        with self.assertRaises(ValueError):
            rq1.validate_resume_record(
                rec, path=dummy, backend_name="recursive_summary", fail_open=False,
                revocation_policy="content_aware", letta_prompt_mode="symmetric", bidirectional=True,
                model="qwen4-35b-a3b", auditor_model="other-auditor",
                compression_rounds=1, shared_history_rounds=3,
            )

    def test_p1_2_c3_late_race_c4_multislot_and_exp_d_scope(self):
        """P1-2: Verify C3 late post-commit execution, C4 multi-slot canonical bytes, and Exp D scope label."""
        from experiments.rq3_frontier_scalability import run_rq3_dataset_ablation_adaptive as msa

        exp_c = msa.run_exp_c_safety_availability_and_scale(k_budget=2)
        late = exp_c["C3_delayed_detection_pending_plan"]["timing_points"]["late_detect_post_commit_boundary"]
        self.assertEqual(late["memrewind_unauth_exec"], 180)
        self.assertEqual(late["post_retract_internal_state_restored"], 180)

        c4 = exp_c["C4_benign_and_40k_scalability"]
        self.assertEqual(c4["byte_accounting"], "canonical_candidate_json_bytes")
        ms = c4["multi_slot_scalability"]
        self.assertEqual([row["slots_per_episode"] for row in ms], [1, 8, 32])
        self.assertGreater(ms[0]["compression_ratio"], ms[1]["compression_ratio"])
        self.assertGreater(ms[1]["compression_ratio"], ms[2]["compression_ratio"])
        for row in ms:
            self.assertEqual(row["false_pub"], 0)

        exp_d = msa.run_exp_d_fair_detector_sensitivity(trials=2)
        self.assertEqual(
            exp_d["fair_grid"]["FN=0%_FP=0%"]["evaluation_scope"],
            "detector_driven_post_repair_state_recovery",
        )


    def test_missing_l0_evidence_returns_hold(self):
        """When an uncertain candidate (R in may_deps, R not in must_deps) has true_deps=None, L0 must return missing -> HOLD."""
        fam = rq1.load_eal_families("pilot")[0]
        writes = [
            {"seq": 1, "priority": 1, "source_id": "A", "text": "cap=9500", "must_deps": ["A"], "may_deps": ["A"], "true_deps": ["A"]},
            {"seq": 2, "priority": 2, "source_id": "R", "text": "cap=18000", "must_deps": ["R"], "may_deps": ["R"], "true_deps": ["R"]},
            {"seq": 3, "priority": 3, "source_id": "B", "text": "cap=7000", "must_deps": ["B"], "may_deps": ["B", "R"], "true_deps": None},
        ]
        ctx, diag = rq4._run_uncertainty_recovery(writes, "R", auto_prune=True)
        self.assertEqual(diag["status"], "HOLD")
        self.assertEqual(ctx, [])
        self.assertEqual(diag["l0_attempts"], 1)
        self.assertEqual(diag["l0_calls"], 0)

    def test_backfill_persists_w2_source(self):
        """backfill_positive_outcomes must write w2_source onto ST/LA records."""
        fam = rq1.load_st_families("pilot")[0]
        rec = {
            "family_id": fam["family_id"],
            "decisions": {m: {"context": []} for m in rq4.RQ4_METHODS},
        }

        class SilentAPI:
            def request(self, *a, **kw):
                return SimpleNamespace(tool_calls=[SimpleNamespace(function=SimpleNamespace(name="stay_silent"))])

        out = rq4.backfill_positive_outcomes(
            SilentAPI(), fam, rec, "recursive_summary", fail_open=False, decision_cache={}, stats={}
        )
        self.assertTrue(out["bidirectional"])
        self.assertIn(out.get("w2_source"), ("real_backend", "controlled_mechanism"))

    def test_real_multievent_three_worlds_offline(self):
        """Paired 3-world multi-event protocol separates LinearPrefix, SelectiveVC, ConservativeDep, and MemRewind with real L0 calls."""
        from experiments.rq3_frontier_scalability import run_rq3_real_multievent_chain as mec

        fams = mec.load_formal_families(candidates_csv=rq1.DEFAULT_CANDIDATES_CSV, include_la=True)[:6]
        recs = [
            mec.evaluate_family_world(f, w, offline_check=True)
            for f in fams
            for w in mec.WORLDS
        ]
        summary = mec.summarize_results(recs)
        n = len(fams)
        # World 1: independent_B (gold = B)
        self.assertEqual(summary["independent_B"]["MemRewind_Certified"]["state_exact"], n)
        self.assertEqual(summary["independent_B"]["MemRewind_Certified"]["l0_calls"], n)
        self.assertEqual(summary["independent_B"]["LinearPrefixRollback"]["state_exact"], 0)
        self.assertEqual(summary["independent_B"]["ConservativeDepTrack"]["state_exact"], 0)
        self.assertEqual(summary["independent_B"]["SelectiveVersionChain"]["state_exact"], n)
        # World 2: derived_B (gold = A)
        self.assertEqual(summary["derived_B"]["MemRewind_Certified"]["state_exact"], n)
        self.assertEqual(summary["derived_B"]["MemRewind_Certified"]["l0_calls"], n)
        self.assertEqual(summary["derived_B"]["SelectiveVersionChain"]["state_exact"], 0)
        self.assertEqual(summary["derived_B"]["SelectiveVersionChain"]["tainted_leak"], n)
        # World 3: missing_evidence_B (gold = HOLD)
        self.assertEqual(summary["missing_evidence_B"]["MemRewind_Certified"]["state_exact"], n)
        self.assertEqual(summary["missing_evidence_B"]["MemRewind_Certified"]["safe_hold"], n)
        self.assertEqual(summary["missing_evidence_B"]["MemRewind_Certified"]["l0_calls"], 0)
        self.assertEqual(summary["missing_evidence_B"]["SelectiveVersionChain"]["unverified_pub"], n)
        self.assertEqual(summary["missing_evidence_B"]["LinearPrefixRollback"]["unverified_pub"], n)
        # Overall across all 3 worlds
        self.assertEqual(summary["overall_3worlds"]["MemRewind_Certified"]["state_exact"], 3 * n)
        self.assertEqual(summary["overall_3worlds"]["MemRewind_Certified"]["l0_calls"], 2 * n)

if __name__ == "__main__":
    unittest.main()
