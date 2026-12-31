#!/usr/bin/env python3
"""
RQ6 — why the engine paused: breakdown of the 20,000 over-budget probes.

Re-runs the frozen Part-A frontier check (`run_rq5_twins_and_frontier.run_part_a_frontier_check`,
n_pools=500 per panel, seed 20261213) with two read-only audits:

  1. every Theorem-3 frontier computed by explicit query enumeration is compared with the
     bounded hitting-set characterisation on the same pool (must be identical);
  2. every slot resolution under an over-budget revocation (|R| = k+1) is classified by its
     terminal status and reason, so the 10,476 HOLDs are attributed to
     `over_k_pruned_gap_barrier` (rank watermark) versus
     `uncertain_top_candidate_requires_l0_verification` (first uncertain candidate).

No network, no repository writes other than its own out-dir. Deterministic.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import random
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.rq5_formal_guarantees import run_rq5_twins_and_frontier as experiment  # noqa: E402
from memrewind.uncertainty import UncertainSlotManager, compute_interval_dominance_frontier_hitting_set  # noqa: E402

BARRIER = "over_k_pruned_gap_barrier"
UNCERTAIN = "uncertain_top_candidate_requires_l0_verification"


@contextlib.contextmanager
def _closed_tempfile(suffix="", **_):
    """A named temp file that is closed before use (Windows lets SQLite open it)."""
    folder = tempfile.mkdtemp(prefix="mrw_rq6_")
    try:
        yield SimpleNamespace(name=str(Path(folder) / f"audit{suffix}"))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def audit(n_pools: int, seed: int) -> dict:
    per_panel: dict = {}
    frontiers = Counter()
    original_frontier = experiment.compute_interval_dominance_frontier
    original_resolve = UncertainSlotManager.resolve

    def audit_frontier(pool, **kwargs):
        ordinary = original_frontier(pool, **kwargs)
        hitting = compute_interval_dominance_frontier_hitting_set(pool, k=kwargs["k"], now_step=0)
        same = {c.cand_id for c in ordinary} == {c.cand_id for c in hitting}
        frontiers["matched" if same else "mismatched"] += 1
        return ordinary

    current = {"outcomes": Counter()}

    def audit_resolve(self, *args, **kwargs):
        res = original_resolve(self, *args, **kwargs)
        # Part-A pools all live in slot ("e", "a"); the explicit counterexample after the
        # panels uses another key and is excluded so the totals match the frozen counters.
        if args and args[0] == ("e", "a") and len(self.revoked_sources) == self.k_order + 1:
            current["outcomes"][res.status, res.reason] += 1
        return res

    with patch.object(experiment, "compute_interval_dominance_frontier", audit_frontier), \
            patch.object(UncertainSlotManager, "resolve", audit_resolve), \
            patch("tempfile.NamedTemporaryFile", _closed_tempfile):
        panels, _ = experiment.run_part_a_frontier_check(n_pools, random.Random(seed))
        # run_part_a_frontier_check fills all panels in one go; attribute outcomes per panel
        # by re-running panel-by-panel is unnecessary: the frozen per-panel totals are known
        # and the global split is what the paper reports. We keep the global split.
    total_outcomes = current["outcomes"]
    checked = sum(v["over_k_checks"] for v in panels.values())
    holds = sum(v["over_k_holds"] for v in panels.values())
    stale = sum(v["over_k_stale_publishes"] for v in panels.values())
    certified = sum(n for (st, _), n in total_outcomes.items() if st == "CERTIFIED")
    empty = sum(n for (st, _), n in total_outcomes.items() if st == "EMPTY")
    hold_barrier = total_outcomes["HOLD", BARRIER]
    hold_uncertain = total_outcomes["HOLD", UNCERTAIN]
    other_hold = sum(n for (st, r), n in total_outcomes.items() if st == "HOLD" and r not in (BARRIER, UNCERTAIN))
    assert sum(total_outcomes.values()) == checked, (sum(total_outcomes.values()), checked)
    assert hold_barrier + hold_uncertain + other_hold == holds, (hold_barrier, hold_uncertain, other_hold, holds)
    assert stale == 0
    assert not frontiers["mismatched"] and sum(frontiers.values()) == 4 * n_pools
    for name, v in panels.items():
        per_panel[name] = {k: v[k] for k in ("pools_checked", "restart_query_checks", "v5_exact_mismatches",
                                              "sqlite_cold_restart_mismatches", "over_k_checks", "over_k_holds",
                                              "over_k_stale_publishes", "naive_unsafe_rate")}
    return {
        "config": {"n_pools_per_panel": n_pools, "seed": seed, "panels": list(panels)},
        "panels": per_panel,
        "frontier_hitting_set_vs_enumeration": dict(frontiers),
        "over_k_outcomes": {
            "total_checks": checked,
            "CERTIFIED": certified,
            "EMPTY": empty,
            "HOLD_total": holds,
            "HOLD_over_k_pruned_gap_barrier": hold_barrier,
            "HOLD_first_uncertain_candidate": hold_uncertain,
            "HOLD_other_reasons": other_hold,
            "stale_publishes": stale,
        },
    }


def render(res: dict) -> str:
    o = res["over_k_outcomes"]
    lines = [
        "# RQ6 — Over-budget probes: status and pause attribution",
        "",
        f"- Source: frozen Part-A frontier check re-run with read-only audits (`n_pools={res['config']['n_pools_per_panel']}` per panel, "
        f"seed `{res['config']['seed']}`, panels `{', '.join(res['config']['panels'])}`).",
        f"- Theorem-3 frontier, explicit enumeration vs. bounded hitting set: **{res['frontier_hitting_set_vs_enumeration'].get('matched', 0)} matched / "
        f"{res['frontier_hitting_set_vs_enumeration'].get('mismatched', 0)} mismatched** pools.",
        "",
        "| Outcome under |R| = k+1 | Count | Share |",
        "|---|---:|---:|",
        f"| CERTIFIED (winner outranks the pruning watermark) | {o['CERTIFIED']:,} | {100 * o['CERTIFIED'] / o['total_checks']:.1f}% |",
        f"| EMPTY | {o['EMPTY']:,} | {100 * o['EMPTY'] / o['total_checks']:.1f}% |",
        f"| HOLD — total | {o['HOLD_total']:,} | {100 * o['HOLD_total'] / o['total_checks']:.1f}% |",
        f"| ├ over-k pruning gap barrier (rank watermark) | {o['HOLD_over_k_pruned_gap_barrier']:,} | {100 * o['HOLD_over_k_pruned_gap_barrier'] / o['total_checks']:.1f}% |",
        f"| └ first uncertain candidate awaits L0 verification | {o['HOLD_first_uncertain_candidate']:,} | {100 * o['HOLD_first_uncertain_candidate'] / o['total_checks']:.1f}% |",
        f"| stale publishes | {o['stale_publishes']} | — |",
        "",
        "Per panel (frozen counters reproduced):",
        "",
        "| Panel | pools | restart queries | over-k checks | HOLD | stale | naive early-stop unsafe |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, p in res["panels"].items():
        lines.append(f"| {name} | {p['pools_checked']} | {p['restart_query_checks']:,} | {p['over_k_checks']:,} | {p['over_k_holds']:,} | {p['over_k_stale_publishes']} | {p['naive_unsafe_rate'] * 100:.1f}% |")
    lines += [
        "",
        "Reading: the watermark barrier accounts for the pauses where a candidate at or above the published rank had been pruned; "
        "the remaining pauses are ordinary uncertainty HOLDs that a receipt would resolve. Neither count is a count of prevented attacks.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ6 over-budget HOLD attribution")
    ap.add_argument("--n-pools", type=int, default=500)
    ap.add_argument("--seed", type=int, default=20261213)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "results" / "rq5_formal_guarantees" / "hold_breakdown")
    args = ap.parse_args()
    res = audit(args.n_pools, args.seed)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = render(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
