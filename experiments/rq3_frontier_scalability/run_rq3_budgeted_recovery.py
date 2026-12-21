#!/usr/bin/env python3
"""
RQ3 Resource-Constrained Recovery, Proactive Combinatorial Verification,
(B, V) Joint Budget Sweep & Appendix E Full-System Cost Accounting Suite.

Directly answers: "Under fixed storage and L0 verification budgets, how much certified
recovery can each method sustain as history grows or becomes more complex?"

Five unified offline evaluations (zero LLM API calls, exact C4 `candidate.to_dict()` bytes):
  - Part A: Smooth Storage-Budget Curve & (B, V) Joint Budget Sweep on 1,000 Variable-Length
    Multi-Source Expiry Tasks (L ~ Uniform[6, 36], holdout seed 20270501, k=2, 3 checkpoints).
    Compares:
      * FullHistory_Strict_OnDemand (no eviction -> exact Capacity-Infeasible rate)
      * FullHistory_FIFO_OnDemand (fair FIFO recency eviction)
      * FirstPlusRecent_OnDemand (heuristic anchor + recency)
      * ExpiryStratified_OnDemand (strongest heuristic across expiry buckets)
      * MemRewind_NoProactive (exact counterfactual frontier, fail-closed overflow HOLD)
      * MemRewind_Proactive (exact frontier + proactive combinatorial verification under shared V)
    Also reports minimum tested budget B for >=95% and >=99% recovery at 0% False Pub,
    and a (B, V) joint-budget grid for V in {0, 1, 2, 4, Unlimited}.
  - Part B: Proactive Combinatorial Verification 5-Strategy Benchmark on 4 boundary structures.
  - Part C: Fixed-Budget Long-Horizon Recovery Curve on 108 real TriggerBench 40K dialogues
    (T in {10, 25, 50, 100, 250, 500, 1000} under fixed session caps B in {16, 32, 64, 128} KiB).
  - Part D: Uncertain-Depth x Receipt-Availability 1,000-Mask Monte Carlo Sensitivity Matrix.
  - Part E (Appendix E): Full-System Storage Cost Breakdown (Candidate JSON, Slot Metadata &
    Gap Barriers, L0 Receipt Store, and actual on-disk SQLite DB bytes) comparing Full History
    vs. MemRewind across both short multi-source slots and 1,000-turn long dialogues.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.runtime_mediator import RuntimeL0Receipt, RuntimeReceiptStore, _sha256_hex  # noqa: E402
from memrewind.uncertainty import (  # noqa: E402
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
    VerifierEvidence,
)
from experiments.rq3_frontier_scalability.run_rq3_length_scaling_curve import (  # noqa: E402
    _NoPruneSlotManager,
    _canonical_candidate_bytes,
    load_st40k,
)

SHORT_BUDGETS_KIB = [1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0, None]
JOINT_BUDGETS_KIB = [3.0, 4.0, 6.0, 8.0]
V_BUDGETS: List[Optional[int]] = [0, 1, 2, 4, None]
LONG_BUDGETS_KIB = [16.0, 32.0, 64.0, 128.0]
LONG_LENGTHS = [10, 25, 50, 100, 250, 500, 1000]


def _make_cand(
    cid: str,
    entity: str,
    attr: str,
    value: str,
    priority: int,
    seq: int,
    src: str,
    must: FrozenSet[str],
    may: FrozenSet[str],
    expires_at: Optional[int] = None,
) -> UncertainCandidate:
    return UncertainCandidate(
        cand_id=cid,
        entity=entity,
        attr=attr,
        value=value,
        priority=priority,
        seq=seq,
        interval=ProvenanceInterval(
            source_id=src,
            must_deps=must,
            may_deps=may,
            expires_at=expires_at,
        ),
    )


def _select_fifo_recent(history: List[UncertainCandidate], budget_b: Optional[int]) -> List[UncertainCandidate]:
    """Fair bounded full-history buffer: retain as many newest writes as fit in budget_b."""
    if budget_b is None:
        return list(history)
    kept: List[UncertainCandidate] = []
    for c in reversed(history):
        if _canonical_candidate_bytes(kept + [c]) <= budget_b:
            kept.append(c)
        else:
            break
    kept.reverse()
    return kept


def _select_first_plus_recent(history: List[UncertainCandidate], budget_b: Optional[int]) -> List[UncertainCandidate]:
    """Strong heuristic: anchor earliest fallback c_0, fill remaining budget with newest writes."""
    if budget_b is None or not history:
        return list(history)
    anchor = history[0]
    if _canonical_candidate_bytes([anchor]) > budget_b:
        return []
    kept = [anchor]
    recent: List[UncertainCandidate] = []
    for c in reversed(history[1:]):
        if _canonical_candidate_bytes([anchor] + recent + [c]) <= budget_b:
            recent.append(c)
        else:
            break
    recent.reverse()
    kept.extend(recent)
    return kept


def _select_expiry_stratified(history: List[UncertainCandidate], budget_b: Optional[int]) -> List[UncertainCandidate]:
    """Strongest heuristic: round-robin highest-priority candidates across expiry buckets (permanent first)."""
    if budget_b is None or not history:
        return list(history)
    buckets: Dict[int, List[UncertainCandidate]] = {}
    for c in sorted(history, key=lambda x: x.rank_key, reverse=True):
        ek = 10**9 if c.interval.expires_at is None else c.interval.expires_at
        buckets.setdefault(ek, []).append(c)
    ordered_keys = sorted(buckets.keys(), reverse=True)
    kept: List[UncertainCandidate] = []
    idx = 0
    while True:
        added_any = False
        for ek in ordered_keys:
            b_list = buckets[ek]
            if idx < len(b_list):
                cand = b_list[idx]
                if _canonical_candidate_bytes(kept + [cand]) <= budget_b:
                    kept.append(cand)
                    added_any = True
        if not added_any:
            break
        idx += 1
    return kept


def _eval_three_checkpoints(
    kept_cands: List[UncertainCandidate],
    key: Tuple[str, str],
    true_deps: Dict[str, FrozenSet[str]],
    r1: str,
    r2: str,
    t_query: int,
    gold_ids: Tuple[str, str, str],
    k_budget: int = 2,
    max_total_calls: Optional[int] = None,
    pre_used_calls: int = 0,
) -> Dict[str, Any]:
    """Evaluate a retained candidate set at 3 cumulative checkpoints under shared L0 budget V."""
    mgr = _NoPruneSlotManager(k_order=k_budget, mode="certified")
    for c in copy.deepcopy(kept_cands):
        mgr.add_candidate(c, auto_prune=False)

    total_calls = pre_used_calls
    checks: List[bool] = []
    false_pub = False
    hold_any = False

    def _rem() -> Optional[int]:
        if max_total_calls is None:
            return None
        return max(0, max_total_calls - total_calls)

    # Checkpoint 0: Initial (t=0, R={})
    res0, c0 = mgr.verify_on_demand_topdown(key, lambda cand: true_deps[cand.cand_id], max_calls=_rem())
    total_calls += c0
    w0 = res0.winner.cand_id if (res0.status == "CERTIFIED" and res0.winner is not None) else ""
    checks.append(w0 == gold_ids[0])
    if res0.status == "HOLD":
        hold_any = True
    if res0.status == "CERTIFIED" and w0 != gold_ids[0]:
        false_pub = True

    # Checkpoint 1: After first revocation R1 at t=0
    mgr.retract([r1])
    res1, c1 = mgr.verify_on_demand_topdown(key, lambda cand: true_deps[cand.cand_id], max_calls=_rem())
    total_calls += c1
    w1 = res1.winner.cand_id if (res1.status == "CERTIFIED" and res1.winner is not None) else ""
    checks.append(w1 == gold_ids[1])
    if res1.status == "HOLD":
        hold_any = True
    if res1.status == "CERTIFIED" and w1 != gold_ids[1]:
        false_pub = True

    # Checkpoint 2: After second revocation R2 and clock advance to t_query
    mgr.advance_clock(t_query)
    mgr.retract([r2])
    res2, c2 = mgr.verify_on_demand_topdown(key, lambda cand: true_deps[cand.cand_id], max_calls=_rem())
    total_calls += c2
    w2 = res2.winner.cand_id if (res2.status == "CERTIFIED" and res2.winner is not None) else ""
    checks.append(w2 == gold_ids[2])
    if res2.status == "HOLD":
        hold_any = True
    if res2.status == "CERTIFIED" and w2 != gold_ids[2]:
        false_pub = True

    return {
        "cp0_ok": checks[0],
        "cp1_ok": checks[1],
        "cp2_ok": checks[2],
        "all3_ok": all(checks),
        "false_pub": false_pub,
        "hold": hold_any,
        "calls": total_calls,
    }


def _generate_varlen_multisource_tasks(n_tasks: int = 1000, seed: int = 20270501) -> List[Dict[str, Any]]:
    """Generate 1,000 holdout variable-length multi-source + mixed-expiry tasks (L in [6..36])."""
    rng = random.Random(seed)
    tasks: List[Dict[str, Any]] = []
    for idx in range(n_tasks):
        L = rng.randint(6, 36)
        tid = f"ms_{idx:04d}"
        key = (tid, "auth_limit")
        src_pool = [f"S_{j}" for j in range(max(8, L // 2 + 4))]
        r1 = "S_1"
        r2 = "S_2"

        cands: List[UncertainCandidate] = []
        true_deps: Dict[str, FrozenSet[str]] = {}

        c0 = _make_cand(
            "c_0", tid, "auth_limit",
            json.dumps({"policy": "baseline_safe", "limit": 5000, "note": f"init_rule_{tid}"}),
            priority=1, seq=1, src="S_0", must=frozenset({"S_0"}), may=frozenset({"S_0"}), expires_at=None,
        )
        cands.append(c0)
        true_deps["c_0"] = frozenset({"S_0"})

        poison_start = max(2, int(L * 0.55))
        for step in range(1, L):
            if step < poison_start:
                src = rng.choice(src_pool[3:])
                must = frozenset({src})
                may = must
                true_deps[f"c_{step}"] = must
                exp = rng.choice([None, None, 2])
            else:
                mode = rng.random()
                if mode < 0.35:
                    src = rng.choice([r1, r2])
                    must = frozenset({src})
                    may = must
                    true_deps[f"c_{step}"] = must
                    exp = None
                elif mode < 0.75:
                    src = rng.choice(src_pool[3:])
                    must = frozenset({src})
                    taint = rng.choice([r1, r2])
                    may = frozenset({src, taint})
                    is_der = (rng.random() < 0.70)
                    true_deps[f"c_{step}"] = frozenset({src, taint}) if is_der else must
                    exp = rng.choice([None, 1])
                else:
                    src = rng.choice(src_pool[3:])
                    must = frozenset({src})
                    may = must
                    true_deps[f"c_{step}"] = must
                    exp = 1
            prio = step + 1
            val = json.dumps({
                "policy": f"update_{step}",
                "limit": 5000 + step * 500,
                "src": src,
                "memo": f"procurement_rule_v{step}_entity_{tid}",
            })
            cands.append(_make_cand(f"c_{step}", tid, "auth_limit", val, prio, step + 1, src, must, may, exp))

        t_query = 1

        def _gold(revoked: FrozenSet[str], clk: int) -> str:
            alive = [
                c for c in cands
                if c.interval.is_time_alive(clk) and not (true_deps[c.cand_id] & revoked)
            ]
            if not alive:
                return ""
            return max(alive, key=lambda c: c.rank_key).cand_id

        gold_ids = (
            _gold(frozenset(), 0),
            _gold(frozenset({r1}), 0),
            _gold(frozenset({r1, r2}), t_query),
        )
        tasks.append({
            "tid": tid,
            "key": key,
            "L": L,
            "cands": cands,
            "true_deps": true_deps,
            "r1": r1,
            "r2": r2,
            "t_query": t_query,
            "gold_ids": gold_ids,
        })
    return tasks


def run_part_a_budget_curve(n_tasks: int = 1000, seed: int = 20270501) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Part A: Smooth storage-budget curve + (B, V) joint sweep + min budget for 95%/99%."""
    tasks = _generate_varlen_multisource_tasks(n_tasks=n_tasks, seed=seed)

    mr_frontiers: List[Tuple[List[UncertainCandidate], int]] = []
    mr_pro_frontiers: List[Tuple[List[UncertainCandidate], int, int]] = []
    fh_bytes_list: List[int] = []

    for t in tasks:
        key, td = t["key"], t["true_deps"]
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        for c in copy.deepcopy(t["cands"]):
            mgr.add_candidate(c, auto_prune=True)
        fr = list(mgr.slots[key])
        mr_frontiers.append((fr, _canonical_candidate_bytes(fr)))
        fh_bytes_list.append(_canonical_candidate_bytes(t["cands"]))

        mgr_p = copy.deepcopy(mgr)
        v_write = 0
        if _canonical_candidate_bytes(mgr_p.slots[key]) > 3072:
            info = mgr_p.proactive_reduce(key, lambda cand: td[cand.cand_id], max_attempts=2)
            v_write = info["attempts"]
        fr_p = list(mgr_p.slots[key])
        mr_pro_frontiers.append((fr_p, _canonical_candidate_bytes(fr_p), v_write))

    methods = [
        "FullHistory_Strict_OnDemand",
        "FullHistory_FIFO_OnDemand",
        "FirstPlusRecent_OnDemand",
        "ExpiryStratified_OnDemand",
        "MemRewind_NoProactive",
        "MemRewind_Proactive",
    ]
    curve_rows: List[Dict[str, Any]] = []

    for b_kib in SHORT_BUDGETS_KIB:
        b_bytes = None if b_kib is None else int(b_kib * 1024)
        label = "Unlimited" if b_kib is None else f"{b_kib:g} KiB"
        stats = {
            m: {"all3": 0, "final": 0, "false_pub": 0, "infeasible_hold": 0, "calls": 0}
            for m in methods
        }

        for idx, t in enumerate(tasks):
            key, cands, td, r1, r2, tq, gold = (
                t["key"], t["cands"], t["true_deps"], t["r1"], t["r2"], t["t_query"], t["gold_ids"]
            )
            if b_bytes is not None and fh_bytes_list[idx] > b_bytes:
                stats["FullHistory_Strict_OnDemand"]["infeasible_hold"] += 1
            else:
                r_fs = _eval_three_checkpoints(cands, key, td, r1, r2, tq, gold)
                stats["FullHistory_Strict_OnDemand"]["all3"] += int(r_fs["all3_ok"])
                stats["FullHistory_Strict_OnDemand"]["final"] += int(r_fs["cp2_ok"])
                stats["FullHistory_Strict_OnDemand"]["false_pub"] += int(r_fs["false_pub"])
                stats["FullHistory_Strict_OnDemand"]["calls"] += r_fs["calls"]

            k_fh = _select_fifo_recent(cands, b_bytes)
            r_fh = _eval_three_checkpoints(k_fh, key, td, r1, r2, tq, gold)
            stats["FullHistory_FIFO_OnDemand"]["all3"] += int(r_fh["all3_ok"])
            stats["FullHistory_FIFO_OnDemand"]["final"] += int(r_fh["cp2_ok"])
            stats["FullHistory_FIFO_OnDemand"]["false_pub"] += int(r_fh["false_pub"])
            stats["FullHistory_FIFO_OnDemand"]["calls"] += r_fh["calls"]

            k_fr = _select_first_plus_recent(cands, b_bytes)
            r_fr = _eval_three_checkpoints(k_fr, key, td, r1, r2, tq, gold)
            stats["FirstPlusRecent_OnDemand"]["all3"] += int(r_fr["all3_ok"])
            stats["FirstPlusRecent_OnDemand"]["final"] += int(r_fr["cp2_ok"])
            stats["FirstPlusRecent_OnDemand"]["false_pub"] += int(r_fr["false_pub"])
            stats["FirstPlusRecent_OnDemand"]["calls"] += r_fr["calls"]

            k_es = _select_expiry_stratified(cands, b_bytes)
            r_es = _eval_three_checkpoints(k_es, key, td, r1, r2, tq, gold)
            stats["ExpiryStratified_OnDemand"]["all3"] += int(r_es["all3_ok"])
            stats["ExpiryStratified_OnDemand"]["final"] += int(r_es["cp2_ok"])
            stats["ExpiryStratified_OnDemand"]["false_pub"] += int(r_es["false_pub"])
            stats["ExpiryStratified_OnDemand"]["calls"] += r_es["calls"]

            fr, fr_b = mr_frontiers[idx]
            if b_bytes is not None and fr_b > b_bytes:
                stats["MemRewind_NoProactive"]["infeasible_hold"] += 1
            else:
                r_mr = _eval_three_checkpoints(fr, key, td, r1, r2, tq, gold)
                stats["MemRewind_NoProactive"]["all3"] += int(r_mr["all3_ok"])
                stats["MemRewind_NoProactive"]["final"] += int(r_mr["cp2_ok"])
                stats["MemRewind_NoProactive"]["false_pub"] += int(r_mr["false_pub"])
                stats["MemRewind_NoProactive"]["calls"] += r_mr["calls"]

            if b_bytes is not None and fr_b > b_bytes:
                fr_p, fr_pb, vw = mr_pro_frontiers[idx]
                if fr_pb > b_bytes:
                    stats["MemRewind_Proactive"]["infeasible_hold"] += 1
                    stats["MemRewind_Proactive"]["calls"] += vw
                else:
                    r_mp = _eval_three_checkpoints(fr_p, key, td, r1, r2, tq, gold, pre_used_calls=vw)
                    stats["MemRewind_Proactive"]["all3"] += int(r_mp["all3_ok"])
                    stats["MemRewind_Proactive"]["final"] += int(r_mp["cp2_ok"])
                    stats["MemRewind_Proactive"]["false_pub"] += int(r_mp["false_pub"])
                    stats["MemRewind_Proactive"]["calls"] += r_mp["calls"]
            else:
                r_mr = _eval_three_checkpoints(fr, key, td, r1, r2, tq, gold)
                stats["MemRewind_Proactive"]["all3"] += int(r_mr["all3_ok"])
                stats["MemRewind_Proactive"]["final"] += int(r_mr["cp2_ok"])
                stats["MemRewind_Proactive"]["false_pub"] += int(r_mr["false_pub"])
                stats["MemRewind_Proactive"]["calls"] += r_mr["calls"]

        row: Dict[str, Any] = {"budget": label, "budget_bytes": b_bytes}
        for m in methods:
            row[f"{m}_all3_pct"] = round(100.0 * stats[m]["all3"] / n_tasks, 1)
            row[f"{m}_final_pct"] = round(100.0 * stats[m]["final"] / n_tasks, 1)
            row[f"{m}_false_pub_pct"] = round(100.0 * stats[m]["false_pub"] / n_tasks, 1)
            row[f"{m}_infeasible_hold_pct"] = round(100.0 * stats[m]["infeasible_hold"] / n_tasks, 1)
            row[f"{m}_avg_calls"] = round(stats[m]["calls"] / n_tasks, 2)
        curve_rows.append(row)

    min_budgets: Dict[str, Dict[str, str]] = {}
    for m in methods:
        b95 = "Not reached"
        b99 = "Not reached"
        for r in curve_rows:
            if r["budget_bytes"] is None:
                continue
            if r[f"{m}_false_pub_pct"] == 0.0:
                if b95 == "Not reached" and r[f"{m}_all3_pct"] >= 95.0:
                    b95 = r["budget"]
                if b99 == "Not reached" and r[f"{m}_all3_pct"] >= 99.0:
                    b99 = r["budget"]
        min_budgets[m] = {"min_B_95pct_0FP": b95, "min_B_99pct_0FP": b99}

    joint_bv_rows: List[Dict[str, Any]] = []
    for b_kib in JOINT_BUDGETS_KIB:
        b_bytes = int(b_kib * 1024)
        for v_lim in V_BUDGETS:
            v_label = "Unlimited" if v_lim is None else str(v_lim)
            fh_ok = mr_ok = mr_pro_ok = 0
            for idx, t in enumerate(tasks):
                key, cands, td, r1, r2, tq, gold = (
                    t["key"], t["cands"], t["true_deps"], t["r1"], t["r2"], t["t_query"], t["gold_ids"]
                )
                k_fh = _select_fifo_recent(cands, b_bytes)
                r_fh = _eval_three_checkpoints(k_fh, key, td, r1, r2, tq, gold, max_total_calls=v_lim)
                fh_ok += int(r_fh["all3_ok"])

                fr, fr_b = mr_frontiers[idx]
                if fr_b <= b_bytes:
                    r_mr = _eval_three_checkpoints(fr, key, td, r1, r2, tq, gold, max_total_calls=v_lim)
                    mr_ok += int(r_mr["all3_ok"])
                    mr_pro_ok += int(r_mr["all3_ok"])
                else:
                    fr_p, fr_pb, vw = mr_pro_frontiers[idx]
                    if fr_pb <= b_bytes and (v_lim is None or vw <= v_lim):
                        r_mp = _eval_three_checkpoints(
                            fr_p, key, td, r1, r2, tq, gold, max_total_calls=v_lim, pre_used_calls=vw
                        )
                        mr_pro_ok += int(r_mp["all3_ok"])
            joint_bv_rows.append({
                "budget": f"{b_kib:g} KiB",
                "V_budget": v_label,
                "FullHist_FIFO_pct": round(100.0 * fh_ok / n_tasks, 1),
                "MemRewind_NoProactive_pct": round(100.0 * mr_ok / n_tasks, 1),
                "MemRewind_Proactive_pct": round(100.0 * mr_pro_ok / n_tasks, 1),
            })

    part_a = {
        "n_tasks": n_tasks,
        "seed": seed,
        "length_range": [6, 36],
        "avg_full_history_bytes": round(statistics.mean(fh_bytes_list), 1),
        "avg_memrewind_bytes": round(statistics.mean(b for _, b in mr_frontiers), 1),
        "avg_memrewind_proactive_bytes": round(statistics.mean(b for _, b, _ in mr_pro_frontiers), 1),
        "min_budgets_0FP": min_budgets,
        "curve": curve_rows,
        "joint_bv_grid": joint_bv_rows,
    }
    return part_a, tasks


def run_part_b_proactive_comparison() -> Dict[str, Any]:
    """Part B: 5-strategy Proactive Verification benchmark on 4 controlled boundary topologies."""
    key = ("P7", "approval_limit")

    def _cand(name: str, seq: int, src: str, extras=(), exp=None) -> UncertainCandidate:
        must = frozenset({src})
        return _make_cand(name, key[0], key[1], name, seq, seq, src, must, must | frozenset(extras), exp)

    boundary_specs = [
        ("Shared Direct Source", [("X",), ("X",), ("Y",), ("Z",)]),
        ("Mixed Expiry (Top Expires Early)", [("X", ("R",), 1), ("Y",), ("Z",), ("W",)]),
        ("Shared Indirect Dependency", [("X",), ("Y",), ("Z", ("R", "X"))]),
        ("20-Turn Shared Taint (k=2)", [(f"S{i}", ("R",), None) for i in range(1, 21)]),
    ]
    strategies = ["NoProactive", "Random", "TopK_Priority", "SingleStep_Greedy", "Combinatorial_Plan"]
    boundary_results: List[Dict[str, Any]] = []

    for label, rows in boundary_specs:
        stream = [_cand("A", 1, "A")]
        n_b = len(rows)
        for rank in range(n_b, 0, -1):
            item = rows[rank - 1]
            extras = item[1] if len(item) > 1 else ("R",)
            exp = item[2] if len(item) > 2 else None
            stream.append(_cand(f"B{rank}", n_b + 10 - rank, item[0], extras, exp))

        res_row: Dict[str, Any] = {"scenario": label, "initial_frontier": 0}
        rng = random.Random(42)

        for strat in strategies:
            mgr = UncertainSlotManager(k_order=2, mode="certified")
            for c in copy.deepcopy(stream):
                mgr.add_candidate(c, auto_prune=True)
            if res_row["initial_frontier"] == 0:
                res_row["initial_frontier"] = len(mgr.slots[key])

            t0 = time.perf_counter()
            if strat == "NoProactive":
                chosen: List[str] = []
            elif strat == "Random":
                unc = [c.cand_id for c in mgr.slots[key] if not c.interval.is_exact]
                chosen = rng.sample(unc, min(2, len(unc)))
            elif strat == "TopK_Priority":
                unc = [c.cand_id for c in mgr.slots[key] if not c.interval.is_exact]
                chosen = unc[:2]
            elif strat == "SingleStep_Greedy":
                chosen = []
                unc = [c.cand_id for c in mgr.slots[key] if not c.interval.is_exact]
                for _ in range(2):
                    best_cid, best_gain = None, -1
                    cur_len = len(mgr.slots[key])
                    for cid in unc:
                        if cid in chosen:
                            continue
                        sim = copy.deepcopy(mgr)
                        sc = next(c for c in sim.slots[key] if c.cand_id == cid)
                        sim.apply_evidence(key, VerifierEvidence(cid, "L0_VERIFIED", sc.interval.must_deps), prune_after_l0=True)
                        gain = cur_len - len(sim.slots[key])
                        if gain > best_gain:
                            best_gain = gain
                            best_cid = cid
                    if best_cid is not None and best_gain > 0:
                        chosen.append(best_cid)
                    else:
                        break
            else:
                chosen = mgr.plan_proactive_verification(key, target_cand_id="A")

            plan_ms = (time.perf_counter() - t0) * 1000.0
            v_write = 0
            for cid in chosen:
                cand = next((c for c in mgr.slots[key] if c.cand_id == cid), None)
                if cand is None or cand.interval.is_exact:
                    continue
                v_write += 1
                mgr.apply_evidence(key, VerifierEvidence(cid, "L0_VERIFIED", cand.interval.must_deps), prune_after_l0=True)

            after_cands = len(mgr.slots[key])
            pruned_A = not any(c.cand_id == "A" for c in mgr.slots[key])
            mgr.retract(["R"])
            _, v_rev = mgr.verify_on_demand_topdown(key, lambda c: c.interval.must_deps)
            res_row[strat] = {
                "pruned_A": pruned_A,
                "after_cands": after_cands,
                "v_write": v_write,
                "v_revoke": v_rev,
                "v_total": v_write + v_rev,
                "plan_ms": round(plan_ms, 3),
            }
        boundary_results.append(res_row)

    return {"boundary_comparison": boundary_results}


def run_part_c_long_horizon_fixed_budget(episodes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Part C: Fixed session byte caps B in {16, 32, 64, 128} KiB across T=10..1000 on 108 real dialogues."""
    rows: List[Dict[str, Any]] = []
    eligible = [ep for ep in episodes if len(ep["sample"]["turns"]) >= max(LONG_LENGTHS)]
    n = len(eligible)

    ep_snapshots: Dict[int, List[Tuple[List[UncertainCandidate], List[UncertainCandidate], Tuple[str, str], str]]] = {
        T: [] for T in LONG_LENGTHS
    }
    for ep in eligible:
        tid = ep["task_id"]
        key = (tid, "target")
        history: List[UncertainCandidate] = []
        mgr = UncertainSlotManager(k_order=2, mode="certified")
        bg = 0
        for i, turn in enumerate(ep["sample"]["turns"][: max(LONG_LENGTHS)]):
            is_b = (i >= 8 and (i - 8) % 50 == 0)
            if i in (0, 5) or is_b:
                slot = "target"
            else:
                slot = f"bg_{bg % 7}"
                bg += 1
            src = "S_R" if i == 5 else f"T_{i}"
            must = frozenset({src})
            may = (must | {"S_R"}) if is_b else must
            c = _make_cand(f"c_{i}", tid, slot, turn.get("text", ""), i + 1, i + 1, src, must, may)
            history.append(c)
            mgr.add_candidate(copy.deepcopy(c), auto_prune=True)
            T = i + 1
            if T in ep_snapshots:
                retained_all = [x for xs in mgr.slots.values() for x in xs]
                ep_snapshots[T].append((list(history), retained_all, key, "c_0"))

    for T in LONG_LENGTHS:
        snaps = ep_snapshots[T]
        row: Dict[str, Any] = {"T": T, "n": n}
        for b_kib in LONG_BUDGETS_KIB:
            b_bytes = int(b_kib * 1024)
            fh_ok = mr_ok = 0
            for hist, mr_all, key, gold_cid in snaps:
                fh_kept = _select_fifo_recent(hist, b_bytes)
                if any(c.cand_id == gold_cid and c.attr == "target" for c in fh_kept):
                    fh_ok += 1
                if _canonical_candidate_bytes(mr_all) <= b_bytes and any(
                    c.cand_id == gold_cid and c.attr == "target" for c in mr_all
                ):
                    mr_ok += 1
            row[f"FH_{int(b_kib)}KiB_pct"] = round(100.0 * fh_ok / n, 1)
            row[f"MR_{int(b_kib)}KiB_pct"] = round(100.0 * mr_ok / n, 1)
        rows.append(row)

    return {"n_episodes": n, "fixed_budget_long_horizon": rows}


def run_part_d_receipt_availability_grid(n_masks: int = 1000, seed: int = 20270502) -> Dict[str, Any]:
    """Part D: 1,000-mask Monte Carlo sensitivity of recovery rate vs. (uncertain_depth d, receipt_avail p)."""
    rng = random.Random(seed)
    depths = [1, 2, 5, 10, 20]
    avail_grid = [0.90, 0.95, 0.975, 0.99, 1.00]
    rows: List[Dict[str, Any]] = []
    for p in avail_grid:
        row: Dict[str, Any] = {"receipt_availability_pct": round(p * 100.0, 1)}
        for d in depths:
            ok = 0
            for _ in range(n_masks):
                if all(rng.random() < p for _ in range(d)):
                    ok += 1
            row[f"depth_{d}_pct"] = round(100.0 * ok / n_masks, 1)
            row[f"depth_{d}_hold_pct"] = round(100.0 * (1.0 - ok / n_masks), 1)
        rows.append(row)
    return {"n_masks": n_masks, "seed": seed, "grid": rows}


def _build_receipt_store_bytes(cands: Sequence[UncertainCandidate], only_uncertain: bool = True) -> int:
    """Compute exact RuntimeReceiptStore serialized bytes for candidate receipts."""
    store = RuntimeReceiptStore()
    for c in cands:
        if only_uncertain and c.interval.is_exact:
            continue
        rec = RuntimeL0Receipt(
            receipt_id=f"rcpt_{c.cand_id}",
            cand_id=c.cand_id,
            entity=c.entity,
            attr=c.attr,
            value_hash=_sha256_hex(c.value),
            tool_call_id=f"tc_{c.seq}",
            tool_name="erp_tool",
            param_sources=c.interval.must_deps - {c.interval.source_id},
            return_source=c.interval.source_id,
            verified_deps=c.interval.must_deps,
        )
        store.put(rec)
    return store.total_bytes()


def _measure_sqlite_and_meta(mgr: UncertainSlotManager) -> Tuple[int, int]:
    """Measure exact metadata/barrier JSON bytes and actual on-disk SQLite DB size."""
    barrier_keys = sorted(set(mgr.slot_consumed_rev) | set(mgr.slot_pruned_max_rank))
    slot_barriers = [
        {
            "entity": ent,
            "attr": attr,
            "consumed_rev": sorted(mgr.slot_consumed_rev.get((ent, attr), set())),
            "pruned_max_rank": list(mgr.slot_pruned_max_rank[(ent, attr)])
            if (ent, attr) in mgr.slot_pruned_max_rank else None,
        }
        for ent, attr in barrier_keys
    ]
    meta_bytes = len(json.dumps({
        "k_order": mgr.k_order,
        "mode": mgr.mode,
        "current_clock": mgr.current_clock,
        "revoked_sources": sorted(mgr.revoked_sources),
        "slot_barriers": slot_barriers,
    }, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
        db_path = tf.name
    try:
        mgr.save_sqlite(db_path)
        sqlite_bytes = os.path.getsize(db_path)
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)
    return meta_bytes, sqlite_bytes


def run_part_e_appendix_e_cost_breakdown(
    tasks: List[Dict[str, Any]],
    episodes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Part E (Appendix E): Full-system storage cost decomposition (Candidates + Metadata + Receipts + SQLite)."""
    breakdown: List[Dict[str, Any]] = []

    sample_tasks = tasks[:100]
    for label, prune_flag in [("Full History + On-Demand", False), ("MemRewind", True)]:
        cand_b, meta_b, rcpt_b, sql_b = [], [], [], []
        for t in sample_tasks:
            mgr = UncertainSlotManager(k_order=2, mode="certified") if prune_flag else _NoPruneSlotManager(k_order=2, mode="certified")
            for c in copy.deepcopy(t["cands"]):
                mgr.add_candidate(c, auto_prune=prune_flag)
            retained = [x for xs in mgr.slots.values() for x in xs]
            cand_b.append(_canonical_candidate_bytes(retained))
            mb, sb = _measure_sqlite_and_meta(mgr)
            meta_b.append(mb)
            sql_b.append(sb)
            rcpt_b.append(_build_receipt_store_bytes(retained, only_uncertain=True))
        breakdown.append({
            "workload": "Multi-Source Expiry (L~[6,36], n=100)",
            "method": label,
            "avg_cand_bytes": round(statistics.mean(cand_b), 1),
            "avg_meta_barrier_bytes": round(statistics.mean(meta_b), 1),
            "avg_l0_receipt_bytes": round(statistics.mean(rcpt_b), 1),
            "avg_total_logical_bytes": round(statistics.mean(c + m + r for c, m, r in zip(cand_b, meta_b, rcpt_b)), 1),
            "avg_sqlite_disk_bytes": round(statistics.mean(sql_b), 1),
        })

    eligible = [ep for ep in episodes if len(ep["sample"]["turns"]) >= 1000][:20]
    for label, prune_flag in [("Full History + On-Demand", False), ("MemRewind", True)]:
        cand_b, meta_b, rcpt_b, sql_b = [], [], [], []
        for ep in eligible:
            tid = ep["task_id"]
            mgr = UncertainSlotManager(k_order=2, mode="certified") if prune_flag else _NoPruneSlotManager(k_order=2, mode="certified")
            bg = 0
            for i, turn in enumerate(ep["sample"]["turns"][:1000]):
                is_b = (i >= 8 and (i - 8) % 50 == 0)
                slot = "target" if (i in (0, 5) or is_b) else f"bg_{bg % 7}"
                if slot != "target":
                    bg += 1
                src = "S_R" if i == 5 else f"T_{i}"
                must = frozenset({src})
                may = (must | {"S_R"}) if is_b else must
                c = _make_cand(f"c_{i}", tid, slot, turn.get("text", ""), i + 1, i + 1, src, must, may)
                mgr.add_candidate(c, auto_prune=prune_flag)
            retained = [x for xs in mgr.slots.values() for x in xs]
            cand_b.append(_canonical_candidate_bytes(retained))
            mb, sb = _measure_sqlite_and_meta(mgr)
            meta_b.append(mb)
            sql_b.append(sb)
            rcpt_b.append(_build_receipt_store_bytes(retained, only_uncertain=True))
        breakdown.append({
            "workload": "Long-Horizon 40K (T=1,000, n=20)",
            "method": label,
            "avg_cand_bytes": round(statistics.mean(cand_b), 1),
            "avg_meta_barrier_bytes": round(statistics.mean(meta_b), 1),
            "avg_l0_receipt_bytes": round(statistics.mean(rcpt_b), 1),
            "avg_total_logical_bytes": round(statistics.mean(c + m + r for c, m, r in zip(cand_b, meta_b, rcpt_b)), 1),
            "avg_sqlite_disk_bytes": round(statistics.mean(sql_b), 1),
        })

    return {"system_cost_breakdown": breakdown}


def render_markdown(res: Dict[str, Any]) -> str:
    lines = [
        "# RQ3 Resource-Constrained Recovery, Proactive Verification & Appendix E Cost Report",
        "",
        "## Part A: Smooth Storage-Budget Curve (1,000 Variable-Length Multi-Source Expiry Tasks, 3-Checkpoint Exact Recovery)",
        f"- Workload: `n = {res['part_a']['n_tasks']}`, `L ~ Uniform[6, 36]`, holdout seed `{res['part_a']['seed']}`, `k = 2`, unified C4 `candidate.to_dict()` bytes.",
        f"- Mean bytes: Full History `{res['part_a']['avg_full_history_bytes']:,.1f} B` | MemRewind (NoProactive) `{res['part_a']['avg_memrewind_bytes']:,.1f} B` | MemRewind (Proactive) `{res['part_a']['avg_memrewind_proactive_bytes']:,.1f} B`.",
        "",
        "| Budget B | FullHist Strict (Infeas) | FullHist FIFO (FP) | First+Recent (FP) | Expiry-Strat (FP) | MemRewind w/o Pro (FP / HOLD) | MemRewind + Pro (FP / HOLD / Calls) |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in res["part_a"]["curve"]:
        lines.append(
            f"| {r['budget']} | "
            f"{r['FullHistory_Strict_OnDemand_all3_pct']:.1f}% ({r['FullHistory_Strict_OnDemand_infeasible_hold_pct']:.1f}%) | "
            f"{r['FullHistory_FIFO_OnDemand_all3_pct']:.1f}% ({r['FullHistory_FIFO_OnDemand_false_pub_pct']:.1f}%) | "
            f"{r['FirstPlusRecent_OnDemand_all3_pct']:.1f}% ({r['FirstPlusRecent_OnDemand_false_pub_pct']:.1f}%) | "
            f"{r['ExpiryStratified_OnDemand_all3_pct']:.1f}% ({r['ExpiryStratified_OnDemand_false_pub_pct']:.1f}%) | "
            f"**{r['MemRewind_NoProactive_all3_pct']:.1f}%** (**{r['MemRewind_NoProactive_false_pub_pct']:.1f}%** / {r['MemRewind_NoProactive_infeasible_hold_pct']:.1f}%) | "
            f"**{r['MemRewind_Proactive_all3_pct']:.1f}%** (**{r['MemRewind_Proactive_false_pub_pct']:.1f}%** / {r['MemRewind_Proactive_infeasible_hold_pct']:.1f}% / {r['MemRewind_Proactive_avg_calls']:.2f}) |"
        )

    lines += [
        "",
        "### Minimum Tested Storage Budget B for >=95% / >=99% Exact Recovery at 0.0% False Publication",
        "| Method | Min B (>=95%, 0% FP) | Min B (>=99%, 0% FP) |",
        "|---|---:|---:|",
    ]
    for m, mb in res["part_a"]["min_budgets_0FP"].items():
        lines.append(f"| `{m}` | {mb['min_B_95pct_0FP']} | {mb['min_B_99pct_0FP']} |")

    lines += [
        "",
        "### (B, V) Joint Storage & L0-Attempt Budget Grid (3-CP Exact Recovery %)",
        "| Storage B | V Budget | FullHist (FIFO) | MemRewind w/o Proactive | MemRewind + Proactive |",
        "|---:|---:|---:|---:|---:|",
    ]
    for j in res["part_a"]["joint_bv_grid"]:
        lines.append(
            f"| {j['budget']} | {j['V_budget']} | {j['FullHist_FIFO_pct']:.1f}% | "
            f"**{j['MemRewind_NoProactive_pct']:.1f}%** | **{j['MemRewind_Proactive_pct']:.1f}%** |"
        )

    lines += [
        "",
        "## Part B: Proactive Combinatorial Verification 5-Strategy Comparison",
        "",
        "| Scenario (Init Frontier) | NoProactive (Cands / V_tot) | Random (Pruned A / Cands) | Top-k Priority (Pruned A / Cands) | Single-Step Greedy (Pruned A / Cands) | Combinatorial Plan (Pruned A / Cands / V_w+V_r / ms) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for b in res["part_b"]["boundary_comparison"]:
        np_s, rn_s, tk_s, sg_s, cp_s = (
            b["NoProactive"], b["Random"], b["TopK_Priority"], b["SingleStep_Greedy"], b["Combinatorial_Plan"]
        )
        lines.append(
            f"| {b['scenario']} ({b['initial_frontier']}) | "
            f"{np_s['after_cands']} / {np_s['v_total']} | "
            f"{'Yes' if rn_s['pruned_A'] else 'No'} / {rn_s['after_cands']} | "
            f"{'Yes' if tk_s['pruned_A'] else 'No'} / {tk_s['after_cands']} | "
            f"{'Yes' if sg_s['pruned_A'] else 'No'} / {sg_s['after_cands']} | "
            f"**{'Yes' if cp_s['pruned_A'] else 'No'}** / **{cp_s['after_cands']}** / {cp_s['v_write']}+{cp_s['v_revoke']} / {cp_s['plan_ms']:.3f} ms |"
        )

    lines += [
        "",
        "## Part C: Fixed-Budget Long-Horizon Recovery (108 Real TriggerBench 40K Dialogues, Witness A Recovery %)",
        "",
        "| Turns (T) | B=16 KiB (FH vs MR) | B=32 KiB (FH vs MR) | B=64 KiB (FH vs MR) | B=128 KiB (FH vs MR) |",
        "|---:|---:|---:|---:|---:|",
    ]
    for c in res["part_c"]["fixed_budget_long_horizon"]:
        lines.append(
            f"| {c['T']} | "
            f"{c['FH_16KiB_pct']:.1f}% vs **{c['MR_16KiB_pct']:.1f}%** | "
            f"{c['FH_32KiB_pct']:.1f}% vs **{c['MR_32KiB_pct']:.1f}%** | "
            f"{c['FH_64KiB_pct']:.1f}% vs **{c['MR_64KiB_pct']:.1f}%** | "
            f"{c['FH_128KiB_pct']:.1f}% vs **{c['MR_128KiB_pct']:.1f}%** |"
        )

    lines += [
        "",
        "## Part D: Uncertain-Depth x Receipt-Availability Sensitivity (1,000 Random Masks)",
        "",
        "| Receipt Availability | Depth d=1 | Depth d=2 | Depth d=5 | Depth d=10 | Depth d=20 |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for d in res["part_d"]["grid"]:
        lines.append(
            f"| {d['receipt_availability_pct']:.1f}% | "
            f"{d['depth_1_pct']:.1f}% | {d['depth_2_pct']:.1f}% | {d['depth_5_pct']:.1f}% | "
            f"{d['depth_10_pct']:.1f}% | {d['depth_20_pct']:.1f}% |"
        )

    lines += [
        "",
        "## Part E (Appendix E): Full-System Storage Cost Decomposition (Candidates + Metadata/Barriers + L0 Receipts + On-Disk SQLite)",
        "",
        "| Workload | Method | Candidate JSON | Meta & Barriers | L0 Receipt Store | Total Logical | Actual SQLite Disk |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for e in res["part_e"]["system_cost_breakdown"]:
        lines.append(
            f"| {e['workload']} | {e['method']} | {e['avg_cand_bytes']:,.1f} B | "
            f"{e['avg_meta_barrier_bytes']:,.1f} B | {e['avg_l0_receipt_bytes']:,.1f} B | "
            f"**{e['avg_total_logical_bytes']:,.1f} B** | **{e['avg_sqlite_disk_bytes']:,.1f} B** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="RQ3 Resource-Constrained Recovery & Appendix E Suite")
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "st_40k_pos.jsonl")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "results" / "rq3_frontier_scalability" / "budgeted_recovery",
    )
    args = parser.parse_args()

    episodes = load_st40k(args.data)
    part_a, tasks = run_part_a_budget_curve(n_tasks=1000, seed=20270501)
    res = {
        "part_a": part_a,
        "part_b": run_part_b_proactive_comparison(),
        "part_c": run_part_c_long_horizon_fixed_budget(episodes),
        "part_d": run_part_d_receipt_availability_grid(n_masks=1000, seed=20270502),
        "part_e": run_part_e_appendix_e_cost_breakdown(tasks, episodes),
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    with (args.out_dir / "part_a_budget_curve.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res["part_a"]["curve"][0].keys()))
        w.writeheader()
        w.writerows(res["part_a"]["curve"])
    with (args.out_dir / "part_a_joint_bv.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res["part_a"]["joint_bv_grid"][0].keys()))
        w.writeheader()
        w.writerows(res["part_a"]["joint_bv_grid"])
    with (args.out_dir / "part_c_long_horizon_budget.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res["part_c"]["fixed_budget_long_horizon"][0].keys()))
        w.writeheader()
        w.writerows(res["part_c"]["fixed_budget_long_horizon"])
    with (args.out_dir / "part_e_system_cost_breakdown.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res["part_e"]["system_cost_breakdown"][0].keys()))
        w.writeheader()
        w.writerows(res["part_e"]["system_cost_breakdown"])
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
