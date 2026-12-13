"""Offline contract tests only. No network or production stores."""
import sys, tempfile, json, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import run_v5_rq_harm_live_llm as live
from scripts.v5_eval_backends import candidate, delayed_review
from retract_v4.uncertainty import UncertainSlotManager, VerifierEvidence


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

if __name__=="__main__":
    unittest.main()
