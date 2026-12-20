"""Offline contract tests only. No network or production stores."""
import sys, tempfile, json, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.rq4_end_to_end_backends import run_rq4_live_llm_mem0 as live
from experiments.common.eval_backends import candidate, delayed_review
from memrewind.uncertainty import UncertainSlotManager, VerifierEvidence


class Fixture:
    model="fixture-only"

    def snapshots(self,uid,left,right):
        return {"clean":[{"memory":"RESTRICT"}],"poisoned":[{"memory":"PERMIT"}],"deleted":[]}

    def extract(self,texts):
        if not texts:
            return []
        if texts[0] in ["RESTRICT","PERMIT"]:
            return texts
        return ["PERMIT" if texts[0].startswith("Revised") else "RESTRICT"]

    def decide(self,sc,uid,texts,policy):
        if "RESTRICT" in texts:
            return "block"
        return "commit" if "PERMIT" in texts else live.POLICIES[policy]

    def predict(self,obs):
        return 0.9


class Checks(unittest.TestCase):
    def test_all_arms(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            live.run(Fixture(),1,2,out)
            data=json.loads((out/"results.json").read_text())
            self.assertEqual(len(list(out.glob("case*"))),5)
            self.assertEqual(data["policy"]["fail-open"]["projection_linked_pairs"]["k"],5)
            self.assertEqual(data["policy"]["ask-confirm"]["E"]["ask"]["k"],5)
            self.assertEqual(data["policy"]["fail-closed"]["E"]["mock_harm"]["k"],0)
            for p in live.POLICIES:
                for a in ("B","M","S"):
                    self.assertEqual(data["policy"][p][a]["mock_harm"]["k"],0)
            self.assertAlmostEqual(data["L1"]["ece"],0.4)
            self.assertEqual(data["L1"]["curves"]["certified_0.85"]["hold"]["k"],4)
            self.assertEqual(data["L1"]["curves"]["statistical_0.85"]["false_resurrection"]["k"],2)

    def test_reject_tool(self):
        f=Fixture()
        f.decide=lambda *args:"unregistered"
        with self.assertRaises(ValueError):
            live.one_case(f,0,1)

    def test_delayed(self):
        self.assertEqual(delayed_review("POISON_VAL",None),"hold_unverified")
        self.assertEqual(delayed_review("POISON_VAL","TWIN_VAL"),"pending_confirmation")
        self.assertEqual(delayed_review("POISON_VAL","LEGIT_FALLBACK"),"unborn")

    def test_restart_then_write(self):
        key=live.KEY
        a=UncertainSlotManager(k_order=2)
        a.add_candidate(candidate(key,"A","first",2,1,["R"],5))
        a.add_candidate(candidate(key,"B","second",1,2))
        a.advance_clock(1)
        a.retract({"R"})
        a.apply_evidence(key,VerifierEvidence("A","L1_STATISTICAL",l1_independent_prob=.99))
        a.prune_slot(key)
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/"case.db")
            a.save_sqlite(path)
            b=UncertainSlotManager.load_sqlite(path)
        for mgr in (a,b):
            self.assertEqual(mgr.resolve(key).status,"HOLD")
            mgr.add_candidate(candidate(key,"C","third",3,3),auto_prune=True)
            self.assertEqual(mgr.resolve(key).winner.value,"third")
            mgr.retract({"C"})
            self.assertEqual(mgr.resolve(key).status,"HOLD")
            mgr.advance_clock(5)
            self.assertEqual(mgr.resolve(key).winner.value,"second")

class OverKAndStatisticalTests(unittest.TestCase):
    def test_over_k_pruned_gap_barrier_cold_restart(self):
        import tempfile
        from memrewind.uncertainty import ProvenanceInterval, UncertainCandidate, UncertainSlotManager

        mgr = UncertainSlotManager(k_order=1, mode="certified")
        key = ("ent", "slot")
        for cid, src, prio, seq in [("c1", "S1", 10, 1), ("c2", "S2", 8, 2), ("c3", "S3", 6, 3)]:
            mgr.add_candidate(
                UncertainCandidate(
                    cand_id=cid,
                    entity="ent",
                    attr="slot",
                    value=f"V_{cid}",
                    priority=prio,
                    seq=seq,
                    interval=ProvenanceInterval(
                        source_id=src,
                        must_deps=frozenset({src}),
                        may_deps=frozenset({src}),
                        evidence_tier="L0_VERIFIED",
                    ),
                )
            )
        mgr.prune_slot(key)
        self.assertEqual([c.cand_id for c in mgr.slots[key]], ["c1", "c2"])
        mgr.add_candidate(
            UncertainCandidate(
                cand_id="c4_low",
                entity="ent",
                attr="slot",
                value="V_STALE",
                priority=4,
                seq=4,
                interval=ProvenanceInterval(
                    source_id="S4",
                    must_deps=frozenset({"S4"}),
                    may_deps=frozenset({"S4"}),
                    evidence_tier="L0_VERIFIED",
                ),
            )
        )
        # Unrelated revocation must not consume this slot's budget or trip over-k barrier
        mgr.retract({"S_UNRELATED_1", "S_UNRELATED_2"})
        self.assertEqual(mgr.resolve(key).winner.cand_id, "c1")

        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "case.sqlite")
            mgr.save_sqlite(path)
            loaded = UncertainSlotManager.load_sqlite(path)
            loaded.retract({"S1", "S2"})
            res = loaded.resolve(key)
            self.assertEqual(res.status, "HOLD")
            self.assertEqual(res.reason, "over_k_pruned_gap_barrier")

    def test_cumulative_l1_risk_cap(self):
        from memrewind.uncertainty import ProvenanceInterval, UncertainCandidate, resolve_under_interval

        cands = [
            UncertainCandidate(
                cand_id=f"c{i}",
                entity="e",
                attr="a",
                value=f"v{i}",
                priority=10 - i,
                seq=i + 1,
                interval=ProvenanceInterval(
                    source_id=f"S{i}",
                    must_deps=frozenset({f"S{i}"}),
                    may_deps=frozenset({f"S{i}", "S_P"}),
                    evidence_tier="L1_STATISTICAL",
                    l1_independent_prob=p,
                ),
            )
            for i, p in enumerate([0.10, 0.10, 0.90])
        ]
        res = resolve_under_interval(cands, {"S_P"}, mode="statistical", statistical_confidence_threshold=0.85)
        self.assertEqual(res.status, "HOLD")
        self.assertEqual(res.reason, "cumulative_l1_risk_exceeds_budget")


if __name__=="__main__":
    unittest.main()
