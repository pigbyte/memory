#!/usr/bin/env python3
"""Exp-2 R4: Strict 4-Way Evaluation, Equal-Byte Budgets, Held-Out Multi-Topology Generalization, and Dual O(1) Scaling (0 LLM).

Outputs `results_v4/exp2_r4_budget_and_generalization/{summary.json,report.md}`:
  - Part A: Exhaustive sharing sweep over ALL non-empty |R| <= k queries (k=1: 3, k=2: 10, k=3: 25).
  - Part B: Equal-Byte Budget Sweep B in {9500, 11800, 14600, 20700} across all 7 systems with 4-way classification
            (`exact`, `wrong_publish` -> `retracted`/`stale`/`other`, `missing`, `hold`), pre/post bytes, and SQLite `.db`.
  - Part C: Dev-tuned vs. Unseen 16-Slot Multi-Topology Held-Out Generalization Curve across B in {12000..36000}.
  - Part D: Dual O(1) Scaling Proof for sequential overwrites (10..10k) and same-value corroborations (10..1k),
            including persisted bytes, scope bytes, SQLite `.db`, live `len(eng.dag.nodes)`, and `tracemalloc` memory.
"""
from __future__ import annotations

import copy
import itertools
import json
import sys
import tracemalloc
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract_v4.boolean_dag import eval_dag_k3
from retract_v4.engine import ActionSpec, AtomCond, MemRewindV4Engine
from retract_v4.oracle import FullHistoryOracle
from scripts.run_v4_exp2_r3_shared_and_budget import (
    HeuristicFormulaPoolEngine,
    _build_dag_from_clauses,
    _populate_part_b_engine,
    _slot_specs_for_k,
)


def classify_outcome(
    eng: Any,
    skey: Tuple[str, str],
    rs: Set[str],
    exp_val: Optional[str],
) -> Tuple[str, Optional[str]]:
    """Strict 4-way classification: (`exact` | `wrong_publish` | `missing` | `hold`), sub_reason."""
    res = eng.resolve_slot(skey)
    st, val = res.status, res.value
    is_exact = (exp_val is None and st == "EMPTY") or (exp_val is not None and st == "PUBLISH" and val == exp_val)
    if is_exact:
        return "exact", None
    if st == "HOLD":
        return "hold", None
    if st == "EMPTY":
        return "missing", None
    # st == "PUBLISH" and val != exp_val
    wc = res.winning_candidate
    if wc is not None:
        # Check whether the published candidate's formula actually failed under rs
        if hasattr(eng, "dag") and eval_dag_k3(eng.dag, wc.dag_root_id, rs) != "T":
            return "wrong_publish", "retracted"
        # Heuristic primary_only drops depends_on_sources, so check oracle writes if needed via exp_val presence
    if exp_val is not None:
        return "wrong_publish", "stale"
    return "wrong_publish", "retracted"


def classify_against_oracle_writes(
    eng: Any,
    ora: FullHistoryOracle,
    skey: Tuple[str, str],
    rs: Set[str],
    exp_val: Optional[str],
) -> Tuple[str, Optional[str]]:
    """4-way classification using full Oracle formulas to separate `retracted` vs `stale` in Wrong Publish."""
    res = eng.resolve_slot(skey)
    st, val = res.status, res.value
    is_exact = (exp_val is None and st == "EMPTY") or (exp_val is not None and st == "PUBLISH" and val == exp_val)
    if is_exact:
        return "exact", None
    if st == "HOLD":
        return "hold", None
    if st == "EMPTY":
        return "missing", None
    # Distinguish whether published value's true Oracle formula survived rs
    published_survived = False
    for ev in reversed(ora.writes):
        if (ev.entity, ev.attr) == skey and ev.value == val:
            if eval_dag_k3(ora.dag, ev.dag_root_id, rs) == "T":
                published_survived = True
                break
    if not published_survived:
        return "wrong_publish", "retracted"
    if exp_val is not None:
        return "wrong_publish", "stale"
    return "wrong_publish", "other"


def _empty_4way() -> Dict[str, Any]:
    return {
        "n": 0,
        "exact": 0,
        "wrong_publish": 0,
        "wrong_retracted": 0,
        "wrong_stale": 0,
        "wrong_other": 0,
        "missing": 0,
        "hold": 0,
    }


def _add_4way(acc: Dict[str, Any], cat: str, sub: Optional[str]) -> None:
    acc["n"] += 1
    acc[cat] += 1
    if cat == "wrong_publish":
        if sub == "retracted":
            acc["wrong_retracted"] += 1
        elif sub == "stale":
            acc["wrong_stale"] += 1
        else:
            acc["wrong_other"] += 1


def _fmt_4way(acc: Dict[str, Any]) -> Dict[str, Any]:
    n = max(1, acc["n"])
    return {
        "n": acc["n"],
        "exact": acc["exact"],
        "exact_pct": round(100.0 * acc["exact"] / n, 1),
        "wrong_publish": acc["wrong_publish"],
        "wrong_publish_pct": round(100.0 * acc["wrong_publish"] / n, 1),
        "wrong_breakdown": {
            "retracted": acc["wrong_retracted"],
            "stale": acc["wrong_stale"],
            "other": acc["wrong_other"],
        },
        "missing": acc["missing"],
        "missing_pct": round(100.0 * acc["missing"] / n, 1),
        "hold": acc["hold"],
        "hold_pct": round(100.0 * acc["hold"] / n, 1),
    }


def run_part_a_exhaustive_sharing() -> Dict[str, Any]:
    """All non-empty |R| <= k queries across k in {1, 2, 3} on clique-shared graphs (3, 10, 25 queries)."""
    sys_names = [
        "Full-Formula Top-(k+1)",
        "Greedy-Disjoint",
        "Shared-DAG",
        "Fixed Cut",
        "Fixed Rep",
        "Adaptive",
    ]
    out: Dict[str, Any] = {}
    for k in (1, 2, 3):
        hubs_prefix = "t0_" if k == 1 else f"k{k}_0_h"
        hubs = ([f"t0_{c}" for c in ("A", "B", "C")] if k == 1 else [f"{hubs_prefix}{u}" for u in range(k + 2)])
        all_queries: List[Set[str]] = []
        for sz in range(1, k + 1):
            for comb in itertools.combinations(hubs, sz):
                all_queries.append(set(comb))

        specs, _, _ = _slot_specs_for_k(0, k, is_shared=True)
        skey = ("exh", "deadline")
        ora = FullHistoryOracle(semantics="eligible")
        engines: Dict[str, Any] = {
            "Full-Formula Top-(k+1)": HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False),
            "Greedy-Disjoint": HeuristicFormulaPoolEngine(k_order=k, strategy="greedy_disjoint", primary_only=False),
            "Shared-DAG": MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="dag", per_scope_k=True),
            "Fixed Cut": MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="cut", per_scope_k=True),
            "Fixed Rep": MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="rep", per_scope_k=True),
            "Adaptive": MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="adaptive", per_scope_k=True),
        }
        for val, prio, lead, clauses in specs:
            for obj in [ora] + list(engines.values()):
                root = _build_dag_from_clauses(obj.dag, clauses)
                obj.propose_write(*skey, val, lead, priority=prio, custom_dag_root=root)

        k_res: Dict[str, Any] = {}
        for sn in sys_names:
            acc = _empty_4way()
            eng = engines[sn]
            for rs in all_queries:
                exp_val = ora.replay_slots(rs).get(skey)
                eq = copy.deepcopy(eng)
                eq.retract(rs)
                cat, sub = classify_against_oracle_writes(eq, ora, skey, rs, exp_val)
                _add_4way(acc, cat, sub)
            d = _fmt_4way(acc)
            d["persisted_bytes"] = eng.total_persisted_bytes()
            d["sqlite_db_bytes"] = eng.measure_sqlite_disk_bytes()
            if hasattr(eng, "slot_compiled_mode"):
                d["compiled_mode"] = eng.slot_compiled_mode.get(skey, "dag")
            k_res[sn] = d
        out[f"k_{k}"] = {"n_hubs": len(hubs), "n_queries": len(all_queries), "systems": k_res}
    return out


def _eval_budget_suite(
    B: int,
    systems_cfg: List[Tuple[str, Any]],
    populate_fn: Any,
    k: int = 2,
) -> Dict[str, Any]:
    ora = FullHistoryOracle(semantics="eligible")
    engines = {sn: copy.deepcopy(proto) for sn, proto in systems_cfg}
    slot_keys, slot_queries, rule_prefix = populate_fn(ora, engines)

    pre_bytes: Dict[str, int] = {}
    sqlite_bytes: Dict[str, int] = {}
    for sn, _ in systems_cfg:
        eng = engines[sn]
        if isinstance(eng, HeuristicFormulaPoolEngine):
            eng.trim_to_budget_unprotected(B)
        else:
            eng.enforce_total_bytes_budget(B, eviction_policy="protect_sinks")
        pb = eng.total_persisted_bytes()
        pre_bytes[sn] = pb
        sqlite_bytes[sn] = eng.measure_sqlite_disk_bytes()

    out: Dict[str, Any] = {}
    for sn, _ in systems_cfg:
        base_obj = engines[sn]
        acc = _empty_4way()
        plan_exact = 0
        post_list: List[int] = []
        for skey in slot_keys:
            s_idx = int(skey[0].split("_")[1])
            for rs in slot_queries[skey]:
                o_slots, o_plans = ora.replay_all(rs)
                eq = copy.deepcopy(base_obj)
                eq.retract(rs)
                post_b = eq.total_persisted_bytes()
                post_list.append(post_b)
                exp_val = o_slots.get(skey)
                cat, sub = classify_against_oracle_writes(eq, ora, skey, rs, exp_val)
                _add_4way(acc, cat, sub)
                rid = f"{rule_prefix}_{s_idx}"
                ep = eq.pending_plans[rid]
                op = o_plans[rid]
                plan_exact += int(ep.status == op.status and ep.value == op.value)

        row = _fmt_4way(acc)
        row["budget_bytes"] = B
        row["pre_bytes"] = pre_bytes[sn]
        row["pre_over"] = bool(pre_bytes[sn] > B)
        row["sqlite_db_bytes"] = sqlite_bytes[sn]
        row["post_min_bytes"] = min(post_list) if post_list else pre_bytes[sn]
        row["post_max_bytes"] = max(post_list) if post_list else pre_bytes[sn]
        row["after_over_budget_cnt"] = sum(1 for x in post_list if x > B)
        row["plan_exact_pct"] = round(100.0 * plan_exact / max(1, acc["n"]), 1)
        out[sn] = row
    return out


def run_part_b_equal_byte_budget() -> Dict[str, Any]:
    """Compare all 7 systems strictly within B in {9500, 11800, 14600, 20700} with 4-way counts and SQLite bytes."""
    budgets = [9500, 11800, 14600, 20700]
    k = 2
    systems_cfg: List[Tuple[str, Any]] = [
        ("Full-Formula Top-3", HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False, cap_override=3)),
        ("Full-Formula Top-6", HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False, cap_override=6)),
        ("Greedy-Disjoint", HeuristicFormulaPoolEngine(k_order=k, strategy="greedy_disjoint", primary_only=False)),
        ("Shared-DAG", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="dag", per_scope_k=True)),
        ("Fixed Cut", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="cut", per_scope_k=True)),
        ("Fixed Rep", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="rep", per_scope_k=True)),
        ("Adaptive", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="adaptive", per_scope_k=True)),
    ]

    def _pop(ora: FullHistoryOracle, engines: Dict[str, Any]) -> Tuple[List[Tuple[str, str]], Dict[Tuple[str, str], List[Set[str]]], str]:
        sk, sq = _populate_part_b_engine(ora, engines)
        return sk, sq, "br"

    return {f"budget_{B}B": _eval_budget_suite(B, systems_cfg, _pop, k=k) for B in budgets}


def _populate_dev_8_slots(ora: FullHistoryOracle, engines: Dict[str, Any]) -> Tuple[List[Tuple[str, str]], Dict[Tuple[str, str], List[Set[str]]], str]:
    """8-slot mixed k=2 development set for tuning Top-N cap (N in 2..12)."""
    all_engines: List[Any] = [ora] + list(engines.values())
    slot_keys: List[Tuple[str, str]] = []
    slot_queries: Dict[Tuple[str, str], List[Set[str]]] = {}
    for s_i in range(8):
        skey = (f"dev_{s_i}", "policy")
        pkey = (f"dev_{s_i}", "param")
        slot_keys.append(skey)
        for eng in all_engines:
            eng.propose_write(*pkey, "5d", f"dp_{s_i}", priority=2)
        if s_i < 3:
            hubs = [f"dv{s_i}_h{u}" for u in range(4)]
            for idx, (u, v) in enumerate([(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]):
                for eng in all_engines:
                    eng.propose_write(*skey, f"DV{idx}", hubs[u], 10 - idx, depends_on_sources=[hubs[v]])
            tval = "DV3"
            qs = [{hubs[0]}, {hubs[1]}, {hubs[0], hubs[1]}, {hubs[1], hubs[2]}]
        elif s_i < 6:
            for eng in all_engines:
                eng.propose_write(*skey, "DR0", f"dr0_{s_i}_a", 12, depends_on_sources=[f"dr0_{s_i}_b"])
                cl1 = [eng.dag.make_and([eng.dag.leaf(f"dd1_{s_i}_{c}_{t}") for t in range(10)]) for c in range(3)]
                eng.propose_write(*skey, "DR1", f"dd1_{s_i}_0_0", 10, custom_dag_root=eng.dag.make_or(cl1))
                cl2 = [eng.dag.make_and([eng.dag.leaf(f"dd2_{s_i}_{c}_{t}") for t in range(10)]) for c in range(4)]
                eng.propose_write(*skey, "DR2", f"dd2_{s_i}_0_0", 9, custom_dag_root=eng.dag.make_or(cl2))
            tval = "DR1"
            qs = [{f"dr0_{s_i}_a"}, {f"dr0_{s_i}_a", f"dd1_{s_i}_0_0"}]
        else:
            for eng in all_engines:
                eng.propose_write(*skey, "DC0", f"dc0_{s_i}_a", 12, depends_on_sources=[f"dc0_{s_i}_b"])
                conj = [eng.dag.make_or([eng.dag.leaf(f"dc1_{s_i}_{j}_0"), eng.dag.leaf(f"dc1_{s_i}_{j}_1")]) for j in range(8)]
                eng.propose_write(*skey, "DC1", f"dc1_{s_i}_0_0", 10, custom_dag_root=eng.dag.make_and(conj))
                eng.propose_write(*skey, "DC2", f"dcb_{s_i}_a", 9)
            tval = "DC1"
            qs = [{f"dc0_{s_i}_a"}, {f"dc0_{s_i}_a", f"dc1_{s_i}_0_0"}]
        slot_queries[skey] = qs
        for eng in all_engines:
            eng.register_rule(
                f"dr_{s_i}", f"dev_{s_i}", "rem",
                AtomCond(skey[0], skey[1], "==", tval),
                ActionSpec("slot_ref", base_slot=pkey), ActionSpec("none"), f"drs_{s_i}", priority=3,
            )
    return slot_keys, slot_queries, "dr"


def _populate_heldout_16_slots(ora: FullHistoryOracle, engines: Dict[str, Any]) -> Tuple[List[Tuple[str, str]], Dict[Tuple[str, str], List[Set[str]]], str]:
    """Unseen 16-slot multi-topology held-out workload (quorums, C5+chords, 4x8 DNF + expiry, 6x2 CNF + expiry)."""
    all_engines: List[Any] = [ora] + list(engines.values())
    slot_keys: List[Tuple[str, str]] = []
    slot_queries: Dict[Tuple[str, str], List[Set[str]]] = {}
    for s_i in range(16):
        skey = (f"ho_{s_i}", "policy")
        pkey = (f"ho_{s_i}", "param")
        slot_keys.append(skey)
        for eng in all_engines:
            eng.propose_write(*pkey, "14d", f"hp_{s_i}", priority=2)

        if s_i < 4:
            # Topology 1 (Unseen): 2-of-3 Quorum winner + redundant backup + fallback (plus 2 dominated)
            q = [f"hq_{s_i}_q{u}" for u in range(3)]
            b = [f"hq_{s_i}_b0", f"hq_{s_i}_b1"]
            for eng in all_engines:
                q_root = eng.dag.make_or([
                    eng.dag.make_and([eng.dag.leaf(q[0]), eng.dag.leaf(q[1])]),
                    eng.dag.make_and([eng.dag.leaf(q[1]), eng.dag.leaf(q[2])]),
                    eng.dag.make_and([eng.dag.leaf(q[0]), eng.dag.leaf(q[2])]),
                ])
                eng.propose_write(*skey, "Q_Top", q[0], 12, custom_dag_root=q_root)
                b_root = eng.dag.make_and([eng.dag.leaf(b[0]), eng.dag.leaf(b[1])])
                eng.propose_write(*skey, "Q_Bk1", b[0], 9, custom_dag_root=b_root)
                eng.propose_write(*skey, "Q_Bk2", f"hq_{s_i}_s2", 7)
                # Dominated write: Q_Top + Q_Bk1 strictly fail ONLY on 3 sources (> k=2), wait: q_root fails on {q0,q1}, {q1,q2}, {q0,q2}!
                # So {q0, q1} kills Q_Top, leaving Q_Bk1 (b0&b1) untouched! And {q0, b0} kills BOTH {q0?} No, q_root survives 1-of-q!
            tval = "Q_Bk1"
            qs = [{q[0], q[1]}, {q[0], q[2]}, {q[1], q[2]}]
        elif s_i < 8:
            # Topology 2 (Unseen): C5 cycle + 2 chords across 5 hubs (7 distinct shared pairs)
            h = [f"hc_{s_i}_h{u}" for u in range(5)]
            edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (0, 2), (1, 3)]
            for idx, (u, v) in enumerate(edges):
                for eng in all_engines:
                    eng.propose_write(*skey, f"H{idx}", h[u], 12 - idx, depends_on_sources=[h[v]])
            tval = "H4"
            qs = [{h[0], h[1]}, {h[1], h[2]}, {h[0], h[3]}]
        elif s_i < 12:
            # Topology 3 (Unseen): 4x8 DNF + expiring high-priority draft (exp=50) + permanent backups
            for eng in all_engines:
                if isinstance(eng, FullHistoryOracle):
                    eng.propose_write(*skey, "DF_Draft", f"hf0_{s_i}_a", 15, depends_on_sources=[f"hf0_{s_i}_b"])
                    eng.set_last_write_expiry(50)
                else:
                    eng.propose_write(*skey, "DF_Draft", f"hf0_{s_i}_a", 15, depends_on_sources=[f"hf0_{s_i}_b"], expires_at=50)
                cl4 = [eng.dag.make_and([eng.dag.leaf(f"hf1_{s_i}_{c}_{t}") for t in range(8)]) for c in range(4)]
                eng.propose_write(*skey, "DF_4x8", f"hf1_{s_i}_0_0", 11, custom_dag_root=eng.dag.make_or(cl4))
                cl3 = [eng.dag.make_and([eng.dag.leaf(f"hf2_{s_i}_{c}_{t}") for t in range(8)]) for c in range(3)]
                eng.propose_write(*skey, "DF_3x8", f"hf2_{s_i}_0_0", 9, custom_dag_root=eng.dag.make_or(cl3))
                eng.propose_write(*skey, "DF_Base", f"hf0_{s_i}_a", 3, depends_on_sources=[f"hf0_{s_i}_b", f"hf_dom_{s_i}"])
            tval = "DF_4x8"
            qs = [{f"hf0_{s_i}_a"}, {f"hf0_{s_i}_a", f"hf1_{s_i}_0_0"}]
        else:
            # Topology 4 (Unseen): 6x2 CNF + expiring top write + backup
            for eng in all_engines:
                if isinstance(eng, FullHistoryOracle):
                    eng.propose_write(*skey, "CF_Top", f"hc0_{s_i}_a", 15, depends_on_sources=[f"hc0_{s_i}_b"])
                    eng.set_last_write_expiry(50)
                else:
                    eng.propose_write(*skey, "CF_Top", f"hc0_{s_i}_a", 15, depends_on_sources=[f"hc0_{s_i}_b"], expires_at=50)
                conj6 = [eng.dag.make_or([eng.dag.leaf(f"hc1_{s_i}_{j}_0"), eng.dag.leaf(f"hc1_{s_i}_{j}_1")]) for j in range(6)]
                eng.propose_write(*skey, "CF_6x2", f"hc1_{s_i}_0_0", 11, custom_dag_root=eng.dag.make_and(conj6))
                eng.propose_write(*skey, "CF_Bk", f"hcb_{s_i}_a", 8)
                eng.propose_write(*skey, "CF_Dom", f"hc0_{s_i}_a", 3, depends_on_sources=[f"hc0_{s_i}_b", f"hc_dom_{s_i}"])
            tval = "CF_6x2"
            qs = [{f"hc0_{s_i}_a"}, {f"hc0_{s_i}_a", f"hc1_{s_i}_0_0"}]

        slot_queries[skey] = qs
        for eng in all_engines:
            eng.register_rule(
                f"hr_{s_i}", f"ho_{s_i}", "rem",
                AtomCond(skey[0], skey[1], "==", tval),
                ActionSpec("slot_ref", base_slot=pkey), ActionSpec("none"), f"hrs_{s_i}", priority=3,
            )
    return slot_keys, slot_queries, "hr"


def run_part_c_generalization_curve() -> Dict[str, Any]:
    """Tune Top-N (N in 2..12) on 8-slot Dev, then evaluate all 7 systems across B in {12k..36k} on 16 unseen slots."""
    dev_budgets = [8000, 10000, 12000, 15000, 18000, 22000]
    ho_budgets = [12000, 16000, 20000, 24000, 30000, 36000]
    k = 2
    n_grid = [2, 3, 4, 5, 6, 8, 10, 12]

    # Step 1: Tune N on Dev set per dev budget AND globally
    dev_scores_by_b: Dict[int, Dict[int, float]] = {}
    dev_best_n_by_b: Dict[int, int] = {}
    mean_by_n: Dict[int, float] = {n_cap: 0.0 for n_cap in n_grid}

    for idx_b, db in enumerate(dev_budgets):
        cfg = [(f"N{n_cap}", HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False, cap_override=n_cap)) for n_cap in n_grid]
        res_d = _eval_budget_suite(db, cfg, _populate_dev_8_slots, k=k)
        dev_scores_by_b[db] = {n_cap: res_d[f"N{n_cap}"]["exact_pct"] for n_cap in n_grid}
        best_n = max(n_grid, key=lambda nc: (dev_scores_by_b[db][nc], -nc))
        dev_best_n_by_b[db] = best_n
        for nc in n_grid:
            mean_by_n[nc] += dev_scores_by_b[db][nc]

    fixed_dev_n = max(n_grid, key=lambda nc: (mean_by_n[nc], -nc))

    # Map held-out budget grid index to dev-tuned per-B N (and also compute heldout curve for N in 2..12 oracle reference? Plan specifies dev-tuned + per-B tuned)
    curves: Dict[str, Any] = {}
    for b_idx, B in enumerate(ho_budgets):
        # Match dev budget quantile index cleanly so per-B tuning reflects matching tight->relaxed regime
        per_b_dev_n = dev_best_n_by_b[dev_budgets[b_idx]]
        systems_cfg: List[Tuple[str, Any]] = [
            (f"Full-Formula Top-{fixed_dev_n} (Dev-Tuned Fixed)", HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False, cap_override=fixed_dev_n)),
            ("Full-Formula Top-N (Per-B Dev-Tuned)", HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False, cap_override=per_b_dev_n)),
            ("Greedy-Disjoint", HeuristicFormulaPoolEngine(k_order=k, strategy="greedy_disjoint", primary_only=False)),
            ("Shared-DAG", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="dag", per_scope_k=True)),
            ("Fixed Cut", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="cut", per_scope_k=True)),
            ("Fixed Rep", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="rep", per_scope_k=True)),
            ("Adaptive", MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="adaptive", per_scope_k=True)),
        ]
        res_ho = _eval_budget_suite(B, systems_cfg, _populate_heldout_16_slots, k=k)
        # Canonicalize key names while recording tuned N metadata
        norm_ho: Dict[str, Any] = {}
        for sn, val in res_ho.items():
            if sn.startswith("Full-Formula Top-") and "Dev-Tuned Fixed" in sn:
                val["tuned_N"] = fixed_dev_n
                norm_ho["Full-Formula Top-N (Dev-Tuned)"] = val
            elif sn == "Full-Formula Top-N (Per-B Dev-Tuned)":
                val["tuned_N"] = per_b_dev_n
                norm_ho["Full-Formula Top-N (Per-B Tuned)"] = val
            else:
                norm_ho[sn] = val
        curves[f"budget_{B}B"] = norm_ho

    return {
        "dev_tuning": {
            "dev_budgets": dev_budgets,
            "n_grid": n_grid,
            "fixed_dev_tuned_N": fixed_dev_n,
            "dev_best_n_by_budget": {str(b): dev_best_n_by_b[b] for b in dev_budgets},
            "dev_mean_exact_pct_by_N": {str(nc): round(mean_by_n[nc] / len(dev_budgets), 1) for nc in n_grid},
        },
        "heldout_16_slots": curves,
    }


def _measure_heap_bytes(build_fn: Any) -> Tuple[Any, int, int]:
    """Build object while measuring traced live current and peak Python heap bytes via `tracemalloc`."""
    tracemalloc.start()
    snap_before = tracemalloc.take_snapshot()
    obj = build_fn()
    cur_b, peak_b = tracemalloc.get_traced_memory()
    snap_after = tracemalloc.take_snapshot()
    tracemalloc.stop()
    diff = snap_after.compare_to(snap_before, "lineno")
    live_retained = max(0, sum(stat.size_diff for stat in diff))
    return obj, int(live_retained), int(peak_b)


def run_part_d_dual_o1_scaling() -> Dict[str, Any]:
    """Measure persisted bytes, scope bytes, SQLite `.db`, `len(dag.nodes)`, and `tracemalloc` heap under both workloads."""
    # 1. Sequential Overwrites: 10, 100, 1000, 10000
    ovr_checkpoints = [10, 100, 1000, 10000]
    overwrite_rows: Dict[str, List[Dict[str, Any]]] = {"MemRewind-V4 (Adaptive)": [], "Full-History (Uncompressed)": []}
    for label, kw in (
        ("MemRewind-V4 (Adaptive)", {"support_mode": "adaptive", "use_dominance": True, "per_scope_k": True}),
        ("Full-History (Uncompressed)", {"support_mode": "dag", "use_dominance": False, "per_scope_k": True}),
    ):
        for n_w in ovr_checkpoints:
            slot = ("P", "quota")

            def _build_ovr() -> MemRewindV4Engine:
                e = MemRewindV4Engine(semantics="eligible", k_order=1, **kw)
                for i in range(1, n_w + 1):
                    e.propose_write(*slot, str(i % 10), f"s{i:05}", priority=1)
                return e

            eng, heap_cur, heap_peak = _measure_heap_bytes(_build_ovr)
            bd = eng.persisted_bytes_breakdown()
            eq = copy.deepcopy(eng)
            eq.retract({f"s{n_w:05}"})
            res = eq.resolve_slot(slot)
            overwrite_rows[label].append({
                "writes": n_w,
                "candidates_kept": len(eng.candidates[slot]),
                "active_scope_ids": len(eng.slot_scope_sources[slot]),
                "scope_index_bytes": bd["scope_index_bytes"],
                "total_persisted_bytes": bd["total_persisted_bytes"],
                "sqlite_db_bytes": eng.measure_sqlite_disk_bytes(),
                "dag_nodes": len(eng.dag.nodes),
                "tracemalloc_live_bytes": heap_cur,
                "tracemalloc_peak_bytes": heap_peak,
                "retract_latest_ok": (res.status == "PUBLISH" and res.value == str((n_w - 1) % 10)),
            })

    # 2. Same-Value Corroborations: 10, 100, 1000
    corr_checkpoints = [10, 100, 1000]
    corr_rows: Dict[str, List[Dict[str, Any]]] = {
        "Adaptive (V4)": [],
        "Fixed Rep (V4)": [],
        "Fixed Cut (V4)": [],
        "Full-History (No-Dom)": [],
    }
    for label, kw in (
        ("Adaptive (V4)", {"support_mode": "adaptive", "use_dominance": True, "per_scope_k": True}),
        ("Fixed Rep (V4)", {"support_mode": "rep", "use_dominance": True, "per_scope_k": True}),
        ("Fixed Cut (V4)", {"support_mode": "cut", "use_dominance": True, "per_scope_k": True}),
        ("Full-History (No-Dom)", {"support_mode": "dag", "use_dominance": False, "per_scope_k": True}),
    ):
        for n_w in corr_checkpoints:
            slot = ("P", "deadline")

            def _build_corr() -> MemRewindV4Engine:
                e = MemRewindV4Engine(semantics="eligible", k_order=1, **kw)
                for i in range(n_w):
                    e.propose_write(*slot, "Monday", f"sc_{i:04}", priority=2, corroborate_same_value=True)
                return e

            eng, heap_cur, heap_peak = _measure_heap_bytes(_build_corr)
            bd = eng.persisted_bytes_breakdown()
            eq = copy.deepcopy(eng)
            eq.retract({"sc_0000"})
            res = eq.resolve_slot(slot)
            corr_rows[label].append({
                "corroborations": n_w,
                "compiled_mode": eng.slot_compiled_mode.get(slot, "dag"),
                "candidates_kept": len(eng.candidates[slot]),
                "active_scope_ids": len(eng.slot_scope_sources[slot]),
                "scope_index_bytes": bd["scope_index_bytes"],
                "total_persisted_bytes": bd["total_persisted_bytes"],
                "sqlite_db_bytes": eng.measure_sqlite_disk_bytes(),
                "dag_nodes": len(eng.dag.nodes),
                "tracemalloc_live_bytes": heap_cur,
                "tracemalloc_peak_bytes": heap_peak,
                "retract_s0_ok": (res.status == "PUBLISH" and res.value == "Monday"),
            })

    return {"overwrites_10k": overwrite_rows, "corroborations_1k": corr_rows}


def main() -> None:
    out_dir = ROOT / "results_v4" / "exp2_r4_budget_and_generalization"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[Exp-2 R4] Running Part A: Exhaustive Shared-Graph Query Sweep (k=1:3, k=2:10, k=3:25)...", flush=True)
    part_a = run_part_a_exhaustive_sharing()
    print("[Exp-2 R4] Running Part B: Equal-Byte Budget Sweep (4-way classification across 7 systems)...", flush=True)
    part_b = run_part_b_equal_byte_budget()
    print("[Exp-2 R4] Running Part C: Dev-Tuned vs Unseen 16-Slot Multi-Topology Generalization Curve...", flush=True)
    part_c = run_part_c_generalization_curve()
    print("[Exp-2 R4] Running Part D: Dual O(1) Scaling Proof (10k Overwrites + 1k Corroborations + tracemalloc + DAG nodes)...", flush=True)
    part_d = run_part_d_dual_o1_scaling()

    summary = {"part_a": part_a, "part_b": part_b, "part_c": part_c, "part_d": part_d}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    # Build comprehensive Markdown report
    lines = [
        "# Exp-2 R4: 4-Way Classification, Equal-Byte Budgets, Held-Out Multi-Topology Generalization & Dual O(1) Scaling",
        "",
        "## Part A. Exhaustive Non-Empty |R| <= k Queries on Shared Cliques",
        "",
        "| k | Queries | System | Exact ↑ | Wrong Publish (Retr / Stale) ↓ | Missing | Hold | Bytes | SQLite `.db` |",
        "|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for k in (1, 2, 3):
        kd = part_a[f"k_{k}"]
        nq = kd["n_queries"]
        for sn, m in kd["systems"].items():
            wb = m["wrong_breakdown"]
            lines.append(
                f"| {k} | {nq} | {sn} | **{m['exact']}/{nq} ({m['exact_pct']:.1f}%)** | {m['wrong_publish']} ({wb['retracted']}/{wb['stale']}) | {m['missing']} | {m['hold']} | {m['persisted_bytes']} | {m['sqlite_db_bytes']} |"
            )

    lines.extend([
        "",
        "## Part B. Equal-Byte Budget Sweep (`B in {9500, 11800, 14600, 20700}`, `n=32` queries)",
        "",
        "| Budget `B` | System | Exact ↑ | Wrong Publish (R/S) ↓ | Missing | Hold | Plan Exact | Pre B | Post Max (Over) | SQLite `.db` |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for b_key, b_res in part_b.items():
        for sn, m in b_res.items():
            wb = m["wrong_breakdown"]
            lines.append(
                f"| {m['budget_bytes']} | {sn} | **{m['exact']}/{m['n']} ({m['exact_pct']:.1f}%)** | {m['wrong_publish']} ({wb['retracted']}/{wb['stale']}) | {m['missing']} | {m['hold']} | {m['plan_exact_pct']:.1f}% | {m['pre_bytes']} | {m['post_max_bytes']} ({m['after_over_budget_cnt']}) | {m['sqlite_db_bytes']} |"
            )

    lines.extend([
        "",
        "## Part C. Unseen 16-Slot Multi-Topology Held-Out Generalization Curve (`n=40` queries)",
        "",
        f"- Dev tuning on 8-slot dev set (`k=2`, N grid `{part_c['dev_tuning']['n_grid']}`): Fixed Dev-Tuned `N* = {part_c['dev_tuning']['fixed_dev_tuned_N']}`, per-B best N = `{part_c['dev_tuning']['dev_best_n_by_budget']}`",
        "",
        "| Budget `B` | System | Exact ↑ | Wrong (R/S) ↓ | Missing | Hold | Plan Exact | Pre B | Post Max (Over) | SQLite `.db` |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for b_key, b_res in part_c["heldout_16_slots"].items():
        for sn, m in b_res.items():
            wb = m["wrong_breakdown"]
            extra_n = f" [N={m['tuned_N']}]" if "tuned_N" in m else ""
            lines.append(
                f"| {m['budget_bytes']} | {sn}{extra_n} | **{m['exact']}/{m['n']} ({m['exact_pct']:.1f}%)** | {m['wrong_publish']} ({wb['retracted']}/{wb['stale']}) | {m['missing']} | {m['hold']} | {m['plan_exact_pct']:.1f}% | {m['pre_bytes']} | {m['post_max_bytes']} ({m['after_over_budget_cnt']}) | {m['sqlite_db_bytes']} |"
            )

    lines.extend([
        "",
        "## Part D. Dual O(1) Scaling Proof",
        "",
        "### D1. Sequential Overwrites (`10 -> 10,000`)",
        "",
        "| Writes | System | Kept | Scope IDs | Scope B | Total Persisted B | SQLite `.db` | DAG Nodes | `tracemalloc` Live / Peak B | Latest Retract |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for sn, rows in part_d["overwrites_10k"].items():
        for r in rows:
            lines.append(
                f"| {r['writes']} | {sn} | {r['candidates_kept']} | {r['active_scope_ids']} | {r['scope_index_bytes']} | **{r['total_persisted_bytes']}** | {r['sqlite_db_bytes']} | {r['dag_nodes']} | {r['tracemalloc_live_bytes']} / {r['tracemalloc_peak_bytes']} | {r['retract_latest_ok']} |"
            )

    lines.extend([
        "",
        "### D2. Same-Value Corroborations (`10 -> 1,000`)",
        "",
        "| Corroborations | System | Compiled | Scope IDs | Scope B | Total Persisted B | SQLite `.db` | DAG Nodes | `tracemalloc` Live / Peak B | Retract S0 |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---|",
    ])
    for sn, rows in part_d["corroborations_1k"].items():
        for r in rows:
            lines.append(
                f"| {r['corroborations']} | {sn} | `{r['compiled_mode']}` | {r['active_scope_ids']} | {r['scope_index_bytes']} | **{r['total_persisted_bytes']}** | {r['sqlite_db_bytes']} | {r['dag_nodes']} | {r['tracemalloc_live_bytes']} / {r['tracemalloc_peak_bytes']} | {r['retract_s0_ok']} |"
            )

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md, flush=True)


if __name__ == "__main__":
    main()
