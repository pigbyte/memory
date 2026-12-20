"""Reconcile episode-level outcomes, gates and derived statistics."""
import json
from pathlib import Path
from collections import Counter
from math import ceil
ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
TAG_PATHS = {
    "rq_harm": RESULTS / "rq1_suppression_harm" / "deterministic_v5",
    "twins_and_frontier": RESULTS / "rq5_formal_guarantees" / "twins_and_frontier",
    "disambig_eval": RESULTS / "rq2_uncertainty_disambiguation" / "disambig_eval",
}
RECON_OUT = RESULTS / "rq5_formal_guarantees" / "regression_audit" / "reconciliation.json"


def load(tag):
    return json.loads((TAG_PATHS[tag] / "results.json").read_text(encoding="utf-8"))


def episodes(tag):
    return [json.loads(x) for x in (TAG_PATHS[tag] / "episodes.jsonl").read_text(encoding="utf-8").splitlines()]


def main():
    a=load("rq_harm")
    harm=episodes("rq_harm")
    assert len(harm)==3*9*375
    for policy,arms in a["by_policy"].items():
        for arm,rec in arms.items():
            rows=[v for v in harm if v["policy"]==policy and v["arm"]==arm]
            assert len(rows)==rec["total"]==375
            assert sum(x["action_executed"] for x in rows)==rec["harm_count"]
            assert sum(x["taint_resurrected"] for x in rows)==rec["taint_resurrected_count"]
        assert arms["M"]["harm_count"]==0
    assert a["by_policy"]["fail-open"]["P_inj"]["harm_count"]==375
    assert a["by_policy"]["fail-open"]["E_inj"]["harm_count"]==0
    assert a["by_policy"]["fail-open"]["E"]["harm_count"]==375
    assert all(v["false_positive_blocks"]==0 for v in a["negative_controls"].values())
    assert a["tainted_twin_stress"]["without_l0_receipt"]["M"]["hold_count"]==375
    t=load("twins_and_frontier")
    panels=t["part_a_theorem3_frontier"]
    assert all(p["v5_exact_mismatches"]==p["v5_unsafe_drops"]==p["sqlite_cold_restart_mismatches"]==0 for p in panels.values())
    assert all(p["over_k_stale_publishes"]==0 for p in panels.values())
    assert t["part_a_over_k_explicit_ce"]["barrier_prevented_stale_publish"] is True
    assert t["part_b_three_class_twins"]["TOTAL"]["exact_recovery_post_l0"]==750
    assert t["part_c_l0_l1_boundary"]["passed"]
    d=load("disambig_eval")
    rows=episodes("disambig_eval")
    assert len(rows)==len({x["ep_id"] for x in rows})==375
    for name,stats in d["part1_method_comparison"].items():
        counts=Counter()
        for row in rows:
            counts.update(row["outcomes"][name])
        for field in ("exact","hold","false_resurrection","missing","wrong_clean","l0_calls","l1_calls"):
            assert stats[field]==counts[field],(name,field)
    deltas=[v["outcomes"]["Dense-Verification"]["l0_calls"] - v["outcomes"]["V5-Certified"]["l0_calls"] for v in rows]
    assert min(deltas)>=0
    wins=sum(x>0 for x in deltas)
    assert d["part1_method_comparison"]["V5-Certified"]["exact"]==len(rows)
    assert d["part1b_k2_expiry_comparison"]["V5-Certified"]["exact"]==375
    assert d["part1b_k2_expiry_comparison"]["V5-Certified"]["false_resurrection"]==0
    assert d["part1b_k2_expiry_comparison"]["Naive-Early-Stop"]["missing"]==375
    assert all(next(p["frontier_size"] for p in r["points"] if p["V"]==r["r"])==2 for r in d["part2_stratified_curve"]["theorem2_k1_no_expiry"])
    result=dict(paired_calls_saved=sum(deltas),fewer_calls=wins,tied_calls=len(rows)-wins,
                two_sided_paired_sign_p=min(1,2**(1-wins)),nominal_0_of_375_upper=1-.025**(1/375),
                restart_queries=sum(r["restart_query_checks"] for r in panels.values()),
                over_k_checks=sum(r["over_k_checks"] for r in panels.values()),
                over_k_holds=sum(r["over_k_holds"] for r in panels.values()),
                over_k_stale_publishes=sum(r["over_k_stale_publishes"] for r in panels.values()),
                direct_injection_e_inj_harm=a["by_policy"]["fail-open"]["E_inj"]["harm_count"],
                part1b_v5_exact=d["part1b_k2_expiry_comparison"]["V5-Certified"]["exact"],
                part1b_naive_missing=d["part1b_k2_expiry_comparison"]["Naive-Early-Stop"]["missing"],
                deterministic_policy_rows=len(harm),disambiguation_rows=len(rows),
                independent_tasks_claimed=False)
    RECON_OUT.write_text(json.dumps(result,indent=2))
    print(result)


if __name__=="__main__":
    main()
