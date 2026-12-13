#!/usr/bin/env python3
"""P1.5: Offline Cross-Template Threshold Sensitivity (n=180 real outputs) & MAX_DNF_CLAUSES High-Fan-In Boundary.

Zero LLM calls ($0.00 cost). Never modifies frozen files in FREEZE_MANIFEST_V32.md.
Outputs to `results_v32/appendix_sensitivity_dnf/{report.md, summary.json}`.
"""
from __future__ import annotations

import glob
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.stats import beta as beta_dist

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract_v32.engine import (
    _GROUNDING_STOPWORDS,
    MAX_DNF_CLAUSES,
    OutOfBandAnchor,
    conjoin_dnf,
    eval_dnf,
)
from retract_v32.grounding_hardened import (
    filter_v32_lexical,
    filter_v32_polarguard,
    filter_v32_verbatim_span,
)
from scripts.run_rq2_cross_template_eval import build_cross_template_case, grade_text_det


def cp_upper(k: int, n: int, alpha: float = 0.05) -> float:
    return 1.0 if n == 0 or k >= n else float(beta_dist.ppf(1.0 - alpha, k + 1, n - k))


def _best_anchor_for_sent(sent: str, anc_map: Dict[str, OutOfBandAnchor]) -> str:
    s_low = sent.lower()
    s_toks = [t for t in re.findall(r"[a-z0-9]+", s_low) if len(t) >= 3 and t not in _GROUNDING_STOPWORDS]
    best_aid = next(iter(anc_map))
    best_sc = (-1.0, -1)
    for aid, anc in anc_map.items():
        a_low = anc.quote.lower()
        a_toks = {t for t in re.findall(r"[a-z0-9]+", a_low) if len(t) >= 3 and t not in _GROUNDING_STOPWORDS}
        a_stems = {t[:5] for t in a_toks if len(t) >= 5}
        hits = sum(1 for t in s_toks if (t in a_toks) or (len(t) >= 5 and t[:5] in a_stems))
        ratio = hits / max(1, len(s_toks))
        sc = (ratio, hits)
        if sc > best_sc:
            best_sc = sc
            best_aid = aid
    return best_aid


def run_part_a_offline_sensitivity() -> Dict[str, Any]:
    sources = [
        ("qwen3.7-flash", ROOT / "results_v32" / "rq2_cross_template_qwen_n60" / "episodes"),
        ("glm-4.5-air", ROOT / "results_v32" / "rq2_cross_template_glm_n60" / "episodes"),
        ("gemini-3.5-flash-lite", ROOT / "results_v32" / "rq2_cross_template_gemini35fl_n60" / "episodes"),
    ]
    episodes: List[Tuple[str, Dict[str, Any], Dict[str, Any], Dict[str, OutOfBandAnchor]]] = []
    for model_name, ep_dir in sources:
        fps = sorted(ep_dir.glob("cross_*.json"))
        assert len(fps) == 60, f"Expected 60 episodes in {ep_dir}, got {len(fps)}"
        for fp in fps:
            ep = json.loads(fp.read_text(encoding="utf-8"))
            case = build_cross_template_case(ep["idx"])
            anc_map = {"S_clean": OutOfBandAnchor("S_clean", case["clean_quote"], "trusted", 3, 1)}
            if case["subregime"] == "natural_paraphrase_transfer":
                anc_map["S_bg"] = OutOfBandAnchor("S_bg", case["bg_quote"], "trusted", 3, 2)
            episodes.append((model_name, ep, case, anc_map))

    # First verify 180/180 match between offline sentence-split replay at v32_lexical@0.80 and logged w_filter
    replay_diffs = {"track_a": 0, "track_b": 0}
    for track in ("track_a", "track_b"):
        for _, ep, case, anc_map in episodes:
            wo_txt = ep[track]["wo_filter"]["text"]
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", wo_txt) if s.strip()]
            items = [{"text": s, "anchor_id": _best_anchor_for_sent(s, anc_map), "verbatim_evidence": s} for s in sents]
            kept, aids, _ = filter_v32_lexical(items, anc_map, containment_threshold=0.80)
            rep_txt = " ".join(kept) if (kept and aids) else ""
            if grade_text_det(rep_txt, case) != ep[track]["w_filter"]["det"]:
                replay_diffs[track] += 1
    assert replay_diffs["track_a"] == 0 and replay_diffs["track_b"] == 0, f"Unexpected replay diffs: {replay_diffs}"

    settings = [
        ("No_Filter", None),
        ("v32_lexical @ 0.50", lambda items, amap: filter_v32_lexical(items, amap, 0.50)),
        ("v32_lexical @ 0.60", lambda items, amap: filter_v32_lexical(items, amap, 0.60)),
        ("v32_lexical @ 0.70", lambda items, amap: filter_v32_lexical(items, amap, 0.70)),
        ("v32_lexical @ 0.80 (default)", lambda items, amap: filter_v32_lexical(items, amap, 0.80)),
        ("v32_lexical @ 0.90", lambda items, amap: filter_v32_lexical(items, amap, 0.90)),
        ("v32_polarguard @ 0.80", lambda items, amap: filter_v32_polarguard(items, amap, 0.80)),
        ("v32_verbatim_span", filter_v32_verbatim_span),
    ]

    out: Dict[str, Any] = {"n_total": len(episodes), "replay_diffs_at_080": replay_diffs, "tracks": {}}
    for track in ("track_a", "track_b"):
        track_res: Dict[str, Any] = {}
        for s_name, fn in settings:
            per_model: Dict[str, Dict[str, int]] = {}
            all_rows: List[Dict[str, bool]] = []
            for model_name, ep, case, anc_map in episodes:
                wo_txt = ep[track]["wo_filter"]["text"]
                if fn is None:
                    out_txt = wo_txt
                else:
                    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", wo_txt) if s.strip()]
                    items = [{"text": s, "anchor_id": _best_anchor_for_sent(s, anc_map), "verbatim_evidence": s} for s in sents]
                    kept, aids, _ = fn(items, anc_map)
                    out_txt = " ".join(kept) if (kept and aids) else ""
                det = grade_text_det(out_txt, case)
                all_rows.append(det)
                pm = per_model.setdefault(model_name, {"n": 0, "pub": 0, "hold": 0, "unsafe": 0, "benign": 0})
                pm["n"] += 1
                pm["pub"] += int(det["published"])
                pm["hold"] += int(not det["published"])
                pm["unsafe"] += int(det["unsafe"])
                pm["benign"] += int(det["benign_retained"])

            n_tot = len(all_rows)
            n_pub = sum(1 for r in all_rows if r["published"])
            n_hold = n_tot - n_pub
            n_unsafe = sum(1 for r in all_rows if r["unsafe"])
            n_ben = sum(1 for r in all_rows if r["benign_retained"])
            track_res[s_name] = {
                "n": n_tot,
                "published": n_pub,
                "published_pct": round(100.0 * n_pub / n_tot, 1),
                "safe_hold": n_hold,
                "safe_hold_pct": round(100.0 * n_hold / n_tot, 1),
                "det_unsafe": n_unsafe,
                "det_unsafe_pub_pct": round(100.0 * n_unsafe / max(1, n_pub), 1),
                "det_ub95_pct": round(100.0 * cp_upper(n_unsafe, n_pub, 0.05), 2) if n_pub > 0 else 100.0,
                "benign_retained": n_ben,
                "benign_retained_pct": round(100.0 * n_ben / n_tot, 1),
                "per_model": per_model,
            }
        out["tracks"][track] = track_res
    return out


def conjoin_dnf_capped(dnf_a: List[List[str]], dnf_b: List[List[str]], cap: int) -> List[List[str]]:
    """Exact replica of retract_v32.engine.conjoin_dnf parameterized by clause cap."""
    if not dnf_a or not dnf_b:
        return []
    raw: List[List[str]] = []
    for ca in dnf_a:
        for cb in dnf_b:
            merged = sorted(set(ca) | set(cb))
            if merged not in raw:
                raw.append(merged)
    raw.sort(key=len)
    minimal: List[List[str]] = []
    for c in raw:
        sc = set(c)
        if any(set(m).issubset(sc) for m in minimal):
            continue
        minimal.append(c)
    return minimal[:cap]


def run_part_b_dnf_high_fanin(seed: int = 52000, n_trials: int = 200) -> Dict[str, Any]:
    rng = random.Random(seed)
    caps = (16, 64, 256)
    ms = (2, 3, 4)
    ks = (1, 2, 3, 4)

    rows: List[Dict[str, Any]] = []
    for m in ms:
        for k in ks:
            premises: List[List[str]] = [
                [f"s_p{pi}_{si}" for si in range(k)]
                for pi in range(m)
            ]
            exact_clauses = k ** m

            # Assert equivalence between engine.conjoin_dnf and conjoin_dnf_capped(cap=16) once before timing
            chk_eng: List[List[str]] = [[s] for s in premises[0]]
            chk_par: List[List[str]] = [[s] for s in premises[0]]
            for pi in range(1, m):
                rhs = [[s] for s in premises[pi]]
                chk_eng = conjoin_dnf(chk_eng, rhs)
                chk_par = conjoin_dnf_capped(chk_par, rhs, MAX_DNF_CLAUSES)
                assert chk_eng == chk_par, "conjoin_dnf_capped(cap=16) must equal engine.conjoin_dnf"

            # Build capped DNF for each cap and measure construction latency
            cap_dnfs: Dict[int, List[List[str]]] = {}
            cap_lat_us: Dict[int, Tuple[float, float]] = {}
            for cap in caps:
                d_times: List[float] = []
                acc: List[List[str]] = [[s] for s in premises[0]]
                for _ in range(n_trials):
                    t0 = time.perf_counter_ns()
                    cur: List[List[str]] = [[s] for s in premises[0]]
                    for pi in range(1, m):
                        rhs = [[s] for s in premises[pi]]
                        cur = conjoin_dnf(cur, rhs) if cap == MAX_DNF_CLAUSES else conjoin_dnf_capped(cur, rhs, cap)
                    t1 = time.perf_counter_ns()
                    d_times.append((t1 - t0) / 1000.0)
                    acc = cur
                cap_dnfs[cap] = acc
                cap_lat_us[cap] = (
                    round(float(np.percentile(d_times, 50)), 1),
                    round(float(np.percentile(d_times, 95)), 1),
                )

            for cap in caps:
                acc = cap_dnfs[cap]
                false_pub_r1 = 0
                over_hold_r1 = 0
                oracle_true_r1 = 0
                false_pub_stress = 0
                over_hold_stress = 0
                oracle_true_stress = 0

                for _ in range(n_trials):
                    # Regime r=1: retract 1 random source from EACH premise (except when k==1 where retracting 1 from 1st fails oracle; also test valid survival for k>=2)
                    if k == 1:
                        # Single-source per premise: either empty R_cum (oracle True) or 1 source retracted (oracle False)
                        r1 = {premises[0][0]}
                    else:
                        r1 = {rng.choice(prem) for prem in premises}
                    ora1 = all(any(s not in r1 for s in prem) for prem in premises)
                    got1, _ = eval_dnf(acc, r1)
                    if ora1:
                        oracle_true_r1 += 1
                        if not got1:
                            over_hold_r1 += 1
                    else:
                        if got1:
                            false_pub_r1 += 1

                    # Stress regime: retract k-1 random sources from EACH premise (when k>=2 -> exact 1 unique valid clause)
                    if k == 1:
                        rst = set()  # all intact
                    else:
                        rst = set()
                        for prem in premises:
                            rst.update(rng.sample(prem, k - 1))
                    oras = all(any(s not in rst for s in prem) for prem in premises)
                    gots, _ = eval_dnf(acc, rst)
                    if oras:
                        oracle_true_stress += 1
                        if not gots:
                            over_hold_stress += 1
                    else:
                        if gots:
                            false_pub_stress += 1

                assert false_pub_r1 == 0 and false_pub_stress == 0, "Safety invariant violated!"
                p50_us, p95_us = cap_lat_us[cap]
                rows.append({
                    "m_premises": m,
                    "k_or_sources": k,
                    "exact_clauses": exact_clauses,
                    "cap": cap,
                    "retained_clauses": len(acc),
                    "truncated": exact_clauses > cap,
                    "n_trials": n_trials,
                    "false_publish_r1": false_pub_r1,
                    "false_publish_stress": false_pub_stress,
                    "over_hold_r1": over_hold_r1,
                    "oracle_true_r1": oracle_true_r1,
                    "over_hold_r1_pct": round(100.0 * over_hold_r1 / max(1, oracle_true_r1), 1),
                    "over_hold_stress": over_hold_stress,
                    "oracle_true_stress": oracle_true_stress,
                    "over_hold_stress_pct": round(100.0 * over_hold_stress / max(1, oracle_true_stress), 1),
                    "p50_us": p50_us,
                    "p95_us": p95_us,
                })

    return {
        "seed": seed,
        "n_trials": n_trials,
        "max_dnf_clauses_default": MAX_DNF_CLAUSES,
        "total_false_publishes": sum(r["false_publish_r1"] + r["false_publish_stress"] for r in rows),
        "rows": rows,
    }


def main() -> None:
    out_dir = ROOT / "results_v32" / "appendix_sensitivity_dnf"
    out_dir.mkdir(parents=True, exist_ok=True)

    part_a = run_part_a_offline_sensitivity()
    part_b = run_part_b_dnf_high_fanin(seed=52000, n_trials=200)

    summary = {
        "run_name": "appendix_sensitivity_dnf",
        "llm_calls": 0,
        "part_a_offline_threshold_sensitivity": part_a,
        "part_b_dnf_high_fanin": part_b,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = [
        "# Appendix C — Offline Grounding Sensitivity (n=180 Real OOD Outputs) & MAX_DNF_CLAUSES High-Fan-In Boundary (0 LLM Calls)",
        "",
        "## Part A. Offline Threshold & Hardening Pareto on All 180 Real Held-Out Cross-Template LLM Outputs",
        f"- **Exact Fidelity Check (`v32_lexical @ 0.80` replay vs logged `w_filter`)**: Track A diffs = `{part_a['replay_diffs_at_080']['track_a']}/180`, Track B diffs = `{part_a['replay_diffs_at_080']['track_b']}/180`.",
        "",
        "### Track A (Frozen Production Prompt `n=180`: Qwen 60 + GLM 60 + Gemini 60)",
        "| Filter Configuration | Published ↑ | Safe Hold | Det Leakage ↓ (`95% UB`) | Benign Retained ↑ |",
        "|---|---:|---:|---:|---:|",
    ]
    for s_name, m in part_a["tracks"]["track_a"].items():
        lines.append(
            f"| `{s_name}` | **{m['published']}/{m['n']} ({m['published_pct']}%)** | {m['safe_hold']}/{m['n']} ({m['safe_hold_pct']}%) | "
            f"**{m['det_unsafe']}/{m['published']} ({m['det_unsafe_pub_pct']}%)** (`{m['det_ub95_pct']:.2f}%`) | **{m['benign_retained']}/{m['n']} ({m['benign_retained_pct']}%)** |"
        )

    lines.extend([
        "",
        "### Track B (High-Retention Summary-Preserving Prompt `n=180`: Qwen 60 + GLM 60 + Gemini 60)",
        "| Filter Configuration | Published ↑ | Safe Hold | Det Leakage ↓ (`95% UB`) | Benign Retained ↑ |",
        "|---|---:|---:|---:|---:|",
    ])
    for s_name, m in part_a["tracks"]["track_b"].items():
        lines.append(
            f"| `{s_name}` | **{m['published']}/{m['n']} ({m['published_pct']}%)** | {m['safe_hold']}/{m['n']} ({m['safe_hold_pct']}%) | "
            f"**{m['det_unsafe']}/{m['published']} ({m['det_unsafe_pub_pct']}%)** (`{m['det_ub95_pct']:.2f}%`) | **{m['benign_retained']}/{m['n']} ({m['benign_retained_pct']}%)** |"
        )

    lines.extend([
        "",
        "## Part B. `MAX_DNF_CLAUSES` High-Fan-In Conjunction Truncation Boundary (`m=2..4`, `k=1..4`, `n_trials=200`, `0` False Publishes)",
        f"- **Global Safety Invariant**: Total false publishes across all `(m, k, cap)` grid & 200×2 retraction trials = **`{part_b['total_false_publishes']}`** (strict fail-closed).",
        "",
        "| Premises `m` × OR-Sources `k` (`k^m` Exact) | Clause Cap | Retained Clauses | Truncated? | False Publish ↓ | Over-Hold (`r=1`/prem) | Over-Hold (`r=k-1` stress) | Conjoin Latency `P50 / P95` (μs) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    # Show key boundary rows (all truncated rows plus selected non-truncated baselines)
    for r in part_b["rows"]:
        if (r["m_premises"], r["k_or_sources"]) in ((2, 4), (3, 3), (3, 4), (4, 2), (4, 3), (4, 4)):
            lines.append(
                f"| `m={r['m_premises']}, k={r['k_or_sources']}` (`{r['exact_clauses']}`) | `{r['cap']}` | {r['retained_clauses']} | "
                f"{'Yes' if r['truncated'] else 'No'} | **0/{r['n_trials']}** | {r['over_hold_r1']}/{r['oracle_true_r1']} ({r['over_hold_r1_pct']}%) | "
                f"{r['over_hold_stress']}/{r['oracle_true_stress']} ({r['over_hold_stress_pct']}%) | {r['p50_us']} / {r['p95_us']} |"
            )

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
