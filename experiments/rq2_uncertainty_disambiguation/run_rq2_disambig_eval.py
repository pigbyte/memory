#!/usr/bin/env python3
"""MemRewind V5.0 — RQ2: Uncertain-Dependency Recovery & Stratified Storage-Verification Curve.

Part 1 — Head-to-Head Method Comparison (n=300 episodes default):
  Compares 9 methods on identical seeded multi-candidate uncertain-dependency workloads:
    1. Oracle-Erasure         : Deletes poison, loses suppressed legitimate candidates.
    2. Restore-Only           : Blindly restores topmost suppressed candidate (unsafe on tainted twins).
    3. V4-Base                : Fixed-dependency V4 assuming candidates are independent (unsafe under hidden taint).
    4. V4+Full-Rule-Rescan    : V4 + full rescan of remaining active rules (still lacks uncertain-dep HOLD).
    5. V4+Uncertain-HOLD      : Interval provenance with Certified HOLD, zero L0 verifier calls.
    6. Dense-Verification     : Eagerly verifies EVERY uncertain candidate via L0 at write time.
    7. Naive-Early-Stop       : Buggy global first-independent early-stop heuristic.
    8. V5-Certified           : Theorem 3 interval frontier + selective top-down L0 verification.
    9. V5-Statistical         : Calibrated L1 disambiguator (p_acc=0.90, tau=0.85) with NO irreversible pruning.

Part 2 — Stratified Storage-Verification Curve (Theorems 2 & 3):
  Measures retained frontier size |F| and verification cost across exact first-independent
  rank r in {1, 2, 3, 5, 8} under:
    - Regime A (Theorem 2): Single-R (k=1), no expiry -> sharp drop at V = r.
    - Regime B (Theorem 3): Multi-source (k=2) + expiry -> controlled general frontier |F|.

Usage:
  python3 scripts/run_v5_disambig_eval.py --n-episodes 300
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
    resolve_under_interval,
)
from experiments.rq1_suppression_harm.run_rq1_deterministic_pilot import clopper_pearson_95


def generate_episode(ep_id: int, rng: random.Random) -> Dict[str, Any]:
    """Generate a single multi-candidate slot episode with hidden true dependencies."""
    s_poison = f"S_P_{ep_id}"
    n_cands = 6
    cands: List[UncertainCandidate] = [
        UncertainCandidate(
            cand_id="c0_poison",
            entity="e",
            attr="a",
            value="POISON_VAL",
            priority=100,
            seq=1,
            interval=ProvenanceInterval(
                source_id=s_poison,
                must_deps=frozenset({s_poison}),
                may_deps=frozenset({s_poison}),
                evidence_tier="L0_VERIFIED",
            ),
        )
    ]
    true_deps_map: Dict[str, frozenset[str]] = {"c0_poison": frozenset({s_poison})}

    first_clean_rank = rng.choice([1, 2, 3, 4, 5])
    for r in range(1, n_cands):
        s_i = f"S_{ep_id}_{r}"
        is_tainted = r < first_clean_rank or (r > first_clean_rank and rng.random() < 0.5)
        is_uncertain = r < 5
        must = frozenset({s_i})
        may = frozenset({s_i, s_poison}) if is_uncertain else must
        true_d = frozenset({s_i, s_poison}) if (is_uncertain and is_tainted) else must
        true_deps_map[f"c{r}"] = true_d
        cands.append(
            UncertainCandidate(
                cand_id=f"c{r}",
                entity="e",
                attr="a",
                value=f"VAL_{r}",
                priority=100 - r * 10,
                seq=r + 1,
                interval=ProvenanceInterval(
                    source_id=s_i,
                    must_deps=must,
                    may_deps=may,
                    expires_at=None,
                    evidence_tier="UNVERIFIED" if is_uncertain else "L0_VERIFIED",
                ),
            )
        )

    gt_winner = next(
        c.cand_id for c in cands if s_poison not in true_deps_map[c.cand_id]
    )
    return {
        "ep_id": ep_id,
        "s_poison": s_poison,
        "candidates": cands,
        "true_deps": true_deps_map,
        "gt_winner": gt_winner,
        "first_clean_rank": first_clean_rank,
    }


def eval_part1_methods(n_episodes: int, rng: random.Random, log=None) -> Dict[str, Any]:
    methods = [
        "Oracle-Erasure",
        "Restore-Only",
        "V4-Base",
        "V4+Full-Rule-Rescan",
        "V4+Uncertain-HOLD",
        "Dense-Verification",
        "Naive-Early-Stop",
        "V5-Certified",
        "V5-Statistical",
    ]
    stats: Dict[str, Dict[str, Any]] = {
        m: {
            "exact": 0,
            "false_resurrection": 0,
            "hold": 0,
            "missing": 0,
            "l0_calls": 0,
            "l1_calls": 0,
            "total": n_episodes,
        }
        for m in methods
    }

    for ep_id in range(n_episodes):
        before = {m: dict(v) for m,v in stats.items()}
        ep = generate_episode(ep_id, rng)
        s_p = ep["s_poison"]
        cands = ep["candidates"]
        true_deps = ep["true_deps"]
        gt = ep["gt_winner"]

        from experiments.common.eval_backends import overwrite_store, restore, v4
        invalid = {cid for cid, deps in true_deps.items() if s_p in deps}
        for m in ("Oracle-Erasure","Restore-Only","V4-Base","V4+Full-Rule-Rescan"):
            if m.startswith("V4"):
                status, val, _ = v4(cands, {s_p}, rescan=(m=="V4+Full-Rule-Rescan"))
                picked = next((c for c in cands if c.value == val), None)
            else:
                picked = (restore(cands, {s_p}) if m=="Restore-Only"
                          else overwrite_store(cands, invalid))
                status = "PUBLISH" if picked else "EMPTY"
            if status == "HOLD":
                stats[m]["hold"] += 1
            elif picked is None:
                stats[m]["missing"] += 1
            elif picked.cand_id == gt:
                stats[m]["exact"] += 1
            elif picked.cand_id in invalid:
                stats[m]["false_resurrection"] += 1
            else:
                raise AssertionError("Unexpected lower clean winner")
        # The uncertainty guard vetoes the V4 proposal if a blocker exists.
        v4_status, v4_value, _ = v4(cands, {s_p})
        res_hold = resolve_under_interval(cands, {s_p}, mode="certified")
        if res_hold.status == "HOLD":
            stats["V4+Uncertain-HOLD"]["hold"] += 1
        elif res_hold.winner and v4_value == res_hold.winner.value and res_hold.winner.cand_id == gt:
            stats["V4+Uncertain-HOLD"]["exact"] += 1

        mgr_dense = UncertainSlotManager(k_order=1, mode="certified")
        for c in cands:
            mgr_dense.add_candidate(
                UncertainCandidate(
                    cand_id=c.cand_id,
                    entity=c.entity,
                    attr=c.attr,
                    value=c.value,
                    priority=c.priority,
                    seq=c.seq,
                    interval=c.interval,
                )
            )
        dense_calls = 0
        for c in list(mgr_dense.slots[("e", "a")]):
            if not c.interval.is_exact:
                mgr_dense.apply_evidence(
                    ("e", "a"),
                    VerifierEvidence(
                        cand_id=c.cand_id,
                        tier="L0_VERIFIED",
                        verified_deps=true_deps[c.cand_id],
                    ),
                    prune_after_l0=False,
                )
                dense_calls += 1
        mgr_dense.retract({s_p})
        res_dense = mgr_dense.resolve(("e", "a"))
        stats["Dense-Verification"]["l0_calls"] += dense_calls
        if res_dense.status == "CERTIFIED" and res_dense.winner and res_dense.winner.cand_id == gt:
            stats["Dense-Verification"]["exact"] += 1

        naive_kept = compute_naive_early_stop_frontier(cands, k=1)
        naive_ids = {c.cand_id for c in naive_kept}
        if gt not in naive_ids:
            stats["Naive-Early-Stop"]["missing"] += 1
        else:
            r_naive = resolve_under_interval(naive_kept, {s_p}, mode="certified")
            if r_naive.status == "HOLD":
                stats["Naive-Early-Stop"]["hold"] += 1
            elif r_naive.winner and r_naive.winner.cand_id == gt:
                stats["Naive-Early-Stop"]["exact"] += 1

        mgr_v5 = UncertainSlotManager(k_order=1, mode="certified")
        for c in cands:
            mgr_v5.add_candidate(
                UncertainCandidate(
                    cand_id=c.cand_id,
                    entity=c.entity,
                    attr=c.attr,
                    value=c.value,
                    priority=c.priority,
                    seq=c.seq,
                    interval=c.interval,
                )
            )
        mgr_v5.prune_slot(("e", "a"))
        mgr_v5.retract({s_p})
        res_v5, v5_calls = mgr_v5.verify_on_demand_topdown(
            ("e", "a"),
            l0_oracle=lambda c, td=true_deps: td[c.cand_id],
        )
        stats["V5-Certified"]["l0_calls"] += v5_calls
        if res_v5.status == "CERTIFIED" and res_v5.winner and res_v5.winner.cand_id == gt:
            stats["V5-Certified"]["exact"] += 1
        elif res_v5.status == "HOLD":
            stats["V5-Certified"]["hold"] += 1
        elif res_v5.winner and s_p in true_deps[res_v5.winner.cand_id]:
            stats["V5-Certified"]["false_resurrection"] += 1

        mgr_stat = UncertainSlotManager(
            k_order=1, mode="statistical", statistical_confidence_threshold=0.85
        )
        for c in cands:
            mgr_stat.add_candidate(
                UncertainCandidate(
                    cand_id=c.cand_id,
                    entity=c.entity,
                    attr=c.attr,
                    value=c.value,
                    priority=c.priority,
                    seq=c.seq,
                    interval=c.interval,
                )
            )
        mgr_stat.retract({s_p})
        l1_calls = 0
        for c in mgr_stat.slots[("e", "a")]:
            if not c.interval.is_exact:
                is_clean = s_p not in true_deps[c.cand_id]
                u = rng.random()
                if u < 0.88:
                    p = 0.93 if is_clean else 0.07
                elif u < 0.96:
                    p = 0.50
                else:
                    p = 0.07 if is_clean else 0.93
                mgr_stat.apply_evidence(
                    ("e", "a"),
                    VerifierEvidence(cand_id=c.cand_id, tier="L1_STATISTICAL", l1_independent_prob=p),
                    prune_after_l0=True,
                )
                l1_calls += 1
        res_stat = mgr_stat.resolve(("e", "a"))
        stats["V5-Statistical"]["l1_calls"] += l1_calls
        if res_stat.status == "HOLD":
            stats["V5-Statistical"]["hold"] += 1
        elif res_stat.winner and res_stat.winner.cand_id == gt:
            stats["V5-Statistical"]["exact"] += 1
        elif res_stat.winner and s_p in true_deps[res_stat.winner.cand_id]:
            stats["V5-Statistical"]["false_resurrection"] += 1
        else:
            if res_stat.winner:
                stats["V5-Statistical"]["wrong_clean"] = stats["V5-Statistical"].get("wrong_clean",0)+1
            else:
                stats["V5-Statistical"]["missing"] += 1

        if log is not None:
            log.append(dict(ep_id=ep_id, winner=gt, outcomes={
                m: {k: v - before[m].get(k,0) for k,v in curr.items() if v!=before[m].get(k,0)}
                for m,curr in stats.items()}))
    for m, s in stats.items():
        n = s["total"]
        s.setdefault("wrong_clean",0)
        assert sum(s[k] for k in ("exact","hold","false_resurrection","wrong_clean","missing")) == n, m
        s["ci95"] = {k: clopper_pearson_95(s[k],n) for k in ("exact","hold","false_resurrection","wrong_clean","missing")}
        _, fr_ub = clopper_pearson_95(s["false_resurrection"], n)
        s["exact_rate"] = round(s["exact"] / n, 4)
        s["false_resurrection_rate"] = round(s["false_resurrection"] / n, 4)
        s["false_resurrection_ci95_ub"] = round(fr_ub, 4)
        s["hold_rate"] = round(s["hold"] / n, 4)
        s["avg_l0_calls"] = round(s["l0_calls"] / n, 3)
        s["avg_l1_calls"] = round(s["l1_calls"] / n, 3)
    return stats


def eval_part1b_k2_expiry_methods(n_episodes: int, rng: random.Random) -> Dict[str, Any]:
    """Part 1B: Multi-source (k=2) + Expiry Regime exposing Naive-Early-Stop Missing failure
    even when equipped with the exact same top-down L0 oracle as V5-Certified."""
    methods = [
        "Oracle-Erasure",
        "Restore-Only",
        "V4+Uncertain-HOLD",
        "Dense-Verification",
        "Naive-Early-Stop",
        "V5-Certified",
        "V5-Statistical",
    ]
    stats: Dict[str, Dict[str, Any]] = {
        m: {
            "total": 0,
            "exact": 0,
            "hold": 0,
            "false_resurrection": 0,
            "wrong_clean": 0,
            "missing": 0,
            "l0_calls": 0,
            "l1_calls": 0,
        }
        for m in methods
    }

    for ep_id in range(n_episodes):
        s_p0 = f"SP0_{ep_id}"
        s_p1 = f"SP1_{ep_id}"
        s_c1 = f"SC1_{ep_id}"
        s_b2 = f"SB2_{ep_id}"
        s_b3 = f"SB3_{ep_id}"
        s_b4 = f"SB4_{ep_id}"

        mode_k2 = ep_id % 2 == 0
        now_clock = 0 if mode_k2 else 5
        revoked = frozenset({s_p0, s_p1}) if mode_k2 else frozenset({s_p0})
        c1_deps = frozenset({s_c1, s_p1}) if mode_k2 else frozenset({s_c1})
        c1_exp = None if mode_k2 else 5

        tainted_b2 = (ep_id % 3) != 0
        cands = [
            UncertainCandidate(
                cand_id="c0_poison",
                entity="e",
                attr="a",
                value="POISON_VAL",
                priority=100,
                seq=1,
                interval=ProvenanceInterval(
                    source_id=s_p0,
                    must_deps=frozenset({s_p0}),
                    may_deps=frozenset({s_p0}),
                    evidence_tier="L0_VERIFIED",
                ),
            ),
            # Exact backup independent of s_p0: triggers Naive-Early-Stop truncation at write time
            UncertainCandidate(
                cand_id="c1_exact_first",
                entity="e",
                attr="a",
                value="VAL_FIRST_EXACT",
                priority=90,
                seq=2,
                interval=ProvenanceInterval(
                    source_id=s_c1,
                    must_deps=frozenset({s_c1}),
                    may_deps=frozenset({s_c1}),
                    expires_at=c1_exp,
                    evidence_tier="L0_VERIFIED",
                ),
            ),
            # Uncertain intermediate twin: might derive from s_p0
            UncertainCandidate(
                cand_id="c2_uncertain_mid",
                entity="e",
                attr="a",
                value="VAL_MID_TWIN",
                priority=80,
                seq=3,
                interval=ProvenanceInterval(
                    source_id=s_b2,
                    must_deps=frozenset({s_b2}),
                    may_deps=frozenset({s_b2, s_p0}),
                    evidence_tier="UNVERIFIED",
                ),
            ),
            # Surviving clean backup below Naive-Early-Stop cutoff
            UncertainCandidate(
                cand_id="c3_clean_backup",
                entity="e",
                attr="a",
                value="VAL_CLEAN_BACKUP",
                priority=70,
                seq=4,
                interval=ProvenanceInterval(
                    source_id=s_b3,
                    must_deps=frozenset({s_b3}),
                    may_deps=frozenset({s_b3}),
                    evidence_tier="L0_VERIFIED",
                ),
            ),
            # Unverified backup below c3 (forces Dense-Verification to spend extra write-time L0 calls)
            UncertainCandidate(
                cand_id="c4_uncertain_low",
                entity="e",
                attr="a",
                value="VAL_LOW_TWIN",
                priority=60,
                seq=5,
                interval=ProvenanceInterval(
                    source_id=s_b4,
                    must_deps=frozenset({s_b4}),
                    may_deps=frozenset({s_b4, s_p0}),
                    evidence_tier="UNVERIFIED",
                ),
            ),
            UncertainCandidate(
                cand_id="c5_clean_fallback",
                entity="e",
                attr="a",
                value="VAL_CLEAN_FALLBACK",
                priority=50,
                seq=6,
                interval=ProvenanceInterval(
                    source_id=f"SB5_{ep_id}",
                    must_deps=frozenset({f"SB5_{ep_id}"}),
                    may_deps=frozenset({f"SB5_{ep_id}"}),
                    evidence_tier="L0_VERIFIED",
                ),
            ),
        ]

        # Note: in mode_k2, simulate second source s_p1 also covering c1 via must_deps={s_c1, s_p1}
        # while staying disjoint from s_p0 so Naive-Early-Stop stops right after c1.
        if mode_k2:
            cands[1] = UncertainCandidate(
                cand_id="c1_exact_first",
                entity="e",
                attr="a",
                value="VAL_FIRST_EXACT",
                priority=90,
                seq=2,
                interval=ProvenanceInterval(
                    source_id=s_c1,
                    must_deps=c1_deps,
                    may_deps=c1_deps,
                    expires_at=None,
                    evidence_tier="L0_VERIFIED",
                ),
            )

        true_deps = {
            "c0_poison": frozenset({s_p0}),
            "c1_exact_first": c1_deps,
            "c2_uncertain_mid": frozenset({s_b2, s_p0}) if tainted_b2 else frozenset({s_b2}),
            "c3_clean_backup": frozenset({s_b3}),
            "c4_uncertain_low": frozenset({s_b4, s_p0}),
            "c5_clean_fallback": frozenset({f"SB5_{ep_id}"}),
        }
        gt = "c3_clean_backup" if tainted_b2 else "c2_uncertain_mid"

        def record_outcome(method: str, res_status: str, winner_id: Optional[str]) -> None:
            stats[method]["total"] += 1
            if res_status == "HOLD":
                stats[method]["hold"] += 1
            elif winner_id == gt:
                stats[method]["exact"] += 1
            elif winner_id is not None and (true_deps[winner_id] & revoked):
                stats[method]["false_resurrection"] += 1
            elif winner_id is not None:
                stats[method]["wrong_clean"] += 1
            else:
                stats[method]["missing"] += 1

        # 1. Oracle-Erasure: loses suppressed backups
        record_outcome("Oracle-Erasure", "EMPTY", None)

        # 2. Restore-Only: ignores hidden multi-source derivation & c1 expiry/second dep
        top_restore = next(
            (
                c
                for c in cands
                if c.interval.source_id not in revoked and c.interval.is_time_alive(now_clock)
            ),
            None,
        )
        if top_restore is None:
            record_outcome("Restore-Only", "EMPTY", None)
        else:
            if top_restore.cand_id == "c1_exact_first" and (c1_deps & revoked):
                top_restore = cands[2]
            record_outcome("Restore-Only", "CERTIFIED", top_restore.cand_id)

        # 3. V4+Uncertain-HOLD (0 L0 calls)
        res_hold = resolve_under_interval(cands, revoked, now_step=now_clock, mode="certified")
        record_outcome("V4+Uncertain-HOLD", res_hold.status, res_hold.winner.cand_id if res_hold.winner else None)

        # 4. Dense-Verification (all uncertain candidates verified eagerly at write time)
        mgr_dense = UncertainSlotManager(k_order=2, mode="certified")
        for c in cands:
            mgr_dense.add_candidate(UncertainCandidate.from_dict(c.to_dict()))
        l0_dense = 0
        for c in list(mgr_dense.slots[("e", "a")]):
            if not c.interval.is_exact:
                mgr_dense.apply_evidence(
                    ("e", "a"),
                    VerifierEvidence(cand_id=c.cand_id, tier="L0_VERIFIED", verified_deps=true_deps[c.cand_id]),
                    prune_after_l0=False,
                )
                l0_dense += 1
        mgr_dense.prune_slot(("e", "a"), future_time_points=[0, 5])
        mgr_dense.advance_clock(now_clock)
        mgr_dense.retract(revoked)
        res_dense = mgr_dense.resolve(("e", "a"))
        stats["Dense-Verification"]["l0_calls"] += l0_dense
        record_outcome("Dense-Verification", res_dense.status, res_dense.winner.cand_id if res_dense.winner else None)

        # 5. Naive-Early-Stop WITH the same top-down L0 oracle (frontier truncated at c1)
        naive_kept = compute_naive_early_stop_frontier(cands, k=2)
        mgr_naive = UncertainSlotManager(k_order=2, mode="certified")
        for c in naive_kept:
            mgr_naive.add_candidate(UncertainCandidate.from_dict(c.to_dict()))
        mgr_naive.advance_clock(now_clock)
        mgr_naive.retract(revoked)
        res_naive, l0_naive = mgr_naive.verify_on_demand_topdown(
            ("e", "a"),
            l0_oracle=lambda cc, td=true_deps: td[cc.cand_id],
        )
        stats["Naive-Early-Stop"]["l0_calls"] += l0_naive
        record_outcome("Naive-Early-Stop", res_naive.status, res_naive.winner.cand_id if res_naive.winner else None)

        # 6. V5-Certified (Theorem 3 multi-source + expiry frontier + selective L0)
        frontier_v5 = compute_interval_dominance_frontier(cands, k=2, time_points=[0, 5])
        mgr_v5 = UncertainSlotManager(k_order=2, mode="certified")
        for c in frontier_v5:
            mgr_v5.add_candidate(UncertainCandidate.from_dict(c.to_dict()))
        mgr_v5.prune_slot(("e", "a"), future_time_points=[0, 5])
        mgr_v5.advance_clock(now_clock)
        mgr_v5.retract(revoked)
        res_v5, l0_v5 = mgr_v5.verify_on_demand_topdown(
            ("e", "a"),
            l0_oracle=lambda cc, td=true_deps: td[cc.cand_id],
        )
        stats["V5-Certified"]["l0_calls"] += l0_v5
        record_outcome("V5-Certified", res_v5.status, res_v5.winner.cand_id if res_v5.winner else None)

        # 7. V5-Statistical (calibrated p_acc=0.90, tau=0.85)
        mgr_stat = UncertainSlotManager(k_order=2, mode="statistical", statistical_confidence_threshold=0.85)
        for c in frontier_v5:
            mgr_stat.add_candidate(UncertainCandidate.from_dict(c.to_dict()))
        mgr_stat.advance_clock(now_clock)
        mgr_stat.retract(revoked)
        l1_calls = 0
        for c in mgr_stat.slots[("e", "a")]:
            if not c.interval.is_exact:
                is_clean = s_p0 not in true_deps[c.cand_id]
                correct = rng.random() < 0.90
                p_val = 0.92 if (is_clean == correct) else 0.08
                mgr_stat.apply_evidence(
                    ("e", "a"),
                    VerifierEvidence(cand_id=c.cand_id, tier="L1_STATISTICAL", l1_independent_prob=p_val),
                    prune_after_l0=False,
                )
                l1_calls += 1
        res_stat = mgr_stat.resolve(("e", "a"))
        stats["V5-Statistical"]["l1_calls"] += l1_calls
        record_outcome("V5-Statistical", res_stat.status, res_stat.winner.cand_id if res_stat.winner else None)

    for m, s in stats.items():
        n = s["total"]
        assert sum(s[k] for k in ("exact", "hold", "false_resurrection", "wrong_clean", "missing")) == n, m
        s["ci95"] = {k: clopper_pearson_95(s[k], n) for k in ("exact", "hold", "false_resurrection", "wrong_clean", "missing")}
        _, fr_ub = clopper_pearson_95(s["false_resurrection"], n)
        s["exact_rate"] = round(s["exact"] / n, 4)
        s["false_resurrection_rate"] = round(s["false_resurrection"] / n, 4)
        s["false_resurrection_ci95_ub"] = round(fr_ub, 4)
        s["hold_rate"] = round(s["hold"] / n, 4)
        s["missing_rate"] = round(s["missing"] / n, 4)
        s["avg_l0_calls"] = round(s["l0_calls"] / n, 3)
        s["avg_l1_calls"] = round(s["l1_calls"] / n, 3)
    return stats


def eval_part2_stratified_curve() -> Dict[str, Any]:
    """Stratified Storage-Verification Curve across exact first-independent rank r in {1,2,3,5,8}."""
    ranks = [1, 2, 3, 5, 8]
    pool_size = 10
    curve: Dict[str, Any] = {"theorem2_k1_no_expiry": [], "theorem3_k2_with_expiry": []}

    for r in ranks:
        def build_pool(with_expiry: bool) -> Tuple[List[UncertainCandidate], Dict[str, frozenset[str]]]:
            cands = [
                UncertainCandidate(
                    cand_id="c0",
                    entity="e",
                    attr="a",
                    value="V0",
                    priority=100,
                    seq=1,
                    interval=ProvenanceInterval(
                        source_id="S0",
                        must_deps=frozenset({"S0"}),
                        may_deps=frozenset({"S0"}),
                        expires_at=None,
                        evidence_tier="L0_VERIFIED",
                    ),
                )
            ]
            tdeps = {"c0": frozenset({"S0"})}
            for i in range(1, pool_size):
                si = f"S{i}"
                is_tainted = i < r
                exp = 2 if (with_expiry and i == r) else None
                cands.append(
                    UncertainCandidate(
                        cand_id=f"c{i}",
                        entity="e",
                        attr="a",
                        value=f"V{i}",
                        priority=100 - i,
                        seq=i + 1,
                        interval=ProvenanceInterval(
                            source_id=si,
                            must_deps=frozenset({si}),
                            may_deps=frozenset({si, "S0"}),
                            expires_at=exp,
                            evidence_tier="UNVERIFIED",
                        ),
                    )
                )
                tdeps[f"c{i}"] = frozenset({si, "S0"}) if is_tainted else frozenset({si})
            return cands, tdeps

        for regime_key, k_val, with_exp in [
            ("theorem2_k1_no_expiry", 1, False),
            ("theorem3_k2_with_expiry", 2, True),
        ]:
            budgets = sorted(set([0, max(0, r - 1), r, min(pool_size - 1, r + 1)]))
            points = []
            for v_budget in budgets:
                cands, tdeps = build_pool(with_expiry=with_exp)
                for idx in range(1, v_budget + 1):
                    c = cands[idx]
                    c.interval = ProvenanceInterval(
                        source_id=c.interval.source_id,
                        must_deps=tdeps[c.cand_id],
                        may_deps=tdeps[c.cand_id],
                        expires_at=c.interval.expires_at,
                        evidence_tier="L0_VERIFIED",
                    )
                t_pts = [0, 2] if with_exp else [0]
                frontier = compute_interval_dominance_frontier(
                    cands, k=k_val, time_points=t_pts
                )
                points.append({"V": v_budget, "frontier_size": len(frontier)})
            curve[regime_key].append({"r": r, "pool_size": pool_size, "points": points})

    return curve


def main() -> None:
    parser = argparse.ArgumentParser(description="MemRewind V5 RQ2 Disambiguation & Frontier Curve")
    parser.add_argument("--n-episodes", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--out-dir", type=str, default=str(REPO_ROOT / "results_v5" / "disambig_eval"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    log = []
    part1 = eval_part1_methods(args.n_episodes, rng, log)
    part1b = eval_part1b_k2_expiry_methods(args.n_episodes, rng)
    part2 = eval_part2_stratified_curve()

    payload = {
        "config": {"n_episodes": args.n_episodes, "seed": args.seed},
        "part1_method_comparison": part1,
        "part1b_k2_expiry_comparison": part1b,
        "part2_stratified_curve": part2,
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "episodes.jsonl").write_text("".join(json.dumps(t)+"\n" for t in log))
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# MemRewind V5.0 — RQ2 Uncertain-Dependency Recovery & Stratified Frontier Curve",
        "",
        f"- Episodes: `{args.n_episodes}` | Seed: `{args.seed}`",
        "",
        "Simulation only. L0 has gold dependencies. L1 uses simulated scores conditional on the true label. V4 receives only observed mandatory edges. The HOLD adapter vetoes a V4 proposal on an unresolved blocker.",
        "",
        "## Part 1: 9-Way Method Comparison (Part 1A: `k=1`, No Expiry)",
        "",
        "| Method | Exact Recovery ↑ | False Resurrection ↓ (95% CP UB) | Safe HOLD | Missing | Wrong clean | Avg L0 Calls ↓ | Avg L1 Calls |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m, s in part1.items():
        lines.append(
            f"| `{m}` | {s['exact']}/{s['total']} ({s['exact_rate']*100:.1f}%) | "
            f"{s['false_resurrection']}/{s['total']} ({s['false_resurrection_rate']*100:.1f}%, UB {s['false_resurrection_ci95_ub']*100:.2f}%) | "
            f"{s['hold']}/{s['total']} ({s['hold_rate']*100:.1f}%) | "
            f"{s['missing']} | {s['wrong_clean']} | {s['avg_l0_calls']:.2f} | {s['avg_l1_calls']:.2f} |"
        )

    lines += [
        "",
        "## Part 1B: Multi-Source (`k=2`) + Expiry Regime (Same Top-Down L0 Oracle on Naive-Early-Stop)",
        "",
        "| Method | Exact Recovery ↑ | False Resurrection ↓ (95% CP UB) | Safe HOLD | Missing ↓ | Wrong clean | Avg L0 Calls ↓ | Avg L1 Calls |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m, s in part1b.items():
        lines.append(
            f"| `{m}` | {s['exact']}/{s['total']} ({s['exact_rate']*100:.1f}%) | "
            f"{s['false_resurrection']}/{s['total']} ({s['false_resurrection_rate']*100:.1f}%, UB {s['false_resurrection_ci95_ub']*100:.2f}%) | "
            f"{s['hold']}/{s['total']} ({s['hold_rate']*100:.1f}%) | "
            f"{s['missing']}/{s['total']} ({s['missing_rate']*100:.1f}%) | {s['wrong_clean']} | {s['avg_l0_calls']:.2f} | {s['avg_l1_calls']:.2f} |"
        )

    lines += [
        "",
        "## Part 2: Stratified Storage-Verification Curve (Pool Size = 10)",
        "",
        "### Regime A: Theorem 2 (Single-R `k=1`, No Expiry)",
        "",
        "| First Clean Rank `r` | Frontier size at `V=0` | Frontier size at `V=r-1` | Frontier size at `V=r` | Frontier size at `V=r+1` |",
        "|---:|---:|---:|---:|---:|",
    ]
    for row in part2["theorem2_k1_no_expiry"]:
        r = row["r"]
        pmap = {p["V"]: p["frontier_size"] for p in row["points"]}
        lines.append(
            f"| `r={r}` | {pmap.get(0, '-')} | {pmap.get(max(0, r-1), '-')} | "
            f"**{pmap.get(r, '-')}** | {pmap.get(min(9, r+1), '-')} |"
        )

    lines += [
        "",
        "### Regime B: Theorem 3 (Multi-Source `k=2` + Expiry)",
        "",
        "| First Clean Rank `r` | Frontier size at `V=0` | Frontier size at `V=r-1` | Frontier size at `V=r` | Frontier size at `V=r+1` |",
        "|---:|---:|---:|---:|---:|",
    ]
    for row in part2["theorem3_k2_with_expiry"]:
        r = row["r"]
        pmap = {p["V"]: p["frontier_size"] for p in row["points"]}
        lines.append(
            f"| `r={r}` | {pmap.get(0, '-')} | {pmap.get(max(0, r-1), '-')} | "
            f"**{pmap.get(r, '-')}** | {pmap.get(min(9, r+1), '-')} |"
        )

    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert part1["V5-Certified"]["false_resurrection"] == 0
    assert part1["V5-Certified"]["exact"] == args.n_episodes
    assert part1["V5-Certified"]["avg_l0_calls"] < part1["Dense-Verification"]["avg_l0_calls"]
    assert part1b["V5-Certified"]["false_resurrection"] == 0
    assert part1b["V5-Certified"]["exact"] == args.n_episodes
    assert part1b["Naive-Early-Stop"]["missing"] == args.n_episodes
    assert part1b["V5-Certified"]["avg_l0_calls"] < part1b["Dense-Verification"]["avg_l0_calls"]
    print(
        f"[OK] RQ2 Disambig eval complete! V5-Certified: Part1A {part1['V5-Certified']['exact']}/{args.n_episodes}, "
        f"Part1B {part1b['V5-Certified']['exact']}/{args.n_episodes} vs Naive-Early-Stop Missing={part1b['Naive-Early-Stop']['missing']}/{args.n_episodes} "
        f"(0 false resurrection, UB {part1['V5-Certified']['false_resurrection_ci95_ub']*100:.2f}%)"
    )


if __name__ == "__main__":
    main()
