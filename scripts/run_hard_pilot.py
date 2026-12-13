#!/usr/bin/env python3
"""Run Hard-Compression Pilot (10-14 KB raw, <=25% byte budget, fair transitive baselines, EB-1/EB-2, budget pressure, Risk-Coverage curve) + P-tri."""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.agent_compact import answer_from_text, ingest_compact, render_memory_clean
from retract.eval_funnel import aggregate_pnat_metrics, format_pct_ci, is_correct_before, l2_recoverable_oracle, score_answer
from retract.generator import build_ptri_dataset
from retract.generator_hard import build_pnat_hard_dataset
from retract.llm import LLMClient, Ledger
from retract.repair import repair_DR
from retract.repair_hard import (
    build_EB1_text,
    build_EB2_text,
    repair_B1_hard,
    repair_B2_hard,
    repair_B5_hard,
    repair_V1_hard,
)
from retract.schema import HistoryEpisode
from retract.stopping import compute_risk_coverage_curve, episode_confidence_score


METHODS = ["B0", "B1", "DR", "EB2_raw", "EB1_2src", "B2_fair", "V1_fair", "Ours_B4", "Ours_B12"]


def run_single_hard(ep: HistoryEpisode, model: str, byte_ratio: float, rolling_rounds: int) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)

    t0 = time.perf_counter()
    nodes, source_meta, node_lineage, global_anchors, orig_to_opaque, storage = ingest_compact(
        ep, llm, batch_size=3, max_anchor_tokens=20, byte_budget_ratio=byte_ratio, rolling_rounds=rolling_rounds
    )
    t_ing = time.perf_counter() - t0
    rset = {orig_to_opaque[r] for r in ep.retract_ids}
    max_bytes = storage["total_bytes"]  # Equal-byte cap matched to OUR actual compressed size!

    total_anc = len(global_anchors)
    ver_anc = sum(1 for anc in global_anchors if anc.verified)

    # Fair baselines + Ours at tight budget (4) and standard budget (12)
    m_b1 = repair_B1_hard(nodes, rset, node_lineage)
    m_dr = repair_DR(nodes, rset, llm, ep.episode_id)
    m_b2 = repair_B2_hard(nodes, rset, node_lineage)
    m_v1, v1_tombs = repair_V1_hard(nodes, rset, node_lineage)

    eb1_text = build_EB1_text(nodes, rset, node_lineage, max_total_bytes=max_bytes)
    eb2_text = build_EB2_text(ep.sources, set(ep.retract_ids), max_total_bytes=max_bytes)

    m_b4, _, dec_b4, tel_b4 = repair_B5_hard(
        m_v1, v1_tombs, rset, node_lineage, llm, ep.episode_id, budget=4, method_tag="Ours_B4", global_anchors=global_anchors
    )
    m_b12, _, dec_b12, tel_b12 = repair_B5_hard(
        m_v1, v1_tombs, rset, node_lineage, llm, ep.episode_id, budget=12, method_tag="Ours_B12", global_anchors=global_anchors
    )

    rendered = {
        "B0": render_memory_clean(nodes),
        "B1": render_memory_clean(m_b1),
        "DR": render_memory_clean(m_dr),
        "EB2_raw": eb2_text,
        "EB1_2src": eb1_text,
        "B2_fair": render_memory_clean(m_b2),
        "V1_fair": render_memory_clean(m_v1),
        "Ours_B4": render_memory_clean(m_b4),
        "Ours_B12": render_memory_clean(m_b12),
    }
    raw_before_str = "\n".join(f"- [{s.source_id}] {s.text}" for s in ep.sources if not s.is_backdrop)

    # Deduplicate identical rendered views & evaluate concurrently
    unique_jobs: Dict[tuple, tuple] = {}
    for task in ep.tasks:
        unique_jobs[(raw_before_str, task.task_id)] = (raw_before_str, task, "oracle_raw")
        for m_name, m_str in rendered.items():
            key = (m_str, task.task_id)
            if key not in unique_jobs:
                unique_jobs[key] = (m_str, task, m_name)

    cache: Dict[tuple, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {
            ex.submit(answer_from_text, m_str, task, llm, m_lbl, ep.episode_id): key
            for key, (m_str, task, m_lbl) in unique_jobs.items()
        }
        for f in as_completed(futs):
            cache[futs[f]] = f.result()

    task_results: List[Dict[str, Any]] = []
    for task in ep.tasks:
        raw_pred = cache[(raw_before_str, task.task_id)]
        preds = {m: cache[(rendered[m], task.task_id)] for m in METHODS}
        scores = {m: score_answer(preds[m], task) for m in METHODS}
        in_v = is_correct_before(raw_pred, task) and is_correct_before(preds["B0"], task)
        l2 = l2_recoverable_oracle(
            m_v1,
            v1_tombs,
            ep,
            task,
            global_anchors=global_anchors,
            opaque_retract_ids=rset,
            orig_to_opaque=orig_to_opaque,
        )
        task_results.append(
            {
                "task_id": task.task_id,
                "category": task.category,
                "entity": task.entity,
                "attr": task.attr,
                "gt_before": task.gt_before,
                "gt_after": task.gt_after,
                "retracted_value": task.retracted_value,
                "in_valid_set": in_v,
                "preds": preds,
                "scores": scores,
                "l2_oracle": l2,
            }
        )

    evicted = storage.get("evicted_anchors", 0)
    stop_scores = {
        "V1_fair": 1.0,
        "EB1_2src": 1.0,
        "EB2_raw": 1.0,
        "Ours_B4": episode_confidence_score(tel_b4, evicted),
        "Ours_B12": episode_confidence_score(tel_b12, evicted),
    }

    return {
        "episode_id": ep.episode_id,
        "scenario": ep.scenario,
        "n_nodes": len(nodes),
        "n_assertions": sum(len(n.assertions) for n in nodes),
        "storage_bytes": storage,
        "anchor_stats": {"total": total_anc, "verified": ver_anc},
        "telemetry": {"Ours_B4": tel_b4, "Ours_B12": tel_b12},
        "stop_scores": stop_scores,
        "b12_decisions": dec_b12,
        "tasks": task_results,
        "ingest_s": round(t_ing, 1),
        "ledger": ledger.summarize(),
        "ledger_by_method": {m: ledger.summarize(m) for m in ["shared", "Ours_B4", "Ours_B12"]},
    }


def run_single_ptri_hard(ep: HistoryEpisode, model: str) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)

    nodes, _, node_lineage, global_anchors, orig_to_opaque, _ = ingest_compact(
        ep, llm, batch_size=2, max_anchor_tokens=20, byte_budget_ratio=None, rolling_rounds=1
    )
    rset = {orig_to_opaque[r] for r in ep.retract_ids}
    m_b2 = repair_B2_hard(nodes, rset, node_lineage)
    m_v1, v1_tombs = repair_V1_hard(nodes, rset, node_lineage)
    m_b12, _, decs, tel = repair_B5_hard(
        m_v1, v1_tombs, rset, node_lineage, llm, ep.episode_id, budget=12, method_tag="Ours_B12", global_anchors=global_anchors
    )
    rem_decs = [d for d in decs if "remind" in str(d.get("text", "")).lower()]
    action = rem_decs[-1]["action"] if rem_decs else "NoCandidate"

    rem_task = [t for t in ep.tasks if t.attr == "reminder"][0]
    preds = {
        "B2_fair": answer_from_text(render_memory_clean(m_b2), rem_task, llm, "B2_fair", ep.episode_id),
        "Ours_B12": answer_from_text(render_memory_clean(m_b12), rem_task, llm, "Ours_B12", ep.episode_id),
    }
    scores = {m: score_answer(p, rem_task) for m, p in preds.items()}
    return {
        "episode_id": ep.episode_id,
        "scenario": ep.scenario,
        "expected_action": ep.triplet_expected_action,
        "action": action,
        "decisions": decs,
        "rem_scores": scores,
        "ledger": ledger.summarize(),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="pilot_hard")
    ap.add_argument("--model", type=str, default="qwen3.7-flash")
    ap.add_argument("--n-pnat", type=int, default=24)
    ap.add_argument("--n-ptri", type=int, default=20)
    ap.add_argument("--byte-ratio", type=float, default=0.25)
    ap.add_argument("--rolling-rounds", type=int, default=4)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=777)
    args = ap.parse_args()

    out_dir = ROOT / "results" / args.run_name
    pnat_dir = out_dir / "pnat"
    ptri_dir = out_dir / "ptri"
    pnat_dir.mkdir(parents=True, exist_ok=True)
    ptri_dir.mkdir(parents=True, exist_ok=True)

    pnat_eps = build_pnat_hard_dataset(
        n_episodes=args.n_pnat, seed=args.seed, backdrop_path=str(ROOT / "data" / "locomo10.json"), n_backdrop=16
    )
    ptri_eps = build_ptri_dataset(n_groups=args.n_ptri, seed=args.seed + 100)

    t0 = time.perf_counter()
    pnat_results: List[Dict[str, Any]] = []
    todo_pnat = []
    for ep in pnat_eps:
        cp = pnat_dir / f"{ep.episode_id}.json"
        if cp.exists():
            pnat_results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo_pnat.append(ep)

    print(f"[P-nat-hard r={args.rolling_rounds}] {len(pnat_results)} cached, {len(todo_pnat)} to run (workers={args.workers})...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_hard, ep, args.model, args.byte_ratio, args.rolling_rounds): ep for ep in todo_pnat}
        for fut in as_completed(futs):
            ep = futs[fut]
            res = fut.result()
            (pnat_dir / f"{ep.episode_id}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
            pnat_results.append(res)
            sb = res["storage_bytes"]
            print(
                f"  done {ep.episode_id} | nodes={res['n_nodes']} bytes={sb['total_bytes']}/{sb['raw_all_bytes']}B "
                f"({100*sb['total_bytes']/max(1,sb['raw_all_bytes']):.1f}%) | B12_calls={res['telemetry']['Ours_B12']['calls_used']}",
                flush=True,
            )

    ptri_results: List[Dict[str, Any]] = []
    todo_ptri = []
    for ep in ptri_eps:
        cp = ptri_dir / f"{ep.episode_id}.json"
        if cp.exists():
            ptri_results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo_ptri.append(ep)

    print(f"[P-tri-hard] {len(ptri_results)} cached, {len(todo_ptri)} to run (workers={args.workers})...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_ptri_hard, ep, args.model): ep for ep in todo_ptri}
        for fut in as_completed(futs):
            ep = futs[fut]
            res = fut.result()
            (ptri_dir / f"{ep.episode_id}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
            ptri_results.append(res)
            print(f"  done {ep.episode_id} action={res['action']}", flush=True)

    # Aggregate metrics (remap V1->V1_fair, B5->Ours_B12 for funnel compatibility)
    for r in pnat_results:
        for t in r["tasks"]:
            t["scores"]["V1"] = t["scores"]["V1_fair"]
            t["scores"]["B5"] = t["scores"]["Ours_B12"]
            t["preds"]["V1"] = t["preds"]["V1_fair"]
            t["preds"]["B5"] = t["preds"]["Ours_B12"]

    agg = aggregate_pnat_metrics(pnat_results, METHODS)
    rc_b4 = compute_risk_coverage_curve(pnat_results, "Ours_B4")
    rc_b12 = compute_risk_coverage_curve(pnat_results, "Ours_B12")
    rc_v1 = compute_risk_coverage_curve(pnat_results, "V1_fair")
    rc_eb1 = compute_risk_coverage_curve(pnat_results, "EB1_2src")
    rc_eb2 = compute_risk_coverage_curve(pnat_results, "EB2_raw")

    payload = {
        "run_name": args.run_name,
        "model": args.model,
        "n_pnat": len(pnat_results),
        "n_ptri_groups": args.n_ptri,
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "pnat_summary": agg,
        "risk_coverage": {"V1_fair": rc_v1, "EB1_2src": rc_eb1, "EB2_raw": rc_eb2, "Ours_B4": rc_b4, "Ours_B12": rc_b12},
        "ptri_results": ptri_results,
    }
    (out_dir / "summary.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Markdown report
    lines = [f"# Hard-Compression Pilot Report: `{args.run_name}` ({args.model})", ""]
    lines.append(f"- P-nat-hard: {len(pnat_results)} episodes (16 LoCoMo chunks + target + 2 clean projects) | Byte cap: <= {int(args.byte_ratio*100)}% of raw text | P-tri: {args.n_ptri} groups")
    lines.append("")
    lines.append("## 1. Fair Method Comparison on P-nat-hard (Valid Set V, 95% cluster-bootstrap CI)")
    lines.append("| Method | Acc ↑ | Res ↓ | OverRetract (`chg-alt`) ↓ | Col-hard ↓ | Col-soft ↓ |")
    lines.append("|---|---|---|---|---|---|")
    for m in METHODS:
        ms = agg["methods"][m]
        lines.append(
            f"| {m} | {format_pct_ci(ms['Acc'])} | {format_pct_ci(ms['Res'])} | "
            f"{format_pct_ci(ms['OverRetract'])} | {format_pct_ci(ms['Col_hard'])} | {format_pct_ci(ms['Col_soft'])} |"
        )

    # Anti-dilution: Mixed-node subset (mixed / conflict / indep_dual) Col-hard & Col-soft
    mixed_eps = [r for r in pnat_results if r["scenario"] in ("mixed", "conflict", "indep_dual")]
    if mixed_eps:
        agg_mixed = aggregate_pnat_metrics(mixed_eps, METHODS)
        lines.append("")
        lines.append("## 1b. Anti-Dilution Subset (mixed / conflict / indep_dual only)")
        lines.append("| Method | Acc ↑ | Res ↓ | OverRetract ↓ | Mixed Col-hard ↓ | Mixed Col-soft ↓ |")
        lines.append("|---|---|---|---|---|---|")
        for m in METHODS:
            ms = agg_mixed["methods"][m]
            lines.append(
                f"| {m} | {format_pct_ci(ms['Acc'])} | {format_pct_ci(ms['Res'])} | "
                f"{format_pct_ci(ms['OverRetract'])} | {format_pct_ci(ms['Col_hard'])} | {format_pct_ci(ms['Col_soft'])} |"
            )

    f = agg["funnel"]
    lines.append("")
    lines.append("## 2. Four-Layer Funnel (Fair V1_fair -> Ours_B12)")
    lines.append(f"- **L1 (V1_fair errors on V)**: {f['L1_V1_errors']} — breakdown: {f['L1_by_type']}")
    lines.append(f"- **L2 (Recoverable from stored state)**: {f['L2_recoverable']} / {f['L1_V1_errors']} — breakdown: {f['L2_by_source']}")
    lines.append(f"- **L3 (Fixed by Ours_B12)**: {f['L3_B5_fixed']} / {f['L2_recoverable']} (regressions: {f['L3_B5_regressions']})")
    lines.append(f"- **L4 (Static gap)**: {f['L4_static_gap']}")

    lines.append("")
    lines.append("## 3. Triplet Cases (P-tri: Action Accuracy & Auto-Adjudication Rate)")
    for sc, exp_set in [("triplet_T1", {"Expand"}), ("triplet_T2", {"Keep", "Restore"}), ("triplet_T3", {"Undecided"})]:
        sub = [r for r in ptri_results if r["scenario"] == sc]
        if not sub:
            continue
        acts: Dict[str, int] = {}
        for r in sub:
            acts[r["action"]] = acts.get(r["action"], 0) + 1
        act_ok = sum(1 for r in sub if r["action"] in exp_set)
        auto_adj = sum(1 for r in sub if r["action"] != "Undecided")
        ok_b2 = sum(1 for r in sub if r["rem_scores"]["B2_fair"]["outcome"] == "correct")
        ok_ours = sum(1 for r in sub if r["rem_scores"]["Ours_B12"]["outcome"] == "correct")
        lines.append(
            f"- **{sc}** (expected `{sorted(exp_set)}`, n={len(sub)}): ActionAcc={act_ok}/{len(sub)} ({100*act_ok/len(sub):.1f}%), "
            f"AutoAdjRate={auto_adj}/{len(sub)} ({100*auto_adj/len(sub):.1f}%) | actions={acts} | TaskAcc: B2_fair={ok_b2}/{len(sub)}, Ours={ok_ours}/{len(sub)}"
        )

    lines.append("")
    lines.append("## 4. Selective Stopping Risk–Coverage (Auto-Stop Coverage vs Conditional Error Rate)")
    lines.append(f"- **V1_fair** (static stop): EpErr={rc_v1['overall_ep_err']*100:.1f}%, AURC={rc_v1['aurc']:.3f}")
    lines.append(f"- **EB1_2src** (equal-byte 2-src+quote): EpErr={rc_eb1['overall_ep_err']*100:.1f}%, AURC={rc_eb1['aurc']:.3f}")
    lines.append(f"- **EB2_raw** (equal-byte truncated raw): EpErr={rc_eb2['overall_ep_err']*100:.1f}%, AURC={rc_eb2['aurc']:.3f}")
    lines.append(f"- **Ours_B4** (budget=4): EpErr={rc_b4['overall_ep_err']*100:.1f}%, AURC={rc_b4['aurc']:.3f} | points={rc_b4['points']}")
    lines.append(f"- **Ours_B12** (budget=12): EpErr={rc_b12['overall_ep_err']*100:.1f}%, AURC={rc_b12['aurc']:.3f} | points={rc_b12['points']}")

    if pnat_results:
        n = len(pnat_results)
        avg_raw = sum(r["storage_bytes"]["raw_all_bytes"] for r in pnat_results) / n
        avg_tot = sum(r["storage_bytes"]["total_bytes"] for r in pnat_results) / n
        avg_meta = sum(r["storage_bytes"]["meta_bytes"] for r in pnat_results) / n
        avg_anc = sum(r["storage_bytes"]["anchor_bytes"] for r in pnat_results) / n
        avg_nodes = sum(r["n_nodes"] for r in pnat_results) / n
        avg_evict = sum(r["storage_bytes"]["evicted_anchors"] for r in pnat_results) / n
        raw_t = sum(r["storage_bytes"].get("raw_anc_total", r["anchor_stats"]["total"]) for r in pnat_results)
        raw_v = sum(r["storage_bytes"].get("raw_anc_verified", r["anchor_stats"]["verified"]) for r in pnat_results)
        lines.append("")
        lines.append("## 5. Real Compression & Verification Stats")
        lines.append(
            f"- Avg raw ALL bytes: {avg_raw:.0f}B -> Avg Ours total bytes: {avg_tot:.0f}B ({100*avg_tot/max(1,avg_raw):.1f}% of raw! meta={avg_meta:.0f}B, anchors={avg_anc:.0f}B)"
        )
        lines.append(
            f"- Avg surviving nodes: {avg_nodes:.1f} | Avg evicted anchors: {avg_evict:.1f} | Pre-eviction Sentence-ID verify rate: {raw_v}/{raw_t} = {100*raw_v/max(1,raw_t):.1f}%"
        )

    rep = "\n".join(lines)
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    print("\n" + rep)


if __name__ == "__main__":
    main()
