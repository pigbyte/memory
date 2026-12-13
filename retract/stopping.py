"""Selective stopping calibration and Risk-Coverage (Auto-Stop vs Conditional Error Rate) curve computation."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple


def episode_confidence_score(telemetry: Dict[str, Any], evicted_anchors: int = 0) -> float:
    """Compute an observable post-repair confidence score in [0, 1] for auto-stopping.

    Higher score => higher confidence that no substantive error remains.
    Uses ONLY runtime-observable features (zero oracle leakage):
      - audit_coverage: fraction of boundary + tombstone candidates audited within budget
      - n_undecided: penalty for unresolved Undecided items
      - budget_exhausted: penalty if budget ran out before finishing candidates
      - evicted_anchors: mild penalty if byte budget forced anchor eviction
    """
    cov = float(telemetry.get("audit_coverage", 0.0))
    n_undec = int(telemetry.get("n_undecided", 0))
    exhausted = 1.0 if telemetry.get("budget_exhausted", False) else 0.0
    evict_pen = min(0.25, 0.03 * evicted_anchors)
    score = cov - 0.35 * n_undec - 0.25 * exhausted - evict_pen
    return max(0.0, min(1.0, round(score, 4)))


def compute_risk_coverage_curve(
    episodes: List[Dict[str, Any]],
    method: str,
    score_key: str = "stop_score",
) -> Dict[str, Any]:
    """Sweep threshold over episode confidence scores to compute Auto-Stop Coverage vs Conditional Error Rate.

    An episode has a substantive error under `method` iff ANY valid-set V task has outcome != "correct".
    Returns operating points [(threshold, coverage, cond_error_rate, undecided_rate, n_stopped, n_err)] and AURC.
    """
    rows: List[Tuple[float, int]] = []  # (score, has_error)
    for ep in episodes:
        valid_tasks = [t for t in ep["tasks"] if t["in_valid_set"]]
        if not valid_tasks:
            continue
        has_err = 1 if any(t["scores"][method]["outcome"] != "correct" for t in valid_tasks) else 0
        sc = float(ep.get("stop_scores", {}).get(method, 1.0))
        rows.append((sc, has_err))

    n = len(rows)
    if n == 0:
        return {"points": [], "aurc": 0.0, "overall_ep_err": 0.0}

    thresholds = sorted({r[0] for r in rows}, reverse=True)
    points: List[Dict[str, Any]] = []
    for thr in thresholds:
        stopped = [r for r in rows if r[0] >= thr]
        k = len(stopped)
        errs = sum(r[1] for r in stopped)
        cov = k / n
        cond_err = errs / k if k else 0.0
        points.append(
            {
                "threshold": thr,
                "coverage": round(cov, 4),
                "cond_error_rate": round(cond_err, 4),
                "undecided_rate": round(1.0 - cov, 4),
                "n_stopped": k,
                "n_err": errs,
            }
        )

    # Trapezoidal AURC over coverage in [0, 1]
    pts_sorted = sorted(points, key=lambda x: x["coverage"])
    aurc = 0.0
    prev_c, prev_r = 0.0, pts_sorted[0]["cond_error_rate"]
    for p in pts_sorted:
        c, r = p["coverage"], p["cond_error_rate"]
        aurc += (c - prev_c) * (prev_r + r) / 2.0
        prev_c, prev_r = c, r

    return {
        "n_episodes": n,
        "overall_ep_err": round(sum(r[1] for r in rows) / n, 4),
        "aurc": round(aurc, 4),
        "points": pts_sorted,
    }
