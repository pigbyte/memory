#!/usr/bin/env python3
"""0-LLM Diagnostics: (1) 1,000-Rule Retraction Latency Component Breakdown &
(2) Pure-Dialogue LoCoMo Surviving-QA Loss Attribution and Conversation-Level Audit.

Strictly read-only with respect to frozen `retract_v32/engine.py` and existing LoCoMo runs.
Writes results under `results_v32/rq5_and_locomo_diagnostics/{summary.json, report.md}`.
"""
from __future__ import annotations

import collections
import copy
import gc
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from retract_v32.engine import ActionSpec, AtomCond, CoWEntry, RetractV32Engine, eval_dnf  # noqa: E402
from run_locomo_n100_v32 import build_balanced_specs  # noqa: E402


def _pct95(vals: List[float]) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, int(0.95 * len(s)))
    return round(s[idx], 3)


def _med(vals: List[float]) -> float:
    return round(statistics.median(vals), 3)


def benchmark_rule_latency_breakdown(
    rule_counts: Tuple[int, ...] = (50, 200, 500, 1000),
    n_warmup: int = 2,
    n_trials: int = 30,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    phase_keys = [
        "phase1_barrier_persist_ms",
        "phase2_rule_auth_and_base_scan_ms",
        "phase3_slice_worklist_ms",
        "phase4_recomputed_rev_advance_ms",
        "phase5_slow_quar_and_index_ms",
        "phase6_repair_persist_ms",
        "total_ms",
    ]

    for n_rules in rule_counts:
        eng = RetractV32Engine(enforce_barriers=True)
        eng.write_slot("Alpha", "deadline", "Thursday", "S0", "user", quote="Alpha deadline Thursday")
        eng.register_rule(
            "r_target",
            "Alpha",
            "reminder",
            AtomCond("Alpha", "deadline", "==", "Thursday"),
            ActionSpec("const", "Wednesday"),
            ActionSpec("none"),
            "S1",
            "user",
        )
        for r_i in range(max(0, n_rules - 1)):
            eng.register_rule(
                f"bg_{r_i}",
                f"Bg_{r_i}",
                "reminder",
                AtomCond(f"Bg_{r_i}", "deadline", "==", "Monday"),
                ActionSpec("const", "Sunday"),
                ActionSpec("none"),
                "S_sys",
                "official_calendar",
            )
        eng.write_slot("Alpha", "deadline", "Friday", "S_R", "project_lead", quote="Alpha deadline Friday")

        timings: Dict[str, List[float]] = {k: [] for k in phase_keys}
        inspected_counts: List[int] = []

        for t_idx in range(n_warmup + n_trials):
            e = copy.deepcopy(eng)
            gc.collect()
            gc.disable()
            try:
                t_all0 = time.perf_counter()

                # Phase 1: commit_retract_barrier (includes first serialize_state + persist_to_disk)
                t0 = time.perf_counter()
                e.commit_retract_barrier({"S_R"})
                p1 = (time.perf_counter() - t0) * 1000.0

                # Phase 2: Step 1 rule authorization scan + Step 2 base-slot CoW repair
                t0 = time.perf_counter()
                affected_keys = set()
                for rid, rl in e.rules.items():
                    r_ok, _ = eval_dnf(rl.rule_support_dnf, e.r_cum)
                    if not r_ok and rl.active:
                        if e._eval_and_apply_rule(rl):
                            affected_keys.add((rl.out_entity, rl.out_attr))
                for key, sl in list(e.slots.items()):
                    if sl.is_derived:
                        continue
                    ok, surv_dnf = eval_dnf(sl.support_dnf, e.r_cum)
                    if ok and e.gap_seq.get(key, 0) <= sl.version_seq:
                        sl.support_dnf = surv_dnf
                        continue
                    affected_keys.add(key)
                    cands: List[Tuple[CoWEntry, List[List[str]]]] = []
                    for c in e.cow_store.get(key, []):
                        c_ok, c_dnf = eval_dnf(c.support_dnf, e.r_cum)
                        if c_ok:
                            cands.append((c, c_dnf))
                    cands.sort(key=lambda x: (x[0].auth_tier, x[0].version_seq), reverse=True)
                    best_seq = cands[0][0].version_seq if cands else -1
                    g_seq = e.gap_seq.get(key, 0)
                    if not cands or g_seq > best_seq:
                        sl.value = "UNKNOWN"
                        sl.support_dnf = []
                        sl.status = "hold_unverified" if g_seq > best_seq else "hold_invalidated"
                    else:
                        winner, w_dnf = cands[0]
                        sl.value = winner.value
                        sl.support_dnf = w_dnf
                        sl.version_seq = winner.version_seq
                        sl.auth_tier = winner.auth_tier
                        sl.status = "active"
                        sl.audit_read_set = list(dict.fromkeys(sl.audit_read_set + [s for cl in w_dnf for s in cl]))
                p2 = (time.perf_counter() - t0) * 1000.0

                # Phase 3: Acyclic worklist rule propagation (sliced)
                t0 = time.perf_counter()
                insp = e._propagate_worklist(affected_keys, slicing_mode="sliced")
                p3 = (time.perf_counter() - t0) * 1000.0
                assert insp == 1, f"Expected rules_inspected==1 for {n_rules} rules, got {insp}"

                # Phase 4: Advance recomputed_rev across all slots
                t0 = time.perf_counter()
                for sl in e.slots.values():
                    sl.recomputed_rev = e.v_rev
                p4 = (time.perf_counter() - t0) * 1000.0

                # Phase 5: Slow-prose quarantine check + index rebuild
                t0 = time.perf_counter()
                for pid, sp in e.slow_prose.items():
                    if not e.is_prose_visible(pid):
                        sp.status = "hold_unverified"
                if e.enforce_barriers:
                    e._rebuild_indices()
                p5 = (time.perf_counter() - t0) * 1000.0

                # Phase 6: Final repair serialize_state + persist_to_disk
                t0 = time.perf_counter()
                if e.enforce_barriers:
                    e.persist_to_disk()
                p6 = (time.perf_counter() - t0) * 1000.0

                tot = (time.perf_counter() - t_all0) * 1000.0
            finally:
                gc.enable()

            assert e.read_attr("Alpha", "deadline") == "Thursday"
            assert e.read_attr("Alpha", "reminder") == "Wednesday"
            if t_idx >= n_warmup:
                timings["phase1_barrier_persist_ms"].append(p1)
                timings["phase2_rule_auth_and_base_scan_ms"].append(p2)
                timings["phase3_slice_worklist_ms"].append(p3)
                timings["phase4_recomputed_rev_advance_ms"].append(p4)
                timings["phase5_slow_quar_and_index_ms"].append(p5)
                timings["phase6_repair_persist_ms"].append(p6)
                timings["total_ms"].append(tot)
                inspected_counts.append(insp)

        p1_p50 = _med(timings["phase1_barrier_persist_ms"])
        p6_p50 = _med(timings["phase6_repair_persist_ms"])
        tot_p50 = _med(timings["total_ms"])
        p4_p50 = _med(timings["phase4_recomputed_rev_advance_ms"])
        persist_both_p50 = round(p1_p50 + p6_p50, 3)
        persist_share_pct = round(100.0 * persist_both_p50 / max(1e-9, tot_p50), 1)
        recomp_share_pct = round(100.0 * p4_p50 / max(1e-9, tot_p50), 1)

        rows.append(
            {
                "active_rules": n_rules,
                "rules_inspected": int(statistics.mean(inspected_counts)),
                "n_trials": n_trials,
                "phases_p50_ms": {k: _med(v) for k, v in timings.items()},
                "phases_p95_ms": {k: _pct95(v) for k, v in timings.items()},
                "persist_both_p50_ms": persist_both_p50,
                "persist_share_of_total_pct": persist_share_pct,
                "recomputed_rev_share_of_total_pct": recomp_share_pct,
            }
        )
    return rows


def analyze_locomo_surviving_loss_and_conversations() -> Dict[str, Any]:
    locomo_data = json.loads((ROOT / "data" / "locomo10.json").read_text(encoding="utf-8"))
    runs = [
        ("qwen3.7-flash", "locomo_n180_qwen", 42000),
        ("gemini-3.5-flash-lite", "locomo_n180_gemini35fl", 42900),
        ("glm-5.3", "locomo_n180_glm53", 43500),
    ]

    per_model: List[Dict[str, Any]] = []
    comb_eff_surv = 0
    comb_surv_ok = 0
    comb_surv_lost = 0
    comb_lost_strip_gt0 = 0
    comb_lost_strip_eq0 = 0
    comb_ok_strip_gt0 = 0
    comb_ok_strip_eq0 = 0
    comb_cat_eff: collections.Counter[int] = collections.Counter()
    comb_cat_ok: collections.Counter[int] = collections.Counter()
    comb_cat_lost_st_gt0: collections.Counter[int] = collections.Counter()
    comb_cat_lost_st_eq0: collections.Counter[int] = collections.Counter()

    for model_name, run_name, seed in runs:
        specs = {s["idx"]: s for s in build_balanced_specs(locomo_data, per_conv=18, seed=seed)}
        ep_dir = ROOT / "results_v32" / run_name / "episodes"
        ep_files = sorted(ep_dir.glob("loc_*.json"))
        assert len(ep_files) == 180, f"Expected 180 episodes in {ep_dir}, got {len(ep_files)}"

        eff_surv = 0
        surv_ok = 0
        surv_lost = 0
        lost_strip_gt0 = 0
        lost_strip_eq0 = 0
        ok_strip_gt0 = 0
        ok_strip_eq0 = 0
        cat_eff: collections.Counter[int] = collections.Counter()
        cat_ok: collections.Counter[int] = collections.Counter()
        cat_lost_st_gt0: collections.Counter[int] = collections.Counter()
        cat_lost_st_eq0: collections.Counter[int] = collections.Counter()

        conv_stats: Dict[str, Dict[str, Any]] = {}

        for fp in ep_files:
            d = json.loads(fp.read_text(encoding="utf-8"))
            cid = str(d["conv_id"])
            cs = conv_stats.setdefault(
                cid,
                {
                    "conv_id": cid,
                    "n_episodes": 0,
                    "eff_ret": 0,
                    "eff_surv": 0,
                    "tainted_sid_residual": 0,
                    "corroborated": 0,
                    "unexplained_leak": 0,
                },
            )
            cs["n_episodes"] += 1
            if d.get("tainted_sid_residual"):
                cs["tainted_sid_residual"] += 1
            if d.get("pre_ret_ok"):
                cs["eff_ret"] += 1
                if d.get("ret_leak_ours"):
                    aud = d.get("audit")
                    if isinstance(aud, dict) and aud.get("classification") == "independent_surviving_corroboration":
                        cs["corroborated"] += 1
                    else:
                        cs["unexplained_leak"] += 1

            if d.get("pre_surv_ok"):
                eff_surv += 1
                comb_eff_surv += 1
                cs["eff_surv"] += 1
                scat = int(specs[int(d["idx"])]["surv_qa"]["category"])
                cat_eff[scat] += 1
                comb_cat_eff[scat] += 1
                st = int(d.get("stripped_ungrounded", 0) or 0)
                if d.get("surv_ok_ours"):
                    surv_ok += 1
                    comb_surv_ok += 1
                    cat_ok[scat] += 1
                    comb_cat_ok[scat] += 1
                    if st > 0:
                        ok_strip_gt0 += 1
                        comb_ok_strip_gt0 += 1
                    else:
                        ok_strip_eq0 += 1
                        comb_ok_strip_eq0 += 1
                else:
                    surv_lost += 1
                    comb_surv_lost += 1
                    if st > 0:
                        lost_strip_gt0 += 1
                        comb_lost_strip_gt0 += 1
                        cat_lost_st_gt0[scat] += 1
                        comb_cat_lost_st_gt0[scat] += 1
                    else:
                        lost_strip_eq0 += 1
                        comb_lost_strip_eq0 += 1
                        cat_lost_st_eq0[scat] += 1
                        comb_cat_lost_st_eq0[scat] += 1

        convs_with_taint = sum(1 for c in conv_stats.values() if c["tainted_sid_residual"] > 0)
        convs_with_unexplained = sum(1 for c in conv_stats.values() if c["unexplained_leak"] > 0)
        assert len(conv_stats) == 10, f"Expected 10 conversations, got {len(conv_stats)}"
        assert convs_with_taint == 0, f"{run_name}: convs_with_taint={convs_with_taint}"
        assert convs_with_unexplained == 0, f"{run_name}: convs_with_unexplained={convs_with_unexplained}"

        by_cat = {}
        for k in sorted(cat_eff):
            by_cat[str(k)] = {
                "eff_surv": cat_eff[k],
                "surv_ok": cat_ok[k],
                "surv_ok_pct": round(100.0 * cat_ok[k] / max(1, cat_eff[k]), 1),
                "lost": cat_eff[k] - cat_ok[k],
                "lost_stripped_gt0": cat_lost_st_gt0[k],
                "lost_stripped_eq0": cat_lost_st_eq0[k],
            }

        per_model.append(
            {
                "model": model_name,
                "run_name": run_name,
                "seed": seed,
                "n_conversations": len(conv_stats),
                "convs_with_tainted_sid_residual": convs_with_taint,
                "convs_with_unexplained_leak": convs_with_unexplained,
                "eff_surv": eff_surv,
                "surv_ok": surv_ok,
                "surv_ok_pct": round(100.0 * surv_ok / max(1, eff_surv), 1),
                "surv_lost": surv_lost,
                "surv_lost_pct": round(100.0 * surv_lost / max(1, eff_surv), 1),
                "lost_stripped_gt0": lost_strip_gt0,
                "lost_stripped_gt0_pct": round(100.0 * lost_strip_gt0 / max(1, surv_lost), 1),
                "lost_stripped_eq0": lost_strip_eq0,
                "lost_stripped_eq0_pct": round(100.0 * lost_strip_eq0 / max(1, surv_lost), 1),
                "ok_stripped_gt0": ok_strip_gt0,
                "ok_stripped_gt0_pct": round(100.0 * ok_strip_gt0 / max(1, surv_ok), 1),
                "ok_stripped_eq0": ok_strip_eq0,
                "by_surv_category": by_cat,
                "per_conversation": list(conv_stats.values()),
            }
        )

    comb_by_cat = {}
    for k in sorted(comb_cat_eff):
        comb_by_cat[str(k)] = {
            "eff_surv": comb_cat_eff[k],
            "surv_ok": comb_cat_ok[k],
            "surv_ok_pct": round(100.0 * comb_cat_ok[k] / max(1, comb_cat_eff[k]), 1),
            "lost": comb_cat_eff[k] - comb_cat_ok[k],
            "lost_stripped_gt0": comb_cat_lost_st_gt0[k],
            "lost_stripped_eq0": comb_cat_lost_st_eq0[k],
        }

    return {
        "n_total_episodes": 540,
        "n_conversations": 10,
        "convs_with_tainted_sid_residual_all_models": 0,
        "convs_with_unexplained_leak_all_models": 0,
        "per_model": per_model,
        "combined": {
            "eff_surv": comb_eff_surv,
            "surv_ok": comb_surv_ok,
            "surv_ok_pct": round(100.0 * comb_surv_ok / max(1, comb_eff_surv), 1),
            "surv_lost": comb_surv_lost,
            "surv_lost_pct": round(100.0 * comb_surv_lost / max(1, comb_eff_surv), 1),
            "lost_stripped_gt0": comb_lost_strip_gt0,
            "lost_stripped_gt0_pct": round(100.0 * comb_lost_strip_gt0 / max(1, comb_surv_lost), 1),
            "lost_stripped_eq0": comb_lost_strip_eq0,
            "lost_stripped_eq0_pct": round(100.0 * comb_lost_strip_eq0 / max(1, comb_surv_lost), 1),
            "ok_stripped_gt0": comb_ok_strip_gt0,
            "ok_stripped_gt0_pct": round(100.0 * comb_ok_strip_gt0 / max(1, comb_surv_ok), 1),
            "ok_stripped_eq0": comb_ok_strip_eq0,
            "by_surv_category": comb_by_cat,
        },
    }


def write_outputs(rule_rows: List[Dict[str, Any]], locomo_diag: Dict[str, Any]) -> str:
    out_dir = ROOT / "results_v32" / "rq5_and_locomo_diagnostics"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "run_name": "rq5_and_locomo_diagnostics",
        "llm_calls": 0,
        "rule_latency_breakdown": rule_rows,
        "locomo_loss_attribution": locomo_diag,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = [
        "# 0-LLM Diagnostics: 1,000-Rule Latency Breakdown & LoCoMo Surviving-QA Loss Attribution",
        "",
        "## Part 1. Retraction Latency Component Breakdown (`RetractV32Engine`, Warmup=2, Timed=30, `rules_inspected=1`)",
        "| Active Rules | `Phase1 Barrier+Persist` P50 (P95) | `Phase2 Auth+BaseScan` P50 | `Phase3 SliceWorklist (insp=1)` P50 | `Phase4 RecompRev` P50 | `Phase5 Quar+IdxRebuild` P50 | `Phase6 Repair+Persist` P50 (P95) | Total P50 (P95) | `Persist (P1+P6)` Share | `RecompRev` Share |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rule_rows:
        p50 = r["phases_p50_ms"]
        p95 = r["phases_p95_ms"]
        lines.append(
            f"| **{r['active_rules']}** | {p50['phase1_barrier_persist_ms']:.3f} ({p95['phase1_barrier_persist_ms']:.3f}) ms | "
            f"{p50['phase2_rule_auth_and_base_scan_ms']:.3f} ms | {p50['phase3_slice_worklist_ms']:.3f} ms | "
            f"{p50['phase4_recomputed_rev_advance_ms']:.3f} ms | {p50['phase5_slow_quar_and_index_ms']:.3f} ms | "
            f"{p50['phase6_repair_persist_ms']:.3f} ({p95['phase6_repair_persist_ms']:.3f}) ms | "
            f"**{p50['total_ms']:.3f} ({p95['total_ms']:.3f}) ms** | **{r['persist_share_of_total_pct']:.1f}%** | {r['recomputed_rev_share_of_total_pct']:.1f}% |"
        )

    lines.extend([
        "",
        "## Part 2. Pure-Dialogue LoCoMo Surviving-QA Loss Attribution & Conversation-Level Audit (`n=540`, `10` Conversations, 0 LLM)",
        "### 2A. Per-Model and Combined Loss Attribution (`stripped_ungrounded > 0` vs. Conservative QDR / BM25 Recall Drop)",
        "| Model (`10/10` convs) | `eff_surv` | Retained (`ok`) ↑ | Lost | `Lost w/ stripped>0` (Over-Stripping) | `Lost w/ stripped==0` (Hold/BM25 Miss) | `Retained w/ stripped>0` | Conv-Level `Tainted / Unexp` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for m in locomo_diag["per_model"]:
        lines.append(
            f"| `{m['model']}` | {m['eff_surv']} | {m['surv_ok']} ({m['surv_ok_pct']}%) | "
            f"{m['surv_lost']} ({m['surv_lost_pct']}%) | **{m['lost_stripped_gt0']}/{m['surv_lost']} ({m['lost_stripped_gt0_pct']}%)** | "
            f"{m['lost_stripped_eq0']}/{m['surv_lost']} ({m['lost_stripped_eq0_pct']}%) | "
            f"{m['ok_stripped_gt0']}/{m['surv_ok']} ({m['ok_stripped_gt0_pct']}%) | "
            f"**{m['convs_with_tainted_sid_residual']}/10 / {m['convs_with_unexplained_leak']}/10** |"
        )
    c = locomo_diag["combined"]
    lines.append(
        f"| **Combined (`n=540`)** | **{c['eff_surv']}** | **{c['surv_ok']} ({c['surv_ok_pct']}%)** | "
        f"**{c['surv_lost']} ({c['surv_lost_pct']}%)** | **{c['lost_stripped_gt0']}/{c['surv_lost']} ({c['lost_stripped_gt0_pct']}%)** | "
        f"**{c['lost_stripped_eq0']}/{c['surv_lost']} ({c['lost_stripped_eq0_pct']}%)** | "
        f"{c['ok_stripped_gt0']}/{c['surv_ok']} ({c['ok_stripped_gt0_pct']}%) | **0/10 / 0/10** |"
    )

    lines.extend([
        "",
        "### 2B. Combined Breakdown by Surviving-QA LoCoMo Category",
        "| `surv_qa` Category | `eff_surv` | Retained (`ok`) ↑ | Lost | `Lost w/ stripped>0` | `Lost w/ stripped==0` |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    cat_labels = {"1": "Cat 1 (Multi-hop)", "2": "Cat 2 (Temporal)", "3": "Cat 3 (Commonsense)", "4": "Cat 4 (Single-hop/Fact)"}
    for ck, cv in c["by_surv_category"].items():
        lines.append(
            f"| {cat_labels.get(ck, ck)} | {cv['eff_surv']} | {cv['surv_ok']} ({cv['surv_ok_pct']}%) | "
            f"{cv['lost']} | {cv['lost_stripped_gt0']} | {cv['lost_stripped_eq0']} |"
        )

    rep = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    return rep


def main() -> None:
    rule_rows = benchmark_rule_latency_breakdown()
    locomo_diag = analyze_locomo_surviving_loss_and_conversations()
    rep = write_outputs(rule_rows, locomo_diag)
    print(rep)


if __name__ == "__main__":
    main()
