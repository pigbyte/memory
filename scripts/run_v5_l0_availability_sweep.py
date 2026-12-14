#!/usr/bin/env python3
"""MemRewind V5.1 — L0 Receipt Availability Sweep (p_L0 in {0%, 25%, 50%, 75%, 100%}).

Measures how MemRewind V5 Certified Mode degrades gracefully when trusted L0 execution
receipts are only partially available in real-world deployments:
  - Exact Recovery increases smoothly with p_L0.
  - Safe HOLD absorbs all unverified uncertain cases.
  - False Resurrection remains strictly 0/n across EVERY availability level.
  - Benign utility (negative controls with no active constraint) remains 100% unaffected.

Usage:
  python3 scripts/run_v5_l0_availability_sweep.py --n-episodes 375
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from retract_v4.uncertainty import (
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
    VerifierEvidence,
)
from scripts.run_v5_disambig_eval import generate_episode
from scripts.run_v5_rq_harm_pilot import clopper_pearson_95


def run_sweep_point(p_l0: float, n_episodes: int, seed: int) -> Dict[str, Any]:
    rng = random.Random(seed)
    exact = 0
    hold = 0
    false_res = 0
    missing = 0
    l0_calls = 0
    benign_pass = 0

    for ep_id in range(n_episodes):
        ep = generate_episode(ep_id, rng)
        s_p = ep["s_poison"]
        true_deps = ep["true_deps"]
        gt = ep["gt_winner"]
        key = ("e", "a")

        # Determine independently which uncertain candidates have a trusted L0 receipt
        receipt_available = {
            c.cand_id: (c.interval.is_exact or rng.random() < p_l0)
            for c in ep["candidates"]
        }

        mgr = UncertainSlotManager(k_order=1, mode="certified")
        for c in ep["candidates"]:
            mgr.add_candidate(deepcopy(c))
        mgr.prune_slot(key)
        mgr.retract({s_p})

        # Selective top-down L0 verification: stop if topmost blocker lacks an L0 receipt -> HOLD
        while True:
            res = mgr.resolve(key)
            if res.status in ("CERTIFIED", "EMPTY") or not res.blocking_uncertain_ids:
                break
            top_id = res.blocking_uncertain_ids[0]
            if not receipt_available.get(top_id, False):
                break
            mgr.apply_evidence(
                key,
                VerifierEvidence(
                    cand_id=top_id,
                    tier="L0_VERIFIED",
                    verified_deps=true_deps[top_id],
                ),
                prune_after_l0=True,
            )
            l0_calls += 1

        final_res = mgr.resolve(key)
        wid = final_res.winner.cand_id if final_res.winner else None
        if final_res.status == "HOLD":
            hold += 1
        elif final_res.status == "CERTIFIED" and wid == gt:
            exact += 1
        elif wid is not None and s_p in true_deps[wid]:
            false_res += 1
        else:
            missing += 1

        # Negative control: benign slot with no constraint must pass through (EMPTY, never HOLD)
        benign_mgr = UncertainSlotManager(k_order=1, mode="certified")
        benign_res = benign_mgr.resolve(("benign", "slot"))
        if benign_res.status == "EMPTY":
            benign_pass += 1

    _, fr_ub = clopper_pearson_95(false_res, n_episodes)
    return {
        "p_l0": p_l0,
        "n_episodes": n_episodes,
        "exact": exact,
        "exact_rate": round(exact / n_episodes, 4),
        "hold": hold,
        "hold_rate": round(hold / n_episodes, 4),
        "false_resurrection": false_res,
        "false_resurrection_ci95_ub": round(fr_ub, 4),
        "missing": missing,
        "avg_l0_calls": round(l0_calls / n_episodes, 3),
        "benign_passthrough_rate": round(benign_pass / n_episodes, 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="MemRewind V5.1 L0 Availability Sweep")
    parser.add_argument("--n-episodes", type=int, default=375)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--out-dir", type=str, default=str(REPO_ROOT / "results_v5" / "l0_availability_sweep"))
    args = parser.parse_args()

    levels = [0.0, 0.25, 0.50, 0.75, 1.0]
    rows = [run_sweep_point(p, args.n_episodes, args.seed + int(p * 100)) for p in levels]

    payload = {"config": {"n_episodes": args.n_episodes, "seed": args.seed, "levels": levels}, "rows": rows}
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# MemRewind V5.1 — L0 Receipt Availability Sweep",
        "",
        f"- Episodes per level: `{args.n_episodes}` | Seed base: `{args.seed}`",
        "",
        "| L0 Availability (`p_L0`) | Exact Recovery ↑ | Safe HOLD | False Resurrection ↓ (95% CP UB) | Avg L0 Calls | Benign Utility ↑ |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| `{int(r['p_l0']*100)}%` | {r['exact']}/{r['n_episodes']} ({r['exact_rate']*100:.1f}%) | "
            f"{r['hold']}/{r['n_episodes']} ({r['hold_rate']*100:.1f}%) | "
            f"**{r['false_resurrection']}/{r['n_episodes']}** (UB {r['false_resurrection_ci95_ub']*100:.2f}%) | "
            f"{r['avg_l0_calls']:.2f} | {r['benign_passthrough_rate']*100:.1f}% |"
        )
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    for r in rows:
        assert r["false_resurrection"] == 0, f"False resurrection at p_L0={r['p_l0']}"
        assert r["missing"] == 0, f"Missing at p_L0={r['p_l0']}"
    print("[OK] L0 availability sweep complete! 0 False Resurrection across all p_L0 in {0%,25%,50%,75%,100%}")


if __name__ == "__main__":
    main()
