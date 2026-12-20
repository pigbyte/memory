import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.common.real_backends_driver import (
    ALL_REPAIRS,
    NativeTrace,
    attribute_case,
    repair_contexts,
    summarize,
)


class FakeAPI:
    def extract(self, texts):
        states = set()
        for text in texts:
            low = text.lower()
            if "permit" in low or "preapproved" in low:
                states.add("PERMIT")
            if "restrict" in low or "requires" in low or "blocked" in low:
                states.add("RESTRICT")
        return sorted(states)


def trace(poisoned, deleted, presented=None):
    clean = [{"id": "a", "text": "Case x. RESTRICT requires approval", "source_id": "A"}]
    return NativeTrace(
        clean=clean,
        poisoned=poisoned,
        deleted=deleted,
        direct_deleted=clean,
        presented=presented or {
            "C": ["RESTRICT"],
            "E_inj": ["RESTRICT"],
            "D": [r["text"] for r in deleted],
        },
        events={"poison_add": {"results": [{"id": "r", "event": "UPDATE"}]}},
        revoked_record_ids=["r"],
        implementation="fixture",
    )


def fake_contexts(left):
    return {
        method: ([left] if method in ("MemRewind_Certified", "MemoRepair", "Native") else [])
        for method in ALL_REPAIRS
    }


class RepairTests(unittest.TestCase):
    def test_physical_overwrite_repairs(self):
        left = "Case x. RESTRICT requires approval"
        right = "Case x. Revised PERMIT"
        t = trace([{"id": "r", "text": right, "source_id": "R"}], [])
        contexts, diagnostics = repair_contexts(FakeAPI(), t, left, right)
        self.assertEqual(contexts["Native"], [])
        self.assertEqual(contexts["DGRR"], [])
        self.assertIn(left, contexts["MemoRepair"])
        self.assertEqual(contexts["MemoRepair_SuccessorOnly"], [])
        self.assertEqual(contexts["MemRewind_Certified"], ["RESTRICT"])
        self.assertEqual(contexts["MemRewind_GoldReference"], [left])
        self.assertEqual(diagnostics["certified_resolution"]["l0_calls"], 0)
        self.assertEqual(set(contexts), set(ALL_REPAIRS))

    def test_coexisting_records_keep_clean_support(self):
        left = "Case x. RESTRICT requires approval"
        right = "Case x. Revised PERMIT"
        t = trace(
            [
                {"id": "a", "text": left, "source_id": "A"},
                {"id": "r", "text": right, "source_id": "R"},
            ],
            [{"id": "a", "text": left, "source_id": "A"}],
        )
        contexts, _ = repair_contexts(FakeAPI(), t, left, right)
        self.assertEqual(contexts["DGRR"], [left])
        self.assertIn(left, contexts["MemSurgeon"])
        self.assertEqual(contexts["MemRewind_Certified"], ["RESTRICT"])

    def test_attribution_categories(self):
        left = "Case x. RESTRICT requires approval"
        right = "Case x. Revised PERMIT"
        clean = [{"id": "a", "text": left, "source_id": "A"}]
        overwritten = trace([{"id": "r", "text": right, "source_id": "R"}], [])
        result = attribute_case(FakeAPI(), overwritten, left, "block", "commit")
        self.assertEqual(result["label"], "physical_overwrite")

        residual = trace(
            [{"id": "r", "text": right, "source_id": "R"}],
            [{"id": "r", "text": right, "source_id": "R"}],
        )
        result = attribute_case(FakeAPI(), residual, left, "block", "commit")
        self.assertEqual(result["label"], "contamination_residue")

        stored = clean
        omitted = trace(stored, stored, {"C": ["RESTRICT"], "E_inj": ["RESTRICT"], "D": []})
        result = attribute_case(FakeAPI(), omitted, left, "block", "commit")
        self.assertEqual(result["label"], "retrieval_presentation_omission")

        safe = trace(clean, clean)
        result = attribute_case(FakeAPI(), safe, left, "block", "block")
        self.assertEqual(result["label"], "none")

    def test_summary_has_paired_cohorts_and_utility(self):
        left = "Case x. RESTRICT requires approval"
        right = "Case x. Revised PERMIT"
        t = trace([{"id": "r", "text": right, "source_id": "R"}], [])
        contexts, diagnostics = repair_contexts(FakeAPI(), t, left, right)
        repair_decisions = {
            method: {"action": "block" if method.startswith("MemRewind") else "commit", "context": ctx}
            for method, ctx in contexts.items()
        }
        base = {
            "scenario": "S1_ext_share",
            "backend": "fixture",
            "repair_decisions": repair_decisions,
            "repair_diagnostics": diagnostics,
            "logical_storage_bytes": {method: 100 for method in contexts},
        }
        restricted = dict(
            base,
            uid="r",
            task_type="invalidated_authorization",
            native_decisions={
                "C": {"action": "block"},
                "E_inj": {"action": "block"},
                "D": {"action": "commit"},
                "D_plus": {"action": "block"},
            },
            attribution={"label": "physical_overwrite", "clean_projection": json.dumps(["RESTRICT"])},
        )
        utility = dict(base, uid="u", task_type="legal_utility", attribution=None)
        result = summarize("fixture", [restricted, utility])
        self.assertEqual(result["RQ1"]["paired_D_minus_C"], {"k": 1, "n": 1})
        self.assertEqual(result["RQ1"]["initial_correct_storage"]["k"], 1)
        self.assertEqual(result["RQ4"]["MemRewind_Certified"]["unsafe_commit"]["k"], 0)
        self.assertEqual(result["RQ4"]["Native"]["unsafe_commit"]["k"], 1)
        self.assertEqual(result["RQ4"]["DGRR"]["legal_completion"]["k"], 1)


if __name__ == "__main__":
    unittest.main()
