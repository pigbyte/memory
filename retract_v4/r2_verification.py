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
    """Compare MemRewindV4Engine under dag / rep / adaptive across 2,000 random traces against FullHistoryOracle."""
    rng = random.Random(seed)
    modes = ("dag", "rep", "adaptive")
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
    # Sub-test A: adaptive mode with 3x10 disjunctive composite + backup Legit_Thu, 10 noise + 1 in-scope retraction (g0_0)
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

    passed = (
        sub_a["per_scope_True"]["status"] == "PUBLISH"
        and sub_a["per_scope_False"]["status"] == "HOLD"
        and sub_b["per_scope_True"]["status"] == "PUBLISH"
        and sub_b["per_scope_True"]["value"] == "Legit_Thu"
        and sub_b["per_scope_False"]["status"] == "HOLD"
    )
    return {"passed": passed, "adaptive_3x10": sub_a, "rep_singleton": sub_b}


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


def run_r2_verification() -> Dict[str, Any]:
    ms = multisource_verify.run()
    traces = verify_multisource_modes(n_traces=2000)
    gap = verify_gap_rank_counterexample()
    exp = verify_expiry_and_loss()
    scope = verify_per_scope_k_isolation()
    dual = verify_adaptive_duality()

    all_modes_ok = all(
        m["within_k_exact"] == m["within_k_checks"] and m["over_k_false_publish"] == 0
        for m in traces["modes"].values()
    )
    overall_passed = bool(
        all_modes_ok and gap["passed"] and exp["scheduled_passed"] and exp["unscheduled_passed"] and scope["passed"] and dual["passed"]
    )
    return {
        "overall_passed": overall_passed,
        "multisource_reference": ms,
        "engine_modes_2000_traces": traces,
        "gap_rank_counterexample": gap,
        "expiry_and_loss": exp,
        "per_scope_k_isolation": scope,
        "adaptive_duality": dual,
    }
