#!/usr/bin/env python3
"""Run 24-episode Quarantine-then-Declassify mechanism verification (`pilot_qdr_check`) + 20 P-tri groups.

Performs the 3 mandatory pre-freeze mechanism checks:
  (a) B=0 visible memory == B1 visible memory on 100% of episodes.
  (b) Per-step B=4 -> 8 -> 12 delta trace of released/restored items (correct recoveries & false releases).
  (c) Full-accounting bytes (meta + anchors + lineage + tombstones) and shared gold denominators.
Also evaluates State-Level Zero-Residue vs Held-Out Task Zero-Detection, Tainted-Zone Benign & Alt Recovery,
MemoRepair_no_raw, and the full 2x2 orthogonal matrix at B=8.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Set

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.agent_compact import answer_from_text, ingest_compact, render_memory_clean
from retract.eval_funnel import cluster_bootstrap_ci, format_pct_ci, is_correct_before, score_answer, value_matches
from retract.generator import build_ptri_dataset
from retract.generator_hard import build_pnat_hard_dataset
from retract.llm import LLMClient, Ledger
from retract.qdr import (
    build_perfact_2src_anchors,
    compute_full_accounting_bytes,
    quarantine_closure,
    run_declassifier,
    run_declassifier_budgets,
)
from retract.repair import repair_DR
from retract.repair_hard import build_EB2_text, compute_full_closure, repair_B1_hard, repair_V1_hard
from retract.schema import HistoryEpisode, MemoryNode


METHODS = [
    "B0",
    "B1",
    "DR_no_raw",
    "V1_fair",
    "EB2_raw",
    "MemoRepair_no_raw",
    "Ours_B0",
    "Ours_B4",
    "Ours_B8",
    "Ours_B12",
    "2x2_PF_Direct",
    "2x2_PF_Ours",
    "2x2_GA_Direct",
    "2x2_GA_Ours",
]


def check_state_level_zero_residue(vis_text: str, ep: HistoryEpisode) -> bool:
    """Check whether ANY retracted gold value (for chg-unknown / chg-alt) still appears in visible memory state."""
    for t in ep.tasks:
        if t.category in ("chg-unknown", "chg-alt") and t.retracted_value:
            # Check if both entity and retracted value co-appear in any visible assertion line
            for line in vis_text.splitlines():
                if value_matches(line, t.entity) and value_matches(line, t.retracted_value):
                    return False
    return True


def run_single_qdr(ep: HistoryEpisode, model: str, byte_ratio: float, rolling_rounds: int) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)

    # 1. Zero-leakage 4-round rolling compression (uniform opaque IDs S0..S19)
    nodes, source_meta, node_lineage, global_anchors, orig_to_opaque, write_storage = ingest_compact(
        ep, llm, batch_size=3, max_anchor_tokens=20, byte_budget_ratio=byte_ratio, rolling_rounds=rolling_rounds
    )
    rset = {orig_to_opaque[r] for r in ep.retract_ids}
    evicted = write_storage.get("evicted_anchors", 0)
    write_tokens = ledger.summarize("shared")["total_tokens"]

    # 2. Quarantine Step 1 (0 LLM calls)
    clean_nodes, q_items = quarantine_closure(nodes, rset, node_lineage)

    # Full-accounting storage bytes (including lineage & tombstones)
    full_bytes = compute_full_accounting_bytes(nodes, global_anchors, q_items, node_lineage)
    full_bytes["raw_all_bytes"] = write_storage["raw_all_bytes"]
    full_bytes["evicted_anchors"] = evicted
    max_total_bytes = full_bytes["persistent_write_bytes"]

    # Equal-byte PerFact-2Src anchors for 2x2 comparison
    pf_anchors = build_perfact_2src_anchors(
        nodes, global_anchors, max_total_bytes=max_total_bytes, meta_bytes=full_bytes["meta_bytes"] + full_bytes["lineage_bytes"]
    )

    # 3. Baselines & Concurrent Declassifiers (Ours B0/B4/B8/B12 in ONE prefix pass + 2x2 + MemoRepair + DR concurrently!)
    m_b1 = repair_B1_hard(nodes, rset, node_lineage)
    m_v1, _ = repair_V1_hard(nodes, rset, node_lineage)
    eb2_text = build_EB2_text(ep.sources, set(ep.retract_ids), max_total_bytes=max_total_bytes)

    with ThreadPoolExecutor(max_workers=6) as dex:
        f_dr = dex.submit(repair_DR, nodes, rset, llm, ep.episode_id)
        f_memo = dex.submit(
            run_declassifier,
            clean_nodes, q_items, rset, [], llm, ep.episode_id, 8,
            mode="memorepair", evicted_count=evicted, method_tag="MemoRepair",
        )
        f_ours = dex.submit(
            run_declassifier_budgets,
            clean_nodes, q_items, rset, global_anchors, llm, ep.episode_id, [0, 4, 8, 12],
            mode="ours", evicted_count=evicted, method_tag="Ours_B12",
        )
        f_pf_dir = dex.submit(
            run_declassifier,
            clean_nodes, q_items, rset, pf_anchors, llm, ep.episode_id, 8,
            mode="direct", evicted_count=evicted, method_tag="2x2_PF_Direct",
        )
        f_pf_ours = dex.submit(
            run_declassifier,
            clean_nodes, q_items, rset, pf_anchors, llm, ep.episode_id, 8,
            mode="ours", evicted_count=evicted, method_tag="2x2_PF_Ours",
        )
        f_ga_dir = dex.submit(
            run_declassifier,
            clean_nodes, q_items, rset, global_anchors, llm, ep.episode_id, 8,
            mode="direct", evicted_count=evicted, method_tag="2x2_GA_Direct",
        )

        m_dr = f_dr.result()
        m_memo, q_memo, tel_memo = f_memo.result()
        ours_by_b = f_ours.result()
        m_b0_q, q_b0, tel_b0 = ours_by_b[0]
        m_b4, q_b4, tel_b4 = ours_by_b[4]
        m_b8, q_b8, tel_b8 = ours_by_b[8]
        m_b12, q_b12, tel_b12 = ours_by_b[12]
        m_pf_dir, _, _ = f_pf_dir.result()
        m_pf_ours, _, _ = f_pf_ours.result()
        m_ga_dir, _, _ = f_ga_dir.result()

    rendered = {
        "B0": render_memory_clean(nodes),
        "B1": render_memory_clean(m_b1),
        "DR_no_raw": render_memory_clean(m_dr),
        "V1_fair": render_memory_clean(m_v1),
        "EB2_raw": eb2_text,
        "MemoRepair_no_raw": render_memory_clean(m_memo),
        "Ours_B0": render_memory_clean(m_b0_q),
        "Ours_B4": render_memory_clean(m_b4),
        "Ours_B8": render_memory_clean(m_b8),
        "Ours_B12": render_memory_clean(m_b12),
        "2x2_PF_Direct": render_memory_clean(m_pf_dir),
        "2x2_PF_Ours": render_memory_clean(m_pf_ours),
        "2x2_GA_Direct": render_memory_clean(m_ga_dir),
        "2x2_GA_Ours": render_memory_clean(m_b8),
    }

    # Mechanism Check (a): B=0 visible memory == B1 visible memory exact equality
    b0_eq_b1 = rendered["Ours_B0"] == rendered["B1"]

    # State-level zero-residue check for every method
    state_zero_res = {m: check_state_level_zero_residue(rendered[m], ep) for m in METHODS}

    # Gold-shared tainted-zone task identification: a task is in the tainted zone iff B1 (Cl(R)) affected it
    # (either category is chg-* OR B1 lost it relative to B0). We evaluate all tasks concurrently with dedup.
    raw_before_str = "\n".join(f"- [{s.source_id}] {s.text}" for s in ep.sources if not s.is_backdrop)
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
        # Shared tainted-zone keep task: a keep task that was actually caught in Cl(R) (lost under B1)
        in_tainted_keep = (task.category == "keep") and (scores["B1"]["outcome"] != "correct")
        task_results.append(
            {
                "task_id": task.task_id,
                "category": task.category,
                "entity": task.entity,
                "attr": task.attr,
                "gt_after": task.gt_after,
                "retracted_value": task.retracted_value,
                "in_valid_set": in_v,
                "in_tainted_keep": in_tainted_keep,
                "preds": preds,
                "scores": scores,
            }
        )

    # Mechanism Check (b): B=4 -> B=8 -> B=12 delta trace of newly published items
    def _pub_map(qs: List[Any]) -> Dict[str, Dict[str, Any]]:
        return {
            q.aid: {"status": q.status, "text": q.published_text, "support": q.validated_support, "audit_rs": q.audit_read_set}
            for q in qs
            if q.status in ("released", "restored")
        }

    p4, p8, p12 = _pub_map(q_b4), _pub_map(q_b8), _pub_map(q_b12)
    delta_trace = {
        "B4_published": p4,
        "B4_to_B8_added": {k: v for k, v in p8.items() if k not in p4},
        "B8_to_B12_added": {k: v for k, v in p12.items() if k not in p8},
    }

    return {
        "episode_id": ep.episode_id,
        "scenario": ep.scenario,
        "b0_eq_b1": b0_eq_b1,
        "closure_size": len(q_items),
        "storage_bytes": full_bytes,
        "write_tokens": write_tokens,
        "state_zero_res": state_zero_res,
        "telemetry": {"Ours_B4": tel_b4, "Ours_B8": tel_b8, "Ours_B12": tel_b12, "MemoRepair": tel_memo},
        "delta_trace": delta_trace,
        "tasks": task_results,
        "ledger_by_method": {m: ledger.summarize(m) for m in ["shared", "MemoRepair", "Ours_B4", "Ours_B8", "Ours_B12"]},
    }


def run_single_ptri_qdr(ep: HistoryEpisode, model: str) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)
    nodes, _, node_lineage, global_anchors, orig_to_opaque, storage = ingest_compact(
        ep, llm, batch_size=2, max_anchor_tokens=20, byte_budget_ratio=None, rolling_rounds=1
    )
    rset = {orig_to_opaque[r] for r in ep.retract_ids}
    # For T3, simulate lost evidence (no derivation, and S_B's anchor did not cover reminder)
    clean_nodes, q_items = quarantine_closure(nodes, rset, node_lineage)
    # Note: in P-tri T1/T2/T3, the reminder node touches S_A in read_set -> quarantined in all 3!
    m_ours, q_ours, _ = run_declassifier(
        clean_nodes, q_items, rset, global_anchors, llm, ep.episode_id, budget=8, mode="ours", evicted_count=0, method_tag="Ours_B8"
    )
    rem_qs = [q for q in q_ours if "remind" in q.text.lower()]
    status = rem_qs[0].status if rem_qs else "not_quarantined"
    rem_task = [t for t in ep.tasks if t.attr == "reminder"][0]
    pred = answer_from_text(render_memory_clean(m_ours), rem_task, llm, "Ours_B8", ep.episode_id)
    sc = score_answer(pred, rem_task)
    return {
        "episode_id": ep.episode_id,
        "scenario": ep.scenario,
        "status": status,
        "reason": rem_qs[0].reason if rem_qs else "",
        "task_outcome": sc["outcome"],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="pilot_qdr_check")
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

    pnat_results: List[Dict[str, Any]] = []
    todo_pnat = []
    for ep in pnat_eps:
        cp = pnat_dir / f"{ep.episode_id}.json"
        if cp.exists():
            pnat_results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo_pnat.append(ep)

    print(f"[QDR P-nat r={args.rolling_rounds}] {len(pnat_results)} cached, {len(todo_pnat)} to run...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_qdr, ep, args.model, args.byte_ratio, args.rolling_rounds): ep for ep in todo_pnat}
        for fut in as_completed(futs):
            ep = futs[fut]
            res = fut.result()
            (pnat_dir / f"{ep.episode_id}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
            pnat_results.append(res)
            fb = res["storage_bytes"]
            print(
                f"  done {ep.episode_id} | B0==B1:{res['b0_eq_b1']} | |Cl(R)|={res['closure_size']} | "
                f"writeB={fb['persistent_write_bytes']}/{fb['raw_all_bytes']} ({100*fb['persistent_write_bytes']/max(1,fb['raw_all_bytes']):.1f}%)",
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

    print(f"[QDR P-tri] {len(ptri_results)} cached, {len(todo_ptri)} to run...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_ptri_qdr, ep, args.model): ep for ep in todo_ptri}
        for fut in as_completed(futs):
            ep = futs[fut]
            res = fut.result()
            (ptri_dir / f"{ep.episode_id}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
            ptri_results.append(res)
            print(f"  done {ep.episode_id} status={res['status']} outcome={res['task_outcome']}", flush=True)

    # Aggregate comprehensive report
    lines = [f"# QDR Mechanism Verification Report: `{args.run_name}` ({args.model})", ""]
    b0_eq_cnt = sum(1 for r in pnat_results if r["b0_eq_b1"])
    lines.append(f"## Check (a): B=0 vs B1 Exact Visibility Consistency: **{b0_eq_cnt}/{len(pnat_results)}**")
    lines.append("")
    lines.append("## 1. Main Comparison (Shared Gold Denominators, 95% cluster-bootstrap CI)")
    lines.append("| Method | State Zero-Res ↑ | Task Zero-Det ↑ | Tainted Benign Ret ↑ | Alt-Recovery (`chg-alt`) ↑ | Global Acc ↑ | Col-hard ↓ | Held/Col-soft ↓ |")
    lines.append("|---|---|---|---|---|---|---|---|")

    for m in METHODS:
        st_ep, td_ep, tb_ep, alt_ep, acc_ep, ch_ep, cs_ep = {}, {}, {}, {}, {}, {}, {}
        for r in pnat_results:
            eid = r["episode_id"]
            vt = [t for t in r["tasks"] if t["in_valid_set"]]
            st_ep[eid] = (1 if r["state_zero_res"][m] else 0, 1)
            has_res = any(t["scores"][m]["outcome"] == "Res" for t in vt)
            td_ep[eid] = (0 if has_res else 1, 1)

            tk = [t for t in vt if t["in_tainted_keep"]]
            tb_ep[eid] = (sum(1 for t in tk if t["scores"][m]["outcome"] == "correct"), len(tk))

            alts = [t for t in vt if t["category"] == "chg-alt"]
            alt_ep[eid] = (sum(1 for t in alts if t["scores"][m]["outcome"] == "correct"), len(alts))

            acc_ep[eid] = (sum(1 for t in vt if t["scores"][m]["outcome"] == "correct"), len(vt))
            keeps = [t for t in vt if t["category"] == "keep"]
            ch_ep[eid] = (sum(1 for t in keeps if t["scores"][m]["outcome"] == "Col_hard"), len(keeps))
            cs_ep[eid] = (sum(1 for t in keeps if t["scores"][m]["outcome"] == "Col_soft"), len(keeps))

        lines.append(
            f"| {m} | {format_pct_ci(cluster_bootstrap_ci(st_ep))} | {format_pct_ci(cluster_bootstrap_ci(td_ep))} | "
            f"{format_pct_ci(cluster_bootstrap_ci(tb_ep))} | {format_pct_ci(cluster_bootstrap_ci(alt_ep))} | "
            f"{format_pct_ci(cluster_bootstrap_ci(acc_ep))} | {format_pct_ci(cluster_bootstrap_ci(ch_ep))} | "
            f"{format_pct_ci(cluster_bootstrap_ci(cs_ep))} |"
        )

    # P-tri table (strict runtime Hold-Invalidated vs Hold-Unverified)
    lines.append("")
    lines.append("## 2. P-tri Runtime Evidence Check (Zero Scenario-Label Cheating)")
    for sc in ["triplet_T1", "triplet_T2", "triplet_T3"]:
        sub = [r for r in ptri_results if r["scenario"] == sc]
        if not sub:
            continue
        cnts: Dict[str, int] = {}
        for r in sub:
            cnts[r["status"]] = cnts.get(r["status"], 0) + 1
        ok = sum(1 for r in sub if r["task_outcome"] == "correct")
        lines.append(f"- **{sc}** (n={len(sub)}): statuses={cnts} | Reminder TaskAcc={ok}/{len(sub)}")

    # Check (c): Full-accounting cost & storage
    n = max(1, len(pnat_results))
    avg_raw = sum(r["storage_bytes"]["raw_all_bytes"] for r in pnat_results) / n
    avg_meta = sum(r["storage_bytes"]["meta_bytes"] for r in pnat_results) / n
    avg_anc = sum(r["storage_bytes"]["anchor_bytes"] for r in pnat_results) / n
    avg_lin = sum(r["storage_bytes"]["lineage_bytes"] for r in pnat_results) / n
    avg_tomb = sum(r["storage_bytes"]["tombstone_bytes"] for r in pnat_results) / n
    avg_pw = sum(r["storage_bytes"]["persistent_write_bytes"] for r in pnat_results) / n
    avg_tot = sum(r["storage_bytes"]["total_with_tombstones_bytes"] for r in pnat_results) / n
    avg_cl = sum(r["closure_size"] for r in pnat_results) / n
    avg_wtok = sum(r["write_tokens"] for r in pnat_results) / n
    avg_b8_tok = sum(r["ledger_by_method"]["Ours_B8"]["total_tokens"] for r in pnat_results) / n
    avg_b8_calls = sum(r["ledger_by_method"]["Ours_B8"]["total_calls"] for r in pnat_results) / n

    lines.append("")
    lines.append("## 3. Check (c): Full-Accounting Storage & Compute Cost")
    lines.append(
        f"- Avg raw bytes: {avg_raw:.0f}B | Persistent write bytes (meta={avg_meta:.0f}B + anchors={avg_anc:.0f}B + lineage={avg_lin:.0f}B): "
        f"**{avg_pw:.0f}B ({100*avg_pw/max(1,avg_raw):.1f}% of raw)** | + tombstones ({avg_tomb:.0f}B) = {avg_tot:.0f}B ({100*avg_tot/max(1,avg_raw):.1f}%)"
    )
    lines.append(
        f"- Avg |Cl(R)| quarantined assertions: {avg_cl:.1f} | Avg write tokens: {avg_wtok:.0f} | Ours_B8 declassify: {avg_b8_calls:.1f} calls, {avg_b8_tok:.0f} tokens"
    )

    # Check (b): B=4 -> B=8 -> B=12 delta summary
    add_4_8 = sum(len(r["delta_trace"]["B4_to_B8_added"]) for r in pnat_results)
    add_8_12 = sum(len(r["delta_trace"]["B8_to_B12_added"]) for r in pnat_results)
    lines.append("")
    lines.append(f"## 4. Check (b): B=4 -> B=8 -> B=12 Delta Trace")
    lines.append(f"- Total newly published items B4->B8: {add_4_8} | B8->B12: {add_8_12}")

    rep = "\n".join(lines)
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    print("\n" + rep)


if __name__ == "__main__":
    main()
