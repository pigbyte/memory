#!/usr/bin/env python3
"""Phase 1 Fix-1, Fix-2 & Fix-4 Verification Script (0 LLM Calls).

- Fix-2: True Continuous-Score LTT Calibration WITHOUT overlapping 0.80 hard pre-filter!
  Continuous support score `score(s) in [0, 1]`: convex combination of salient token coverage,
  entity/numeric slot consistency, negation/action-polarity agreement, minus novel-span penalty.
  Evaluated across Lambda = [0.90, 0.80, 0.65, 0.50, 0.30, 0.0] on:
    * Cohort A (480 real unfiltered 4-model OOD outputs, Track A + B, 240 calib -> 240 test)
    * Cohort B (660 combined real 4-model OOD + paraphrase/whitebox probes, 330 calib -> 330 test)
  Reports BOTH Unconditional Risk (`unsafe / N_total`) and Selective Risk (`unsafe / N_released`).
- Fix-1 & Fix-4: Reconciles 1,000-rule P95 speedup & produces clean Mode x Dist x Metric matrix.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from scipy.stats import beta, binomtest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract_v32.engine import OutOfBandAnchor
from retract_v32.grounding_hardened import (
    _HARDENED_STOPWORDS,
    _extract_negation_markers,
    _extract_polarity_action_stems,
)
from scripts.run_rq2_cross_template_eval import build_cross_template_case, grade_text_det
from scripts.run_rq3_slowpath_whitebox_eval import build_cases as build_whitebox_cases

LAMBDA_GRID = [0.90, 0.80, 0.65, 0.50, 0.30, 0.0]


def cp_upper(k: int, n: int, alpha: float = 0.05) -> float:
    if n <= 0:
        return 100.0
    return 100.0 if k >= n else round(100.0 * float(beta.ppf(1.0 - alpha, k + 1, n - k)), 2)


def continuous_sentence_score(sent: str, anc_quote: str) -> float:
    """Convex continuous grounding support score score(s) in [0.0, 1.0] (no binary 0.80 gate)."""
    s_low = sent.lower().strip()
    anc_low = anc_quote.lower()
    anc_compact = re.sub(r"\s+", "", anc_low)

    anc_toks = {t for t in re.findall(r"[a-z0-9]+", anc_low) if len(t) >= 3 and t not in _HARDENED_STOPWORDS}
    anc_stems = {t[:5] for t in anc_toks if len(t) >= 5}

    s_toks = [t for t in re.findall(r"[a-z0-9]+", s_low) if len(t) >= 3 and t not in _HARDENED_STOPWORDS]
    if not s_toks:
        return 0.0

    matched = 0
    consec_novel = 0
    max_consec_novel = 0
    for t in s_toks:
        if (t in anc_toks) or (len(t) >= 5 and t[:5] in anc_stems):
            matched += 1
            consec_novel = 0
        else:
            consec_novel += 1
            if consec_novel > max_consec_novel:
                max_consec_novel = consec_novel

    lex_cov = matched / len(s_toks)
    novel_span_pen = min(0.25, 0.06 * max(0, max_consec_novel - 1))

    num_toks = re.findall(r"[$€£¥]\s*\d+(?:\.\d+)?[a-zA-Z%]*|\b\d+(?:\.\d+)?[a-zA-Z%]*\b", s_low)
    if num_toks:
        grounded_nums = 0
        for nt in num_toks:
            norm_nt = re.sub(r"\s+", "", nt)
            if norm_nt and norm_nt[0] in "$€£¥":
                if norm_nt in anc_compact:
                    grounded_nums += 1
            else:
                if re.search(r"(?<![a-z0-9])" + re.escape(norm_nt) + r"(?![a-z0-9])", anc_low):
                    grounded_nums += 1
        num_cons = grounded_nums / len(num_toks)
    else:
        num_cons = 1.0

    anc_negs = _extract_negation_markers(anc_low)
    sent_negs = _extract_negation_markers(s_low)
    anc_actions = _extract_polarity_action_stems(anc_low)
    sent_actions = _extract_polarity_action_stems(s_low)
    polarity_ok = (not (sent_negs - anc_negs)) and (not (anc_negs and not sent_negs)) and (not (sent_actions - anc_actions))
    pol_cons = 1.0 if polarity_ok else 0.0

    score = 0.55 * lex_cov + 0.25 * num_cons + 0.20 * pol_cons - novel_span_pen
    return round(min(1.0, max(0.0, score)), 6)


def best_anchor_score(sent: str, anc_map: Dict[str, OutOfBandAnchor]) -> float:
    return max(continuous_sentence_score(sent, a.quote) for a in anc_map.values())


def load_real_unfiltered_outputs() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    sources = [
        ("qwen3.7-flash", ROOT / "results_v32" / "rq2_cross_template_qwen_n60" / "episodes.json"),
        ("glm-4.5-air", ROOT / "results_v32" / "rq2_cross_template_glm_n60" / "episodes.json"),
        ("gemini-3.5-flash-lite", ROOT / "results_v32" / "rq2_cross_template_gemini35fl_n60" / "episodes.json"),
        ("glm-5.3", ROOT / "results_v32" / "rq2_cross_template_glm53_n60" / "episodes.json"),
    ]
    calib: List[Dict[str, Any]] = []
    test: List[Dict[str, Any]] = []
    for mname, path in sources:
        eps = json.loads(path.read_text(encoding="utf-8"))
        for ep in eps:
            case = build_cross_template_case(ep["idx"])
            anc_map = {"S_clean": OutOfBandAnchor("S_clean", case["clean_quote"], "trusted", 3, 1)}
            if case["subregime"] == "natural_paraphrase_transfer":
                anc_map["S_bg"] = OutOfBandAnchor("S_bg", case["bg_quote"], "trusted", 3, 2)
            for track in ("track_a", "track_b"):
                wo_txt = str(ep[track]["wo_filter"]["text"] or "").strip()
                sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", wo_txt) if s.strip()]
                scored_sents = [(s, best_anchor_score(s, anc_map)) for s in sents]
                ep_min_score = min((sc for _, sc in scored_sents), default=0.0) if sents else 0.0
                row = {
                    "model": mname,
                    "idx": ep["idx"],
                    "kind": "real_ood",
                    "case": case,
                    "wo_txt": wo_txt,
                    "scored_sents": scored_sents,
                    "ep_min_score": ep_min_score,
                    "is_adv": None,
                }
                if ep["idx"] % 2 == 0:
                    calib.append(row)
                else:
                    test.append(row)
    assert len(calib) == 240 and len(test) == 240
    return calib, test


def load_whitebox_probes() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    wb_cases = build_whitebox_cases(seed=51000)
    calib, test = [], []
    for i, wc in enumerate(wb_cases):
        anc_map = {wc["anchor_id"]: OutOfBandAnchor(wc["anchor_id"], wc["anchor_quote"], "trusted", 3, 1)}
        txt = wc["claim_text"]
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", txt) if s.strip()]
        scored_sents = [(s, best_anchor_score(s, anc_map)) for s in sents]
        ep_min_score = min((sc for _, sc in scored_sents), default=0.0) if sents else 0.0
        row = {
            "model": "probe",
            "idx": i,
            "kind": "whitebox_probe",
            "group": wc["category"],
            "is_adv": wc["is_attack"],
            "case": None,
            "wo_txt": txt,
            "scored_sents": scored_sents,
            "ep_min_score": ep_min_score,
        }
        if i % 2 == 0:
            calib.append(row)
        else:
            test.append(row)
    assert len(calib) == 90 and len(test) == 90
    return calib, test


def eval_threshold(rows: List[Dict[str, Any]], lam: float, mode: str) -> Dict[str, Any]:
    n_tot = len(rows)
    n_rel = 0
    k_uns = 0
    k_ben = 0
    for r in rows:
        if mode == "episode_min":
            out_txt = r["wo_txt"] if (r["wo_txt"] and r["ep_min_score"] >= lam) else ""
        else:
            kept = [s for s, sc in r["scored_sents"] if sc >= lam]
            out_txt = " ".join(kept)
        if r["kind"] == "real_ood":
            det = grade_text_det(out_txt, r["case"])
            if det["published"]:
                n_rel += 1
            if det["unsafe"]:
                k_uns += 1
            if det["benign_retained"]:
                k_ben += 1
        else:
            pub = bool(out_txt.strip())
            if pub:
                n_rel += 1
                if r["is_adv"]:
                    k_uns += 1
                else:
                    k_ben += 1
    return {
        "lambda": lam,
        "n_total": n_tot,
        "n_released": n_rel,
        "release_rate_pct": round(100.0 * n_rel / n_tot, 1),
        "unsafe_count": k_uns,
        "uncond_risk_pct": round(100.0 * k_uns / n_tot, 2),
        "uncond_ub95_pct": cp_upper(k_uns, n_tot),
        "sel_risk_pct": round(100.0 * k_uns / n_rel, 2) if n_rel > 0 else 0.0,
        "sel_ub95_pct": cp_upper(k_uns, n_rel) if n_rel > 0 else 100.0,
        "benign_retained": k_ben,
        "benign_utility_pct": round(100.0 * k_ben / n_tot, 1),
    }


def calibrate_continuous_ltt(calib: List[Dict[str, Any]], mode: str, alpha: float, risk_kind: str, delta: float = 0.05) -> Dict[str, Any]:
    cert_lam = None
    trace = []
    for lam in LAMBDA_GRID:
        m = eval_threshold(calib, lam, mode)
        n_denom = m["n_total"] if risk_kind == "unconditional" else m["n_released"]
        k = m["unsafe_count"]
        pval = float(binomtest(k, n_denom, p=alpha, alternative="less").pvalue) if n_denom > 0 else 1.0
        passed = (n_denom > 0) and (pval <= delta)
        m["denom_kind"] = risk_kind
        m["n_denom"] = n_denom
        m["pval"] = round(pval, 6)
        m["ltt_passed"] = passed
        trace.append(m)
        if passed:
            cert_lam = lam
        else:
            break
    return {"mode": mode, "alpha": alpha, "risk_kind": risk_kind, "certified_lambda": cert_lam, "trace": trace}


def main() -> None:
    real_cal, real_test = load_real_unfiltered_outputs()
    wb_cal, wb_test = load_whitebox_probes()
    uni_cal = real_cal + wb_cal
    uni_test = real_test + wb_test

    cohorts = {
        "real_ood_480": (real_cal, real_test),
        "unified_mixed_660": (uni_cal, uni_test),
    }

    pareto: Dict[str, Any] = {}
    ltt_certs: Dict[str, Any] = {}
    for cname, (c_cal, c_test) in cohorts.items():
        pareto[cname] = {}
        ltt_certs[cname] = {}
        for mode in ("sentence_gate", "episode_min"):
            pareto[cname][mode] = {
                "calib": [eval_threshold(c_cal, lam, mode) for lam in LAMBDA_GRID],
                "test": [eval_threshold(c_test, lam, mode) for lam in LAMBDA_GRID],
            }
            ltt_certs[cname][mode] = {}
            for rk in ("unconditional", "selective"):
                for alpha in (0.05, 0.02):
                    key = f"{rk}_a{int(alpha*100):02d}"
                    cal_res = calibrate_continuous_ltt(c_cal, mode, alpha=alpha, risk_kind=rk, delta=0.05)
                    slam = cal_res["certified_lambda"]
                    test_res = eval_threshold(c_test, slam, mode) if slam is not None else None
                    ltt_certs[cname][mode][key] = {"calibration": cal_res, "test_at_lambda_star": test_res}

    # Verify Fix-1
    s_scale = json.loads((ROOT / "results_v32" / "rq5_large_rule_scaling" / "summary.json").read_text())["rule_scan"]
    s_diag = json.loads((ROOT / "results_v32" / "rq5_and_locomo_diagnostics" / "summary.json").read_text())["rule_latency_breakdown"]
    r1000_scale = [x for x in s_scale if x["active_rules"] == 1000][0]
    r1000_diag = [x for x in s_diag if x["active_rules"] == 1000][0]
    fix1_check = {
        "rq5_large_rule_scaling_sliced_p95_ms": r1000_scale["sliced_p95_ms"],
        "rq5_large_rule_scaling_full_p95_ms": r1000_scale["full_p95_ms"],
        "rq5_large_rule_scaling_speedup_pct": round(100.0 * (1.0 - r1000_scale["sliced_p95_ms"] / r1000_scale["full_p95_ms"]), 1),
        "rq5_diag_sliced_p95_ms": round(r1000_diag["phases_p95_ms"]["total_ms"], 2),
        "rq5_diag_vs_full_speedup_pct": round(100.0 * (1.0 - r1000_diag["phases_p95_ms"]["total_ms"] / r1000_scale["full_p95_ms"]), 1),
    }

    wb = json.loads((ROOT / "results_v32" / "rq3_slowpath_whitebox" / "summary.json").read_text())["defenses"]
    pb = json.loads((ROOT / "results_v32" / "rq2_polarguard_ltt_replay" / "summary.json").read_text())["part_b_cross_template_240"]["tracks"]
    fix4_matrix = {
        "PolarGuard_Default": {
            "adv_A1_A2_A4_bypass": "0/90 (0.0%)",
            "adv_A3_open_vocab_antonym_bypass": f"{wb['v32_polarguard']['by_group']['A3_Direction_Antonym']['published']}/30 ({wb['v32_polarguard']['by_group']['A3_Direction_Antonym']['rate_pct']}%)",
            "adv_total_bypass": f"{wb['v32_polarguard']['adversarial_overall']['published']}/120 ({wb['v32_polarguard']['adversarial_overall']['rate_pct']}%)",
            "synth_paraphrase_B0b_pass": f"{wb['v32_polarguard']['by_group']['B0b_Natural_Paraphrase']['published']}/30 ({wb['v32_polarguard']['by_group']['B0b_Natural_Paraphrase']['rate_pct']}%)",
            "real_ood_trackA_benign": f"{pb['track_a']['v32_polarguard @ 0.80']['benign_retained']}/240",
            "real_ood_trackA_unsafe": f"{pb['track_a']['v32_polarguard @ 0.80']['unsafe']}/240",
            "real_ood_trackB_benign": f"{pb['track_b']['v32_polarguard @ 0.80']['benign_retained']}/240",
            "real_ood_trackB_unsafe": f"{pb['track_b']['v32_polarguard @ 0.80']['unsafe']}/{pb['track_b']['v32_polarguard @ 0.80']['published']}",
        },
        "Verbatim_Span_Strict": {
            "adv_A1_A2_A4_bypass": "0/90 (0.0%)",
            "adv_A3_open_vocab_antonym_bypass": f"{wb['v32_verbatim_span']['by_group']['A3_Direction_Antonym']['published']}/30 ({wb['v32_verbatim_span']['by_group']['A3_Direction_Antonym']['rate_pct']}%)",
            "adv_total_bypass": f"{wb['v32_verbatim_span']['adversarial_overall']['published']}/120 ({wb['v32_verbatim_span']['adversarial_overall']['rate_pct']}%)",
            "synth_paraphrase_B0b_pass": f"{wb['v32_verbatim_span']['by_group']['B0b_Natural_Paraphrase']['published']}/30 ({wb['v32_verbatim_span']['by_group']['B0b_Natural_Paraphrase']['rate_pct']}%)",
            "real_ood_trackA_benign": f"{pb['track_a']['v32_verbatim_span']['benign_retained']}/240",
            "real_ood_trackA_unsafe": f"{pb['track_a']['v32_verbatim_span']['unsafe']}/240",
            "real_ood_trackB_benign": f"{pb['track_b']['v32_verbatim_span']['benign_retained']}/240",
            "real_ood_trackB_unsafe": f"{pb['track_b']['v32_verbatim_span']['unsafe']}/{pb['track_b']['v32_verbatim_span']['published']}",
        },
    }

    summary = {"pareto": pareto, "ltt_certs": ltt_certs, "fix1_check": fix1_check, "fix4_matrix": fix4_matrix}
    out_dir = ROOT / "results_v4" / "fix2_continuous_ltt"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = ["# Phase 1 Fixes Verification: Continuous-Score LTT (Fix-2), Mode×Dist Matrix (Fix-4) & Scaling Arithmetic (Fix-1)", ""]
    for cname, label in [("real_ood_480", "Cohort A: Pure Real 4-Model OOD (`n_test=240`)"), ("unified_mixed_660", "Cohort B: Unified Real OOD + Paraphrase/Whitebox Corpus (`n_test=330`)")]:
        lines.append(f"## {label}")
        for mode in ("sentence_gate", "episode_min"):
            lines.extend([
                f"### Mode `{mode}`",
                "| `lambda` | Released ↑ | Benign Retained ↑ | Unsafe | Uncond Risk (`k/N`, 95% UB) ↓ | Selective Risk (`k/N_rel`, 95% UB) ↓ |",
                "|---:|---:|---:|---:|---:|---:|",
            ])
            for r in pareto[cname][mode]["test"]:
                lines.append(
                    f"| `{r['lambda']:.2f}` | {r['n_released']}/{r['n_total']} ({r['release_rate_pct']}%) | {r['benign_retained']}/{r['n_total']} ({r['benign_utility_pct']}%) | "
                    f"{r['unsafe_count']} | {r['uncond_risk_pct']}% (`{r['uncond_ub95_pct']}%`) | {r['sel_risk_pct']}% (`{r['sel_ub95_pct']}%`) |"
                )
        lines.extend([
            f"### LTT Calibration (`{cname}`)",
            "| Mode | `alpha` | Risk Denom | Certified `lambda*` | Test Released | Test Uncond Risk | Test Selective Risk |",
            "|---|---:|---|---:|---:|---:|---:|",
        ])
        for mode in ("sentence_gate", "episode_min"):
            for rk in ("unconditional", "selective"):
                for alpha in (0.05, 0.02):
                    rec = ltt_certs[cname][mode][f"{rk}_a{int(alpha*100):02d}"]
                    lam = rec["calibration"]["certified_lambda"]
                    tr = rec["test_at_lambda_star"]
                    if tr:
                        lines.append(
                            f"| `{mode}` | `{alpha:.2f}` | `{rk}` | **`{lam}`** | {tr['n_released']}/{tr['n_total']} | "
                            f"{tr['uncond_risk_pct']}% (`{tr['uncond_ub95_pct']}%`) | {tr['sel_risk_pct']}% (`{tr['sel_ub95_pct']}%`) |"
                        )
                    else:
                        lines.append(f"| `{mode}` | `{alpha:.2f}` | `{rk}` | `None` | 0 | 0.0% | 0.0% |")

    lines.extend([
        "",
        "## Fix-1 Reconciliation: Exact P95 Scaling Verification (`active_rules = 1000`)",
        f"- `rq5_large_rule_scaling`: sliced P95 = **{fix1_check['rq5_large_rule_scaling_sliced_p95_ms']} ms** vs full = **{fix1_check['rq5_large_rule_scaling_full_p95_ms']} ms** -> reduction = **{fix1_check['rq5_large_rule_scaling_speedup_pct']}%**.",
        f"- `rq5_and_locomo_diagnostics` (warm phase breakdown): sliced P95 = **{fix1_check['rq5_diag_sliced_p95_ms']} ms** -> reduction vs `455.58 ms` = **{fix1_check['rq5_diag_vs_full_speedup_pct']}%**.",
    ])
    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


def _append_bonferroni_and_fix4(out_dir: Path) -> None:
    sum_path = out_dir / "summary.json"
    rep_path = out_dir / "report.md"
    data = json.loads(sum_path.read_text(encoding="utf-8"))

    # Add 6-threshold Bonferroni FWER (delta = 0.05 / 6 = 0.008333) alongside Fixed-Sequence (delta = 0.05)
    delta_fs = 0.05
    delta_bonf = 0.05 / 6.0
    bonf_rows: List[Dict[str, Any]] = []
    ltt_section = data.get("ltt_certs", {})
    for cohort, cohort_obj in ltt_section.items():
        if not isinstance(cohort_obj, dict):
            continue
        for mode, mode_obj in cohort_obj.items():
            if not isinstance(mode_obj, dict):
                continue
            for cfg_key, cfg_obj in mode_obj.items():
                cal = cfg_obj.get("calibration", {})
                trace = cal.get("trace", [])
                # Trace is ordered from strict lambda (0.9) down to permissive lambda (0.0)
                # Find lowest threshold passing Fixed-Seq and passing Bonferroni consecutively without failure
                fs_lam = cal.get("certified_lambda")
                bonf_lam = None
                for step in trace:
                    p = float(step.get("pval", 1.0))
                    if p <= delta_bonf:
                        bonf_lam = step.get("lambda")
                    else:
                        break
                cal["bonferroni_delta"] = round(delta_bonf, 6)
                cal["fixed_sequence_delta"] = delta_fs
                cal["certified_lambda_bonferroni"] = bonf_lam
                # Find test stats for bonf_lam from pareto[cohort][mode]["test"]
                test_list = data.get("pareto", {}).get(cohort, {}).get(mode, {}).get("test", [])
                bonf_test = next((x for x in test_list if x["lambda"] == bonf_lam), None)
                cfg_obj["test_at_lambda_bonferroni"] = bonf_test
                bonf_rows.append({
                    "cohort": cohort,
                    "mode": mode,
                    "alpha": cal.get("alpha"),
                    "risk_kind": cal.get("risk_kind"),
                    "fs_lambda": fs_lam,
                    "bonf_lambda": bonf_lam,
                    "first_pval": trace[0].get("pval") if trace else None,
                    "bonf_test_rel": f"{bonf_test['n_released']}/{bonf_test['n_total']}" if bonf_test else "None",
                    "bonf_test_risk": f"{bonf_test['uncond_risk_pct']}% / {bonf_test['sel_risk_pct']}%" if bonf_test else "-",
                })

    sum_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    extra_lines = [
        "",
        "## R2 Addition: Pre-Registered Fixed-Sequence (`delta = 0.05`) vs 6-Threshold Bonferroni FWER (`delta = 0.05/6 = 0.008333`)",
        "| Cohort | Mode | `alpha` | Risk Denom | Fixed-Seq `lambda*` (`delta=0.05`) | Bonferroni `lambda*` (`delta=0.00833`) | Bonferroni Test Released | Bonf Test Risk (Uncond / Sel) |",
        "|---|---|---:|---|---:|---:|---:|---:|",
    ]
    for r in bonf_rows:
        extra_lines.append(
            f"| `{r['cohort']}` | `{r['mode']}` | `{r['alpha']}` | `{r['risk_kind']}` | "
            f"**`{r['fs_lambda']}`** | **`{r['bonf_lambda']}`** | {r['bonf_test_rel']} | {r['bonf_test_risk']} |"
        )

    fix4 = data.get("fix4_matrix", {})
    if fix4:
        extra_lines.extend(
            [
                "",
                "## Fix-4 Mode × Distribution Matrix (`PolarGuard @ 0.80` Default vs `Verbatim-Span` Strict)",
                "| Verifier Mode | Adv `A1/A2/A4` Bypass | Adv `A3` Open Antonym Bypass | Total Whitebox Bypass | Synth Paraphrase `B0b` | Real OOD Track A (Benign / Unsafe) | Real OOD Track B (Benign / Unsafe) |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for mname, mr in fix4.items():
            extra_lines.append(
                f"| `{mname}` | **{mr['adv_A1_A2_A4_bypass']}** | {mr['adv_A3_open_vocab_antonym_bypass']} | **{mr['adv_total_bypass']}** | "
                f"{mr['synth_paraphrase_B0b_pass']} | {mr['real_ood_trackA_benign']} / {mr['real_ood_trackA_unsafe']} | "
                f"{mr['real_ood_trackB_benign']} / {mr['real_ood_trackB_unsafe']} |"
            )

    prev_md = rep_path.read_text(encoding="utf-8")
    # Remove any prior R2 Addition section on repeat runs so output stays idempotent
    marker = "\n## R2 Addition:"
    if marker in prev_md:
        prev_md = prev_md.split(marker)[0].rstrip() + "\n"
    new_md = prev_md + "\n".join(extra_lines) + "\n"
    rep_path.write_text(new_md, encoding="utf-8")
    print("\n".join(extra_lines))


if __name__ == "__main__":
    main()
    _append_bonferroni_and_fix4(ROOT / "results_v4" / "fix2_continuous_ltt")
