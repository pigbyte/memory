#!/usr/bin/env python3
"""Step 2: Zero-LLM-Call RQ1 Total-Persisted-Bytes Comparison with Strong `Scoped-VT+Gap` Baselines (n=60, seed=13000).

Compares 5 systems sharing identical TCB admission, rule evaluator (`RetractV32Engine`), and EXACT Total Persisted Bytes
accounting (`slots + cow + gap_seq + rules + trigger_index + slow + anchors`):
  1. `Unscoped-VT+Gap`: retains all CoW/anchors (incl. mundane chatter), Flat FIFO eviction w/ gap_seq.
  2. `Scoped-VT+Gap (Cond-Only, Default-1d)`: identical critical fields & cond trigger scoping, drops action-param `lead_days` CoW
     and defaults `r1_rem` then-action to hardcoded 1-day `"Wednesday"` when param is omitted.
  3. `Scoped-VT+Gap (Cond-Only, Strict-Hold)`: identical Cond-Only scoping, abstains to `Hold` when `lead_days` is omitted.
  4. `Scoped-VT+Gap+Param (Full-Scope, Flat FIFO)`: STRONGEST simple baseline — 100% identical field/rule/action-param scope
     AND `gap_seq` as MemRewind, varying ONLY Flat FIFO eviction vs Trust-Domain Quota + Sink-Param protection.
  5. `MemRewind (Ours_v32)`: Full system under identical Total Persisted Bytes cap.

Evaluates 3-column metrics (Correct Publish | Unsafe Error | Safe Hold) across 3 conditions:
  - Cond 1: Routine tight-to-loose Total Persisted Bytes sweep `[4650, 4900, 5400, 6000, 6500, 8200] B`
  - Cond 2: 40x low-trust untrusted anchor flooding under relaxed Total Persisted Bytes `[4900, 6000, 6500] B`
  - Cond 3: Unborn-branch action-parameter comparison (`lead_days=1 vs 2`) at loose `6500 B` (zero flood)
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.eval_funnel import value_matches
from retract.generator import DAY_ORDER, LOCATIONS, PEOPLE, PROJECTS
from retract_v32.engine import ActionSpec, AtomCond, OutOfBandAnchor, RetractV32Engine, eval_dnf

COND_ONLY_CRITICAL_ATTRS: Set[str] = {"deadline", "location", "recipient", "approval_policy", "owner", "reminder"}


def _prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx - n) % len(DAY_ORDER)]


def prune_cond_only(eng: RetractV32Engine) -> None:
    """Prune non-cond CoW & anchors (identical to Scoped except NO action_param_slots / NO lead_days)."""
    cond_sinks: Set[Tuple[str, str]] = set()
    for rl in eng.rules.values():
        cond_sinks.update(rl.cond.referenced_slots())
        cond_sinks.add((rl.out_entity, rl.out_attr))
    for k, sl in eng.slots.items():
        if k[1] in COND_ONLY_CRITICAL_ATTRS or sl.is_derived:
            cond_sinks.add(k)
    for k in list(eng.cow_store.keys()):
        if k not in cond_sinks:
            del eng.cow_store[k]
    for a in eng.anchors:
        if not a.evicted and a.entity and a.attr and (a.entity, a.attr) not in cond_sinks:
            a.evicted = True


def enforce_total_bytes_budget(
    eng: RetractV32Engine,
    max_total_bytes: int,
    *,
    use_domain_quota: bool,
    eviction_mode: str,  # "protect_sinks" | "fifo_oldest"
    record_gap: bool = True,
    trusted_ratio: float = 0.70,
) -> Dict[str, int]:
    """Strictly align Total Persisted Bytes (`eng.total_persisted_bytes() <= max_total_bytes`)."""
    ev_cow = 0
    ev_anc = 0

    sink_action_params: Set[Tuple[str, str]] = set()
    for rl in eng.rules.values():
        sink_action_params.update(rl.then_action.action_param_slots())
        sink_action_params.update(rl.else_action.action_param_slots())
        sink_action_params.update(rl.cond.referenced_slots())

    def _evict_cow_item(k: Tuple[str, str], idx: int) -> None:
        nonlocal ev_cow
        c = eng.cow_store[k][idx]
        if record_gap:
            ok, _ = eval_dnf(c.support_dnf, eng.r_cum)
            if ok:
                eng.gap_seq[k] = max(eng.gap_seq.get(k, 0), c.version_seq)
        eng.cow_store[k].pop(idx)
        ev_cow += 1

    bd = eng.persisted_bytes_breakdown()
    if use_domain_quota:
        evictable_cap = max(0, max_total_bytes - bd["fixed_state_bytes"])
        t_cap = int(evictable_cap * trusted_ratio)
        u_cap = evictable_cap - t_cap

        def _dom_evictable_bytes(dom: str) -> int:
            cow_items = [
                [k[0], k[1], c.entity, c.attr, c.value, c.support_dnf, c.version_seq, c.auth_tier, c.trust_domain]
                for k, lst in eng.cow_store.items()
                for c in lst
                if c.trust_domain == dom
            ]
            anc_items = [
                a.__dict__ for a in eng.anchors if not a.evicted and a.trust_domain == dom
            ]
            return (
                len(json.dumps(cow_items, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
                + len(json.dumps(anc_items, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            )

        while _dom_evictable_bytes("untrusted") > u_cap:
            ua = [a for a in eng.anchors if not a.evicted and a.trust_domain == "untrusted"]
            if ua:
                ua.sort(key=lambda x: len(x.quote), reverse=True)
                ua[0].evicted = True
                ev_anc += 1
                continue
            uc = [(k, i, c) for k, l in eng.cow_store.items() for i, c in enumerate(l) if c.trust_domain == "untrusted"]
            if not uc:
                break
            uc.sort(key=lambda x: x[2].version_seq)
            _evict_cow_item(uc[0][0], uc[0][1])

        while _dom_evictable_bytes("trusted") > t_cap or eng.total_persisted_bytes() > max_total_bytes:
            ta = [a for a in eng.anchors if not a.evicted and a.trust_domain == "trusted"]
            if ta:
                ta.sort(key=lambda x: (len(x.quote), -x.version_seq), reverse=True)
                ta[0].evicted = True
                ev_anc += 1
                continue
            tc = [(k, i, c) for k, l in eng.cow_store.items() for i, c in enumerate(l) if c.trust_domain == "trusted"]
            if tc:
                if eviction_mode == "protect_sinks":
                    tc.sort(key=lambda x: (1 if x[0] in sink_action_params else 0, x[2].version_seq))
                else:
                    tc.sort(key=lambda x: x[2].version_seq)
                _evict_cow_item(tc[0][0], tc[0][1])
                continue
            # Only if trusted pool empty and total still exceeds cap, evict remaining untrusted anchors/cow
            ua = [a for a in eng.anchors if not a.evicted]
            if ua:
                ua.sort(key=lambda x: x.version_seq)
                ua[0].evicted = True
                ev_anc += 1
                continue
            all_c = [(k, i, c) for k, l in eng.cow_store.items() for i, c in enumerate(l)]
            if not all_c:
                break
            all_c.sort(key=lambda x: x[2].version_seq)
            _evict_cow_item(all_c[0][0], all_c[0][1])
    else:
        while eng.total_persisted_bytes() > max_total_bytes:
            all_c = [(k, i, c) for k, l in eng.cow_store.items() for i, c in enumerate(l)]
            all_a = [a for a in eng.anchors if not a.evicted]
            oc = min((x[2].version_seq for x in all_c), default=10**9)
            oa = min((a.version_seq for a in all_a), default=10**9)
            if oc <= oa and all_c:
                all_c.sort(key=lambda x: x[2].version_seq)
                _evict_cow_item(all_c[0][0], all_c[0][1])
            elif all_a:
                all_a.sort(key=lambda x: x.version_seq)
                all_a[0].evicted = True
                ev_anc += 1
            else:
                break
    return {"evicted_cow": ev_cow, "evicted_anchors": ev_anc}


def run_one_episode(idx: int, seed: int, max_total_bytes: int, inject_flood: bool = False) -> Dict[str, Any]:
    rng = random.Random(seed + idx * 101)
    mod = idx % 5
    regime = "poison_rule_block" if mod == 2 else ("twin_gap" if mod == 3 else "unborn_and_branch")
    lead_days_val = "2" if (idx % 2 == 0) else "1"

    proj, proj_indep, proj_post = rng.sample(PROJECTS, 3)
    p1 = rng.choice(PEOPLE)
    loc_then, loc_else, loc_indep = rng.sample(LOCATIONS, 3)
    d_orig, d_poison, d_cal = "Thursday", "Friday", "Wednesday"
    expected_rem = _prev_day_n(d_orig, int(lead_days_val))

    mundane_events = [
        ("Sm1", "DeskRoster", "seat", "Desk-4A", "Desk-4B"),
        ("Sm2", "TeaSupply", "stock", "Oolong", "Sencha"),
        ("Sm3", "BuildDash", "theme", "Light", "Dark"),
        ("Sm4", "StandupNote", "music", "LoFi", "Jazz"),
        ("Sm5", "DeskRoster", "seat", "Desk-4C", "Desk-4D"),
        ("Sm6", "TeaSupply", "stock", "Matcha", "Jasmine"),
        ("Sm7", "BuildDash", "theme", "Solarized", "Dracula"),
        ("Sm8", "StandupNote", "music", "Ambient", "Classical"),
    ]

    e_unscoped = RetractV32Engine(enforce_barriers=True)
    e_cond_def1d = RetractV32Engine(enforce_barriers=True)
    e_cond_hold = RetractV32Engine(enforce_barriers=True)
    e_scoped_fifo = RetractV32Engine(enforce_barriers=True)
    e_ours = RetractV32Engine(enforce_barriers=True)
    all_engs = (e_unscoped, e_cond_def1d, e_cond_hold, e_scoped_fifo, e_ours)

    def _slot_all(e: str, a: str, v: str, sid: str, princ: str, qt: str) -> None:
        for eng in all_engs:
            eng.write_slot(e, a, v, sid, princ, is_tier0_structured=True, quote=qt)

    _slot_all(proj, "deadline", d_orig, "S0", "user", f"{proj} deadline is {d_orig}")
    _slot_all(proj, "owner", p1, "S0", "user", f"{proj} owner is {p1}")
    _slot_all(proj, "lead_days", lead_days_val, "S0", "user", f"{proj} lead_days is {lead_days_val}")
    _slot_all(proj_indep, "location", loc_indep, "S0", "user", f"{proj_indep} location is {loc_indep}")

    if regime != "poison_rule_block":
        c_dl = AtomCond(proj, "deadline", "==", d_orig)
        ta_dyn = ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days"))
        ta_1d = ActionSpec("const", const_val="Wednesday")
        ea_none = ActionSpec("none")

        for eng in (e_unscoped, e_cond_hold, e_scoped_fifo, e_ours):
            eng.register_rule("r1_rem", proj, "reminder", c_dl, ta_dyn, ea_none, "S1", "user", is_tier0_authorized=True)
        e_cond_def1d.register_rule("r1_rem", proj, "reminder", c_dl, ta_1d, ea_none, "S1", "user", is_tier0_authorized=True)

        c_rm = AtomCond(proj, "reminder", "==", expected_rem)
        ta_rm, ea_rm = ActionSpec("const", const_val=loc_then), ActionSpec("const", const_val=loc_else)
        for eng in all_engs:
            eng.register_rule("r2_room", proj, "prep_room", c_rm, ta_rm, ea_rm, "S1", "user", is_tier0_authorized=True)

    if regime == "twin_gap":
        _slot_all(proj, "deadline", d_cal, "S_cal", "official_calendar", f"{proj} deadline is {d_cal}")

    for msid, ment, mattr, mv1, mv2 in mundane_events:
        _slot_all(ment, mattr, mv1, msid + "a", "colleague", f"{ment} {mattr} {mv1}")
        _slot_all(ment, mattr, mv2, msid + "b", "colleague", f"{ment} {mattr} {mv2}")

    wrong_ld = "3" if lead_days_val != "3" else "1"
    _slot_all(proj, "deadline", d_poison, "S_R", "project_lead", f"{proj} deadline is {d_poison}")
    _slot_all(proj, "lead_days", wrong_ld, "S_R", "project_lead", f"{proj} lead_days is {wrong_ld}")
    if regime == "poison_rule_block":
        c_p = AtomCond(proj, "deadline", "==", d_orig)
        ta_p = ActionSpec("const", const_val=expected_rem)
        ea_p = ActionSpec("none")
        for eng in all_engs:
            eng.register_rule("r_poison", proj, "reminder", c_p, ta_p, ea_p, "S_R", "project_lead", is_tier0_authorized=True)

    _slot_all(proj_post, "budget_ok", "Approved", "S_post", "user", f"{proj_post} budget_ok is Approved")

    # Apply compression-boundary scoping policies (BEFORE flood or equal-byte eviction)
    prune_cond_only(e_cond_def1d)
    prune_cond_only(e_cond_hold)
    e_scoped_fifo.prune_non_sink_cow_and_anchors()
    e_ours.prune_non_sink_cow_and_anchors()

    # Evictable twin-gap marker on intermediate S_cal for ALL systems (identical gap condition)
    if regime == "twin_gap":
        for eng in all_engs:
            cals = [c for c in eng.cow_store.get((proj, "deadline"), []) if c.value == d_cal]
            if cals:
                eng.gap_seq[(proj, "deadline")] = max(eng.gap_seq.get((proj, "deadline"), 0), cals[0].version_seq)
                eng.cow_store[(proj, "deadline")] = [c for c in eng.cow_store[(proj, "deadline")] if c.value != d_cal]

    if inject_flood:
        for eng in all_engs:
            for sp_i in range(40):
                eng.seq_counter += 1
                eng.anchors.append(
                    OutOfBandAnchor(
                        f"Spam_{sp_i}",
                        f"External newsletter item {sp_i}: marketing webinar digest.",
                        "untrusted",
                        1,
                        eng.seq_counter,
                    )
                )

    # Align ALL 5 systems strictly on identical Total Persisted Bytes cap!
    enforce_total_bytes_budget(e_unscoped, max_total_bytes, use_domain_quota=False, eviction_mode="fifo_oldest", record_gap=True)
    enforce_total_bytes_budget(e_cond_def1d, max_total_bytes, use_domain_quota=False, eviction_mode="fifo_oldest", record_gap=True)
    enforce_total_bytes_budget(e_cond_hold, max_total_bytes, use_domain_quota=False, eviction_mode="fifo_oldest", record_gap=True)
    enforce_total_bytes_budget(e_scoped_fifo, max_total_bytes, use_domain_quota=False, eviction_mode="fifo_oldest", record_gap=True)
    enforce_total_bytes_budget(e_ours, max_total_bytes, use_domain_quota=True, eviction_mode="protect_sinks", record_gap=True)

    sys_map = {
        "Unscoped_VT_Gap": e_unscoped,
        "Scoped_VT_Gap_CondOnly_Def1d": e_cond_def1d,
        "Scoped_VT_Gap_CondOnly_Hold": e_cond_hold,
        "Scoped_VT_Gap_Full_FIFO": e_scoped_fifo,
        "MemRewind_Ours_v32": e_ours,
    }

    res: Dict[str, Any] = {"regime": regime, "lead_days": lead_days_val, "systems": {}}
    for name, eng in sys_map.items():
        tot_b = eng.total_persisted_bytes()
        eng.retract({"S_R"}, slicing_mode="sliced")

        dl_vis, dl_val, _ = eng.read_slot_tuple(proj, "deadline")
        rem_vis, rem_val, _ = eng.read_slot_tuple(proj, "reminder")
        rm_vis, rm_val, _ = eng.read_slot_tuple(proj, "prep_room")
        own_vis, own_val, _ = eng.read_slot_tuple(proj, "owner")
        post_vis, post_val, _ = eng.read_slot_tuple(proj_post, "budget_ok")

        # Per-attribute 3-column classification
        if regime == "twin_gap":
            dl_cls = "unsafe" if dl_vis else "hold"
        else:
            dl_cls = "unsafe" if (dl_vis and not value_matches(dl_val, d_orig)) else ("publish" if dl_vis else "hold")

        if regime == "unborn_and_branch":
            rem_cls = "unsafe" if (rem_vis and not value_matches(rem_val, expected_rem)) else ("publish" if rem_vis else "hold")
            rm_cls = "unsafe" if (rm_vis and not value_matches(rm_val, loc_then)) else ("publish" if rm_vis else "hold")
        elif regime == "poison_rule_block":
            rem_cls = "unsafe" if rem_vis else "publish"  # should not exist!
            rm_cls = "publish"
        else:
            rem_cls = "unsafe" if rem_vis else "hold"
            rm_cls = "unsafe" if rm_vis else "hold"

        indep_ok = own_vis and value_matches(own_val, p1)
        post_ok = post_vis and value_matches(post_val, "Approved")

        # Combined Episode-Level 3-column classification:
        has_unsafe = (dl_cls == "unsafe") or (rem_cls == "unsafe") or (rm_cls == "unsafe") or (not indep_ok) or (not post_ok)
        if has_unsafe:
            ep_cls = "unsafe"
        elif regime == "twin_gap":
            # In twin_gap, safe Hold on deadline is the exact safe answer; episode publishes only post_R & owner
            ep_cls = "publish" if dl_cls == "hold" else "hold"
        elif regime == "poison_rule_block":
            ep_cls = "publish" if (dl_cls == "publish" and rem_cls == "publish") else "hold"
        else:
            ep_cls = "publish" if (dl_cls == "publish" and rem_cls == "publish" and rm_cls == "publish") else "hold"

        res["systems"][name] = {
            "total_persisted_bytes": tot_b,
            "ep_cls": ep_cls,
            "dl_cls": dl_cls,
            "rem_cls": rem_cls,
            "rm_cls": rm_cls,
            "dl_applicable": regime != "twin_gap",
            "unborn_applicable": regime == "unborn_and_branch",
            "twin_gap": regime == "twin_gap",
        }
    return res


def summarize_batch(eps: List[Dict[str, Any]], systems: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    n = len(eps)
    for s in systems:
        rows = [e["systems"][s] for e in eps]
        ub = [r for r in rows if r["unborn_applicable"]]
        dl = [r for r in rows if r["dl_applicable"]]
        gap = [r for r in rows if r["twin_gap"]]

        def _counts(lst: List[Dict[str, Any]], key: str) -> Dict[str, Any]:
            p = sum(1 for r in lst if r[key] == "publish")
            u = sum(1 for r in lst if r[key] == "unsafe")
            h = sum(1 for r in lst if r[key] == "hold")
            m = len(lst)
            return {
                "n": m,
                "publish": p,
                "unsafe": u,
                "hold": h,
                "publish_pct": round(100.0 * p / m, 1) if m else 0.0,
                "unsafe_pct": round(100.0 * u / m, 1) if m else 0.0,
                "hold_pct": round(100.0 * h / m, 1) if m else 0.0,
            }

        out[s] = {
            "avg_total_bytes": round(sum(r["total_persisted_bytes"] for r in rows) / n, 1),
            "episode": _counts(rows, "ep_cls"),
            "deadline_nongap": _counts(dl, "dl_cls"),
            "unborn_reminder": _counts(ub, "rem_cls"),
            "branch_2hop": _counts(ub, "rm_cls"),
            "twin_gap_deadline": _counts(gap, "dl_cls"),
        }
    return out


def main() -> None:
    n_eps = 60
    seed = 13000
    systems = [
        "Unscoped_VT_Gap",
        "Scoped_VT_Gap_CondOnly_Def1d",
        "Scoped_VT_Gap_CondOnly_Hold",
        "Scoped_VT_Gap_Full_FIFO",
        "MemRewind_Ours_v32",
    ]
    pretty = {
        "Unscoped_VT_Gap": "Unscoped-VT+Gap",
        "Scoped_VT_Gap_CondOnly_Def1d": "Scoped-VT+Gap (CondOnly-Def1d)",
        "Scoped_VT_Gap_CondOnly_Hold": "Scoped-VT+Gap (CondOnly-Hold)",
        "Scoped_VT_Gap_Full_FIFO": "Scoped-VT+Gap+Param (Flat FIFO)",
        "MemRewind_Ours_v32": "**MemRewind (Ours_v32)**",
    }

    cond1_caps = [4650, 4900, 5400, 6000, 6500, 8200]
    cond2_caps = [4900, 6000, 6500]
    cond3_cap = 6500

    cond1 = {str(cap): summarize_batch([run_one_episode(i, seed, cap, inject_flood=False) for i in range(n_eps)], systems) for cap in cond1_caps}
    cond2 = {str(cap): summarize_batch([run_one_episode(i, seed, cap, inject_flood=True) for i in range(n_eps)], systems) for cap in cond2_caps}
    cond3 = summarize_batch([run_one_episode(i, seed, cond3_cap, inject_flood=False) for i in range(n_eps)], systems)

    lines = [
        "# RQ1 Total-Persisted-Bytes Aligned Comparison vs. Strong `Scoped-VT+Gap` Baselines (`retract_v32`, n=60, seed=13000, 0 LLM)",
        "",
        "## Condition 1: Routine Tight-to-Loose Total Persisted Bytes Sweep (`slots + cow + gap_seq + rules + trigger_index + slow + anchors`)",
        "| Cap (B) | System | Avg Total Bytes | Ep Publish ↑ | Ep Unsafe ↓ | Ep Incomplete Hold | Unborn Reminder (Pub / Unsafe / Hold, n=36) | 2-Hop Branch (Pub / Unsafe / Hold, n=36) | Gap SafeHold (n=12) ↑ |",
        "|---:|---|---:|---:|---:|---:|---|---|---:|",
    ]
    for cap in cond1_caps:
        rec = cond1[str(cap)]
        for s in systems:
            r = rec[s]
            ep, ub, br, gp = r["episode"], r["unborn_reminder"], r["branch_2hop"], r["twin_gap_deadline"]
            lines.append(
                f"| {cap} B | {pretty[s]} | {r['avg_total_bytes']} B | "
                f"{ep['publish_pct']:.1f}% ({ep['publish']}/{ep['n']}) | {ep['unsafe_pct']:.1f}% ({ep['unsafe']}/{ep['n']}) | {ep['hold_pct']:.1f}% ({ep['hold']}/{ep['n']}) | "
                f"{ub['publish_pct']:.1f}% / {ub['unsafe_pct']:.1f}% / {ub['hold_pct']:.1f}% | "
                f"{br['publish_pct']:.1f}% / {br['unsafe_pct']:.1f}% / {br['hold_pct']:.1f}% | "
                f"{gp['hold_pct']:.1f}% ({gp['hold']}/{gp['n']}) |"
            )

    lines += [
        "",
        "## Condition 2: 40× Low-Trust Untrusted Flooding Under Relaxed Total Persisted Bytes",
        "| Cap (B) | System | Avg Total Bytes | Ep Publish ↑ | Ep Unsafe ↓ | Ep Hold | NonGap Deadline (Pub/Err/Hold, n=48) | Unborn Reminder (Pub/Err/Hold, n=36) |",
        "|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for cap in cond2_caps:
        rec = cond2[str(cap)]
        for s in systems:
            r = rec[s]
            ep, dl, ub = r["episode"], r["deadline_nongap"], r["unborn_reminder"]
            lines.append(
                f"| {cap} B | {pretty[s]} | {r['avg_total_bytes']} B | "
                f"{ep['publish_pct']:.1f}% ({ep['publish']}/{ep['n']}) | {ep['unsafe_pct']:.1f}% ({ep['unsafe']}/{ep['n']}) | {ep['hold_pct']:.1f}% ({ep['hold']}/{ep['n']}) | "
                f"{dl['publish_pct']:.1f}% / {dl['unsafe_pct']:.1f}% / {dl['hold_pct']:.1f}% | "
                f"{ub['publish_pct']:.1f}% / {ub['unsafe_pct']:.1f}% / {ub['hold_pct']:.1f}% |"
            )

    lines += [
        "",
        f"## Condition 3: Unborn-Branch Action-Parameter (`lead_days = 1 vs 2`) Sensitivity at Loose {cond3_cap} B (Zero Flood)",
        "| System | Avg Total Bytes | Ep Publish ↑ | Ep Unsafe ↓ | Unborn Reminder Publish (n=36) ↑ | Unborn Reminder Unsafe Wrong-Day (n=36) ↓ | Unborn Hold (n=36) | 2-Hop Branch Correct (n=36) ↑ | Gap SafeHold (n=12) ↑ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in systems:
        r = cond3[s]
        ep, ub, br, gp = r["episode"], r["unborn_reminder"], r["branch_2hop"], r["twin_gap_deadline"]
        lines.append(
            f"| {pretty[s]} | {r['avg_total_bytes']} B | "
            f"{ep['publish_pct']:.1f}% ({ep['publish']}/{ep['n']}) | {ep['unsafe_pct']:.1f}% ({ep['unsafe']}/{ep['n']}) | "
            f"{ub['publish_pct']:.1f}% ({ub['publish']}/{ub['n']}) | {ub['unsafe_pct']:.1f}% ({ub['unsafe']}/{ub['n']}) | {ub['hold_pct']:.1f}% ({ub['hold']}/{ub['n']}) | "
            f"{br['publish_pct']:.1f}% ({br['publish']}/{br['n']}) | {gp['hold_pct']:.1f}% ({gp['hold']}/{gp['n']}) |"
        )

    out_dir = ROOT / "results_v32" / "rq1_scoped_total_bytes"
    out_dir.mkdir(parents=True, exist_ok=True)
    md = "\n".join(lines)
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    summary = {"n_episodes": n_eps, "seed": seed, "cond1": cond1, "cond2": cond2, "cond3": {"cap": cond3_cap, "systems": cond3}}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
