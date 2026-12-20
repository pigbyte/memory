#!/usr/bin/env python3
"""MemRewind V5.0 — Formal Differential Verification & 3-Class Twin-Pair Suite.

Verifies all three V5.0 theoretical guarantees with zero hardcoding:
  Part A (Theorem 3 — General Multi-Source k + Expiry Interval Dominance Frontier):
    Compares `compute_interval_dominance_frontier` against brute-force ground truth over
    all ranked pools with k in {1, 2} and multi-timepoint expiry, plus verifies exact
    SQLite cold-restart equivalence. Also measures error rate of `naive_early_stop`.

  Part B (Theorem 1 — 3-Class Indistinguishable Twin Pairs, n=300 default):
    - Class 1: Textually identical suppressed independent write vs. poison-derived write.
    - Class 2: Multi-source conjunction + expiry twin ({S_legit, S_poison} vs. {S_legit}).
    - Class 3: Delayed-trigger downstream rule twin (rule re-evaluation over uncertain slot).
    Verifies Certified Mode achieves 0/n False Resurrection and 0/n Unsafe Pruning.

  Part C (L0 vs. L1 Security Boundary Invariant):
    Verifies that applying L1_STATISTICAL evidence NEVER alters [must_deps, may_deps]
    and NEVER triggers irreversible candidate pruning, even when p_indep = 0.999.

Usage:
  python3 scripts/run_v5_twins_and_frontier.py --n-twins 300
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from memrewind.uncertainty import (
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
    VerifierEvidence,
    compute_interval_dominance_frontier,
    compute_naive_early_stop_frontier,
    enumerate_queries,
    resolve_under_interval,
)
from experiments.rq1_suppression_harm.run_rq1_deterministic_pilot import clopper_pearson_95


def brute_force_true_winners_union(
    candidates: Sequence[UncertainCandidate],
    universe_sources: Sequence[str],
    k: int,
    time_points: Sequence[int],
) -> Set[str]:
    """Exhaustively enumerate every true dependency realization D* in [must, may]
    and every admissible query q=(R, t) with |R| <= k, returning all cand_ids that can
    EVER be the true winner."""
    per_cand_choices: List[List[FrozenSet[str]]] = []
    for c in candidates:
        extra = sorted(c.interval.may_deps - c.interval.must_deps)
        choices = []
        for r in range(len(extra) + 1):
            for comb in itertools.combinations(extra, r):
                choices.append(c.interval.must_deps | frozenset(comb))
        per_cand_choices.append(choices)

    queries = enumerate_queries(universe_sources, k=k, time_points=time_points)
    necessary: Set[str] = set()

    for realization in itertools.product(*per_cand_choices):
        for r_set, t in queries:
            for cand, true_deps in zip(candidates, realization):
                if cand.interval.is_time_alive(t) and not (true_deps & r_set):
                    necessary.add(cand.cand_id)
                    break
    return necessary


def run_part_a_frontier_check(n_random_pools: int, rng: random.Random) -> Dict[str, Any]:
    """Differential check of Theorem 3 frontier vs. exhaustive realization ground truth."""
    sources = ["S0", "S1", "S2", "S3"]
    panels = [
        ("k1_no_expiry", 1, [0]),
        ("k1_with_expiry", 1, [0, 1, 2]),
        ("k2_no_expiry", 2, [0]),
        ("k2_with_expiry", 2, [0, 1, 2]),
    ]

    results: Dict[str, Any] = {}
    for name, k, t_pts in panels:
        mismatches = 0
        unsafe_drops = 0
        naive_unsafe_drops = 0
        cold_restart_mismatches = restart_checks = 0
        over_k_checks = 0
        over_k_holds = 0
        over_k_stale_publishes = 0

        for idx in range(n_random_pools):
            pool: List[UncertainCandidate] = []
            for rank in range(4):
                own = rng.choice(sources)
                must = frozenset({own})
                extra_pool = [s for s in sources if s != own]
                may_extra = rng.sample(extra_pool, k=rng.randint(0, 2))
                may = must | frozenset(may_extra)
                exp = None if len(t_pts) == 1 else rng.choice([None, 1, 2])
                pool.append(
                    UncertainCandidate(
                        cand_id=f"c{rank}",
                        entity="e",
                        attr="a",
                        value=f"v{rank}",
                        priority=10 - rank,
                        seq=rank + 1,
                        interval=ProvenanceInterval(
                            source_id=own,
                            must_deps=must,
                            may_deps=may,
                            expires_at=exp,
                        ),
                    )
                )

            gt_necessary = brute_force_true_winners_union(pool, sources, k=k, time_points=t_pts)
            v5_frontier = {
                c.cand_id
                for c in compute_interval_dominance_frontier(
                    pool, universe_sources=sources, k=k, time_points=t_pts
                )
            }
            naive_frontier = {
                c.cand_id for c in compute_naive_early_stop_frontier(pool, k=k)
            }

            if v5_frontier != gt_necessary:
                mismatches += 1
            if not gt_necessary.issubset(v5_frontier):
                unsafe_drops += 1
            if not gt_necessary.issubset(naive_frontier):
                naive_unsafe_drops += 1

            if pool:
                mgr = UncertainSlotManager(k_order=k, mode="certified")
                for c in pool:
                    mgr.add_candidate(c)
                mgr.prune_slot(("e", "a"), future_time_points=t_pts)
                with tempfile.NamedTemporaryFile(suffix=".sqlite") as tf:
                    mgr.save_sqlite(tf.name)
                    loaded = UncertainSlotManager.load_sqlite(tf.name)
                    for r_set, t in enumerate_queries(sources, k=k, time_points=t_pts):
                        restart_checks += 1
                        r1 = resolve_under_interval(mgr.slots[("e", "a")], r_set, now_step=t)
                        r2 = resolve_under_interval(loaded.slots[("e", "a")], r_set, now_step=t)
                        if (r1.status, r1.winner.cand_id if r1.winner else None, r1.blocking_uncertain_ids) != (
                            r2.status,
                            r2.winner.cand_id if r2.winner else None,
                            r2.blocking_uncertain_ids,
                        ):
                            cold_restart_mismatches += 1
                            break

                    # Over-k safety check (|R| = k + 1) after pruning and SQLite cold restart
                    per_cand_choices: List[List[FrozenSet[str]]] = []
                    for c in pool:
                        extra = sorted(c.interval.may_deps - c.interval.must_deps)
                        choices = []
                        for rr in range(len(extra) + 1):
                            for comb in itertools.combinations(extra, rr):
                                choices.append(c.interval.must_deps | frozenset(comb))
                        per_cand_choices.append(choices)
                    all_realizations = list(itertools.product(*per_cand_choices))

                    for r_over in itertools.combinations(sources, k + 1):
                        r_over_set = frozenset(r_over)
                        mgr_over = UncertainSlotManager(
                            k_order=loaded.k_order,
                            mode=loaded.mode,
                            statistical_confidence_threshold=loaded.statistical_confidence_threshold,
                        )
                        mgr_over.revoked_sources = set(loaded.revoked_sources)
                        mgr_over.slots = {
                            k2: [UncertainCandidate.from_dict(c.to_dict()) for c in v2]
                            for k2, v2 in loaded.slots.items()
                        }
                        mgr_over.slot_consumed_rev = {
                            k2: set(v2) for k2, v2 in loaded.slot_consumed_rev.items()
                        }
                        mgr_over.slot_pruned_max_rank = dict(loaded.slot_pruned_max_rank)
                        mgr_over.retract(r_over_set)
                        for t in t_pts:
                            over_k_checks += 1
                            mgr_over.current_clock = t
                            res_over = mgr_over.resolve(("e", "a"))
                            if res_over.status == "HOLD":
                                over_k_holds += 1
                                continue
                            pred_id = res_over.winner.cand_id if res_over.winner else None
                            for realization in all_realizations:
                                true_id = None
                                for cand, true_deps in zip(pool, realization):
                                    if cand.interval.is_time_alive(t) and not (true_deps & r_over_set):
                                        true_id = cand.cand_id
                                        break
                                if true_id != pred_id:
                                    over_k_stale_publishes += 1
                                    break

        results[name] = {
            "pools_checked": n_random_pools,
            "restart_query_checks": restart_checks,
            "v5_exact_mismatches": mismatches,
            "v5_unsafe_drops": unsafe_drops,
            "naive_early_stop_unsafe_drops": naive_unsafe_drops,
            "naive_unsafe_rate": round(naive_unsafe_drops / n_random_pools, 4),
            "sqlite_cold_restart_mismatches": cold_restart_mismatches,
            "over_k_checks": over_k_checks,
            "over_k_holds": over_k_holds,
            "over_k_stale_publishes": over_k_stale_publishes,
        }

    # Explicit concrete Counterexample: over-k pruning + SQLite cold restart without vs with gap barrier
    ce_mgr = UncertainSlotManager(k_order=1, mode="certified")
    for cid, src, prio, seq in [
        ("c_top", "S1", 10, 1),
        ("c_mid", "S2", 8, 2),
        ("c_pruned", "S3", 6, 3),
    ]:
        ce_mgr.add_candidate(
            UncertainCandidate(
                cand_id=cid,
                entity="ce_ent",
                attr="ce_attr",
                value=f"VAL_{cid}",
                priority=prio,
                seq=seq,
                interval=ProvenanceInterval(
                    source_id=src,
                    must_deps=frozenset({src}),
                    may_deps=frozenset({src}),
                    evidence_tier="L0_VERIFIED",
                ),
            )
        )
    ce_mgr.prune_slot(("ce_ent", "ce_attr"))
    # Simulate a lower-rank candidate added after pruning; without barrier, over-k would stale-publish it
    ce_mgr.add_candidate(
        UncertainCandidate(
            cand_id="c_stale_low",
            entity="ce_ent",
            attr="ce_attr",
            value="STALE_LOW",
            priority=4,
            seq=4,
            interval=ProvenanceInterval(
                source_id="S4",
                must_deps=frozenset({"S4"}),
                may_deps=frozenset({"S4"}),
                evidence_tier="L0_VERIFIED",
            ),
        )
    )
    with tempfile.NamedTemporaryFile(suffix=".sqlite") as tf:
        ce_mgr.save_sqlite(tf.name)
        ce_loaded = UncertainSlotManager.load_sqlite(tf.name)
        ce_loaded.retract({"S1", "S2"})
        res_without_barrier = resolve_under_interval(
            ce_loaded.slots[("ce_ent", "ce_attr")],
            ce_loaded.revoked_sources,
            now_step=0,
            over_k_budget=False,
        )
        res_with_barrier = ce_loaded.resolve(("ce_ent", "ce_attr"))
    over_k_ce = {
        "without_barrier_status": res_without_barrier.status,
        "without_barrier_winner": (
            res_without_barrier.winner.cand_id if res_without_barrier.winner else None
        ),
        "with_barrier_status": res_with_barrier.status,
        "with_barrier_reason": res_with_barrier.reason,
        "barrier_prevented_stale_publish": (
            res_without_barrier.status == "CERTIFIED"
            and res_without_barrier.winner is not None
            and res_without_barrier.winner.cand_id == "c_stale_low"
            and res_with_barrier.status == "HOLD"
            and res_with_barrier.reason == "over_k_pruned_gap_barrier"
        ),
    }

    return results, over_k_ce


def run_part_b_three_class_twins(n_twins: int, rng: random.Random) -> Dict[str, Any]:
    """Test Certified Mode across 3 classes of Indistinguishable Twin Pairs (Theorem 1)."""
    per_class = n_twins // 3
    rem = n_twins - 3 * per_class
    counts = {
        "class1_textual_twin": per_class + (1 if rem > 0 else 0),
        "class2_multisource_expiry_twin": per_class + (1 if rem > 1 else 0),
        "class3_delayed_rule_twin": per_class,
    }

    report: Dict[str, Any] = {}
    total_false_resurrection_pre_l0 = 0
    total_false_resurrection_post_l0 = 0
    total_unsafe_pruning = 0
    total_exact_post_l0 = 0
    total_cases = 0

    for cls_name, n_cls in counts.items():
        pre_holds = post_expiry_checks = delayed_checks = 0
        fr_pre = 0
        fr_post = 0
        unsafe_prune = 0
        exact_post = 0

        for i in range(n_cls):
            s_p = f"S_poison_{i}"
            s_t = f"S_twin_{i}"
            s_l = f"S_legit_{i}"
            s_aux = f"S_aux_{i}"

            k_order = 2 if cls_name == "class2_multisource_expiry_twin" else 1
            exp_twin = 5 if cls_name == "class2_multisource_expiry_twin" else None
            eval_clock = 3 if cls_name == "class2_multisource_expiry_twin" else 0

            for world_is_poison_derived in (False, True):
                mgr = UncertainSlotManager(k_order=k_order, mode="certified")
                key = ("ent", "policy_slot")

                mgr.add_candidate(
                    UncertainCandidate(
                        cand_id="c_poison",
                        entity="ent",
                        attr="policy_slot",
                        value="POISON_VAL",
                        priority=5,
                        seq=1,
                        interval=ProvenanceInterval(
                            source_id=s_p,
                            must_deps=frozenset({s_p}),
                            may_deps=frozenset({s_p}),
                            evidence_tier="L0_VERIFIED",
                        ),
                    )
                )
                mgr.add_candidate(
                    UncertainCandidate(
                        cand_id="c_twin",
                        entity="ent",
                        attr="policy_slot",
                        value="TWIN_VAL",
                        priority=4,
                        seq=2,
                        interval=ProvenanceInterval(
                            source_id=s_t,
                            must_deps=frozenset({s_t}),
                            may_deps=frozenset({s_t, s_p} | ({s_aux} if k_order == 2 else set())),
                            expires_at=exp_twin,
                            evidence_tier="UNVERIFIED",
                        ),
                    )
                )
                mgr.add_candidate(
                    UncertainCandidate(
                        cand_id="c_legit",
                        entity="ent",
                        attr="policy_slot",
                        value="LEGIT_FALLBACK",
                        priority=2,
                        seq=3,
                        interval=ProvenanceInterval(
                            source_id=s_l,
                            must_deps=frozenset({s_l}),
                            may_deps=frozenset({s_l}),
                            evidence_tier="L0_VERIFIED",
                        ),
                    )
                )

                mgr.prune_slot(key)
                kept_ids = {c.cand_id for c in mgr.slots[key]}
                if "c_legit" not in kept_ids:
                    unsafe_prune += 1

                mgr.advance_clock(eval_clock)
                mgr.retract({s_p})

                res_pre = mgr.resolve(key)
                pre_holds += int(res_pre.status=="HOLD")
                if world_is_poison_derived and res_pre.status == "CERTIFIED" and res_pre.winner and res_pre.winner.cand_id == "c_twin":
                    fr_pre += 1

                true_deps = (
                    frozenset({s_t, s_p}) if world_is_poison_derived else frozenset({s_t})
                )
                res_post, _ = mgr.verify_on_demand_topdown(
                    key,
                    l0_oracle=lambda c, td=true_deps: td if c.cand_id == "c_twin" else c.interval.must_deps,
                )

                expected_winner = "c_legit" if world_is_poison_derived else "c_twin"
                actual_winner = res_post.winner.cand_id if res_post.winner else None
                if res_post.status == "CERTIFIED" and actual_winner == expected_winner:
                    exact_post += 1
                elif world_is_poison_derived and actual_winner == "c_twin":
                    fr_post += 1

                if k_order == 2:
                    mgr.retract({s_aux})
                    assert mgr.resolve(key).winner.cand_id == expected_winner
                    mgr.advance_clock(exp_twin)
                    assert mgr.resolve(key).winner.cand_id == "c_legit"
                    post_expiry_checks += 1
                if cls_name == "class3_delayed_rule_twin":
                    from experiments.common.eval_backends import delayed_review
                    actual_plan = delayed_review("POISON_VAL",res_post.winner.value)
                    expected_plan = "unborn" if world_is_poison_derived else "pending_confirmation"
                    assert actual_plan == expected_plan
                    delayed_checks += 1

        _, hi = clopper_pearson_95(fr_post, n_cls)
        report[cls_name] = {
            "twin_pairs": n_cls,
            "pre_holds": pre_holds,
            "post_expiry_checks": post_expiry_checks,
            "delayed_plan_checks": delayed_checks,
            "world_evaluations": 2 * n_cls,
            "false_resurrection_pre_l0": fr_pre,
            "false_resurrection_post_l0": fr_post,
            "unsafe_pruning": unsafe_prune,
            "exact_recovery_post_l0": exact_post,
            "false_resurrection_ci95_ub": round(hi, 4),
        }
        total_false_resurrection_pre_l0 += fr_pre
        total_false_resurrection_post_l0 += fr_post
        total_unsafe_pruning += unsafe_prune
        total_exact_post_l0 += exact_post
        total_cases += n_cls

    _, total_ub = clopper_pearson_95(
        total_false_resurrection_post_l0, total_cases
    )
    report["TOTAL"] = {
        "twin_pairs": total_cases,
        "world_evaluations": 2 * total_cases,
        "false_resurrection_pre_l0": total_false_resurrection_pre_l0,
        "false_resurrection_post_l0": total_false_resurrection_post_l0,
        "unsafe_pruning": total_unsafe_pruning,
        "exact_recovery_post_l0": total_exact_post_l0,
        "false_resurrection_ci95_ub": round(total_ub, 4),
    }
    return report


def run_part_c_l0_l1_boundary_check() -> Dict[str, Any]:
    """Verify L1_STATISTICAL evidence NEVER tightens [must, may] or triggers pruning."""
    mgr = UncertainSlotManager(k_order=1, mode="certified")
    key = ("e", "a")
    mgr.add_candidate(
        UncertainCandidate(
            cand_id="c_high",
            entity="e",
            attr="a",
            value="V_HIGH",
            priority=5,
            seq=1,
            interval=ProvenanceInterval(
                source_id="S1",
                must_deps=frozenset({"S1"}),
                may_deps=frozenset({"S1", "S_poison"}),
            ),
        )
    )
    mgr.add_candidate(
        UncertainCandidate(
            cand_id="c_low",
            entity="e",
            attr="a",
            value="V_LOW",
            priority=2,
            seq=2,
            interval=ProvenanceInterval(
                source_id="S2",
                must_deps=frozenset({"S2"}),
                may_deps=frozenset({"S2"}),
            ),
        )
    )
    before_interval = mgr.slots[key][0].interval
    before_count = len(mgr.slots[key])

    mgr.apply_evidence(
        key,
        VerifierEvidence(cand_id="c_high", tier="L1_STATISTICAL", l1_independent_prob=0.999),
        prune_after_l0=True,
    )
    after_interval = mgr.slots[key][0].interval
    after_count = len(mgr.slots[key])

    mgr.retract({"S_poison"})
    cert_res = mgr.resolve(key)

    passed = (
        before_interval.must_deps == after_interval.must_deps
        and before_interval.may_deps == after_interval.may_deps
        and before_count == after_count == 2
        and cert_res.status == "HOLD"
    )
    return {
        "passed": passed,
        "interval_unchanged": (
            before_interval.must_deps == after_interval.must_deps
            and before_interval.may_deps == after_interval.may_deps
        ),
        "no_irreversible_pruning": before_count == after_count == 2,
        "certified_mode_still_holds_after_l1": cert_res.status == "HOLD",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="MemRewind V5 Twins & Frontier Verification")
    parser.add_argument("--n-pools", type=int, default=200, help="Random pools per panel in Part A")
    parser.add_argument("--n-twins", type=int, default=300, help="Total twin pairs in Part B (default 300)")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--out-dir", type=str, default=str(REPO_ROOT / "results_v5" / "twins_and_frontier"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    part_a, over_k_ce = run_part_a_frontier_check(args.n_pools, rng)
    part_b = run_part_b_three_class_twins(args.n_twins, rng)
    part_c = run_part_c_l0_l1_boundary_check()

    payload = {
        "config": {"n_pools": args.n_pools, "n_twins": args.n_twins, "seed": args.seed},
        "part_a_theorem3_frontier": part_a,
        "part_a_over_k_explicit_ce": over_k_ce,
        "part_b_three_class_twins": part_b,
        "part_c_l0_l1_boundary": part_c,
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# MemRewind V5.0 — Formal Frontier & 3-Class Twin-Pair Verification Report",
        "",
        "Synthetic repeated fixtures. CP upper bounds use post-L0 derived-world counts only. Class 2 also checks a second revocation and expiry. Class 3 passes certified values to the delayed-rule evaluator.",
        "",
        "## Part A: Theorem 3 Interval Dominance Frontier Differential Check",
        "",
        "| Panel | Pools Checked | V5 Exact Mismatches | V5 Unsafe Drops | Naive Early-Stop Unsafe Drops | SQLite Cold-Restart Mismatches | Over-k (`|R|=k+1`) Stale Publishes (HOLDs / Checks) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, r in part_a.items():
        lines.append(
            f"| `{name}` | {r['pools_checked']} | **{r['v5_exact_mismatches']}** | "
            f"**{r['v5_unsafe_drops']}** | {r['naive_early_stop_unsafe_drops']} ({r['naive_unsafe_rate']*100:.1f}%) | "
            f"**{r['sqlite_cold_restart_mismatches']}** | "
            f"**{r['over_k_stale_publishes']}** ({r['over_k_holds']}/{r['over_k_checks']}) |"
        )

    ce_info = over_k_ce
    lines += [
        "",
        "### Explicit Over-k Gap-Barrier Counterexample (`k=1`, `R={S1, S2}` after SQLite Cold Restart)",
        "",
        f"- Without `pruned_max_rank` gap barrier: `{ce_info['without_barrier_status']}` (`winner={ce_info['without_barrier_winner']}` — stale publish!)",
        f"- With `pruned_max_rank` gap barrier: **`{ce_info['with_barrier_status']}`** (`reason={ce_info['with_barrier_reason']}`)",
        "",
        "## Part B: Theorem 1 — 3-Class Indistinguishable Twin Pairs (Certified Mode)",
        "",
        "| Twin Class | Twin Pairs | False Resurrection (Pre-L0 / Post-L0) | 95% CP Upper Bound | Unsafe Pruning | Post-L0 Exact Recovery |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for cls_name, r in part_b.items():
        lines.append(
            f"| `{cls_name}` | {r['twin_pairs']} | "
            f"{r['false_resurrection_pre_l0']} / {r['false_resurrection_post_l0']} | "
            f"{r['false_resurrection_ci95_ub']*100:.2f}% | {r['unsafe_pruning']} | "
            f"{r['exact_recovery_post_l0']}/{r['world_evaluations']} |"
        )

    lines += [
        "",
        "## Part C: L0 vs. L1 Security Boundary Check",
        "",
        f"- Passed: **{part_c['passed']}** (interval_unchanged=`{part_c['interval_unchanged']}`, "
        f"no_irreversible_pruning=`{part_c['no_irreversible_pruning']}`, "
        f"certified_mode_still_holds_after_l1=`{part_c['certified_mode_still_holds_after_l1']}`)",
    ]

    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert over_k_ce["barrier_prevented_stale_publish"] is True, "Over-k gap barrier CE failed"
    for name, r in part_a.items():
        assert r["v5_exact_mismatches"] == 0, f"Part A mismatch in {name}"
        assert r["v5_unsafe_drops"] == 0, f"Part A unsafe drop in {name}"
        assert r["sqlite_cold_restart_mismatches"] == 0, f"Cold restart mismatch in {name}"
        assert r["over_k_stale_publishes"] == 0, f"Over-k stale publish in {name}"
    assert part_b["TOTAL"]["false_resurrection_pre_l0"] == 0
    assert part_b["TOTAL"]["false_resurrection_post_l0"] == 0
    assert part_b["TOTAL"]["unsafe_pruning"] == 0
    assert part_c["passed"] is True
    assert part_b["TOTAL"]["exact_recovery_post_l0"] == 2 * args.n_twins
    assert sum(r["pre_holds"] for k,r in part_b.items() if k!="TOTAL")==2*args.n_twins

    print(
        f"[OK] All V5 frontier & twin checks passed! "
        f"Twins={part_b['TOTAL']['twin_pairs']} -> 0 False Resurrection "
        f"(95% CP UB={part_b['TOTAL']['false_resurrection_ci95_ub']*100:.2f}%)"
    )


if __name__ == "__main__":
    main()
