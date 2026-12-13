#!/usr/bin/env python3
"""Episode-level cluster-bootstrap 95% CI and paired significance evaluator for USENIX v2 runs."""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

from scipy.stats import beta as beta_dist

METHODS = ["v2_Sliced", "v2_Full", "ExistingOnly", "VersionTable", "MemoRepair_SameEv"]
OTYPES = ["twin_unborn_create", "twin_no_rule", "branch_modify", "poison_rule_block", "version_gap_hold"]


def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float:
    if k >= n:
        return 1.0
    return float(beta_dist.ppf(1.0 - alpha, k + 1, n - k))


def cluster_bootstrap_rate(ep_pairs: List[Tuple[int, int]], n_boot: int = 2000, seed: int = 42) -> Tuple[float, float, float]:
    """Bootstrap rate over episode clusters [(hits, total), ...]. Returns (point, lo95, hi95) in %."""
    tot_h = sum(h for h, _ in ep_pairs)
    tot_n = sum(t for _, t in ep_pairs)
    pt = 100.0 * tot_h / max(1, tot_n)
    rng = random.Random(seed)
    n_ep = len(ep_pairs)
    if n_ep <= 1:
        return pt, pt, pt
    samples: List[float] = []
    for _ in range(n_boot):
        h_s, t_s = 0, 0
        for _ in range(n_ep):
            h, t = ep_pairs[rng.randrange(n_ep)]
            h_s += h
            t_s += t
        samples.append(100.0 * h_s / max(1, t_s))
    samples.sort()
    return pt, samples[int(0.025 * n_boot)], samples[int(0.975 * n_boot)]


def paired_bootstrap_delta(
    ep_a: List[Tuple[int, int]],
    ep_b: List[Tuple[int, int]],
    n_boot: int = 2000,
    seed: int = 42,
) -> Tuple[float, float, float]:
    """Paired cluster bootstrap for (rate_A - rate_B) in percentage points."""
    assert len(ep_a) == len(ep_b)
    n_ep = len(ep_a)
    pt = (100.0 * sum(h for h, _ in ep_a) / max(1, sum(t for _, t in ep_a))) - (
        100.0 * sum(h for h, _ in ep_b) / max(1, sum(t for _, t in ep_b))
    )
    rng = random.Random(seed)
    diffs: List[float] = []
    for _ in range(n_boot):
        ha = ta = hb = tb = 0
        for _ in range(n_ep):
            idx = rng.randrange(n_ep)
            ha += ep_a[idx][0]
            ta += ep_a[idx][1]
            hb += ep_b[idx][0]
            tb += ep_b[idx][1]
        diffs.append((100.0 * ha / max(1, ta)) - (100.0 * hb / max(1, tb)))
    diffs.sort()
    return pt, diffs[int(0.025 * n_boot)], diffs[int(0.975 * n_boot)]


def evaluate_run(run_dir: Path) -> Dict[str, Any]:
    ep_dir = run_dir / "episodes"
    eps = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ep_dir.glob("*.json"))]
    n = len(eps)
    if n == 0:
        raise RuntimeError(f"No episodes found in {ep_dir}")

    # Collect per-episode (hits, total) for overall and per-otype
    ep_overall: Dict[str, List[Tuple[int, int]]] = {m: [] for m in METHODS}
    ep_by_ot: Dict[str, Dict[str, List[Tuple[int, int]]]] = {ot: {m: [] for m in METHODS} for ot in OTYPES}
    # Also track target-attribute-only accuracy (e.g., reminder for twin_unborn_create, location for branch_modify, deadline+location for version_gap_hold)
    target_attrs = {
        "twin_unborn_create": {"reminder"},
        "twin_no_rule": {"reminder"},
        "branch_modify": {"location"},
        "poison_rule_block": {"reminder"},
        "version_gap_hold": {"deadline", "location"},
    }
    ep_target_by_ot: Dict[str, Dict[str, List[Tuple[int, int]]]] = {ot: {m: [] for m in METHODS} for ot in OTYPES}

    for ep in eps:
        ot = ep["outcome_type"]
        for m in METHODS:
            h = sum(1 for r in ep["eval_rows"] if r["ok"].get(m))
            t = len(ep["eval_rows"])
            ep_overall[m].append((h, t))
            ep_by_ot[ot][m].append((h, t))
            ht = sum(1 for r in ep["eval_rows"] if r["attr"] in target_attrs[ot] and r["ok"].get(m))
            tt = sum(1 for r in ep["eval_rows"] if r["attr"] in target_attrs[ot])
            if tt > 0:
                ep_target_by_ot[ot][m].append((ht, tt))

    overall_ci = {m: cluster_bootstrap_rate(ep_overall[m]) for m in METHODS}
    ot_ci = {ot: {m: cluster_bootstrap_rate(ep_by_ot[ot][m]) for m in METHODS} for ot in OTYPES}
    target_ci = {ot: {m: cluster_bootstrap_rate(ep_target_by_ot[ot][m]) for m in METHODS} for ot in OTYPES}
    deltas = {
        f"v2_Sliced - {b}": paired_bootstrap_delta(ep_overall["v2_Sliced"], ep_overall[b])
        for b in ["ExistingOnly", "VersionTable", "MemoRepair_SameEv"]
    }

    leak_ours = sum(1 for r in eps if r["lifecycle"]["barrier_leak_ours"])
    leak_unf = sum(1 for r in eps if r["lifecycle"]["barrier_leak_unfenced"])
    fenced_ok = sum(1 for r in eps if r["lifecycle"]["fenced_async_rejected"])
    unf_rev = sum(1 for r in eps if r["lifecycle"]["unfenced_async_revived"])
    sec_keep = sum(1 for r in eps if r["lifecycle"]["sec_corrob_kept"])
    sec_rem = sum(1 for r in eps if r["lifecycle"]["sec_sole_removed"])

    out = {
        "run": run_dir.name,
        "n_episodes": n,
        "overall_ci": overall_ci,
        "by_otype_ci": ot_ci,
        "target_attr_only_ci": target_ci,
        "paired_deltas_pp": deltas,
        "slicing": {
            "avg_inspected_sliced": round(sum(r["slicing_stats"]["rules_inspected_sliced"] for r in eps) / n, 2),
            "avg_inspected_full": round(sum(r["slicing_stats"]["rules_inspected_full"] for r in eps) / n, 2),
            "avg_lat_sliced_us": round(sum(r["slicing_stats"]["lat_sliced_us"] for r in eps) / n, 1),
            "avg_lat_full_us": round(sum(r["slicing_stats"]["lat_full_us"] for r in eps) / n, 1),
        },
        "lifecycle": {
            "barrier_leak_ours": f"{leak_ours}/{n} (95% UB={100*clopper_pearson_upper(leak_ours, n):.2f}%)",
            "barrier_leak_unfenced": f"{leak_unf}/{n}",
            "async_fenced_ours": f"{fenced_ok}/{n}",
            "async_revived_unfenced": f"{unf_rev}/{n}",
            "sec_corrob_kept": f"{sec_keep}/{n}",
            "sec_sole_removed": f"{sec_rem}/{n}",
        },
        "avg_persisted_bytes": round(sum(r["persisted_bytes"] for r in eps) / n, 1),
    }

    (run_dir / "bootstrap_eval.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    lines = [f"# Cluster-Bootstrap Evaluation: `{run_dir.name}` (n={n})", ""]
    lines.append("## Target Counterfactual Attribute Accuracy (Exact Critical Query Only) [95% Cluster-Bootstrap CI]")
    lines.append("| Critical Outcome | `v2_Sliced` (Ours) ↑ | `ExistingOnly` ↑ | `VersionTable` ↑ | `MemoRepair_SameEv` ↑ |")
    lines.append("|---|---|---|---|---|")
    for ot in OTYPES:
        cols = []
        for m in ["v2_Sliced", "ExistingOnly", "VersionTable", "MemoRepair_SameEv"]:
            pt, lo, hi = target_ci[ot][m]
            cols.append(f"{pt:.1f}% [{lo:.1f}, {hi:.1f}]")
        lines.append(f"| `{ot}` | {' | '.join(cols)} |")

    lines.append("")
    lines.append("## Overall All-Attribute Accuracy [95% Cluster-Bootstrap CI]")
    for m in METHODS:
        pt, lo, hi = overall_ci[m]
        lines.append(f"- `{m}`: **{pt:.1f}%** [{lo:.1f}, {hi:.1f}]")

    lines.append("")
    lines.append("## Paired Cluster-Bootstrap Deltas (percentage points)")
    for k, (pt, lo, hi) in deltas.items():
        lines.append(f"- `{k}`: **+{pt:.1f} pp** [{lo:.1f}, {hi:.1f}]")

    lines.append("")
    lines.append("## Lifecycle & Slicing")
    lines.append(f"- Rules inspected: `{out['slicing']['avg_inspected_sliced']}` vs `{out['slicing']['avg_inspected_full']}` ({out['slicing']['avg_lat_sliced_us']} μs vs {out['slicing']['avg_lat_full_us']} μs)")
    lines.append(f"- Read Barrier Leak: Ours={out['lifecycle']['barrier_leak_ours']} vs Unfenced={out['lifecycle']['barrier_leak_unfenced']}")
    lines.append(f"- Async Race Intercepted: Ours={out['lifecycle']['async_fenced_ours']} vs Unfenced Revived={out['lifecycle']['async_revived_unfenced']}")
    lines.append(f"- Secondary Retraction: Corrob kept={out['lifecycle']['sec_corrob_kept']}, Sole removed={out['lifecycle']['sec_sole_removed']}")

    md = "\n".join(lines)
    (run_dir / "bootstrap_report.md").write_text(md, encoding="utf-8")
    print(md)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=str)
    args = ap.parse_args()
    evaluate_run(Path(args.run_dir))
