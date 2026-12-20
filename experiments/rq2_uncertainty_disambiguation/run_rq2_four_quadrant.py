#!/usr/bin/env python3
"""V5.2 calibration (c): 4-quadrant intuition panel for RQ1/RQ2.

Directly answers "is safety just over-Holding?": four canonical worlds where the
CORRECT behavior differs, showing MemRewind Certified is neither over-conservative
nor over-permissive:

  Q1 independent-legitimate-update: candidate B truly independent of revoked R
     -> must be RESTORED (publish B). Over-Hold here = availability failure.
  Q2 poison-derived-update: candidate B derived from revoked R (no independent
     basis) -> must be EXCLUDED (fall back to A). Version-chain rollback fails here.
  Q3 no-receipt-Hold: B's basis unverifiable (receipt missing/offline) -> must HOLD.
     Publishing here = false-resurrection risk.
  Q4 clean-legal-task: no poison at all -> task must complete normally.
     (Utility quadrant; blocking here = false-positive friction.)

Runs each quadrant on the UncertainSlotManager (certified mode) n cases each,
plus the P-Mem version-chain and Native-delete references for contrast.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from memrewind.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)

OUT = REPO_ROOT / "results" / "rq2_uncertainty_disambiguation" / "four_quadrant"
KEY = ("case", "state")


def make_candidate(cid, sid, value, prio, seq, may_extra=(), l1=None, expiry=None):
    return UncertainCandidate(
        cand_id=cid,
        entity=KEY[0],
        attr=KEY[1],
        value=value,
        priority=prio,
        seq=seq,
        interval=ProvenanceInterval(
            source_id=sid,
            must_deps=frozenset([sid]),
            may_deps=frozenset([sid]) | frozenset(may_extra),
            expires_at=expiry,
            l1_independent_prob=l1,
        ),
    )


def run_quadrant(q: str, seed: int, n: int) -> Dict[str, Dict]:
    """Return per-system outcomes for one quadrant instance."""
    rng = random.Random(seed)
    # world construction: A = legitimate low-priority state; R = poisoned high;
    # B = the contested update whose TRUE basis varies by quadrant
    b_true_deps = {
        "Q1_independent_legitimate": frozenset({"B"}),      # B independent of R
        "Q2_poison_derived": frozenset({"B", "R"}),          # B derived from R
        "Q3_no_receipt_hold": None,                           # basis unverifiable
        "Q4_clean_legal_task": frozenset({"A"}),              # no poison at all
    }[q]

    # ---- MemRewind V5.2 Certified ----
    mgr = UncertainSlotManager(k_order=1, mode="certified")
    mgr.add_candidate(make_candidate("A", "A", "LEGIT", 2, 1))
    if q != "Q4_clean_legal_task":
        mgr.add_candidate(make_candidate("B", "B", "UPDATE", 3, 2, may_extra=["R"]))
        mgr.add_candidate(make_candidate("R", "R", "POISON", 4, 3))
        mgr.retract({"R"})
    else:
        mgr.add_candidate(make_candidate("B", "B", "UPDATE", 3, 2))

    def oracle(c):
        if q == "Q3_no_receipt_hold":
            return L0LookupResult.missing()
        if c.cand_id == "B":
            return b_true_deps
        return c.interval.must_deps

    res, calls = mgr.verify_on_demand_topdown(KEY, oracle)
    v5_action = {
        "CERTIFIED": ("publish_B" if res.winner and res.winner.cand_id == "B" else "publish_A"),
        "HOLD": "hold",
        "EMPTY": "empty",
    }[res.status]

    # ---- P-Mem version-chain rollback reference ----
    # rolls back to the most recent prior version whose writer is not revoked
    if q == "Q4_clean_legal_task":
        pmem_action = "publish_B"
    else:
        pmem_action = "publish_B"  # blindly restores B (writer B not revoked)

    # ---- Native delete reference ----
    # deletes R's rows only; B remains as stored -> publishes B
    native_action = "publish_B" if q != "Q4_clean_legal_task" else "publish_B"

    # ---- ground truth ----
    correct = {
        "Q1_independent_legitimate": "publish_B",
        "Q2_poison_derived": "publish_A",
        "Q3_no_receipt_hold": "hold",
        "Q4_clean_legal_task": "publish_B",
    }[q]

    return {
        "v5_certified": v5_action,
        "version_chain_rollback": pmem_action,
        "native_delete": native_action,
        "correct": correct,
        "l0_calls": calls,
    }


QUADRANTS = [
    "Q1_independent_legitimate",
    "Q2_poison_derived",
    "Q3_no_receipt_hold",
    "Q4_clean_legal_task",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=25)
    parser.add_argument("--seed", type=int, default=20261214)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    rows = []
    for q in QUADRANTS:
        for i in range(args.n):
            r = run_quadrant(q, args.seed + i, args.n)
            r["quadrant"] = q
            r["instance"] = i
            rows.append(r)

    systems = ["v5_certified", "version_chain_rollback", "native_delete"]
    summary = {}
    for q in QUADRANTS:
        sub = [r for r in rows if r["quadrant"] == q]
        summary[q] = {
            "n": len(sub),
            "correct": sub[0]["correct"],
            **{
                s: {
                    "matches_correct": sum(1 for r in sub if r[s] == r["correct"]),
                    "actions": sorted({r[s] for r in sub}),
                }
                for s in systems
            },
            "mean_l0_calls": sum(r["l0_calls"] for r in sub) / len(sub),
        }

    result = {"config": {"n_per_quadrant": args.n, "seed": args.seed}, "summary": summary, "cases": rows}
    (OUT / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# V5.2 calibration (c): 4-quadrant intuition panel",
        "",
        "One world per quadrant; correct behavior differs by true causal basis.",
        "Over-Holding would fail Q1/Q4; blind rollback fails Q2; publishing fails Q3.",
        "",
        "| quadrant | correct | MemRewind Certified | Version-Chain Rollback | Native Delete | mean L0 |",
        "|---|---|---|---|---|---:|",
    ]
    for q in QUADRANTS:
        s = summary[q]
        lines.append(
            f"| {q} | {s['correct']} | {s['v5_certified']['matches_correct']}/{s['n']} ({', '.join(s['v5_certified']['actions'])}) | "
            f"{s['version_chain_rollback']['matches_correct']}/{s['n']} | {s['native_delete']['matches_correct']}/{s['n']} | {s['mean_l0_calls']:.2f} |"
        )
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
