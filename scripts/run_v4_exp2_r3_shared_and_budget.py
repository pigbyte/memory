#!/usr/bin/env python3
"""Exp-2 R3: Dependency-Sharing Sweep, Equal Persisted-Byte Budget Comparison, and Single-Slot O(1) Scaling.

Zero LLM calls. Directly addresses Reviewer R3 items P1-2, P1-3, P1-1:
  - Apples-to-apples JSON/SQLite schema across ALL baselines by implementing heuristics
    (`Primary-Only Top-(k+1)`, `Full-Formula Top-(k+1)`, `Greedy-Disjoint-Cover`) as subclasses
    of `MemRewindV4Engine` with heuristic post-write truncation and NO `evicted_gap_rank` guard.
  - Part A: Dependency-sharing sweep (rho in {0.0, 0.25, 0.50, 0.75, 1.0}) across k in {1, 2, 3}
    scoring strictly on AFFECTED slots + shared PendingPlan rule evaluation + unaffected slot check.
  - Part B: Equal Persisted-Byte Budget sweep on a 12-slot mixed `k=2` workload
    (4 K4 correlated-collapse + 4 3x10 DNF + 4 8x2 CNF slots) across realistic budgets
    B in {9500, 11800, 14600, 20700} bytes, asserting `actual_persisted_bytes <= B` for every system.
  - Part C: Single-slot 10 -> 10,000 writes O(1) Active-Scope storage scaling (MemRewind-V3 vs Full-History).
"""
from __future__ import annotations

import copy
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract_v4.boolean_dag import BooleanDAG
from retract_v4.engine import ActionSpec, AtomCond, Candidate, MemRewindV4Engine
from retract_v4.oracle import FullHistoryOracle


def _pct_stats(ms_list: List[float]) -> Tuple[float, float]:
    if not ms_list:
        return 0.0, 0.0
    s = sorted(ms_list)
    return round(s[len(s) // 2], 3), round(s[min(len(s) - 1, int(math.ceil(0.95 * len(s))) - 1)], 3)


class HeuristicFormulaPoolEngine(MemRewindV4Engine):
    """Unified-schema heuristic baseline subclassing MemRewindV4Engine.

    Shares identical candidate, BooleanDAG, rule, PendingPlan, and SQLite serialization formats
    with MemRewind-V3, differing ONLY in heuristic truncation without `evicted_gap_rank`.
    """

    def __init__(
        self,
        *,
        k_order: int = 1,
        strategy: str = "top_rank",  # "top_rank" | "greedy_disjoint"
        primary_only: bool = False,
        cap_override: Optional[int] = None,
    ) -> None:
        super().__init__(
            semantics="eligible",
            k_order=k_order,
            support_mode="dag",
            use_dominance=False,
            per_scope_k=True,
        )
        assert strategy in ("top_rank", "greedy_disjoint")
        self.strategy = strategy
        self.primary_only = primary_only
        self.cap_override = cap_override

    def propose_write(
        self,
        entity: str,
        attr: str,
        value: str,
        source_id: str,
        priority: int,
        *,
        custom_dag_root: Optional[int] = None,
        depends_on_sources: Optional[List[str]] = None,
        **kwargs: Any,
    ) -> Tuple[bool, str]:
        if self.primary_only:
            # Primary-Only ignores secondary conjuncts/alternatives and tracks only primary source_id
            dag_root = self.dag.leaf(source_id)
            return super().propose_write(
                entity, attr, value, source_id, priority,
                custom_dag_root=dag_root, depends_on_sources=None, **kwargs,
            )
        return super().propose_write(
            entity, attr, value, source_id, priority,
            custom_dag_root=custom_dag_root, depends_on_sources=depends_on_sources, **kwargs,
        )

    def _compress_slot_candidates(self, key: Tuple[str, str], added_dag_root: Optional[int] = None) -> int:
        pool = self.candidates.get(key, [])
        pool.sort(key=lambda c: c.rank, reverse=True)
        self.slot_rep_records.pop(key, None)
        self.slot_cut_records.pop(key, None)
        self.slot_cut_extra_scope.pop(key, None)
        self.slot_compiled_mode[key] = "dag"
        lim = self.cap_override if self.cap_override is not None else (self.k_order + 1)
        if len(pool) <= lim:
            self._sync_active_scope(key)
            return 0

        dropped = len(pool) - lim
        if self.strategy == "top_rank":
            self.candidates[key] = pool[:lim]
        else:
            # Greedy-Disjoint-Cover: always keep highest-rank winner, then maximize new uncovered sources
            kept: List[Candidate] = [pool[0]]
            covered: Set[str] = set(self.dag.sources_of(pool[0].dag_root_id))
            remaining = list(pool[1:])
            while remaining and len(kept) < lim:
                best_idx = 0
                best_gain = -1
                for idx, cand in enumerate(remaining):
                    gain = len(self.dag.sources_of(cand.dag_root_id) - covered)
                    if gain > best_gain:
                        best_gain = gain
                        best_idx = idx
                picked = remaining.pop(best_idx)
                kept.append(picked)
                covered.update(self.dag.sources_of(picked.dag_root_id))
            kept.sort(key=lambda c: c.rank, reverse=True)
            self.candidates[key] = kept

        # Intentionally do NOT set `evicted_gap_rank`: heuristics lack fail-closed gap guards.
        self._sync_active_scope(key)
        return dropped

    def trim_to_budget_unprotected(self, max_total_bytes: int) -> int:
        """Drop lowest-rank backup candidates until `total_persisted_bytes() <= max_total_bytes` without gap guards."""
        dropped_keys: Set[Tuple[str, str]] = set()
        evicted = 0
        while self.total_persisted_bytes() > max_total_bytes:
            backups = []
            for k, pool in self.candidates.items():
                if len(pool) > 1:
                    ordered = sorted(pool, key=lambda c: c.rank, reverse=True)
                    c_low = ordered[-1]
                    backups.append((c_low.rank, k, c_low))
            if not backups:
                break
            backups.sort(key=lambda x: x[0])
            _, k_drop, c_drop = backups[0]
            self.candidates[k_drop].remove(c_drop)
            self._sync_active_scope(k_drop)
            dropped_keys.add(k_drop)
            evicted += 1
        for k in dropped_keys:
            self._sync_active_slot_cache(k)
        if dropped_keys:
            self._recompute_triggered_rules(dropped_keys)
        return evicted


def _build_dag_from_clauses(dag: BooleanDAG, clauses: List[List[str]]) -> int:
    return dag.make_or([dag.make_and([dag.leaf(s) for s in cl]) for cl in clauses])


def _slot_specs_for_k(s_i: int, k: int, is_shared: bool) -> Tuple[List[Tuple[str, int, str, List[List[str]]]], List[Set[str]], str]:
    """Generate (val, prio, lead_src, DNF-clause-list), valid <=k retractions, and trigger target."""
    if not is_shared:
        specs: List[Tuple[str, int, str, List[List[str]]]] = []
        n_cands = k + 2
        for j in range(n_cands):
            s0, s1 = f"d{s_i}_{j}_a", f"d{s_i}_{j}_b"
            specs.append((f"V_{j}", 10 - j, s0, [[s0, s1]]))
        retract_queries = [{f"d{s_i}_{j}_b" for j in range(k)}]
        return specs, retract_queries, f"V_{k}"

    if k == 1:
        a, b, c = f"t{s_i}_A", f"t{s_i}_B", f"t{s_i}_C"
        specs = [
            ("V_0", 5, a, [[a, b]]),
            ("V_1", 4, c, [[c, a]]),
            ("V_2", 3, b, [[b, c]]),
        ]
        return specs, [{a}, {b}, {c}], "V_2"

    if k == 2:
        hubs = [f"k2_{s_i}_h{u}" for u in range(4)]
        pairs = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
        specs = [
            (
                f"V_{idx}",
                10 - idx,
                hubs[u] if (idx % 2 == 0) else hubs[v],
                [[hubs[u], hubs[v]]],
            )
            for idx, (u, v) in enumerate(pairs)
        ]
        queries = [
            {hubs[0]}, {hubs[1]}, {hubs[2]}, {hubs[3]},
            {hubs[0], hubs[1]}, {hubs[1], hubs[2]}, {hubs[2], hubs[3]},
        ]
        return specs, queries, "V_3"

    # k == 3: Full K_5 clique (all C(5,2)=10 = C(2+3, 3) pairs across 5 hubs)
    hubs = [f"k3_{s_i}_h{u}" for u in range(5)]
    pairs = [(u, v) for u in range(5) for v in range(u + 1, 5)]
    specs = [
        (
            f"V_{idx}",
            15 - idx,
            hubs[u] if (idx % 2 == 0) else hubs[v],
            [[hubs[u], hubs[v]]],
        )
        for idx, (u, v) in enumerate(pairs)
    ]
    queries = [
        {hubs[0]}, {hubs[1]}, {hubs[2]},
        {hubs[0], hubs[1]}, {hubs[1], hubs[2]}, {hubs[0], hubs[2]},
        {hubs[0], hubs[1], hubs[2]},
    ]
    return specs, queries, "V_4"


def run_part_a_sharing_sweep(n_slots: int = 24) -> Dict[str, Any]:
    """Sweep sharing fraction rho in {0.0, 0.25, 0.50, 0.75, 1.0} across k in {1, 2, 3}."""
    rhos = [0.0, 0.25, 0.50, 0.75, 1.0]
    sys_names = [
        "Primary-Only Top-(k+1)",
        "Full-Formula Top-(k+1)",
        "Greedy-Disjoint-Cover",
        "Shared-DAG (Counterfactual)",
        "MemRewind-V3 (Adaptive)",
        "Full-History (Uncompressed)",
    ]
    out: Dict[str, Any] = {}

    for k in (1, 2, 3):
        k_key = f"k_{k}"
        out[k_key] = {}
        for rho in rhos:
            n_shared = round(rho * n_slots)
            agg = {
                sn: {
                    "aff_exact": 0, "aff_hold": 0, "aff_false": 0, "aff_n": 0,
                    "unaff_exact": 0, "unaff_n": 0,
                    "plan_exact": 0, "plan_n": 0,
                    "bytes": 0, "sqlite": 0, "lat_ms": [],
                }
                for sn in sys_names
            }

            ora = FullHistoryOracle(semantics="eligible")
            prm = HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=True)
            fft = HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False)
            gdc = HeuristicFormulaPoolEngine(k_order=k, strategy="greedy_disjoint", primary_only=False)
            sdg = MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="dag", per_scope_k=True)
            v3m = MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="adaptive", per_scope_k=True)
            full_hist = MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="dag", use_dominance=False, per_scope_k=True)

            engines: Dict[str, Any] = {
                "Primary-Only Top-(k+1)": prm,
                "Full-Formula Top-(k+1)": fft,
                "Greedy-Disjoint-Cover": gdc,
                "Shared-DAG (Counterfactual)": sdg,
                "MemRewind-V3 (Adaptive)": v3m,
                "Full-History (Uncompressed)": full_hist,
            }

            slot_keys: List[Tuple[str, str]] = []
            slot_queries: Dict[Tuple[str, str], List[Set[str]]] = {}
            slot_sources: Dict[Tuple[str, str], Set[str]] = {}

            for s_i in range(n_slots):
                is_sh = (s_i < n_shared)
                skey = (f"slot_{s_i}", "policy")
                pkey = (f"slot_{s_i}", "param")
                slot_keys.append(skey)
                specs, qs, target_val = _slot_specs_for_k(s_i, k, is_sh)
                slot_queries[skey] = qs
                slot_sources[skey] = {src for _, _, _, cl in specs for c in cl for src in c}

                ora.propose_write(*pkey, "7d", f"p_{s_i}", priority=2)
                for eng in engines.values():
                    eng.propose_write(*pkey, "7d", f"p_{s_i}", priority=2)

                for val, prio, lead, clauses in specs:
                    ora.propose_write(*skey, val, lead, prio, custom_dag_root=_build_dag_from_clauses(ora.dag, clauses))
                    for eng in engines.values():
                        eng.propose_write(*skey, val, lead, prio, custom_dag_root=_build_dag_from_clauses(eng.dag, clauses))

                rid = f"rule_{s_i}"
                ora.register_rule(
                    rid, f"slot_{s_i}", "rem",
                    AtomCond(skey[0], skey[1], "==", target_val),
                    ActionSpec("slot_ref", base_slot=pkey), ActionSpec("none"), f"rsrc_{s_i}", priority=3,
                )
                for eng in engines.values():
                    eng.register_rule(
                        rid, f"slot_{s_i}", "rem",
                        AtomCond(skey[0], skey[1], "==", target_val),
                        ActionSpec("slot_ref", base_slot=pkey), ActionSpec("none"), f"rsrc_{s_i}", priority=3,
                    )

            for sn, eng in engines.items():
                agg[sn]["bytes"] = eng.total_persisted_bytes()
                agg[sn]["sqlite"] = eng.measure_sqlite_disk_bytes()

            for target_slot in slot_keys:
                for rs in slot_queries[target_slot]:
                    o_slots, o_plans = ora.replay_all(rs)
                    for sn, base_eng in engines.items():
                        obj = copy.deepcopy(base_eng)
                        t0 = time.perf_counter()
                        obj.retract(rs)
                        lat = (time.perf_counter() - t0) * 1000.0
                        agg[sn]["lat_ms"].append(lat)

                        for chk_i, ck in enumerate(slot_keys):
                            is_aff = not slot_sources[ck].isdisjoint(rs)
                            exp_val = o_slots.get(ck)
                            r_sl = obj.resolve_slot(ck)
                            r_st, r_val = r_sl.status, r_sl.value
                            is_exact = (exp_val is None and r_st == "EMPTY") or (exp_val is not None and r_st == "PUBLISH" and r_val == exp_val)
                            is_hold = (not is_exact) and (r_st == "HOLD")
                            is_false = (not is_exact) and (not is_hold)

                            if is_aff:
                                agg[sn]["aff_n"] += 1
                                agg[sn]["aff_exact"] += int(is_exact)
                                agg[sn]["aff_hold"] += int(is_hold)
                                agg[sn]["aff_false"] += int(is_false)
                                rid = f"rule_{chk_i}"
                                exp_p = o_plans[rid]
                                ep = obj.pending_plans[rid]
                                p_ok = (ep.status == exp_p.status and ep.value == exp_p.value)
                                agg[sn]["plan_n"] += 1
                                agg[sn]["plan_exact"] += int(p_ok)
                            else:
                                agg[sn]["unaff_n"] += 1
                                agg[sn]["unaff_exact"] += int(is_exact)

            rho_res: Dict[str, Any] = {}
            for sn in sys_names:
                d = agg[sn]
                p50, p95 = _pct_stats(d["lat_ms"])
                rho_res[sn] = {
                    "affected_n": d["aff_n"],
                    "affected_exact_pct": round(100.0 * d["aff_exact"] / max(1, d["aff_n"]), 1),
                    "affected_hold_pct": round(100.0 * d["aff_hold"] / max(1, d["aff_n"]), 1),
                    "affected_false_pct": round(100.0 * d["aff_false"] / max(1, d["aff_n"]), 1),
                    "unaffected_n": d["unaff_n"],
                    "unaffected_exact_pct": round(100.0 * d["unaff_exact"] / max(1, d["unaff_n"]), 1),
                    "plan_exact_pct": round(100.0 * d["plan_exact"] / max(1, d["plan_n"]), 1),
                    "total_persisted_bytes": d["bytes"],
                    "sqlite_disk_bytes": d["sqlite"],
                    "p50_ms": p50,
                    "p95_ms": p95,
                }
            out[k_key][f"rho_{rho:.2f}"] = rho_res
    return out


def _populate_part_b_engine(ora: Optional[FullHistoryOracle], engines: Dict[str, Any]) -> Tuple[List[Tuple[str, str]], Dict[Tuple[str, str], List[Set[str]]]]:
    """Build mixed 12-slot k=2 workload (4 K4 + 4 3x10 DNF + 4 8x2 CNF)."""
    all_engines: List[Any] = ([ora] if ora is not None else []) + list(engines.values())
    slot_keys: List[Tuple[str, str]] = []
    slot_queries: Dict[Tuple[str, str], List[Set[str]]] = {}

    for s_i in range(12):
        skey = (f"b_{s_i}", "policy")
        pkey = (f"b_{s_i}", "param")
        slot_keys.append(skey)
        for eng in all_engines:
            eng.propose_write(*pkey, "7d", f"bp_{s_i}", priority=2)

        if s_i < 4:
            # 4 K4 correlated-collapse slots + 2 dominated redundant writes
            hubs = [f"k{s_i}_h{u}" for u in range(4)]
            pairs = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
            for idx, (u, v) in enumerate(pairs):
                lead = hubs[u] if idx % 2 == 0 else hubs[v]
                dep = hubs[v] if idx % 2 == 0 else hubs[u]
                for eng in all_engines:
                    eng.propose_write(*skey, f"V{idx}", lead, 10 - idx, depends_on_sources=[dep])
            for ex in range(2):
                for eng in all_engines:
                    eng.propose_write(*skey, f"D{ex}", hubs[0], 3 - ex, depends_on_sources=[hubs[1], f"dm{s_i}_{ex}"])
            tval = "V3"
            qs = [{hubs[0]}, {hubs[1]}, {hubs[0], hubs[1]}, {hubs[1], hubs[2]}]
        elif s_i < 8:
            # 4 3x10 DNF slots: small winner R0, huge 3x10 DNF backup R1 + 4x10 DNF backup R2
            for eng in all_engines:
                eng.propose_write(*skey, "R0", f"r0_{s_i}_a", 12, depends_on_sources=[f"r0_{s_i}_b"])
                cl1 = [eng.dag.make_and([eng.dag.leaf(f"d1_{s_i}_{c}_{t}") for t in range(10)]) for c in range(3)]
                eng.propose_write(*skey, "R1", f"d1_{s_i}_0_0", 10, custom_dag_root=eng.dag.make_or(cl1))
                cl2 = [eng.dag.make_and([eng.dag.leaf(f"d2_{s_i}_{c}_{t}") for t in range(10)]) for c in range(4)]
                eng.propose_write(*skey, "R2", f"d2_{s_i}_0_0", 9, custom_dag_root=eng.dag.make_or(cl2))
                for ex in range(2):
                    eng.propose_write(*skey, f"DR{ex}", f"r0_{s_i}_a", 3 - ex, depends_on_sources=[f"r0_{s_i}_b", f"ex_{s_i}_{ex}"])
            tval = "R1"
            qs = [{f"r0_{s_i}_a"}, {f"r0_{s_i}_a", f"d1_{s_i}_0_0"}]
        else:
            # 4 8x2 CNF slots: small winner C0, 8x2 CNF backup C1, backup C2
            for eng in all_engines:
                eng.propose_write(*skey, "C0", f"c0_{s_i}_a", 12, depends_on_sources=[f"c0_{s_i}_b"])
                conj = [eng.dag.make_or([eng.dag.leaf(f"c1_{s_i}_{j}_0"), eng.dag.leaf(f"c1_{s_i}_{j}_1")]) for j in range(8)]
                eng.propose_write(*skey, "C1", f"c1_{s_i}_0_0", 10, custom_dag_root=eng.dag.make_and(conj))
                eng.propose_write(*skey, "C2", f"cb_{s_i}_a", 9)
                for ex in range(2):
                    eng.propose_write(*skey, f"DC{ex}", f"c0_{s_i}_a", 3 - ex, depends_on_sources=[f"c0_{s_i}_b", f"dc_{s_i}_{ex}"])
            tval = "C1"
            qs = [{f"c0_{s_i}_a"}, {f"c0_{s_i}_a", f"c1_{s_i}_0_0"}]

        slot_queries[skey] = qs
        for eng in all_engines:
            eng.register_rule(
                f"br_{s_i}", f"b_{s_i}", "rem",
                AtomCond(skey[0], skey[1], "==", tval),
                ActionSpec("slot_ref", base_slot=pkey), ActionSpec("none"), f"brs_{s_i}", priority=3,
            )

    return slot_keys, slot_queries


def run_part_b_equal_byte_budget() -> Dict[str, Any]:
    """Compare all systems trimmed strictly within identical persisted-byte budgets B in {9500, 11800, 14600, 20700}."""
    budgets = [9500, 11800, 14600, 20700]
    k = 2
    sys_names = [
        "Full-Formula Top-(k+1)",
        "Greedy-Disjoint-Cover",
        "Shared-DAG (MemRewind)",
        "MemRewind-V3 (Adaptive)",
    ]
    out: Dict[str, Any] = {}

    for B in budgets:
        b_key = f"budget_{B}B"
        ora = FullHistoryOracle(semantics="eligible")
        engines: Dict[str, Any] = {
            "Full-Formula Top-(k+1)": HeuristicFormulaPoolEngine(k_order=k, strategy="top_rank", primary_only=False),
            "Greedy-Disjoint-Cover": HeuristicFormulaPoolEngine(k_order=k, strategy="greedy_disjoint", primary_only=False),
            "Shared-DAG (MemRewind)": MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="dag", per_scope_k=True),
            "MemRewind-V3 (Adaptive)": MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="adaptive", per_scope_k=True),
        }
        slot_keys, slot_queries = _populate_part_b_engine(ora, engines)

        for sn, eng in engines.items():
            if isinstance(eng, HeuristicFormulaPoolEngine):
                eng.trim_to_budget_unprotected(B)
            else:
                eng.enforce_total_bytes_budget(B, eviction_policy="protect_sinks")
            actual_b = eng.total_persisted_bytes()
            assert actual_b <= B, f"{sn} exceeded budget {B}: actual={actual_b}"

        b_res: Dict[str, Any] = {}
        for sn in sys_names:
            base_obj = engines[sn]
            aff_exact = aff_hold = aff_false = plan_exact = aff_n = 0
            for skey in slot_keys:
                s_idx = int(skey[0].split("_")[1])
                for rs in slot_queries[skey]:
                    o_slots, o_plans = ora.replay_all(rs)
                    obj_q = copy.deepcopy(base_obj)
                    obj_q.retract(rs)
                    exp_val = o_slots.get(skey)
                    r_sl = obj_q.resolve_slot(skey)
                    r_st, r_val = r_sl.status, r_sl.value
                    ep = obj_q.pending_plans[f"br_{s_idx}"]
                    p_ok = (ep.status == o_plans[f"br_{s_idx}"].status and ep.value == o_plans[f"br_{s_idx}"].value)
                    is_exact = (exp_val is None and r_st == "EMPTY") or (exp_val is not None and r_st == "PUBLISH" and r_val == exp_val)
                    is_hold = (not is_exact) and (r_st == "HOLD")
                    is_false = (not is_exact) and (not is_hold)
                    aff_n += 1
                    aff_exact += int(is_exact)
                    aff_hold += int(is_hold)
                    aff_false += int(is_false)
                    plan_exact += int(p_ok)

            b_res[sn] = {
                "budget_bytes": B,
                "actual_persisted_bytes": base_obj.total_persisted_bytes(),
                "sqlite_disk_bytes": base_obj.measure_sqlite_disk_bytes(),
                "affected_n": aff_n,
                "affected_exact_pct": round(100.0 * aff_exact / max(1, aff_n), 1),
                "affected_hold_pct": round(100.0 * aff_hold / max(1, aff_n), 1),
                "affected_false_pct": round(100.0 * aff_false / max(1, aff_n), 1),
                "plan_exact_pct": round(100.0 * plan_exact / max(1, aff_n), 1),
            }
        out[b_key] = b_res
    return out


def run_part_c_slot_o1_scaling() -> Dict[str, Any]:
    """Compare single-slot 10 -> 10,000 writes + post-write retraction between MemRewind-V3 (Active-Scope O(1)) and Full-History."""
    checkpoints = [10, 100, 1000, 10000]
    results: Dict[str, List[Dict[str, Any]]] = {"MemRewind-V3 (Active-Scope O(1))": [], "Full-History (No-Dom)": []}
    configs = [
        ("MemRewind-V3 (Active-Scope O(1))", {"support_mode": "adaptive", "use_dominance": True, "per_scope_k": True}),
        ("Full-History (No-Dom)", {"support_mode": "dag", "use_dominance": False, "per_scope_k": True}),
    ]
    for label, kw in configs:
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, **kw)
        slot = ("P", "quota")
        for i in range(1, 10001):
            eng.propose_write(*slot, str(i % 10), f"s{i:05}", priority=1)
            if i in checkpoints:
                bd = eng.persisted_bytes_breakdown()
                eq = copy.deepcopy(eng)
                eq.retract({f"s{i:05}"})
                res = eq.resolve_slot(slot)
                results[label].append({
                    "writes": i,
                    "candidates_kept": len(eng.candidates[slot]),
                    "active_scope_ids": len(eng.slot_scope_sources[slot]),
                    "scope_index_bytes": bd["scope_index_bytes"],
                    "total_persisted_bytes": bd["total_persisted_bytes"],
                    "sqlite_disk_bytes": eng.measure_sqlite_disk_bytes(),
                    "retract_latest_ok": (res.status == "PUBLISH" and res.value == str((i - 1) % 10)),
                })
    return results


def main() -> None:
    out_dir = ROOT / "results_v4" / "exp2_r3_shared_and_budget"
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    part_a = run_part_a_sharing_sweep()
    t1 = time.perf_counter()
    part_b = run_part_b_equal_byte_budget()
    t2 = time.perf_counter()
    part_c = run_part_c_slot_o1_scaling()
    t3 = time.perf_counter()

    summary = {
        "runtime_s": {"part_a": round(t1 - t0, 2), "part_b": round(t2 - t1, 2), "part_c": round(t3 - t2, 2)},
        "part_a_sharing_sweep": part_a,
        "part_b_equal_byte_budget": part_b,
        "part_c_o1_slot_scaling": part_c,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# Exp-2 R3: Shared-Dependency Collapse Sweep, Equal-Byte Budget & Active-Scope $O(1)$ Scaling",
        "",
        "## Part A: Dependency-Sharing Sweep (`k in {1,2,3}`, `rho in {0.0 .. 1.0}`, Unified Schema, Strictly Affected Slots)",
    ]
    for k_key, rmap in part_a.items():
        lines.extend([
            "",
            f"### `{k_key}` (`k = {k_key.split('_')[1]}`)",
            "| Sharing `rho` | System | Aff Exact ↑ | Aff False ↓ | Aff Hold | Unaff Exact ↑ | Plan Exact ↑ | Bytes ↓ | SQLite `.db` |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for rk, smap in rmap.items():
            for sn, r in smap.items():
                lines.append(
                    f"| `{rk}` | `{sn}` | **{r['affected_exact_pct']}%** | **{r['affected_false_pct']}%** | {r['affected_hold_pct']}% | "
                    f"{r['unaffected_exact_pct']}% | **{r['plan_exact_pct']}%** | {r['total_persisted_bytes']:,} B | {r['sqlite_disk_bytes']:,} B |"
                )

    lines.extend(["", "## Part B: Equal Persisted-Byte Budget Comparison (`k=2`, 12 Mixed Slots: `4 K4 + 4 3x10 DNF + 4 8x2 CNF`)"])
    for bk, smap in part_b.items():
        lines.extend([
            "",
            f"### `{bk}`",
            "| System | Actual Bytes (<= Budget) | SQLite `.db` | Aff Exact ↑ | Aff False ↓ | Aff Hold | Plan Exact ↑ |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ])
        for sn, r in smap.items():
            lines.append(
                f"| `{sn}` | {r['actual_persisted_bytes']:,} B | {r['sqlite_disk_bytes']:,} B | "
                f"**{r['affected_exact_pct']}%** | **{r['affected_false_pct']}%** | {r['affected_hold_pct']}% | **{r['plan_exact_pct']}%** |"
            )

    lines.extend(["", "## Part C: Single-Slot 10,000-Write Active-Scope $O(1)$ Scaling"])
    lines.extend([
        "| System | Writes | Candidates Kept | Active Scope IDs | `scope_index_bytes` | Total Bytes ↓ | SQLite `.db` ↓ | Retract Latest OK |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ])
    for sn, rows in part_c.items():
        for r in rows:
            lines.append(
                f"| `{sn}` | {r['writes']:,} | {r['candidates_kept']} | {r['active_scope_ids']} | "
                f"**{r['scope_index_bytes']:,} B** | **{r['total_persisted_bytes']:,} B** | **{r['sqlite_disk_bytes']:,} B** | {r['retract_latest_ok']} |"
            )

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
