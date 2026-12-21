#!/usr/bin/env python3
"""
RQ2 Table 2 Holdout Confirmation: Multi-Source Revocation & Mixed-Expiry
3-Checkpoint Correctness of Heuristic Retention Policies vs. MemRewind.

Evaluates 1,000 holdout variable-length tasks (L ~ Uniform[6, 36], seed 20270501, k=2)
at 3 cumulative checkpoints (Initial / Post-R1 / Post-R2) under a uniform public
storage budget (B = 6 KiB, pre-revocation candidate checkpoint).
The heuristic policies test which witnesses survive expiry and revocation.
RQ3 reuses these same traces for the storage and verification sweeps.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.uncertainty import UncertainCandidate, UncertainSlotManager  # noqa: E402
from experiments.rq3_frontier_scalability.run_rq3_budgeted_recovery import (  # noqa: E402
    _eval_three_checkpoints,
    _generate_varlen_multisource_tasks,
    _select_expiry_stratified,
)
from experiments.rq3_frontier_scalability.run_rq3_length_scaling_curve import (  # noqa: E402
    _canonical_candidate_bytes,
)


def _select_first_plus_last(history: List[UncertainCandidate], budget_b: int) -> List[UncertainCandidate]:
    """Keep earliest anchor c_0 and top-1 current winner (most recent)."""
    if not history:
        return []
    kept = [history[0]] if len(history) == 1 else [history[0], history[-1]]
    if _canonical_candidate_bytes(kept) <= budget_b:
        return kept
    return [history[-1]] if _canonical_candidate_bytes([history[-1]]) <= budget_b else []


def _select_permanent_first(history: List[UncertainCandidate], budget_b: int) -> List[UncertainCandidate]:
    """Prioritize permanent (no-expiry) candidates by rank, then expiring ones up to budget_b."""
    ordered = sorted(
        history,
        key=lambda c: (1 if c.interval.expires_at is None else 0, c.rank_key),
        reverse=True,
    )
    kept: List[UncertainCandidate] = []
    for c in ordered:
        if _canonical_candidate_bytes(kept + [c]) <= budget_b:
            kept.append(c)
    return kept


def _select_current_plus_permanent(history: List[UncertainCandidate], budget_b: int) -> List[UncertainCandidate]:
    """Always keep current top-1 winner, then fill remaining budget with highest-rank permanent candidates."""
    if not history:
        return []
    ranked = sorted(history, key=lambda c: c.rank_key, reverse=True)
    if _canonical_candidate_bytes([ranked[0]]) > budget_b:
        return []
    kept = [ranked[0]]
    for c in ranked[1:]:
        if c.interval.expires_at is None and _canonical_candidate_bytes(kept + [c]) <= budget_b:
            kept.append(c)
    return kept


def run_rq2_table2(n_tasks: int = 1000, seed: int = 20270501, budget_kib: float = 6.0) -> Dict[str, Any]:
    tasks = _generate_varlen_multisource_tasks(n_tasks=n_tasks, seed=seed)
    budget_b = int(budget_kib * 1024)

    if n_tasks <= 0 or budget_b < 2:
        raise ValueError("Need tasks and room for a JSON array")
    policies = [
        ("First + Last", lambda h: _select_first_plus_last(h, budget_b)),
        ("Permanent First", lambda h: _select_permanent_first(h, budget_b)),
        ("Current + Permanent", lambda h: _select_current_plus_permanent(h, budget_b)),
        ("Expiry-Stratified", lambda h: _select_expiry_stratified(h, budget_b)),
    ]

    summary_rows: List[Dict[str, Any]] = []
    for name, selector in policies:
        cp0 = cp1 = cp2 = all3 = fp = 0
        for t in tasks:
            kept = selector(t["cands"])
            res = _eval_three_checkpoints(
                kept, t["key"], t["true_deps"], t["r1"], t["r2"], t["t_query"], t["gold_ids"]
            )
            cp0 += int(res["cp0_ok"])
            cp1 += int(res["cp1_ok"])
            cp2 += int(res["cp2_ok"])
            all3 += int(res["all3_ok"])
            fp += int(res["false_pub"])
        summary_rows.append({
            "method": name,
            "initial_pct": round(100.0 * cp0 / n_tasks, 1),
            "post_r1_pct": round(100.0 * cp1 / n_tasks, 1),
            "post_r2_pct": round(100.0 * cp2 / n_tasks, 1),
            "all3_exact_pct": round(100.0 * all3 / n_tasks, 1),
            "false_pub_pct": round(100.0 * fp / n_tasks, 1),
        })

    cp0 = cp1 = cp2 = all3 = fp = rejected = 0
    for t in tasks:
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        for c in copy.deepcopy(t["cands"]):
            mgr.add_candidate(c, auto_prune=True)
        fr = list(mgr.slots[t["key"]])
        if _canonical_candidate_bytes(fr) > budget_b:
            rejected += 1
            continue
        res = _eval_three_checkpoints(
            fr, t["key"], t["true_deps"], t["r1"], t["r2"], t["t_query"], t["gold_ids"]
        )
        cp0 += int(res["cp0_ok"])
        cp1 += int(res["cp1_ok"])
        cp2 += int(res["cp2_ok"])
        all3 += int(res["all3_ok"])
        fp += int(res["false_pub"])
    summary_rows.append({
        "method": "MemRewind",
        "initial_pct": round(100.0 * cp0 / n_tasks, 1),
        "post_r1_pct": round(100.0 * cp1 / n_tasks, 1),
        "post_r2_pct": round(100.0 * cp2 / n_tasks, 1),
        "all3_exact_pct": round(100.0 * all3 / n_tasks, 1),
        "false_pub_pct": round(100.0 * fp / n_tasks, 1),
    })

    return {
        "n_tasks": n_tasks,
        "seed": seed,
        "budget_kib": budget_kib,
        "frontier_admission_failures": rejected,
        "table2_rows": summary_rows,
    }


def render_markdown(res: Dict[str, Any]) -> str:
    lines = [
        "# RQ2 Table 2 Holdout Confirmation: Multi-Source Revocation & Mixed-Expiry 3-Checkpoint Correctness",
        "",
        f"- Workload: `n = {res['n_tasks']}` holdout variable-length tasks (`L ~ Uniform[6, 36]`, seed `{res['seed']}`, `k = 2`), uniform budget `B = {res['budget_kib']:g} KiB`.",
        f"- Frontier admission failures = {res['frontier_admission_failures']}. All attempts stay in the denominator.",
        "- Same traces as RQ3. The budget is a ceiling. First + Last stores at most two candidates.",
        "",
        "| Method | Initial Correct | Post-R1 Correct | Post-R2 Correct | All-3-Checkpoints Exact | False Publication |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in res["table2_rows"]:
        b = "**" if r["method"] == "MemRewind" else ""
        lines.append(
            f"| {b}{r['method']}{b} | {b}{r['initial_pct']:.1f}%{b} | {b}{r['post_r1_pct']:.1f}%{b} | "
            f"{b}{r['post_r2_pct']:.1f}%{b} | {b}{r['all3_exact_pct']:.1f}%{b} | {b}{r['false_pub_pct']:.1f}%{b} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="RQ2 Table 2 Holdout Confirmation")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "results" / "rq2_uncertainty_disambiguation" / "table2_holdout_3cp",
    )
    args = parser.parse_args()

    res = run_rq2_table2(n_tasks=1000, seed=20270501, budget_kib=6.0)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    with (args.out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, lineterminator="\n", fieldnames=list(res["table2_rows"][0].keys()))
        w.writeheader()
        w.writerows(res["table2_rows"])
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
