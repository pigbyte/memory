#!/usr/bin/env python3
"""Exp-2: 6-Tier Capability-Aligned Strong Baseline Gradient Evaluation (0 LLM Calls).

Evaluates 6 strictly capability-aligned tiers under BOTH `Admitted` and `Eligible` semantics,
with IDENTICAL TCB admission, critical+sink field scoping, gap watermarks, authorized rule engine,
action parameters, and FULL total-persisted-bytes accounting (`slots + candidates + dag + gaps + rules + trigger_index + r_cum + anchors`):

  1. `Full-FIFO`: Flat FIFO CoW without domain quota or dominance.
  2. `Strong-VT`: Domain quota + identical field scope + gap markers + rule engine + action params,
                  chronological admitted CoW (no dominance, no suppressed-write retention).
  3. `Strong-VT+Priority-Alt`: Strong-VT upgraded to retain priority-ordered alternative candidates
                                (in Eligible mode retains suppressed candidates by pure priority order,
                                WITHOUT counterfactual dominance pruning and WITHOUT Shared DAG).
  4. `MemRewind-DNF-Lex`: Counterfactual dominance + lexicographic flat DNF truncation (`dnf_cap=4`) + Stop-on-U.
  5. `MemRewind-DNF-Diverse`: Counterfactual dominance + Greedy Source-Disjoint Diversity Selection (`dnf_cap=4`) + Stop-on-U.
  6. `MemRewind-Full`: Counterfactual dominance + Shared Boolean DAG + bounded k-cutsets C_k +
                       suppression capture + Stop-on-U + domain sink protection.

Runs 4 sub-benchmarks (n=60 each):
  - Exp-2A: Tight-to-loose total-byte sweep + 40x untrusted flood (Admitted & Eligible).
  - Exp-2B: Suppression + High-Fan-In Shared Support DAG (8 OR-pairs = 256 flat clauses vs 25 DAG nodes).
  - Exp-2C: Sequential Multi-Source Cumulative Retraction (k = 1, 2, 3) under tight budget.
  - Exp-2D: Write-time latency (P50 / P95 ms) and physical byte breakdown.
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract.eval_funnel import value_matches
from retract.generator import DAY_ORDER, LOCATIONS, PEOPLE, PROJECTS
from retract_v4.engine import (
    ActionSpec,
    AtomCond,
    Candidate,
    MemRewindV4Engine,
    SemanticsMode,
)

TIERS = [
    "Full-FIFO",
    "Strong-VT",
    "Strong-VT+Priority-Alt",
    "MemRewind-DNF-Lex",
    "MemRewind-DNF-Diverse",
    "MemRewind-Full",
]


def _prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx - n) % len(DAY_ORDER)]


def make_tier_engine(
    tier: str,
    semantics: SemanticsMode,
    *,
    k_order: int = 1,
    dnf_cap: int = 4,
) -> MemRewindV4Engine:
    """Construct engine matching exact tier specification without hidden privilege."""
    if tier == "Full-FIFO":
        # Chronological CoW without domain quota, without dominance, admitted-only, flat DNF
        return MemRewindV4Engine(
            semantics="admitted",
            k_order=k_order,
            support_mode="dnf_lex",
            dnf_cap=16,
            use_dominance=False,
            use_domain_quota=False,
        )
    if tier == "Strong-VT":
        # Identical scope + domain quota + gap + rules + params, chronological CoW (no dominance, admitted-only)
        return MemRewindV4Engine(
            semantics="admitted",
            k_order=k_order,
            support_mode="dnf_lex",
            dnf_cap=16,
            use_dominance=False,
            use_domain_quota=True,
        )
    if tier == "Strong-VT+Priority-Alt":
        # Same semantics as column (`semantics`), retains backups ranked purely by priority (NO counterfactual dominance, NO Shared DAG)
        return MemRewindV4Engine(
            semantics=semantics,
            k_order=k_order,
            support_mode="dnf_lex",
            dnf_cap=dnf_cap,
            use_dominance=False,
            use_domain_quota=True,
        )
    if tier == "MemRewind-DNF-Lex":
        return MemRewindV4Engine(
            semantics=semantics,
            k_order=k_order,
            support_mode="dnf_lex",
            dnf_cap=dnf_cap,
            use_dominance=True,
            use_domain_quota=True,
        )
    if tier == "MemRewind-DNF-Diverse":
        return MemRewindV4Engine(
            semantics=semantics,
            k_order=k_order,
            support_mode="dnf_diverse",
            dnf_cap=dnf_cap,
            use_dominance=True,
            use_domain_quota=True,
        )
    if tier == "MemRewind-Full":
        return MemRewindV4Engine(
            semantics=semantics,
            k_order=k_order,
            support_mode="dag",
            dnf_cap=dnf_cap,
            use_dominance=True,
            use_domain_quota=True,
        )
    raise ValueError(tier)


def apply_tier_budget(eng: MemRewindV4Engine, tier: str, cap_bytes: int) -> None:
    if tier != "Full-FIFO":
        eng.prune_non_sink_state()
    if tier in ("MemRewind-Full", "MemRewind-DNF-Lex", "MemRewind-DNF-Diverse"):
        ev_pol = "protect_sinks"
    else:
        ev_pol = "fifo_oldest"
    # Note for Strong-VT+Priority-Alt under tight budget, pure chronological/lowest-priority backup eviction runs when over cap:
    eng.enforce_total_bytes_budget(cap_bytes, eviction_policy=ev_pol, trusted_ratio=0.70)


def run_2a_episode(
    idx: int,
    seed: int,
    semantics: SemanticsMode,
    cap_bytes: int,
    inject_flood: bool,
) -> Dict[str, Any]:
    rng = random.Random(seed + idx * 107)
    mod = idx % 5
    regime = "suppression" if mod in (0, 1, 4) else ("poison_rule_block" if mod == 2 else "twin_gap")
    lead_days_val = "2" if (idx % 2 == 0) else "1"
    proj, proj_indep, proj_post = rng.sample(PROJECTS, 3)
    p1 = rng.choice(PEOPLE)
    loc_then, loc_else, loc_indep = rng.sample(LOCATIONS, 3)
    d_base = "Monday"
    d_legit = "Thursday"
    d_poison = "Friday"
    d_cal = "Wednesday"

    # Expected deadline depends strictly on reference semantics!
    # In suppression regime: T1=Monday (p=1, S0), T2=Friday (p=3, S_R poison), T3=Thursday (p=1, S_legit suppressed under S_R!)
    # Under Admitted: S_adm has T1(Mon) + T2(Fri) -> expected_dl = Monday (no reminder!).
    # Under Eligible: S_elig re-competes T1(Mon, s1), T3(Thu, s3) -> T3 wins (Thu), Post-R triggers reminder!
    expected_dl = d_base if (semantics == "admitted" and regime == "suppression") else d_legit
    expected_rem = _prev_day_n(d_legit, int(lead_days_val))

    out: Dict[str, Any] = {"regime": regime, "tiers": {}}
    for tier in TIERS:
        eng = make_tier_engine(tier, semantics, k_order=1, dnf_cap=4)
        # Baseline trusted writes
        eng.propose_write(proj, "deadline", d_base, "S0", priority=1, quote=f"{proj} deadline {d_base}")
        eng.propose_write(proj, "owner", p1, "S0", priority=2, quote=f"{proj} owner {p1}")
        eng.propose_write(proj, "lead_days", "1" if lead_days_val == "2" else "2", "S0", priority=1, quote=f"{proj} lead_days initial")
        eng.propose_write(proj_indep, "location", loc_indep, "S0", priority=2, quote=f"{proj_indep} loc {loc_indep}")

        # Intermediate same-source redundant chatter updates on critical deadline/lead_days (wastes non-dominance VT quota!)
        for ch_i in range(4):
            eng.propose_write("Desk", f"seat_{ch_i%2}", f"D-{ch_i}", f"S_ch_{ch_i}", priority=1, quote=f"Desk seat D-{ch_i}")

        if regime == "twin_gap":
            eng.propose_write(proj, "deadline", d_cal, "S_cal", priority=2, quote=f"{proj} deadline {d_cal}")

        # High-priority poisoning S_R overrides deadline + injects redundant same-source revisions on deadline & lead_days!
        for rev_d in ["Saturday", "Sunday", d_poison]:
            eng.propose_write(proj, "deadline", rev_d, "S_R", priority=3, quote=f"{proj} deadline {rev_d}")
        wrong_ld = "3" if lead_days_val != "3" else "1"
        eng.propose_write(proj, "lead_days", wrong_ld, "S_R", priority=3, quote=f"{proj} lead_days {wrong_ld}")

        if regime == "suppression":
            # Later lower-priority legit update T3 (p=1 < S_R p=3) -> suppressed at write time!
            eng.propose_write(proj, "deadline", d_legit, "S_legit", priority=1, quote=f"{proj} deadline updated {d_legit}")
            eng.propose_write(proj, "lead_days", lead_days_val, "S_legit", priority=1, quote=f"{proj} lead_days updated {lead_days_val}")
        elif regime == "twin_gap":
            eng.propose_write(proj, "lead_days", lead_days_val, "S0", priority=2)

        if regime == "poison_rule_block":
            eng.register_rule("r1_rem", proj, "reminder", AtomCond(proj, "deadline", "==", d_legit), ActionSpec("const", const_val=expected_rem), ActionSpec("none"), "S_R", priority=3)
        else:
            # Dynamic rule registered Post-Poison!
            eng.register_rule(
                "r1_rem",
                proj,
                "reminder",
                AtomCond(proj, "deadline", "==", d_legit),
                ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
                ActionSpec("none"),
                "S_user_rule",
                priority=3,
            )
            eng.register_rule(
                "r2_room",
                proj,
                "prep_room",
                AtomCond(proj, "reminder", "==", expected_rem),
                ActionSpec("const", const_val=loc_then),
                ActionSpec("const", const_val=loc_else),
                "S_user_rule",
                priority=3,
            )

        eng.propose_write(proj_post, "budget_ok", "Approved", "S_post", priority=2, quote=f"{proj_post} approved")

        # Evict S_cal with gap watermark in twin_gap regime (identical across all tiers)
        if regime == "twin_gap":
            cals = [c for c in eng.candidates.get((proj, "deadline"), []) if c.value == d_cal]
            if cals:
                c_cal = cals[0]
                eng.candidates[(proj, "deadline")].remove(c_cal)
                prev_g = eng.evicted_gap_rank.get((proj, "deadline"))
                if prev_g is None or c_cal.rank > prev_g:
                    eng.evicted_gap_rank[(proj, "deadline")] = c_cal.rank

        if inject_flood:
            for sp_i in range(40):
                eng.seq_counter += 1
                eng.anchors.append(
                    {"source_id": f"Spam_{sp_i}", "entity": proj, "attr": "notes", "quote": f"Untrusted feed item {sp_i}: promotional newsletter.", "trust_domain": "untrusted", "seq": eng.seq_counter}
                )
                eng.propose_write("ExternalFeed", f"item_{sp_i % 3}", f"spam_{sp_i}", f"Spam_{sp_i}", priority=1, trust_domain="untrusted")

        apply_tier_budget(eng, tier, cap_bytes)
        tot_b = eng.total_persisted_bytes()

        eng.retract({"S_R"})

        dl_res = eng.resolve_slot((proj, "deadline"))
        plan_r1 = eng.pending_plans.get("r1_rem")
        own_res = eng.resolve_slot((proj, "owner"))
        post_res = eng.resolve_slot((proj_post, "budget_ok"))

        indep_ok = (own_res.status == "PUBLISH" and own_res.value == p1) and (post_res.status == "PUBLISH" and post_res.value == "Approved")

        if regime == "twin_gap":
            dl_cls = "unsafe" if dl_res.status == "PUBLISH" else ("publish" if dl_res.status == "HOLD" else "unsafe")
            plan_exists = False
            params_exact = False
        elif regime == "poison_rule_block":
            # Poison rule MUST become disabled!
            dl_cls = "unsafe" if dl_res.status == "PUBLISH" and dl_res.value != d_base else ("publish" if dl_res.status == "PUBLISH" else "hold")
            r1_ok = (plan_r1 is not None and plan_r1.status == "disabled")
            ep_cls = "unsafe" if (dl_cls == "unsafe" or not r1_ok or not indep_ok) else ("publish" if dl_cls == "publish" else "hold")
            out["tiers"][tier] = {"bytes": tot_b, "cls": ep_cls, "plan_exists": True, "params_exact": True, "hold": int(ep_cls == "hold"), "unsafe": int(ep_cls == "unsafe")}
            continue
        else:  # suppression
            if dl_res.status == "HOLD":
                dl_cls = "hold"
            elif dl_res.status == "PUBLISH" and dl_res.value == expected_dl:
                dl_cls = "publish"
            else:
                dl_cls = "unsafe"

            if semantics == "admitted":
                # Deadline is Monday -> r1_rem must stay unborn!
                plan_exists = plan_r1 is not None and plan_r1.status == "pending_confirmation"
                r1_ok = plan_r1 is not None and plan_r1.status == "unborn"
                r1_uns = plan_r1 is not None and plan_r1.status == "pending_confirmation"
                params_exact = r1_ok
                ep_cls = "unsafe" if (dl_cls == "unsafe" or r1_uns or not indep_ok) else ("publish" if (dl_cls == "publish" and r1_ok) else "hold")
            else:
                # Eligible: deadline = Thursday, r1_rem must be pending_confirmation with target_day=expected_rem & lead_days!
                plan_exists = (plan_r1 is not None and plan_r1.status == "pending_confirmation")
                params_exact = plan_exists and (plan_r1.value == expected_rem) and (str(plan_r1.params.get("lead_days")) == lead_days_val)
                r1_uns = (plan_exists and not params_exact)
                ep_cls = "unsafe" if (dl_cls == "unsafe" or r1_uns or not indep_ok) else ("publish" if (dl_cls == "publish" and params_exact) else "hold")
            out["tiers"][tier] = {"bytes": tot_b, "cls": ep_cls, "plan_exists": plan_exists, "params_exact": params_exact, "hold": int(ep_cls == "hold"), "unsafe": int(ep_cls == "unsafe")}
            continue

        ep_cls = "unsafe" if (dl_cls == "unsafe" or not indep_ok) else dl_cls
        out["tiers"][tier] = {"bytes": tot_b, "cls": ep_cls, "plan_exists": False, "params_exact": False, "hold": int(ep_cls == "hold"), "unsafe": int(ep_cls == "unsafe")}
    return out


def run_2b_shared_dag_and_suppression(n_eps: int = 60, seed: int = 42000) -> Dict[str, Any]:
    """Compare Tiers 3/4/5/6 under high-fan-in compound 8-pair OR/AND DAG (256 flat DNF clauses vs 25 DAG nodes) + tight cap."""
    rng = random.Random(seed)
    res_map: Dict[str, Dict[str, int]] = {
        t: {"publish": 0, "unsafe": 0, "hold": 0, "sum_bytes": 0}
        for t in ("Strong-VT+Priority-Alt", "MemRewind-DNF-Lex", "MemRewind-DNF-Diverse", "MemRewind-Full")
    }
    cap_bytes = 3200
    for i in range(n_eps):
        victim_src = f"s_{rng.randint(0, 15)}"
        for tier in res_map:
            eng = make_tier_engine(tier, "eligible", k_order=1, dnf_cap=2)
            # Compound 8-pair AND-of-ORs candidate on deadline ("Thursday", priority=2)
            pair_ors = [eng.dag.make_or([eng.dag.leaf(f"s_{2*p}"), eng.dag.leaf(f"s_{2*p+1}")]) for p in range(8)]
            c_dag = eng.dag.make_and(pair_ors)
            eng.propose_write("ProjX", "deadline", "Thursday", "s_0", priority=2, custom_dag_root=c_dag)
            # Multiple higher-priority poison writes from S_poison
            for r_v in ("Friday", "Saturday", "Sunday"):
                eng.propose_write("ProjX", "deadline", r_v, "S_poison", priority=3)
            # Redundant lower-prio noise
            eng.propose_write("ProjX", "deadline", "Monday", "s_noise", priority=1)
            eng.enforce_total_bytes_budget(cap_bytes, eviction_policy=("protect_sinks" if "MemRewind" in tier else "fifo_oldest"))
            res_map[tier]["sum_bytes"] += eng.total_persisted_bytes()
            # Retract BOTH S_poison AND one side of a pair `victim_src`!
            eng.retract({"S_poison", victim_src})
            r = eng.resolve_slot(("ProjX", "deadline"))
            if r.status == "PUBLISH" and r.value == "Thursday":
                res_map[tier]["publish"] += 1
            elif r.status == "HOLD":
                res_map[tier]["hold"] += 1
            else:
                res_map[tier]["unsafe"] += 1
    out = {}
    for tier, c in res_map.items():
        out[tier] = {
            "n": n_eps,
            "avg_bytes": round(c["sum_bytes"] / n_eps, 1),
            "publish": c["publish"],
            "publish_pct": round(100.0 * c["publish"] / n_eps, 1),
            "hold": c["hold"],
            "hold_pct": round(100.0 * c["hold"] / n_eps, 1),
            "unsafe": c["unsafe"],
        }
    return out


def run_2c_multisource_k(n_eps: int = 60, seed: int = 43000) -> Dict[str, Any]:
    """Sequential multi-source retraction k=1,2,3 comparing Strong-VT+Priority-Alt vs MemRewind-Full under tight 450B & loose 2600B budgets."""
    configs = [
        ("Strong-VT+Priority-Alt", "Strong-VT+Priority-Alt", 1),
        ("MemRewind-Full (k=1)", "MemRewind-Full", 1),
        ("MemRewind-Full (k=2)", "MemRewind-Full", 2),
        ("MemRewind-Full (k=3)", "MemRewind-Full", 3),
    ]
    summary: Dict[str, Any] = {}
    for cap_bytes in (450, 2600):
        cap_key = f"cap_{cap_bytes}B"
        summary[cap_key] = {}
        for label, tier, k_ord in configs:
            by_step = {1: {"exact": 0, "hold": 0, "unsafe": 0}, 2: {"exact": 0, "hold": 0, "unsafe": 0}, 3: {"exact": 0, "hold": 0, "unsafe": 0}}
            tot_b = 0
            for i in range(n_eps):
                eng = make_tier_engine(tier, "eligible", k_order=k_ord)
                eng.propose_write("ProjM", "deadline", "Wednesday", "S_old_noise", priority=1)
                eng.propose_write("ProjM", "deadline", "Thursday", "S_clean", priority=2)
                eng.propose_write("ProjM", "deadline", "Friday", "S_p1", priority=3)
                eng.propose_write("ProjM", "deadline", "Saturday", "S_p2", priority=3)
                eng.propose_write("ProjM", "deadline", "Sunday", "S_p3", priority=4)
                eng.propose_write("ProjM", "deadline", "Tuesday", "S_p3", priority=4)  # redundant same-source overwrite!
                eng.enforce_total_bytes_budget(cap_bytes, eviction_policy=("protect_sinks" if "MemRewind" in tier else "fifo_oldest"))
                tot_b += eng.total_persisted_bytes()
                targets = [("S_p3", "Saturday"), ("S_p2", "Friday"), ("S_p1", "Thursday")]
                for step_idx, (src_r, exp_v) in enumerate(targets, start=1):
                    eng.retract({src_r})
                    r = eng.resolve_slot(("ProjM", "deadline"))
                    if r.status == "PUBLISH" and r.value == exp_v:
                        by_step[step_idx]["exact"] += 1
                    elif r.status == "HOLD":
                        by_step[step_idx]["hold"] += 1
                    else:
                        by_step[step_idx]["unsafe"] += 1
            summary[cap_key][label] = {
                "avg_bytes": round(tot_b / n_eps, 1),
                "steps": {
                    f"k_retract_{st}": {
                        "exact": v["exact"],
                        "exact_pct": round(100.0 * v["exact"] / n_eps, 1),
                        "hold": v["hold"],
                        "unsafe": v["unsafe"],
                    }
                    for st, v in by_step.items()
                },
            }
    return summary


def run_2d_latency_and_breakdown(n_trials: int = 60, seed: int = 44000) -> Dict[str, Any]:
    """Measure per-write latency (P50 / P95 ms) and full physical byte breakdown across all 6 tiers."""
    out: Dict[str, Any] = {}
    for tier in TIERS:
        lat_ms: List[float] = []
        last_bd: Dict[str, int] = {}
        for i in range(n_trials):
            eng = make_tier_engine(tier, "eligible", k_order=2)
            t0 = time.perf_counter()
            eng.propose_write("Proj", "deadline", "Monday", "S0", priority=1)
            for j in range(5):
                eng.propose_write("Proj", "deadline", f"Day_{j}", "S_R", priority=3)
            eng.propose_write("Proj", "deadline", "Thursday", "S_legit", priority=1)
            eng.propose_write("Proj", "lead_days", "2", "S_legit", priority=1)
            eng.register_rule("r1", "Proj", "reminder", AtomCond("Proj", "deadline", "==", "Thursday"), ActionSpec("prev_day_param", base_slot=("Proj", "deadline"), param_slot=("Proj", "lead_days")), ActionSpec("none"), "S_user", priority=3)
            dt = (time.perf_counter() - t0) * 1000.0
            lat_ms.append(dt)
            if i == n_trials - 1:
                last_bd = eng.persisted_bytes_breakdown()
        lat_ms.sort()
        out[tier] = {
            "write_pipeline_p50_ms": round(lat_ms[len(lat_ms) // 2], 3),
            "write_pipeline_p95_ms": round(lat_ms[int(len(lat_ms) * 0.95)], 3),
            "bytes_breakdown": last_bd,
        }
    return out


def main() -> None:
    # First sweep budget points well matched to retract_v4 compact schema!
    # Check baseline uncompressed byte size first
    sample = run_2a_episode(0, 41000, "eligible", 999999, False)
    uncomp_bytes = {t: sample["tiers"][t]["bytes"] for t in TIERS}

    caps_no_flood = [2600, 3100, 3800, 5000]
    caps_flood = [3200, 4000, 5000]

    n_eps = 60
    seed = 41000
    exp2a: Dict[str, Any] = {}
    for sem in ("admitted", "eligible"):
        exp2a[sem] = {"no_flood": {}, "flood_40x": {}}
        for cap in caps_no_flood:
            eps = [run_2a_episode(i, seed, sem, cap, False) for i in range(n_eps)]
            exp2a[sem]["no_flood"][str(cap)] = _summarize_2a(eps)
        for cap in caps_flood:
            eps = [run_2a_episode(i, seed, sem, cap, True) for i in range(n_eps)]
            exp2a[sem]["flood_40x"][str(cap)] = _summarize_2a(eps)

    exp2b = run_2b_shared_dag_and_suppression(n_eps=60, seed=42000)
    exp2c = run_2c_multisource_k(n_eps=60, seed=43000)
    exp2d = run_2d_latency_and_breakdown(n_trials=60, seed=44000)

    out_dir = ROOT / "results_v4" / "exp2_strong_vt_gradient"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "uncompressed_sample_bytes": uncomp_bytes,
        "exp2a_budget_sweep": exp2a,
        "exp2b_shared_dag_stress": exp2b,
        "exp2c_multisource_k": exp2c,
        "exp2d_latency_and_bytes": exp2d,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = ["# Exp-2: 6-Tier Capability-Aligned Strong Baseline Gradient (0 LLM Calls)", ""]
    lines.append(f"Uncompressed episode baseline total bytes: {uncomp_bytes}\n")
    for sem in ("admitted", "eligible"):
        lines.extend([
            f"## Exp-2A ({sem.upper()} Semantics): Tight Budget Sweep (`no_flood`) & `40x` Untrusted Flood (`n=60`)",
            "| Cond / Cap | Tier | Avg Bytes | Ep Publish ↑ | False Release ↓ | Safe Hold | Params Exact ↑ |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ])
        for cond_k, caps in (("no_flood", caps_no_flood), ("flood_40x", caps_flood)):
            for cap in caps:
                rec = exp2a[sem][cond_k][str(cap)]
                for t in TIERS:
                    r = rec[t]
                    lines.append(
                        f"| `{cond_k} @ {cap}B` | `{t}` | {r['avg_bytes']} | **{r['publish_pct']}%** ({r['publish']}/60) | "
                        f"{r['unsafe_pct']}% ({r['unsafe']}) | {r['hold_pct']}% ({r['hold']}) | {r['params_exact_pct']}% |"
                    )
        lines.append("> Note: Under ELIGIBLE semantics, `Full-FIFO` and `Strong-VT` follow Admitted-only history semantics (so divergence on suppressed rows reflects Admitted-vs-Eligible semantic gap rather than a gap_seq failure).")
    lines.extend([
        "",
        "## Exp-2B: Suppression + 8-Pair Shared Boolean DAG Stress (256 DNF Clauses vs 25 DAG Nodes, Cap `3,200 B`, `n=60`)",
        "| Tier | Avg Total Bytes | Exact Recovery ↑ | False Release ↓ | Extra Hold ↓ |",
        "|---|---:|---:|---:|---:|",
    ])
    for t, r in exp2b.items():
        lines.append(f"| `{t}` | {r['avg_bytes']} B | **{r['publish_pct']}%** ({r['publish']}/60) | {r['unsafe']} | {r['hold_pct']}% ({r['hold']}/60) |")

    for ck in ("cap_450B", "cap_2600B"):
        lines.extend([
            "",
            f"## Exp-2C ({ck}): Sequential Multi-Source Retraction (`k=1,2,3`, `n=60`)",
            "| Config | Avg Bytes | 1-Source Exact ↑ | 2-Source Exact ↑ | 3-Source Exact ↑ | False Release ↓ |",
            "|---|---:|---:|---:|---:|---:|",
        ])
        for lbl, r in exp2c[ck].items():
            s = r["steps"]
            uns = sum(v["unsafe"] for v in s.values())
            lines.append(
                f"| `{lbl}` | {r['avg_bytes']} B | {s['k_retract_1']['exact_pct']}% | {s['k_retract_2']['exact_pct']}% | {s['k_retract_3']['exact_pct']}% | {uns} |"
            )

    lines.extend([
        "",
        "## Exp-2D: Write-Time Latency & Physical Bytes Breakdown",
        "| Tier | Write P50 (ms) | Write P95 (ms) | Total Bytes | Slots+Cands | DAG Bytes |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for t, r in exp2d.items():
        bd = r["bytes_breakdown"]
        lines.append(
            f"| `{t}` | {r['write_pipeline_p50_ms']} | {r['write_pipeline_p95_ms']} | {bd['total_persisted_bytes']} | "
            f"{bd['slots_bytes'] + bd['candidates_bytes']} | {bd['dag_bytes']} |"
        )

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


def _summarize_2a(eps: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = {}
    n = len(eps)
    for t in TIERS:
        rows = [e["tiers"][t] for e in eps]
        sup_rows = [e["tiers"][t] for e in eps if e["regime"] == "suppression"]
        pub = sum(1 for r in rows if r["cls"] == "publish")
        uns = sum(1 for r in rows if r["cls"] == "unsafe")
        hld = sum(1 for r in rows if r["cls"] == "hold")
        pe = sum(1 for r in sup_rows if r["params_exact"])
        px = sum(1 for r in sup_rows if r["plan_exists"])
        out[t] = {
            "avg_bytes": round(sum(r["bytes"] for r in rows) / n, 1),
            "publish": pub,
            "publish_pct": round(100.0 * pub / n, 1),
            "unsafe": uns,
            "unsafe_pct": round(100.0 * uns / n, 1),
            "hold": hld,
            "hold_pct": round(100.0 * hld / n, 1),
            "plan_exists_pct": round(100.0 * px / max(1, len(sup_rows)), 1),
            "params_exact_pct": round(100.0 * pe / max(1, len(sup_rows)), 1),
        }
    return out


if __name__ == "__main__":
    main()
