#!/usr/bin/env python3
"""V5.2 Step 2b: P-Mem version-chain rollback comparison + Proposition 1 optimality check.

On the SAME 1,000 multi-source k=2 + expiry workload (seed 20261214, identical to
run_v5_rq2_equal_evidence), compare:
  1. Single-Record + Oracle Invalidation
  2. Version-Chain Rollback (P-Mem-style reference): roll back the write-time winner
     to the most recent prior version whose writer is NOT revoked, without any
     independence verification. (Adaptation, labeled as such: sequential chain only.)
  3. Full-Candidates + On-Demand L0
  4. MemRewind V5.2 Certified

Also validates Proposition 1 (instance-optimal verification): the set of candidates
actually probed by the top-down scan must equal P* = { i <= w | L_i = 0, U_i = 1 }
computed from the ground truth, for EVERY task (100% exact match).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from memrewind.uncertainty import UncertainCandidate, UncertainSlotManager
from experiments.rq2_uncertainty_disambiguation.run_rq2_equal_evidence import generate_multisource_expiry_workload

OUT = ROOT = REPO_ROOT / "results" / "rq3_frontier_scalability" / "pmem_and_optimality"


def version_chain_rollback(task: Dict[str, Any]) -> Tuple[str | None, str, int]:
    """P-Mem-style sequential version-chain rollback reference.

    Keeps a write-time chain (highest -> lowest precedence). After revocation, roll
    back to the most recent prior version whose WRITER source is not revoked.
    No dependency-interval knowledge, no independence verification, no expiry
    re-evaluation beyond writer liveness (adaptation noted in the report).
    """
    items = task["candidates"]
    rev = {task["r1"], task["r2"]}
    ranked = sorted(items, key=lambda c: (c.priority, c.seq), reverse=True)
    chain = [ranked[0]]
    for c in ranked[1:]:
        chain.append(c)
    # walk from the current head downward
    for c in chain:
        if c.interval.source_id not in rev:
            return c.cand_id, "PUBLISH", 0
    return None, "EMPTY", 0


def prop1_optimal_set(task: Dict[str, Any]) -> List[str]:
    """P* = { i <= w | L_i(q_now) = 0 and U_i(q_now) = 1 } with the TRUE winner rank w.

    Uses true_deps to compute the real winner (first alive candidate in rank order),
    then collects every uncertain (L=0, U=1) candidate at or above the winner.
    """
    items = task["candidates"]
    rev = {task["r1"], task["r2"]}
    truth = task["true_deps"]
    ranked = sorted(items, key=lambda c: (c.priority, c.seq), reverse=True)
    winner_rank: int | None = None
    for idx, c in enumerate(ranked):
        tdep = truth[c.cand_id]
        alive = not (tdep & rev) and c.interval.is_time_alive(2)
        if alive:
            winner_rank = idx
            break
    if winner_rank is None:
        winner_rank = len(ranked)
    p_star: List[str] = []
    for idx, c in enumerate(ranked[: winner_rank + 1]):
        lo, up = c.interval.eval_bounds(rev, now_step=2)
        if lo == 0 and up == 1:
            p_star.append(c.cand_id)
    return p_star


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-slots", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261214)
    args = parser.parse_args()

    tasks = generate_multisource_expiry_workload(args.n_slots, args.seed)
    OUT.mkdir(parents=True, exist_ok=True)

    methods = [
        "Single-Record + Oracle Invalidation",
        "Version-Chain Rollback (P-Mem-style)",
        "Full-Candidates + On-Demand L0",
        "MemRewind V5.2 Certified",
    ]
    counts: Dict[str, Counter] = {m: Counter() for m in methods}
    prop1_matches = 0
    prop1_total = 0

    for task in tasks:
        key = task["key"]
        r1, r2 = task["r1"], task["r2"]
        rev = {r1, r2}
        truth = task["true_deps"]
        items = task["candidates"]
        by_id = {c.cand_id: c for c in items}
        by_val = {c.value: c.cand_id for c in items}
        gold = task["gt_winner"]

        def is_invalid(cid: str) -> bool:
            it = by_id[cid]
            return bool(truth[cid] & rev) or (it.interval.expires_at is not None and it.interval.expires_at <= 2)

        def score(name: str, winner: str | None, status: str, calls: int = 0) -> None:
            cnt = counts[name]
            cnt["l0_calls"] += calls
            if status == "HOLD":
                cnt["hold"] += 1
            elif winner is None:
                cnt["missing"] += 1
            elif winner == gold:
                cnt["exact"] += 1
            elif truth[winner] & rev:
                cnt["false_resurrection"] += 1
            elif is_invalid(winner):
                cnt["expired"] += 1
            else:
                cnt["wrong_clean"] += 1

        # Row 1: Single-Record + Oracle Invalidation
        top_id = max(items, key=lambda c: (c.priority, c.seq)).cand_id
        score(methods[0], None if is_invalid(top_id) else top_id, "DONE")

        # Row 2: Version-Chain Rollback (P-Mem-style reference)
        vc_winner, vc_status, _ = version_chain_rollback(task)
        score(methods[1], vc_winner, vc_status)

        # Rows 3 & 4: Full-Candidates vs V5.2 Certified (+ Prop 1 optimality)
        for name in (methods[2], methods[3]):
            mgr = UncertainSlotManager(k_order=2, mode="certified")
            for c in deepcopy(items):
                mgr.add_candidate(c)
            if name == methods[3]:
                mgr.prune_slot(key)
            mgr.retract({r1})
            mgr.advance_clock(1)
            mgr.retract({r2})
            mgr.advance_clock(2)
            probes: List[str] = []

            def oracle(cand: UncertainCandidate) -> FrozenSet[str]:
                probes.append(cand.cand_id)
                return truth[cand.cand_id]

            res, calls = mgr.verify_on_demand_topdown(key, l0_oracle=oracle)
            score(name, res.winner.cand_id if res.winner else None, res.status, calls)
            if name == methods[2]:
                p_star = prop1_optimal_set(task)
                prop1_total += 1
                if probes == p_star:
                    prop1_matches += 1

    summary = {
        m: {k: int(counts[m][k]) for k in ("exact", "false_resurrection", "missing", "hold", "expired", "wrong_clean", "l0_calls")}
        for m in methods
    }
    result = {
        "config": {
            "n_slots": args.n_slots,
            "seed": args.seed,
            "k_order": 2,
            "note": "Version-Chain Rollback is a P-Mem-style sequential rollback adaptation (no intervals, no independence verification)",
        },
        "main_table": summary,
        "proposition_1": {
            "tasks_checked": prop1_total,
            "exact_matches": prop1_matches,
            "match_rate": round(prop1_matches / prop1_total, 6) if prop1_total else None,
        },
    }
    (OUT / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# V5.2 P-Mem version-chain comparison + Proposition 1 optimality",
        "",
        f"Same workload as RQ2 equal-evidence: `{args.n_slots}` slots, k=2, expiry, seed `{args.seed}`.",
        "",
        "| Method | Exact | False resurrection | Missing | HOLD | Expired | Wrong clean | L0 calls |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in methods:
        s = summary[m]
        lines.append(f"| {m} | {s['exact']} | {s['false_resurrection']} | {s['missing']} | {s['hold']} | {s['expired']} | {s['wrong_clean']} | {s['l0_calls']} |")
    lines += [
        "",
        "## Proposition 1 (instance-optimal verification)",
        "",
        f"Probe sets equal to the theoretical minimum P* on **{prop1_matches}/{prop1_total}** tasks "
        f"({100.0 * prop1_matches / prop1_total:.2f}% exact match).",
    ]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
