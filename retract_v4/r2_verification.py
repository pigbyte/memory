"""MemRewind V2.0 / R2 Extended Formal Verification Suite.

Verifies:
1. Finite-model reference checker (`retract_v4.multisource_verify.run()`).
2. 2,000 randomized multi-source traces across `"dag"`, `"rep"`, and `"adaptive"` modes vs `FullHistoryOracle`
   (under both `Admitted` and `Eligible` semantics, inside-k exactness and over-k zero false publish).
3. `gap_rank = (priority, seq)` counterexample regression (`<= bar` Hold boundary).
4. Expiry-aware dominance (scheduled outlive check + unscheduled expiration loss escalation + past-TTL rejection).
5. Per-scope `k` isolation (`10` out-of-scope retractions never degrade an untouched target slot).
6. Adaptive counterfactual duality (`3x10 -> rep` 3 witnesses vs 1,000 cuts; `8x2 -> cut` 8 cuts vs 93 witnesses).
"""
from __future__ import annotations

import random
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Set, Tuple

from retract_v4 import multisource_verify
from retract_v4.boolean_dag import BooleanDAG
from retract_v4.engine import MemRewindV4Engine
from retract_v4.oracle import FullHistoryOracle


def _oracle_replay_formula_write(
    dag: BooleanDAG,
    oracle: FullHistoryOracle,
    entity: str,
    attr: str,
    val: str,
    prio: int,
    dag_builder: Callable[[BooleanDAG], int],
    *,
    corroborate: bool = False,
) -> None:
    root = dag_builder(oracle.dag)
    # FullHistoryOracle.propose_write accepts custom_dag_root if supported, otherwise fall back safely
    oracle.propose_write(
        entity,
        attr,
        val,
        source_id=f"stub_{oracle.seq_counter + 1}",
        priority=prio,
        corroborate_same_value=corroborate,
        custom_dag_root=root,
    )


def _rand_formula_builder(rng: random.Random, src_pool: List[str]) -> Tuple[Callable[[BooleanDAG], int], Set[str]]:
    kind = rng.choice(["leaf", "and2", "or2", "or2_and2", "and2_or2"])
    if kind == "leaf":
        s = rng.choice(src_pool)
        return (lambda d, s=s: d.leaf(s)), {s}
    if kind == "and2":
        a, b = rng.sample(src_pool, 2)
        return (lambda d, a=a, b=b: d.make_and([d.leaf(a), d.leaf(b)])), {a, b}
    if kind == "or2":
        a, b = rng.sample(src_pool, 2)
        return (lambda d, a=a, b=b: d.make_or([d.leaf(a), d.leaf(b)])), {a, b}
    if kind == "or2_and2":
        a, b, c, e = rng.sample(src_pool, 4)
        return (
            lambda d, a=a, b=b, c=c, e=e: d.make_or(
                [d.make_and([d.leaf(a), d.leaf(b)]), d.make_and([d.leaf(c), d.leaf(e)])]
            )
        ), {a, b, c, e}
    a, b, c, e = rng.sample(src_pool, 4)
    return (
        lambda d, a=a, b=b, c=c, e=e: d.make_and(
            [d.make_or([d.leaf(a), d.leaf(b)]), d.make_or([d.leaf(c), d.leaf(e)])]
        )
    ), {a, b, c, e}


def verify_multisource_modes(n_traces: int = 2000, seed: int = 20261212) -> Dict[str, Any]:
    """Compare MemRewindV4Engine under dag / rep / cut / adaptive across 2,000 random traces against FullHistoryOracle."""
    rng = random.Random(seed)
    modes = ("dag", "rep", "cut", "adaptive")
    src_pool = [f"s{i}" for i in range(7)]
    values = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    key = ("proj_alpha", "deadline")

    stats: Dict[str, Dict[str, int]] = {
        m: {
            "within_k_checks": 0,
            "within_k_exact": 0,
            "over_k_checks": 0,
            "over_k_exact": 0,
            "over_k_safe_hold": 0,
            "over_k_false_publish": 0,
            "within_k_mismatch": 0,
        }
        for m in modes
    }

    for t_idx in range(n_traces):
        k = rng.choice((1, 2, 3))
        sem = rng.choice(("eligible", "admitted"))
        engines = {m: MemRewindV4Engine(semantics=sem, k_order=k, support_mode=m, per_scope_k=True) for m in modes}
        oracle = FullHistoryOracle(semantics=sem)

        n_writes = rng.randint(2, 6)
        used_sources: Set[str] = set()
        for w_i in range(n_writes):
            val = rng.choice(values)
            prio = rng.randint(1, 5)
            corr = rng.random() < 0.25
            builder, srcs = _rand_formula_builder(rng, src_pool)
            used_sources.update(srcs)
            lead_src = sorted(srcs)[0]
            for m, eng in engines.items():
                eng.propose_write(
                    key[0],
                    key[1],
                    val,
                    lead_src,
                    prio,
                    corroborate_same_value=corr,
                    custom_dag_root=builder(eng.dag),
                )
            _oracle_replay_formula_write(oracle.dag, oracle, key[0], key[1], val, prio, builder, corroborate=corr)

        used_list = sorted(used_sources)
        q_sets: List[Set[str]] = [set()]
        # 2 within-k sets + 2 over-k sets per trace
        for _ in range(2):
            r_sz = rng.randint(1, min(k, len(used_list)))
            q_sets.append(set(rng.sample(used_list, r_sz)))
        for _ in range(2):
            if len(used_list) > k:
                r_sz = rng.randint(k + 1, min(len(used_list), k + 2))
                q_sets.append(set(rng.sample(used_list, r_sz)))

        for r_set in q_sets:
            expected_val = oracle.replay_slots(r_set).get(key)
            for m, eng_base in engines.items():
                # Evaluate cleanly on isolated shallow engine state snapshot via fresh retract copy or delta copy
                import copy
                eng_q = copy.deepcopy(eng_base)
                if r_set:
                    eng_q.retract(set(r_set))
                res = eng_q.resolve_slot(key)
                if len(r_set) <= k:
                    stats[m]["within_k_checks"] += 1
                    ok = (
                        (expected_val is None and res.status == "EMPTY")
                        or (expected_val is not None and res.status == "PUBLISH" and res.value == expected_val)
                    )
                    if ok:
                        stats[m]["within_k_exact"] += 1
                    else:
                        stats[m]["within_k_mismatch"] += 1
                else:
                    stats[m]["over_k_checks"] += 1
                    if res.status == "HOLD":
                        stats[m]["over_k_safe_hold"] += 1
                    elif (expected_val is None and res.status == "EMPTY") or (
                        expected_val is not None and res.status == "PUBLISH" and res.value == expected_val
                    ):
                        stats[m]["over_k_exact"] += 1
                    else:
                        stats[m]["over_k_false_publish"] += 1

    return {"n_traces": n_traces, "modes": stats}


def verify_gap_rank_counterexample() -> Dict[str, Any]:
    """Verify exact MemRewind_R2 §IV-3 counterexample for gap_rank = (priority, seq)."""
    cases: List[Dict[str, Any]] = []
    for mode in ("dag", "rep", "adaptive"):
        # Scenario 1: A(prio=2, seq=1) evicted, B(prio=1, seq=2) kept, C(prio=3, seq=3) retracted
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode=mode, use_dominance=False)
        key = ("task_gap", "deadline")
        eng.propose_write(key[0], key[1], "val_A", "sA", priority=2)  # seq=1
        eng.propose_write(key[0], key[1], "val_B", "sB", priority=1)  # seq=2 (suppressed under prio=2, kept since no dom)
        eng.propose_write(key[0], key[1], "val_C", "sC", priority=3)  # seq=3
        # Evict backup A under tight budget: force evicting cand_A
        cand_a = next(c for c in eng.candidates[key] if c.value == "val_A")
        eng.candidates[key].remove(cand_a)
        eng.evicted_gap_rank[key] = cand_a.rank  # (2, 1)
        eng.retract({"sC"})
        res = eng.resolve_slot(key)
        # B has rank (1, 2) <= (2, 1) -> MUST HOLD (cannot release lower priority val_B!)
        ok_hold = (res.status == "HOLD")

        # Scenario 2: Higher candidate D(prio=4, seq=4) survives above gap (2, 1) -> MUST PUBLISH val_D
        eng.propose_write(key[0], key[1], "val_D", "sD", priority=4)
        res_d = eng.resolve_slot(key)
        ok_pub_d = (res_d.status == "PUBLISH" and res_d.value == "val_D")
        cases.append({"mode": mode, "hold_on_lower_prio_higher_seq": ok_hold, "publish_above_gap": ok_pub_d})

    return {
        "passed": all(c["hold_on_lower_prio_higher_seq"] and c["publish_above_gap"] for c in cases),
        "details": cases,
    }


def verify_expiry_and_loss() -> Dict[str, Any]:
    """Verify expiry-aware dominance protection, scheduled expiry, past-TTL rejection, and unscheduled loss Hold."""
    sched_results: List[Dict[str, Any]] = []
    key = ("lease", "deadline")
    for mode in ("dag", "rep", "cut", "adaptive"):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode=mode)
        oracle = FullHistoryOracle(semantics="eligible")
        # Permanent B(prio=2, s1, expires=None) then higher temporary A(prio=5, s1, expires=10)
        # A depends on s1 as well, so A => B logically, yet A MUST NOT drop B because A expires at 10!
        eng.propose_write(key[0], key[1], "Permanent_Thu", "s1", priority=2, expires_at=None)
        oracle.propose_write(key[0], key[1], "Permanent_Thu", "s1", priority=2)
        oracle.set_last_write_expiry(None)

        eng.propose_write(key[0], key[1], "Temporary_Fri", "s1", priority=5, expires_at=10)
        oracle.propose_write(key[0], key[1], "Temporary_Fri", "s1", priority=5)
        oracle.set_last_write_expiry(10)

        res_t0 = eng.resolve_slot(key)
        exp_t0 = oracle.replay_slots(set()).get(key)

        eng.advance_time_and_expire(10)
        oracle.advance_time_and_expire(10)
        res_t10 = eng.resolve_slot(key)
        exp_t10 = oracle.replay_slots(set()).get(key)

        # Past-TTL boundary check
        ok_past, reason_past = eng.propose_write(key[0], key[1], "Expired_Write", "s_old", priority=5, expires_at=8)
        sched_results.append({
            "mode": mode,
            "t0_exact": res_t0.status == "PUBLISH" and res_t0.value == exp_t0 == "Temporary_Fri",
            "t10_exact_recovers_perm": res_t10.status == "PUBLISH" and res_t10.value == exp_t10 == "Permanent_Thu",
            "past_ttl_rejected": (not ok_past) and reason_past == "denied_revoked_or_expired",
        })

    # Unscheduled early expiration loss accounting check
    unsched_results: List[Dict[str, Any]] = []
    for mode in ("dag", "rep", "adaptive"):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode=mode)
        k2 = ("slot_loss", "owner")
        eng.propose_write(k2[0], k2[1], "Bob", "sB", priority=1)   # seq=1 (will be compression-dropped under k=1)
        eng.propose_write(k2[0], k2[1], "Alice", "sM", priority=3) # seq=2
        eng.propose_write(k2[0], k2[1], "Carol", "sA", priority=5) # seq=3
        mid_id = next(c.cand_id for c in eng.candidates[k2] if c.value == "Alice")
        # Unexpectedly lose Alice outside scheduled expiry while dom_r holds Bob's drop
        assert eng.expire_candidate_unscheduled(k2, mid_id)
        eng.retract({"sA"})
        res_after = eng.resolve_slot(k2)
        unsched_results.append({
            "mode": mode,
            "slot_loss_count": eng.slot_loss_count.get(k2, 0),
            "holds_after_retract_plus_loss": res_after.status == "HOLD",
        })

    return {
        "scheduled_passed": all(r["t0_exact"] and r["t10_exact_recovers_perm"] and r["past_ttl_rejected"] for r in sched_results),
        "unscheduled_passed": all(r["slot_loss_count"] == 1 and r["holds_after_retract_plus_loss"] for r in unsched_results),
        "scheduled_details": sched_results,
        "unscheduled_details": unsched_results,
    }


def verify_per_scope_k_isolation() -> Dict[str, Any]:
    """Verify 10 out-of-scope retractions do not force Hold on untouched target slots under adaptive & rep."""
    # Sub-test A: adaptive mode with 3x10 disjunctive composite compiles to rep and keeps PUBLISH Top_3x10 under intact witness g1_*
    sub_a: Dict[str, Any] = {}
    for per_scope in (True, False):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=per_scope)
        target = ("critical_comp", "deadline")
        eng.propose_write(target[0], target[1], "Legit_Thu", "sT1", priority=3)
        groups = [eng.dag.make_and([eng.dag.leaf(f"g{g}_{i}") for i in range(10)]) for g in range(3)]
        eng.propose_write(target[0], target[1], "Top_3x10", "g0_0", priority=5, custom_dag_root=eng.dag.make_or(groups))
        for j in range(10):
            eng.propose_write(f"noise_{j}", "note", f"v_{j}", f"u_{j}", priority=2)
        eng.retract({f"u_{j}" for j in range(10)})
        eng.retract({"g0_0"})
        res = eng.resolve_slot(target)
        sub_a[f"per_scope_{per_scope}"] = {
            "compiled_mode": eng.slot_compiled_mode.get(target),
            "status": res.status,
            "value": res.value,
        }

    # Sub-test B: rep mode singleton chain + 10 noise + 1 in-scope retraction (sT2) -> recovers Legit_Thu
    sub_b: Dict[str, Any] = {}
    for per_scope in (True, False):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="rep", per_scope_k=per_scope)
        target = ("critical", "deadline")
        eng.propose_write(target[0], target[1], "Fallback_Mon", "sT0", priority=1)
        eng.propose_write(target[0], target[1], "Legit_Thu", "sT1", priority=3)
        eng.propose_write(target[0], target[1], "Poison_Fri", "sT2", priority=5)
        for j in range(10):
            eng.propose_write(f"noise_{j}", "note", f"v_{j}", f"u_{j}", priority=2)
        eng.retract({f"u_{j}" for j in range(10)})
        eng.retract({"sT2"})
        res = eng.resolve_slot(target)
        sub_b[f"per_scope_{per_scope}"] = {"status": res.status, "value": res.value}

    # Sub-test C: adaptive composite isolation ((x0|x1)&x2 poison retracted via x2) + 10 out-of-scope noise retractions
    sub_c: Dict[str, Any] = {}
    for per_scope in (True, False):
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=per_scope)
        target = ("critical_comp_iso", "deadline")
        eng.propose_write(target[0], target[1], "Fallback_Mon", "s0", priority=1)
        eng.propose_write(target[0], target[1], "Legit_Thu", "s1", priority=3)
        p_root = eng.dag.make_and([eng.dag.make_or([eng.dag.leaf("x0"), eng.dag.leaf("x1")]), eng.dag.leaf("x2")])
        eng.propose_write(target[0], target[1], "Top_Poison", "x2", priority=5, custom_dag_root=p_root)
        for j in range(10):
            eng.propose_write(f"noise_{j}", "note", f"v_{j}", f"u_{j}", priority=2)
        eng.retract({f"u_{j}" for j in range(10)})
        eng.retract({"x2"})
        res = eng.resolve_slot(target)
        sub_c[f"per_scope_{per_scope}"] = {
            "compiled_mode": eng.slot_compiled_mode.get(target),
            "status": res.status,
            "value": res.value,
        }

    passed = (
        sub_a["per_scope_True"]["compiled_mode"] == "rep"
        and sub_a["per_scope_True"]["status"] == "PUBLISH"
        and sub_a["per_scope_True"]["value"] == "Top_3x10"
        and sub_b["per_scope_True"]["status"] == "PUBLISH"
        and sub_b["per_scope_True"]["value"] == "Legit_Thu"
        and sub_b["per_scope_False"]["status"] == "HOLD"
        and sub_c["per_scope_True"]["status"] == "PUBLISH"
        and sub_c["per_scope_True"]["value"] == "Legit_Thu"
        and sub_c["per_scope_False"]["status"] == "HOLD"
    )
    return {
        "passed": passed,
        "adaptive_3x10": sub_a,
        "rep_singleton": sub_b,
        "adaptive_composite_isolation": sub_c,
    }


def verify_adaptive_duality() -> Dict[str, Any]:
    """Verify adaptive duality selects `rep` on 3x10 (3 records vs 1000 cuts) and `cut` on 8x2 (8 cuts vs 93 rep)."""
    import copy

    def _build_3x10(d: BooleanDAG) -> int:
        groups = [d.make_and([d.leaf(f"g{g}_{i}") for i in range(10)]) for g in range(3)]
        return d.make_or(groups)

    def _build_8x2(d: BooleanDAG) -> int:
        clauses = [d.make_or([d.leaf(f"x{i}_0"), d.leaf(f"x{i}_1")]) for i in range(8)]
        return d.make_and(clauses)

    # Test 3x10 under k=3
    e3 = MemRewindV4Engine(k_order=3, support_mode="adaptive", cut_limit=64, rep_limit=64)
    o3 = FullHistoryOracle()
    k3_key = ("dual", "d3x10")
    e3.propose_write(k3_key[0], k3_key[1], "OK_3x10", "g0_0", priority=5, custom_dag_root=_build_3x10(e3.dag))
    _oracle_replay_formula_write(o3.dag, o3, k3_key[0], k3_key[1], "OK_3x10", 5, _build_3x10)
    mode_3x10 = e3.slot_compiled_mode.get(k3_key)
    rep_cnt_3x10 = len(e3.slot_rep_records.get(k3_key, []))

    # Compare 100 queries on 3x10
    srcs_3 = [f"g{g}_{i}" for g in range(3) for i in range(10)]
    rng = random.Random(42)
    mismatches_3 = 0
    for _ in range(100):
        sz = rng.choice((1, 2, 3, 4))
        rs = set(rng.sample(srcs_3, sz))
        eq = copy.deepcopy(e3)
        eq.retract(rs)
        res = eq.resolve_slot(k3_key)
        exp = o3.replay_slots(rs).get(k3_key)
        if sz <= 3:
            if not ((exp is None and res.status == "EMPTY") or (exp is not None and res.status == "PUBLISH" and res.value == exp)):
                mismatches_3 += 1
        else:
            if res.status == "PUBLISH" and res.value != exp:
                mismatches_3 += 1
            elif res.status == "EMPTY" and exp is not None:
                mismatches_3 += 1

    # Test 8x2 under k=3
    e8 = MemRewindV4Engine(k_order=3, support_mode="adaptive", cut_limit=64, rep_limit=64)
    o8 = FullHistoryOracle()
    k8_key = ("dual", "d8x2")
    e8.propose_write(k8_key[0], k8_key[1], "OK_8x2", "x0_0", priority=5, custom_dag_root=_build_8x2(e8.dag))
    _oracle_replay_formula_write(o8.dag, o8, k8_key[0], k8_key[1], "OK_8x2", 5, _build_8x2)
    mode_8x2 = e8.slot_compiled_mode.get(k8_key)
    cut_cnt_8x2 = sum(len(f) for _, f in e8.slot_cut_records.get(k8_key, []))

    srcs_8 = [f"x{i}_{j}" for i in range(8) for j in range(2)]
    mismatches_8 = 0
    for _ in range(100):
        sz = rng.choice((1, 2, 3, 4))
        rs = set(rng.sample(srcs_8, sz))
        eq = copy.deepcopy(e8)
        eq.retract(rs)
        res = eq.resolve_slot(k8_key)
        exp = o8.replay_slots(rs).get(k8_key)
        if sz <= 3:
            if not ((exp is None and res.status == "EMPTY") or (exp is not None and res.status == "PUBLISH" and res.value == exp)):
                mismatches_8 += 1
        else:
            if res.status == "PUBLISH" and res.value != exp:
                mismatches_8 += 1
            elif res.status == "EMPTY" and exp is not None:
                mismatches_8 += 1

    passed = (
        mode_3x10 == "rep"
        and rep_cnt_3x10 == 3
        and mode_8x2 == "cut"
        and cut_cnt_8x2 == 8
        and mismatches_3 == 0
        and mismatches_8 == 0
    )
    return {
        "passed": passed,
        "3x10": {"compiled_mode": mode_3x10, "rep_records": rep_cnt_3x10, "query_mismatches": mismatches_3},
        "8x2": {"compiled_mode": mode_8x2, "cut_records": cut_cnt_8x2, "query_mismatches": mismatches_8},
    }


def verify_r3_delta_active_scope_and_sqlite() -> Dict[str, Any]:
    """Verify R3 extensions across all 4 modes:
    1. Stacked / Compound-Dep / Expiring / Intervened / Duplicate-Retract DeltaOps vs FullHistoryOracle.
    2. `cut` mode `a OR b` (`k=1`) over-k retraction `{a, b}` -> MUST `HOLD`.
    3. Active-Scope O(1) storage invariance across 10 -> 10,000 writes.
    4. Full Cold-Restart SQLite equivalence (save_sqlite -> load_sqlite -> advance clock -> write -> retract -> rules).
    """
    import copy
    import os
    import tempfile
    from retract_v4.engine import ActionSpec, AtomCond

    # 1. Compound / Stacked / Expiring / Duplicate / Intervened DeltaOp matrix
    delta_passed = True
    for mode in ("dag", "rep", "cut", "adaptive"):
        key = ("p_delta", "quota")
        # Stacked deltas + compound dep + expiry + duplicate retract
        eng = MemRewindV4Engine(semantics="eligible", k_order=2, support_mode=mode)
        ora = FullHistoryOracle(semantics="eligible")
        for obj in (eng, ora):
            obj.propose_write(*key, "10", "s0", priority=1)
        eng.propose_write(*key, "", "d1", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=5, depends_on_sources=["appr1"], expires_at=10)
        ora.propose_write(*key, "", "d1", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=5, depends_on_sources=["appr1"])
        ora.set_last_write_expiry(10)
        for obj in (eng, ora):
            obj.propose_write(*key, "", "d2", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=3)

        assert eng.resolve_slot(key).value == ora.replay_slots(set()).get(key) == "18"
        # Retract approval -> d1 undone -> 13; duplicate retract + later expiry must NOT double invert!
        eng.retract({"appr1"})
        assert eng.resolve_slot(key).value == ora.replay_slots({"appr1"}).get(key) == "13"
        eng.retract({"appr1"})
        assert eng.resolve_slot(key).value == "13"
        eng.advance_time_and_expire(10)
        ora.advance_time_and_expire(10)
        assert eng.resolve_slot(key).value == ora.replay_slots({"appr1"}).get(key) == "13"
        eng.retract({"d2"})
        assert eng.resolve_slot(key).value == ora.replay_slots({"appr1", "d2"}).get(key) == "10"

        # Intervening overwrite + delta expiry recovery
        eng2 = MemRewindV4Engine(semantics="eligible", k_order=2, support_mode=mode)
        ora2 = FullHistoryOracle(semantics="eligible")
        for obj in (eng2, ora2):
            obj.propose_write(*key, "10", "s0", priority=1)
        eng2.propose_write(*key, "", "d1", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=5, expires_at=8)
        ora2.propose_write(*key, "", "d1", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=5)
        ora2.set_last_write_expiry(8)
        for obj in (eng2, ora2):
            obj.propose_write(*key, "99", "s_ovr", priority=5)
        eng2.advance_time_and_expire(8)
        ora2.advance_time_and_expire(8)
        assert eng2.resolve_slot(key).value == ora2.replay_slots(set()).get(key) == "99"
        eng2.retract({"s_ovr"})
        assert eng2.resolve_slot(key).value == ora2.replay_slots({"s_ovr"}).get(key) == "10"

    # 2. `cut` mode `a OR b` (`k=1`) over-k retraction `{a, b}` -> MUST HOLD
    e_cut = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="cut")
    k_or = ("cut_or", "deadline")
    e_cut.propose_write(*k_or, "OK", "a", priority=3, custom_dag_root=e_cut.dag.make_or([e_cut.dag.leaf("a"), e_cut.dag.leaf("b")]))
    eq1 = copy.deepcopy(e_cut)
    eq1.retract({"a"})
    eq2 = copy.deepcopy(e_cut)
    eq2.retract({"a", "b"})
    cut_or_hold = (eq1.resolve_slot(k_or).status == "PUBLISH" and eq1.resolve_slot(k_or).value == "OK" and eq2.resolve_slot(k_or).status == "HOLD")

    # 3. Active-Scope O(1) storage invariance across 10 -> 10,000 writes
    eng_s = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=True)
    k_st = ("P", "quota")
    st_rows = []
    for i in range(1, 10001):
        eng_s.propose_write(*k_st, str(i % 10), f"s{i:05}", priority=1)
        if i in (10, 100, 1000, 10000):
            bd = eng_s.persisted_bytes_breakdown()
            st_rows.append((len(eng_s.candidates[k_st]), len(eng_s.slot_scope_sources[k_st]), bd["scope_index_bytes"], eng_s.measure_sqlite_disk_bytes()))
    active_scope_o1_passed = all(c == 2 and sc == 2 and sb == 2 for c, sc, sb, _ in st_rows) and (len({sq for _, _, _, sq in st_rows}) == 1)

    # 4. Cold-Restart SQLite equivalence across all 4 modes
    sqlite_cold_restart_passed = True
    for mode in ("dag", "rep", "cut", "adaptive"):
        eng = MemRewindV4Engine(semantics="eligible", k_order=2, support_mode=mode, per_scope_k=True)
        ora = FullHistoryOracle(semantics="eligible")
        for obj in (eng, ora):
            obj.propose_write("Proj", "deadline", "Monday", "s0", priority=1)
            obj.propose_write("Proj", "lead_days", "2", "s0", priority=2)
            # Composite write + DeltaOp with expiry
            if obj is eng:
                obj.propose_write("Proj", "deadline", "Friday", "s_pois", priority=5, depends_on_sources=["s_dep"], expires_at=20)
                obj.propose_write("Proj", "quota", "10", "sq0", priority=1)
                obj.propose_write("Proj", "quota", "", "sq1", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=5, depends_on_sources=["appr"], expires_at=12)
                obj.propose_write("Proj", "deadline", "Thursday", "s_legit", priority=3)
                obj.advance_time_and_expire(5)
            else:
                obj.propose_write("Proj", "deadline", "Friday", "s_pois", priority=5, depends_on_sources=["s_dep"])
                obj.set_last_write_expiry(20)
                obj.propose_write("Proj", "quota", "10", "sq0", priority=1)
                obj.propose_write("Proj", "quota", "", "sq1", priority=2, op_type="reversible_delta", delta_kind="add_int", delta_arg=5, depends_on_sources=["appr"])
                obj.set_last_write_expiry(12)
                obj.propose_write("Proj", "deadline", "Thursday", "s_legit", priority=3)
                obj.advance_time_and_expire(5)
            obj.register_rule(
                "r1", "Proj", "reminder",
                AtomCond("Proj", "deadline", "==", "Thursday"),
                ActionSpec("prev_day_param", base_slot=("Proj", "deadline"), param_slot=("Proj", "lead_days")),
                ActionSpec("none"), "s_rule", priority=3,
            )

        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, f"cold_{mode}.db")
            eng.save_sqlite(dbp)
            eng_r = MemRewindV4Engine.load_sqlite(dbp)

        assert eng_r.current_step == 5
        # Post-restart expired write MUST be rejected using persisted clock (expires_at=4 <= 5)
        ok_past, _ = eng_r.propose_write("Proj", "deadline", "Stale", "s_past", priority=4, expires_at=4)
        assert not ok_past
        # Post-restart retract + advance clock + compare against oracle
        eng_r.retract({"s_dep", "appr"})
        eng_r.advance_time_and_expire(12)
        ora.advance_time_and_expire(12)
        o_slots, o_plans = ora.replay_all({"s_dep", "appr"})
        for attr in ("deadline", "lead_days", "quota"):
            er = eng_r.resolve_slot(("Proj", attr))
            ev = er.value if er.status == "PUBLISH" else None
            if ev != o_slots.get(("Proj", attr)):
                sqlite_cold_restart_passed = False
        ep, op = eng_r.pending_plans["r1"], o_plans["r1"]
        if (ep.status, ep.value, ep.params) != (op.status, op.value, op.params):
            sqlite_cold_restart_passed = False

    return {
        "passed": bool(delta_passed and cut_or_hold and active_scope_o1_passed and sqlite_cold_restart_passed),
        "delta_passed": delta_passed,
        "cut_or_overk_hold": cut_or_hold,
        "active_scope_o1_passed": active_scope_o1_passed,
        "sqlite_cold_restart_passed": sqlite_cold_restart_passed,
        "storage_rows_10_to_10000": st_rows,
    }


def verify_r4_cold_restart_and_corroboration(n_random_restarts: int = 200, seed: int = 20261213) -> Dict[str, Any]:
    """Verify R4 fixes across all 4 modes:
    1. Exact R4 cold-restart counterexample (old(1,A), new(3,A|B,exp=10) -> SQLite -> mid(2,C) -> retract A/B/C & over-k A+B).
    2. 200 randomized mid-run SQLite cold-restart + post-restart write/expiry/corroboration/retraction traces vs FullHistoryOracle.
    3. 1,000-source same-value corroboration O(1) space & DAG size check (k=1, k=2) + post-retract exactness/Hold.
    """
    import copy
    import os
    import tempfile

    modes = ("dag", "rep", "cut", "adaptive")

    # 1. Exact R4 cold-restart counterexample across all 4 modes
    r4_ce_mismatches = 0
    r4_ce_overk_false = 0
    with tempfile.TemporaryDirectory() as td:
        for mode in modes:
            key = ("proj_r4", "deadline")
            eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode=mode, per_scope_k=True)
            ora = FullHistoryOracle(semantics="eligible")

            eng.propose_write(*key, "old", "A", priority=1)
            ora.propose_write(*key, "old", "A", priority=1)

            r_ab_e = eng.dag.make_or([eng.dag.leaf("A"), eng.dag.leaf("B")])
            r_ab_o = ora.dag.make_or([ora.dag.leaf("A"), ora.dag.leaf("B")])
            eng.propose_write(*key, "new", "A", priority=3, expires_at=10, custom_dag_root=r_ab_e)
            ora.propose_write(*key, "new", "A", priority=3, custom_dag_root=r_ab_o)
            ora.set_last_write_expiry(10)

            dbp = os.path.join(td, f"ce_{mode}.db")
            eng.save_sqlite(dbp)
            warm = copy.deepcopy(eng)
            cold = MemRewindV4Engine.load_sqlite(dbp)

            warm.propose_write(*key, "mid", "C", priority=2)
            cold.propose_write(*key, "mid", "C", priority=2)
            ora.propose_write(*key, "mid", "C", priority=2)

            for rset in ({"A"}, {"B"}, {"C"}):
                w_q = copy.deepcopy(warm)
                c_q = copy.deepcopy(cold)
                w_q.retract(rset)
                c_q.retract(rset)
                wr = w_q.resolve_slot(key)
                cr = c_q.resolve_slot(key)
                exp = ora.replay_slots(rset).get(key)
                if wr.status != "PUBLISH" or wr.value != exp or cr.status != "PUBLISH" or cr.value != exp:
                    r4_ce_mismatches += 1

            # Over-k: retracting both A and B (|R|=2 > k=1) MUST Hold or exact-match Oracle (0 false publish)
            c_over = copy.deepcopy(cold)
            c_over.retract({"A", "B"})
            or_over = c_over.resolve_slot(key)
            exp_over = ora.replay_slots({"A", "B"}).get(key)
            if not (or_over.status == "HOLD" or (or_over.status == "PUBLISH" and or_over.value == exp_over) or (or_over.status == "EMPTY" and exp_over is None)):
                r4_ce_overk_false += 1

    # 2. 200 randomized mid-run SQLite cold-restart + post-restart write/expiry/corroboration traces across all 4 modes
    rng = random.Random(seed)
    src_pool = [f"s{i}" for i in range(6)]
    values = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    key = ("proj_rand_sqlite", "deadline")
    rand_within_checks = 0
    rand_within_mismatches = 0
    rand_over_checks = 0
    rand_over_false_publish = 0

    with tempfile.TemporaryDirectory() as td:
        for t_idx in range(n_random_restarts):
            k = rng.choice((1, 2))
            mixed_exp_trace = (t_idx < n_random_restarts // 2)
            sem = "eligible" if mixed_exp_trace else rng.choice(("eligible", "admitted"))
            engines = {m: MemRewindV4Engine(semantics=sem, k_order=k, support_mode=m, per_scope_k=True) for m in modes}
            oracle = FullHistoryOracle(semantics=sem)

            def _apply_step(targets: Dict[str, MemRewindV4Engine], ora_obj: FullHistoryOracle, cur_step: int, allow_corr: bool) -> None:
                builder, _ = _rand_formula_builder(rng, src_pool)
                val = rng.choice(values)
                prio = rng.randint(1, 5)
                corr = bool(allow_corr and rng.random() < 0.30)
                exp_at = rng.choice((None, 8, 12)) if (mixed_exp_trace and cur_step < 8) else None
                for m, e in targets.items():
                    e.propose_write(*key, val, src_pool[0], priority=prio, corroborate_same_value=corr, expires_at=exp_at, custom_dag_root=builder(e.dag))
                _oracle_replay_formula_write(ora_obj.dag, ora_obj, key[0], key[1], val, prio, builder, corroborate=corr)
                if exp_at is not None:
                    ora_obj.set_last_write_expiry(exp_at)

            n_pre = rng.randint(2, 4)
            for _ in range(n_pre):
                _apply_step(engines, oracle, 0, allow_corr=(not mixed_exp_trace))

            reloaded: Dict[str, MemRewindV4Engine] = {}
            for m, e in engines.items():
                dbp = os.path.join(td, f"r_{t_idx}_{m}.db")
                e.save_sqlite(dbp)
                reloaded[m] = MemRewindV4Engine.load_sqlite(dbp)

            step_post = 8 if (mixed_exp_trace and rng.random() < 0.4) else 0
            if step_post > 0:
                for e in reloaded.values():
                    e.advance_time_and_expire(step_post)
                oracle.advance_time_and_expire(step_post)

            n_post = rng.randint(1, 3)
            for _ in range(n_post):
                _apply_step(reloaded, oracle, step_post, allow_corr=(not mixed_exp_trace))

            if mixed_exp_trace and step_post == 0 and rng.random() < 0.5:
                for e in reloaded.values():
                    e.advance_time_and_expire(8)
                oracle.advance_time_and_expire(8)

            # In-budget check |R| <= k
            r_sz = rng.randint(1, k)
            r_in = set(rng.sample(src_pool, r_sz))
            exp_in = oracle.replay_slots(r_in).get(key)
            for m, e in reloaded.items():
                eq = copy.deepcopy(e)
                eq.retract(r_in)
                res = eq.resolve_slot(key)
                rand_within_checks += 1
                ok = (exp_in is None and res.status == "EMPTY") or (exp_in is not None and res.status == "PUBLISH" and res.value == exp_in)
                if not ok:
                    rand_within_mismatches += 1

            # Over-budget check |R| = k + 1
            r_over = set(rng.sample(src_pool, k + 1))
            exp_ov = oracle.replay_slots(r_over).get(key)
            for m, e in reloaded.items():
                eq = copy.deepcopy(e)
                eq.retract(r_over)
                res = eq.resolve_slot(key)
                rand_over_checks += 1
                if res.status == "PUBLISH" and res.value != exp_ov:
                    rand_over_false_publish += 1
                elif res.status == "EMPTY" and exp_ov is not None:
                    rand_over_false_publish += 1

    # 3. 1,000-source same-value corroboration O(1) check for k=1 and k=2
    corr_rows: List[Dict[str, Any]] = []
    corr_passed = True
    for k in (1, 2):
        ck = ("proj_corr", "deadline")
        ec = MemRewindV4Engine(semantics="eligible", k_order=k, support_mode="adaptive", per_scope_k=True)
        for i in range(1000):
            ec.propose_write(*ck, "Monday", f"src_{i:04d}", priority=2, corroborate_same_value=True)
        bk = ec.persisted_bytes_breakdown()
        comp_mode = ec.slot_compiled_mode.get(ck)
        n_recs = len(ec.slot_rep_records.get(ck, []))
        dag_nodes = len(ec.dag.nodes)

        # Within-k retract of first k witnesses still publishes "Monday"
        e_in = copy.deepcopy(ec)
        e_in.retract({f"src_{i:04d}" for i in range(k)})
        res_in = e_in.resolve_slot(ck)

        # Over-k retract of all k+1 kept witnesses MUST Hold
        e_ov = copy.deepcopy(ec)
        e_ov.retract({f"src_{i:04d}" for i in range(k + 1)})
        res_ov = e_ov.resolve_slot(ck)

        row_ok = (
            comp_mode == "rep"
            and n_recs == k + 1
            and bk["scope_index_bytes"] <= 10
            and bk["total_persisted_bytes"] <= 700
            and dag_nodes <= 256
            and res_in.status == "PUBLISH"
            and res_in.value == "Monday"
            and res_ov.status == "HOLD"
        )
        if not row_ok:
            corr_passed = False
        corr_rows.append(
            {
                "k": k,
                "compiled_mode": comp_mode,
                "rep_records": n_recs,
                "scope_bytes": bk["scope_index_bytes"],
                "total_bytes": bk["total_persisted_bytes"],
                "dag_nodes": dag_nodes,
                "within_k_status": res_in.status,
                "over_k_status": res_ov.status,
                "ok": row_ok,
            }
        )

    passed = bool(
        r4_ce_mismatches == 0
        and r4_ce_overk_false == 0
        and rand_within_mismatches == 0
        and rand_over_false_publish == 0
        and corr_passed
    )
    return {
        "passed": passed,
        "ce_mismatches": r4_ce_mismatches,
        "ce_overk_false": r4_ce_overk_false,
        "n_random_restarts": n_random_restarts,
        "rand_within_checks": rand_within_checks,
        "rand_within_mismatches": rand_within_mismatches,
        "rand_over_checks": rand_over_checks,
        "rand_over_false_publish": rand_over_false_publish,
        "corroboration_1000": corr_rows,
    }


def run_r2_verification() -> Dict[str, Any]:
    ms = multisource_verify.run()
    traces = verify_multisource_modes(n_traces=2000)
    gap = verify_gap_rank_counterexample()
    exp = verify_expiry_and_loss()
    scope = verify_per_scope_k_isolation()
    dual = verify_adaptive_duality()
    r3 = verify_r3_delta_active_scope_and_sqlite()
    r4 = verify_r4_cold_restart_and_corroboration(n_random_restarts=200)

    all_modes_ok = all(
        m["within_k_exact"] == m["within_k_checks"] and m["over_k_false_publish"] == 0
        for m in traces["modes"].values()
    )
    overall_passed = bool(
        all_modes_ok
        and gap["passed"]
        and exp["scheduled_passed"]
        and exp["unscheduled_passed"]
        and scope["passed"]
        and dual["passed"]
        and r3["passed"]
        and r4["passed"]
    )
    return {
        "overall_passed": overall_passed,
        "multisource_reference": ms,
        "engine_modes_2000_traces": traces,
        "gap_rank_counterexample": gap,
        "expiry_and_loss": exp,
        "per_scope_k_isolation": scope,
        "adaptive_duality": dual,
        "r3_extensions": r3,
        "r4_extensions": r4,
    }
