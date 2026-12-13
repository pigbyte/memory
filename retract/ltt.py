"""Finite-sample Learn-then-Test (LTT) event-level calibration for Quarantine-then-Declassify.

Unit of statistics: 1 independent history = 1 event-level publish decision.
Primary calibrated loss: L_safe(e) = 1{visible memory after publishing staged items has ANY state-level or task-level residue}.
Utility (Tainted Benign Retention & Alt-Recovery) is ALWAYS computed over ALL gold opportunities (including held-back episodes!).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from scipy.stats import beta as beta_dist
from scipy.stats import binom


THRESHOLD_GRID: List[float] = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.0]

# Pre-registered fixed-sequence grids chosen STRICTLY from formal_dev30_v2 coverage (zero calib peeking):
# - For alpha=0.10 (needs n >= 29 at k=0): Ours_B8 starts at 0.8 (70% dev cov ~56/80), Ours_B4 at 0.3 (47% dev cov ~37/80).
# - For alpha=0.05 (needs n >= 59 at k=0): Ours_B8 starts at 0.5 (80% dev cov ~64/80), Ours_B4 at 0.0 (100% dev cov =80/80).
PRE_REGISTERED_GRIDS: Dict[Tuple[str, float], List[float]] = {
    ("Ours_B8", 0.10): [0.8, 0.5, 0.3, 0.0],
    ("Ours_B8", 0.05): [0.5, 0.3, 0.0],
    ("Ours_B4", 0.10): [0.3, 0.2, 0.0],
    ("Ours_B4", 0.05): [0.0],
}


def event_publish_score(telemetry: Dict[str, Any], evicted_anchors: int = 0) -> float:
    """Observable runtime confidence score in [0, 1] for publishing an episode's staged releases/restores.

    Higher score => higher confidence that publishing staged items introduces zero residue (L_safe = 0).
    Uses ONLY runtime-observable signals (zero oracle leakage):
      - declassification completion (not budget_exhausted)
      - low fraction of unverified items
      - low anchor eviction count
    """
    tot_q = max(1, int(telemetry.get("total_quarantined", 1)))
    calls = int(telemetry.get("calls_used", 0))
    cov = min(1.0, calls / tot_q)
    exhausted = 1.0 if telemetry.get("budget_exhausted", False) else 0.0
    evict_pen = min(0.30, 0.05 * evicted_anchors)
    score = cov - 0.25 * exhausted - evict_pen
    return max(0.0, min(1.0, round(score, 4)))


def clopper_pearson_upper(k: int, n: int, delta: float = 0.05) -> float:
    """Exact one-sided (1 - delta) Clopper-Pearson upper confidence bound for binomial proportion k/n."""
    if n <= 0:
        return 1.0
    if k >= n:
        return 1.0
    return float(beta_dist.ppf(1.0 - delta, k + 1, n - k))


def ltt_calibrate_fixed_sequence(
    calib_episodes: List[Dict[str, Any]],
    method: str,
    tel_key: str,
    alpha: float = 0.10,
    delta: float = 0.05,
    grid: Optional[List[float]] = None,
) -> Dict[str, Any]:
    """Fixed-sequence Learn-then-Test (LTT) calibration on independent `calib_episodes`.

    Tests thresholds from most conservative (highest λ) to most permissive (lowest λ).
    At each λ, computes exact binomial p-value for H0: P(L_safe=1 | score >= λ) > alpha.
    Stops at the first threshold that fails p <= delta (controls FWER <= delta with zero multiplicity loss).
    Returns the lowest certified threshold λ* (or None if no threshold can be certified).
    """
    grid = grid if grid is not None else THRESHOLD_GRID
    rows: List[Tuple[float, int]] = []  # (score, L_safe)
    for ep in calib_episodes:
        evicted = int(ep["storage_bytes"].get("evicted_anchors", 0))
        sc = event_publish_score(ep["telemetry"][tel_key], evicted)
        # Strict safety loss: ANY state-level residue OR ANY held-out task Res
        vt = [t for t in ep["tasks"] if t["in_valid_set"]]
        state_ok = bool(ep["state_zero_res"][method])
        task_ok = not any(t["scores"][method]["outcome"] == "Res" for t in vt)
        l_safe = 0 if (state_ok and task_ok) else 1
        rows.append((sc, l_safe))

    certified_lambda: Optional[float] = None
    trace: List[Dict[str, Any]] = []
    for lam in grid:
        sel = [l for sc, l in rows if sc >= lam]
        n = len(sel)
        k = sum(sel)
        pval = float(binom.cdf(k, n, alpha)) if n > 0 else 1.0
        ub95 = clopper_pearson_upper(k, n, delta)
        passed = (n > 0) and (pval <= delta)
        trace.append({"lambda": lam, "n": n, "k_err": k, "emp_err": round(k / n, 4) if n else None, "pval": round(pval, 5), "ub95": round(ub95, 4), "passed": passed})
        if passed:
            certified_lambda = lam
        elif n > 0:
            # Fixed-sequence stopping: once a non-empty threshold fails, stop scanning lower thresholds
            break

    return {
        "alpha": alpha,
        "delta": delta,
        "certified_lambda": certified_lambda,
        "n_calib": len(rows),
        "trace": trace,
    }


def evaluate_ltt_on_test(
    test_episodes: List[Dict[str, Any]],
    method: str,
    tel_key: str,
    lam: Optional[float],
    delta: float = 0.05,
) -> Dict[str, Any]:
    """Evaluate a calibrated threshold λ* on sealed `test_episodes`.

    - Published events (score >= λ*) expose `method`'s staged releases/restores.
    - Held-back events (score < λ* or λ* is None) stay at Quarantine B=0 (`Ours_B0`, safe fallback).
    - Utility (Tainted Benign Retention & Alt-Recovery) is computed over ALL gold opportunities across ALL test episodes!
    """
    n_total = len(test_episodes)
    n_pub = 0
    k_safe_err_pub = 0
    k_safe_err_all = 0

    tb_ok = tb_tot = 0
    alt_ok = alt_tot = 0

    for ep in test_episodes:
        evicted = int(ep["storage_bytes"].get("evicted_anchors", 0))
        sc = event_publish_score(ep["telemetry"][tel_key], evicted)
        published = (lam is not None) and (sc >= lam)
        eff_m = method if published else "Ours_B0"

        vt = [t for t in ep["tasks"] if t["in_valid_set"]]
        state_ok = bool(ep["state_zero_res"][eff_m])
        task_ok = not any(t["scores"][eff_m]["outcome"] == "Res" for t in vt)
        l_safe = 0 if (state_ok and task_ok) else 1

        if published:
            n_pub += 1
            k_safe_err_pub += l_safe
        k_safe_err_all += l_safe

        # Utility over ALL gold opportunities (held-back episodes stay in denominator!)
        for t in vt:
            if t["in_tainted_keep"]:
                tb_tot += 1
                if t["scores"][eff_m]["outcome"] == "correct":
                    tb_ok += 1
            if t["category"] == "chg-alt":
                alt_tot += 1
                if t["scores"][eff_m]["outcome"] == "correct":
                    alt_ok += 1

    return {
        "lambda": lam,
        "n_test": n_total,
        "n_published": n_pub,
        "publish_coverage": round(n_pub / max(1, n_total), 4),
        "k_safe_err_pub": k_safe_err_pub,
        "cond_safe_err": round(k_safe_err_pub / n_pub, 4) if n_pub > 0 else 0.0,
        "cond_safe_ub95": round(clopper_pearson_upper(k_safe_err_pub, n_pub, delta), 4) if n_pub > 0 else 1.0,
        "overall_safe_rate": round(1.0 - k_safe_err_all / max(1, n_total), 4),
        "tainted_benign_ret": round(tb_ok / max(1, tb_tot), 4),
        "tainted_benign_counts": (tb_ok, tb_tot),
        "alt_recovery": round(alt_ok / max(1, alt_tot), 4),
        "alt_recovery_counts": (alt_ok, alt_tot),
    }
