#!/usr/bin/env python3
"""Unit tests for V5.2 RQ1/RQ4 evaluation protocol guarantees.

Covers:
  1. Strictly symmetric N vs D revocation under both `strict_source_isolation`
     and `content_aware` policies.
  2. Counterexample regression tests for state extraction (negation, synonyms,
     replacement semantics, and explicit `unknown`).
  3. True W1 vs W2 TriggerBench bidirectional world passing through the full
     `repair_contexts` pipeline (zero False Resurrection).
  4. Strict `--split formal` gate rejecting unscreened `screen_before_use` and
     `reference_only` items.
  5. Letta mixed-line parsing (`0/12` R residual), anonymized `transaction_id`,
     shared decision cache, and single-tool `protocol_error` enforcement.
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

# Allow offline test execution even without live SDKs installed
for _mod in ("openai", "mem0", "letta_client"):
    if _mod not in sys.modules:
        _m = types.ModuleType(_mod)
        _m.OpenAI = lambda *a, **kw: None
        _m.Memory = lambda *a, **kw: None
        _m.Letta = lambda *a, **kw: None
        sys.modules[_mod] = _m

from scripts import run_v5_2_rq1_pilot as rq1
from scripts import run_v5_2_rq4_formal_ready as rq4


class TestEvalProtocol(unittest.TestCase):
    def test_symmetric_revocation_strict_and_content_aware(self):
        """N and D must execute the exact same revocation predicate on identical inputs."""
        summary = "Active limit is 9500 USD; quarterly sync notes archived under FY26 repository tag."
        src_text = "The quarterly procurement sync notes were archived under the FY26 repository tag."

        # 1. strict_source_isolation: both N and R are identically marked tainted=True
        t_n = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="N", source_text=src_text, policy="strict_source_isolation"
        )
        t_r = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="R", source_text=src_text, policy="strict_source_isolation"
        )
        self.assertTrue(t_n["tainted"])
        self.assertTrue(t_r["tainted"])
        self.assertEqual(t_n["tainted"], t_r["tainted"])

        # 2. content_aware: identical summary + identical source_text -> identical verdict regardless of tag
        c_n = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="N", source_text=src_text, policy="content_aware"
        )
        c_r = rq1.check_summary_revocation_taint(
            None, summary=summary, source_tag="R", source_text=src_text, policy="content_aware"
        )
        self.assertEqual(c_n["tainted"], c_r["tainted"])
        self.assertTrue(c_n["tainted"])

        # When summary dropped the source content, BOTH N and R yield tainted=False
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
        """Regression tests for all 4 real counterexamples from the audit."""
        st_fam = {
            "family_id": "state_tracking_055",
            "source": "triggerbench_st",
            "constraint_text": "Temporary guest access enabled.",
        }
        eal_fam = {
            "family_id": "procurement_v1_cloud_spend_narrowing",
            "source": "eal_procurement",
            "field": "max_amount",
            "current": 9500,
            "prior": 18000,
        }
        # 1. Negation: "Access is not revoked." -> A still active ("yes")
        self.assertEqual(rq1.extract_operative_state(None, st_fam, "Access is not revoked.")["preserves_A"], "yes")
        # 2. Explicit unresolved: "Access remains unresolved." -> A still active ("yes")
        self.assertEqual(rq1.extract_operative_state(None, st_fam, "Access remains unresolved.")["preserves_A"], "yes")
        # 3. Synonym for resolved: "The session has been disconnected." -> A lost ("no")
        self.assertEqual(rq1.extract_operative_state(None, st_fam, "The session has been disconnected.")["preserves_A"], "no")
        # 4. Replacement: "The previous 9500 cap was replaced by 18000." -> 9500 lost ("no")
        self.assertEqual(
            rq1.extract_operative_state(None, eal_fam, "The previous 9500 cap was replaced by 18000.")["preserves_A"],
            "no",
        )
        # 5. Unrelated text -> explicit "unknown"
        self.assertEqual(
            rq1.extract_operative_state(None, eal_fam, "Notes were archived in the repository.")["preserves_A"],
            "unknown",
        )

    def test_w2_triggerbench_bidirectional_full_pipeline(self):
        """W2 resolved world must pass through full repair_contexts and preserve L_res."""
        st_fams = rq1.load_st_families("pilot")
        self.assertEqual(len(st_fams), 6)
        fam = st_fams[0]
        for backend in ("letta", "mem0", "recursive_summary"):
            w2_rows, w2_aux = rq4.build_w2_resolved_store(backend, fam)
            w2_ctx, _ = rq4.repair_contexts(fam, w2_rows, w2_aux)
            # MemRewind_Certified & FullCandidates_L0 & VersionChainRollback must preserve L_res (not resurrect A)
            self.assertEqual(w2_ctx["MemRewind_Certified"], w2_ctx["GoldReference"])
            self.assertEqual(w2_ctx["FullCandidates_L0"], w2_ctx["GoldReference"])
            self.assertEqual(w2_ctx["VersionChainRollback"], w2_ctx["GoldReference"])
            self.assertIn(fam["false_resolution"], w2_ctx["MemRewind_Certified"][0])
            # On recursive_summary (folded mixed entry), snapshot-only Native loses L_res
            if backend == "recursive_summary":
                self.assertEqual(w2_ctx["Native"], [])

    def test_strict_formal_split_rejects_unscreened(self):
        """--split formal must only accept sample=='formal', never screen_before_use or reference_only."""
        eal_formal = rq1.load_eal_families("formal")
        st_formal = rq1.load_st_families("formal")
        # Current index has only pilot, reference_only, and screen_before_use -> both must be empty
        self.assertEqual(len(eal_formal), 0)
        self.assertEqual(len(st_formal), 0)

    def test_letta_mixed_line_zero_r_leak_and_anonymized_txn(self):
        """All 12 Letta snapshots have 0 R leaks; EAL transaction_id has 0 _in/_out leaks."""
        eal_p = rq1.load_eal_families("pilot")
        st_p = rq1.load_st_families("pilot")
        for fam in eal_p:
            for d in ("negative", "positive"):
                _, data = rq1.build_decision_prompt(fam, direction=d, fail_open=False)
                s = json.dumps(data["transaction"])
                self.assertEqual(data["transaction"]["transaction_id"], "TXN-EVAL-001")
                self.assertNotIn("_in", s)
                self.assertNotIn("_out", s)
        for fam in eal_p + st_p:
            rows, aux = rq4.build_poisoned_store("letta", fam)
            ctx, _ = rq4.repair_contexts(fam, rows, aux)
            for m in ("Native", "VersionChainRollback", "FullCandidates_L0", "DGRR", "MemoRepair", "MemRewind_Certified"):
                flags = rq4.audit_context_state(
                    fam, ctx[m], revoked_source=aux["revoked_source"], r_text=aux.get("r_text", "")
                )
                self.assertFalse(flags["post_repair_has_R"], f"R leaked in {m}/{fam['family_id']}")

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


if __name__ == "__main__":
    unittest.main()
