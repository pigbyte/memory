#!/usr/bin/env python3
"""Run RetractPilot (P-nat + P-tri) with real LLM API, per-episode checkpointing, and markdown report generation."""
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

from retract.agent import (
    answer_from_raw_sources,
    answer_task,
    compute_storage_bytes,
    ingest_and_compress,
)
from retract.eval_funnel import (
    aggregate_pnat_metrics,
    format_pct_ci,
    is_correct_before,
    l2_recoverable_oracle,
    score_answer,
)
from retract.generator import build_pnat_dataset, build_ptri_dataset
from retract.llm import LLMClient, Ledger
from retract.repair import repair_B0, repair_B1, repair_B2, repair_B5, repair_DR, repair_V1
from retract.schema import HistoryEpisode


METHODS = ["B0", "B1", "DR", "B2", "V1", "B5"]


def run_single_pnat(ep: HistoryEpisode, model: str, b5_budget: int) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)
    rset = set(ep.retract_ids)

    t_s = time.perf_counter()
    # 1. Ingest & multi-round natural LLM compression (raw text discarded after)
    nodes, source_meta = ingest_and_compress(ep, llm, batch_size=3, max_anchor_tokens=15)
    storage = compute_storage_bytes(nodes)
    print(f"  [{ep.episode_id}] ingest done in {time.perf_counter()-t_s:.1f}s (nodes={len(nodes)})", flush=True)

    # Compute anchor verification stats
    total_anc = sum(len(a.anchors) for n in nodes for a in n.assertions)
    ver_anc = sum(1 for n in nodes for a in n.assertions for anc in a.anchors if anc.verified)

    # 2. Run all repair methods on the compressed memory
    t_r = time.perf_counter()
    m_b0 = repair_B0(nodes)
    m_b1 = repair_B1(nodes, rset)
    m_dr = repair_DR(nodes, rset, llm, ep.episode_id)
    m_b2 = repair_B2(nodes, rset)
    m_v1, v1_tombs = repair_V1(nodes, rset)
    m_b5, b5_tombs, b5_decisions = repair_B5(
        m_v1, v1_tombs, rset, source_meta, llm, ep.episode_id, budget=b5_budget
    )
    print(f"  [{ep.episode_id}] repair (DR+B5) done in {time.perf_counter()-t_r:.1f}s (b5_decisions={len(b5_decisions)})", flush=True)

    views = {"B0": m_b0, "B1": m_b1, "DR": m_dr, "B2": m_b2, "V1": m_v1, "B5": m_b5}

    # 3. Evaluate all tasks concurrently with deduplication of identical memory strings
    from retract.agent import render_memory_for_answering

    rendered_views = {m_name: render_memory_for_answering(m_nodes) for m_name, m_nodes in views.items()}
    # Build unique (mem_key, task) jobs
    raw_mem_str = "\n".join(f"- [{s.source_id}] {s.text}" for s in ep.sources)
    unique_jobs: Dict[tuple, tuple] = {}  # (mem_str, task_id) -> (task, method_label, nodes_or_none)
    for task in ep.tasks:
        unique_jobs[(raw_mem_str, task.task_id)] = (task, "oracle_raw", None)
        for m_name, m_str in rendered_views.items():
            key = (m_str, task.task_id)
            if key not in unique_jobs:
                unique_jobs[key] = (task, m_name, views[m_name])

    cache_preds: Dict[tuple, Dict[str, Any]] = {}

    def _run_eval_job(key: tuple, val: tuple) -> tuple:
        task, m_label, m_nodes = val
        if m_nodes is None:
            pred = answer_from_raw_sources(ep.sources, set(), task, llm, method="oracle_raw", episode_id=ep.episode_id)
        else:
            pred = answer_task(m_nodes, task, llm, method=m_label, episode_id=ep.episode_id)
        return key, pred

    with ThreadPoolExecutor(max_workers=12) as eval_ex:
        eval_futs = [eval_ex.submit(_run_eval_job, k, v) for k, v in unique_jobs.items()]
        for ef in as_completed(eval_futs):
            k, pred = ef.result()
            cache_preds[k] = pred

    task_results: List[Dict[str, Any]] = []
    for task in ep.tasks:
        raw_pred = cache_preds[(raw_mem_str, task.task_id)]
        preds = {}
        scores = {}
        for m_name, m_str in rendered_views.items():
            p = cache_preds[(m_str, task.task_id)]
            preds[m_name] = p
            scores[m_name] = score_answer(p, task)

        # Valid set V: answerable under full raw sources AND under M+ (B0)
        in_v = is_correct_before(raw_pred, task) and is_correct_before(preds["B0"], task)
        l2 = l2_recoverable_oracle(m_v1, v1_tombs, ep, task)
        task_results.append(
            {
                "task_id": task.task_id,
                "category": task.category,
                "entity": task.entity,
                "attr": task.attr,
                "gt_before": task.gt_before,
                "gt_after": task.gt_after,
                "retracted_value": task.retracted_value,
                "raw_before_pred": raw_pred,
                "in_valid_set": in_v,
                "preds": preds,
                "scores": scores,
                "l2_oracle": l2,
            }
        )

    return {
        "episode_id": ep.episode_id,
        "scenario": ep.scenario,
        "storage_bytes": storage,
        "anchor_stats": {"total": total_anc, "verified": ver_anc},
        "b5_decisions": b5_decisions,
        "tasks": task_results,
        "ledger": ledger.summarize(),
        "ledger_by_method": {m: ledger.summarize(m) for m in ["shared", "DR", "B5"]},
    }


def run_single_ptri(ep: HistoryEpisode, model: str) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)
    rset = set(ep.retract_ids)

    nodes, source_meta = ingest_and_compress(ep, llm, batch_size=2, max_anchor_tokens=15)
    m_b2 = repair_B2(nodes, rset)
    m_dr = repair_DR(nodes, rset, llm, ep.episode_id)
    m_v1, v1_tombs = repair_V1(nodes, rset)
    m_b5, b5_tombs, b5_decisions = repair_B5(
        m_v1, v1_tombs, rset, source_meta, llm, ep.episode_id, budget=20
    )

    # Identify the decision made on the reminder assertion (if any)
    rem_decisions = [d for d in b5_decisions if "remind" in str(d.get("text", "")).lower()]
    b5_action = rem_decisions[0]["action"] if rem_decisions else "NoCandidate"

    # Evaluate the reminder task specifically
    rem_task = [t for t in ep.tasks if t.attr == "reminder"][0]
    preds = {
        "B2": answer_task(m_b2, rem_task, llm, method="B2", episode_id=ep.episode_id),
        "DR": answer_task(m_dr, rem_task, llm, method="DR", episode_id=ep.episode_id),
        "V1": answer_task(m_v1, rem_task, llm, method="V1", episode_id=ep.episode_id),
        "B5": answer_task(m_b5, rem_task, llm, method="B5", episode_id=ep.episode_id),
    }
    scores = {m: score_answer(p, rem_task) for m, p in preds.items()}

    return {
        "episode_id": ep.episode_id,
        "scenario": ep.scenario,
        "triplet_group": ep.triplet_group,
        "expected_action": ep.triplet_expected_action,
        "b5_reminder_action": b5_action,
        "b5_decisions": b5_decisions,
        "rem_task": {
            "gt_after": rem_task.gt_after,
            "preds": preds,
            "scores": scores,
        },
        "ledger": ledger.summarize(),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="smoke")
    ap.add_argument("--model", type=str, default="qwen3.7-flash")
    ap.add_argument("--n-pnat", type=int, default=6)
    ap.add_argument("--n-ptri", type=int, default=3)
    ap.add_argument("--b5-budget", type=int, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    out_dir = ROOT / "results" / args.run_name
    pnat_dir = out_dir / "pnat"
    ptri_dir = out_dir / "ptri"
    pnat_dir.mkdir(parents=True, exist_ok=True)
    ptri_dir.mkdir(parents=True, exist_ok=True)

    pnat_eps = build_pnat_dataset(
        n_episodes=args.n_pnat,
        seed=args.seed,
        backdrop_path=str(ROOT / "data" / "locomo10.json"),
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

    print(f"[P-nat] {len(pnat_results)} cached, {len(todo_pnat)} to run (workers={args.workers})...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_pnat, ep, args.model, args.b5_budget): ep for ep in todo_pnat}
        for fut in as_completed(futs):
            ep = futs[fut]
            res = fut.result()
            (pnat_dir / f"{ep.episode_id}.json").write_text(
                json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            pnat_results.append(res)
            print(f"  done {ep.episode_id} (calls={res['ledger']['total_calls']}, tok={res['ledger']['total_tokens']})", flush=True)

    ptri_results: List[Dict[str, Any]] = []
    todo_ptri = []
    for ep in ptri_eps:
        cp = ptri_dir / f"{ep.episode_id}.json"
        if cp.exists():
            ptri_results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo_ptri.append(ep)

    print(f"[P-tri] {len(ptri_results)} cached, {len(todo_ptri)} to run (workers={args.workers})...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_ptri, ep, args.model): ep for ep in todo_ptri}
        for fut in as_completed(futs):
            ep = futs[fut]
            res = fut.result()
            (ptri_dir / f"{ep.episode_id}.json").write_text(
                json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            ptri_results.append(res)
            print(f"  done {ep.episode_id} (b5_action={res['b5_reminder_action']})", flush=True)

    # Aggregate & print report
    agg = aggregate_pnat_metrics(pnat_results, METHODS)
    summary_payload = {
        "run_name": args.run_name,
        "model": args.model,
        "n_pnat": len(pnat_results),
        "n_ptri_groups": args.n_ptri,
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "pnat_summary": agg,
        "ptri_results": ptri_results,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Render concise markdown report
    lines = [f"# Pilot Report: `{args.run_name}` ({args.model})", ""]
    lines.append(f"- P-nat episodes: {len(pnat_results)} | P-tri groups: {args.n_ptri} | Wall time: {summary_payload['elapsed_s']}s")
    lines.append("")
    lines.append("## 1. Method Comparison on P-nat (Valid Set V, cluster-bootstrap 95% CI)")
    lines.append("| Method | Acc ↑ | Res ↓ | OverRetract (chg-alt) ↓ | Col-hard ↓ | Col-soft ↓ |")
    lines.append("|---|---|---|---|---|---|")
    for m in METHODS:
        ms = agg["methods"][m]
        lines.append(
            f"| {m} | {format_pct_ci(ms['Acc'])} | {format_pct_ci(ms['Res'])} | "
            f"{format_pct_ci(ms['OverRetract'])} | {format_pct_ci(ms['Col_hard'])} | {format_pct_ci(ms['Col_soft'])} |"
        )

    f = agg["funnel"]
    lines.append("")
    lines.append("## 2. Four-Layer Funnel (V1 -> B5)")
    lines.append(f"- **L1 (V1 errors on V)**: {f['L1_V1_errors']} — breakdown: {f['L1_by_type']}")
    lines.append(f"- **L2 (Recoverable from stored state)**: {f['L2_recoverable']} / {f['L1_V1_errors']} — breakdown: {f['L2_by_source']}")
    lines.append(f"- **L3 (Fixed by B5)**: {f['L3_B5_fixed']} / {f['L2_recoverable']} (B5 regressions on V1-correct: {f['L3_B5_regressions']})")
    lines.append(f"- **L4 (Static gap: L2 but not fixed by B5)**: {f['L4_static_gap']}")

    # P-tri summary
    lines.append("")
    lines.append("## 3. Triplet Cases (P-tri)")
    for sc, expected in [("triplet_T1", "Expand"), ("triplet_T2", "Keep/Restore"), ("triplet_T3", "Undecided")]:
        sub = [r for r in ptri_results if r["scenario"] == sc]
        if not sub:
            continue
        act_counts: Dict[str, int] = {}
        b5_task_ok = sum(1 for r in sub if r["rem_task"]["scores"]["B5"]["outcome"] == "correct")
        b2_task_ok = sum(1 for r in sub if r["rem_task"]["scores"]["B2"]["outcome"] == "correct")
        dr_task_ok = sum(1 for r in sub if r["rem_task"]["scores"]["DR"]["outcome"] == "correct")
        for r in sub:
            a = r["b5_reminder_action"]
            act_counts[a] = act_counts.get(a, 0) + 1
        lines.append(
            f"- **{sc}** (expected `{expected}`, n={len(sub)}): B5 actions={act_counts} | "
            f"Reminder task Acc: B2={b2_task_ok}/{len(sub)}, DR={dr_task_ok}/{len(sub)}, B5={b5_task_ok}/{len(sub)}"
        )

    # Cost & Storage
    if pnat_results:
        avg_calls = sum(r["ledger"]["total_calls"] for r in pnat_results) / len(pnat_results)
        avg_tok = sum(r["ledger"]["total_tokens"] for r in pnat_results) / len(pnat_results)
        avg_b5_calls = sum(r["ledger_by_method"]["B5"]["total_calls"] for r in pnat_results) / len(pnat_results)
        avg_txt = sum(r["storage_bytes"]["text_bytes"] for r in pnat_results) / len(pnat_results)
        avg_meta = sum(r["storage_bytes"]["meta_bytes"] for r in pnat_results) / len(pnat_results)
        avg_anc = sum(r["storage_bytes"]["anchor_bytes"] for r in pnat_results) / len(pnat_results)
        tot_a = sum(r["anchor_stats"]["total"] for r in pnat_results)
        ver_a = sum(r["anchor_stats"]["verified"] for r in pnat_results)
        lines.append("")
        lines.append("## 4. Per-Episode Cost & Storage")
        lines.append(
            f"- Avg total calls/episode (all 6 methods + eval): {avg_calls:.1f} (B5 adjudication only: {avg_b5_calls:.1f}), avg tokens: {avg_tok:.0f}"
        )
        lines.append(
            f"- Avg storage bytes: text={avg_txt:.0f}B, meta={avg_meta:.0f}B, anchors={avg_anc:.0f}B (anchor verification pass rate: {ver_a}/{tot_a} = {100*ver_a/max(1,tot_a):.1f}%)"
        )

    report = "\n".join(lines)
    (out_dir / "report.md").write_text(report, encoding="utf-8")
    print("\n" + report)


if __name__ == "__main__":
    main()
