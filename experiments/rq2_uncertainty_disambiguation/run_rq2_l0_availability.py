#!/usr/bin/env python3
"""MemRewind V5.1 — Nested-Mask L0 Receipt Availability Sweep.

Fixes both statistical methodology issues:
  1. Uses the EXACT same fixed task pool (n=375, task_seed=20261213) across all availability
     levels with monotone nested receipt masks (mask_seed=20261214), so curves are paired and
     strictly monotone.
  2. Reports exact theoretical expected recovery sum_d (n_d / n) * p^d alongside empirical
     recovery, total L0 attempts vs. successful receipts, conditional false resurrection given
     published outputs, and accurately labels empty-slot checks as Empty-Slot Negative Control.

Usage:
  python3 scripts/run_v5_l0_availability_sweep.py --n-episodes 375
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from memrewind.uncertainty import UncertainSlotManager, VerifierEvidence
from experiments.rq2_uncertainty_disambiguation.run_rq2_disambig_eval import generate_episode
from experiments.rq1_suppression_harm.run_rq1_deterministic_pilot import clopper_pearson_95


def main() -> None:
    parser = argparse.ArgumentParser(description="MemRewind V5.1 Nested-Mask L0 Availability Sweep")
    parser.add_argument("--n-episodes", type=int, default=375)
    parser.add_argument("--task-seed", type=int, default=20261213)
    parser.add_argument("--mask-seed", type=int, default=20261214)
    parser.add_argument("--out-dir", type=str, default=str(REPO_ROOT / "results_v5" / "l0_availability_sweep"))
    args = parser.parse_args()

    # 1. Fixed task pool shared across ALL availability levels
    task_rng = random.Random(args.task_seed)
    episodes = [generate_episode(i, task_rng) for i in range(args.n_episodes)]

    # 2. Pre-assign uniform u in [0, 1) per (ep_id, cand_id) for monotone nested receipt masks
    mask_rng = random.Random(args.mask_seed)
    receipt_u: List[Dict[str, float]] = [
        {c.cand_id: mask_rng.random() for c in ep["candidates"]}
        for ep in episodes
    ]

    # 3. Compute exact required L0 depth d_i per task (at p=1.0) for theoretical curve E[rec] = sum (n_d/N) p^d
    depth_hist: Counter = Counter()
    for ep in episodes:
        mgr = UncertainSlotManager(k_order=1, mode="certified")
        key = ("e", "a")
        for c in ep["candidates"]:
            mgr.add_candidate(deepcopy(c))
        mgr.prune_slot(key)
        mgr.retract({ep["s_poison"]})
        _, d = mgr.verify_on_demand_topdown(key, l0_oracle=lambda c, td=ep["true_deps"]: td[c.cand_id])
        depth_hist[d] += 1

    levels = [0.0, 0.25, 0.50, 0.75, 0.90, 0.95, 0.975, 1.0]
    rows: List[Dict[str, Any]] = []

    for p_l0 in levels:
        exact = hold = false_res = missing = wrong_clean = 0
        l0_attempts = l0_successes = l0_failures = 0
        empty_slot_neg_ctrl_pass = 0

        for ep, u_map in zip(episodes, receipt_u):
            s_p = ep["s_poison"]
            true_deps = ep["true_deps"]
            gt = ep["gt_winner"]
            key = ("e", "a")

            mgr = UncertainSlotManager(k_order=1, mode="certified")
            for c in ep["candidates"]:
                mgr.add_candidate(deepcopy(c))
            mgr.prune_slot(key)
            mgr.retract({s_p})

            while True:
                res = mgr.resolve(key)
                if res.status in ("CERTIFIED", "EMPTY") or not res.blocking_uncertain_ids:
                    break
                top_id = res.blocking_uncertain_ids[0]
                l0_attempts += 1
                if u_map[top_id] < p_l0:
                    l0_successes += 1
                    mgr.apply_evidence(
                        key,
                        VerifierEvidence(
                            cand_id=top_id,
                            tier="L0_VERIFIED",
                            verified_deps=true_deps[top_id],
                        ),
                        prune_after_l0=True,
                    )
                else:
                    l0_failures += 1
                    break

            final_res = mgr.resolve(key)
            wid = final_res.winner.cand_id if final_res.winner else None
            if final_res.status == "HOLD":
                hold += 1
            elif wid is None:
                missing += 1
            elif wid == gt:
                exact += 1
            elif s_p in true_deps[wid]:
                false_res += 1
            else:
                wrong_clean += 1

            # Empty-slot negative control (separate from real benign-utility evaluation)
            empty_mgr = UncertainSlotManager(k_order=1, mode="certified")
            if empty_mgr.resolve(("empty", "slot")).status == "EMPTY":
                empty_slot_neg_ctrl_pass += 1

        published = args.n_episodes - hold - missing
        theo_expected = sum(cnt * (p_l0 ** d) for d, cnt in depth_hist.items()) / args.n_episodes
        fr_cond_ub = clopper_pearson_95(false_res, published)[1] if published > 0 else None

        rows.append(
            {
                "p_l0": p_l0,
                "n_episodes": args.n_episodes,
                "exact": exact,
                "exact_rate": round(exact / args.n_episodes, 4),
                "theoretical_expected_rate": round(theo_expected, 4),
                "hold": hold,
                "published": published,
                "false_resurrection": false_res,
                "false_resurrection_given_published_ci95_ub": (
                    round(fr_cond_ub, 4) if fr_cond_ub is not None else None
                ),
                "l0_successes": l0_successes,
                "l0_failures": l0_failures,
                "l0_attempts": l0_attempts,
                "empty_slot_neg_ctrl_pass": empty_slot_neg_ctrl_pass,
            }
        )

    payload = {
        "config": {
            "n_episodes": args.n_episodes,
            "task_seed": args.task_seed,
            "mask_seed": args.mask_seed,
            "nested_receipt_masks": True,
            "depth_distribution": {str(k): int(v) for k, v in sorted(depth_hist.items())},
        },
        "rows": rows,
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# MemRewind V5.1 — Nested-Mask L0 Receipt Availability Sweep",
        "",
        f"- Shared fixed pool: `{args.n_episodes}` tasks (`task_seed={args.task_seed}`, `mask_seed={args.mask_seed}`, nested masks)",
        f"- Required L0 depth distribution: `{dict(sorted(depth_hist.items()))}`",
        "",
        "| Single-Receipt `p_L0` | Exact Recovery ↑ | Theoretical `E[p^d]` | Safe HOLD | L0 Success / Attempts | FR Given Published ↓ | Empty-Slot Neg. Ctrl |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        pct = f"{r['p_l0']*100:.1f}".rstrip("0").rstrip(".") + "%"
        fr_str = (
            f"**{r['false_resurrection']}/{r['published']}** (UB {r['false_resurrection_given_published_ci95_ub']*100:.2f}%)"
            if r["published"] > 0
            else "N/A (0 published)"
        )
        lines.append(
            f"| `{pct}` | {r['exact']}/{r['n_episodes']} ({r['exact_rate']*100:.1f}%) | "
            f"{r['theoretical_expected_rate']*100:.1f}% | {r['hold']} | "
            f"{r['l0_successes']} / {r['l0_attempts']} | {fr_str} | "
            f"{r['empty_slot_neg_ctrl_pass']}/{r['n_episodes']} |"
        )
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    for r in rows:
        assert r["false_resurrection"] == 0
    print(f"[OK] Nested-mask L0 sweep complete! Depth dist={dict(sorted(depth_hist.items()))}, 0 FR across all 8 levels.")


if __name__ == "__main__":
    main()
