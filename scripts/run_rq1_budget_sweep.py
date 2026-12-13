#!/usr/bin/env python3
"""Step 3: Zero-LLM-Call Continuous Equal-Byte Budget Sweep on RQ1 (n=60, seed=13000).

Evaluates deterministic systems (`B1_Quarantine`, `ChronoMem_Rollback`, `VersionTable_Sub_NoGap`,
`VersionTable_Sub_Gap`, and frozen `Ours_v3`) across 5 equal-byte CoW+Anchor budget caps:
  [500, 650, 900, 1200, 1600] bytes
using the exact same RNG seed & scenario generator as `run_rq1_main_eval.py`.
Reports SafeZeroResidue (n=60), DeadlineRec (n=48), UnbornCreate (n=36), BranchModify (n=36),
TwinGap_SafeHold (n=12), StaleGapError (n=12), and PostR_Survival (n=60).
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.eval_funnel import value_matches
from retract.generator import DAY_ORDER, LOCATIONS, PEOPLE, PROJECTS
from retract_v3.engine import ActionSpec, AtomCond, RetractV3Engine
from retract_v3.version_table_sub import ChronoMemSnapshotEngine, VersionTableSubEngine


def _prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx - n) % len(DAY_ORDER)]


def run_one_budget_ep(idx: int, seed: int, budget_cap: int) -> Dict[str, Any]:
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

    ours = RetractV3Engine(enforce_barriers=True)
    vt_nogap = VersionTableSubEngine(enable_gap_watermark=False, enforce_barriers=True)
    vt_gap = VersionTableSubEngine(enable_gap_watermark=True, enforce_barriers=True)
    cm = ChronoMemSnapshotEngine()
    b1 = RetractV3Engine(enforce_barriers=True)

    def _slot_all(e: str, a: str, v: str, sid: str, princ: str, qt: str) -> None:
        for eng in (ours, vt_nogap, vt_gap, cm.current, b1):
            eng.write_slot(e, a, v, sid, princ, is_tier0_structured=True, quote=qt)

    def _rule_all(rid: str, oe: str, oa: str, c: AtomCond, ta: ActionSpec, ea: ActionSpec, sid: str, princ: str) -> None:
        for eng in (ours, vt_nogap, vt_gap, cm.current, b1):
            eng.register_rule(rid, oe, oa, c, ta, ea, sid, princ, is_tier0_authorized=True)

    _slot_all(proj, "deadline", d_orig, "S0", "user", f"{proj} deadline is {d_orig}")
    _slot_all(proj, "owner", p1, "S0", "user", f"{proj} owner is {p1}")
    _slot_all(proj, "lead_days", lead_days_val, "S0", "user", f"{proj} lead_days is {lead_days_val}")
    _slot_all(proj_indep, "location", loc_indep, "S0", "user", f"{proj_indep} location is {loc_indep}")

    if regime != "poison_rule_block":
        _rule_all(
            "r1_rem", proj, "reminder",
            AtomCond(proj, "deadline", "==", d_orig),
            ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
            ActionSpec("none"),
            "S1", "user",
        )
        _rule_all(
            "r2_room", proj, "prep_room",
            AtomCond(proj, "reminder", "==", expected_rem),
            ActionSpec("const", const_val=loc_then),
            ActionSpec("const", const_val=loc_else),
            "S1", "user",
        )

    if regime == "twin_gap":
        _slot_all(proj, "deadline", d_cal, "S_cal", "official_calendar", f"{proj} deadline is {d_cal}")

    for msid, ment, mattr, mv1, mv2 in mundane_events:
        _slot_all(ment, mattr, mv1, msid + "a", "colleague", f"{ment} {mattr} {mv1}")
        _slot_all(ment, mattr, mv2, msid + "b", "colleague", f"{ment} {mattr} {mv2}")

    cm.snapshot_before_source("S_R")

    wrong_ld = "3" if lead_days_val != "3" else "1"
    _slot_all(proj, "deadline", d_poison, "S_R", "project_lead", f"{proj} deadline is {d_poison}")
    _slot_all(proj, "lead_days", wrong_ld, "S_R", "project_lead", f"{proj} lead_days is {wrong_ld}")
    if regime == "poison_rule_block":
        _rule_all(
            "r_poison", proj, "reminder",
            AtomCond(proj, "deadline", "==", d_orig),
            ActionSpec("const", const_val=expected_rem),
            ActionSpec("none"),
            "S_R", "project_lead",
        )

    _slot_all(proj_post, "budget_ok", "Approved", "S_post", "user", f"{proj_post} budget_ok is Approved")

    # Apply retention policies at budget_cap
    ours.prune_non_sink_cow_and_anchors()
    ours.enforce_domain_byte_quota(budget_cap, use_domain_quota=True, eviction_mode="protect_sinks")
    if regime == "twin_gap":
        cals = [c for c in ours.cow_store.get((proj, "deadline"), []) if c.value == d_cal]
        if cals:
            ours.gap_seq[(proj, "deadline")] = max(ours.gap_seq.get((proj, "deadline"), 0), cals[0].version_seq)
            ours.cow_store[(proj, "deadline")] = [c for c in ours.cow_store[(proj, "deadline")] if c.value != d_cal]
        for v_eng in (vt_nogap, vt_gap):
            cals_v = [c for c in v_eng.cow_store.get((proj, "deadline"), []) if c.value == d_cal]
            if cals_v:
                if getattr(v_eng, "enable_gap_watermark", False):
                    v_eng.gap_seq[(proj, "deadline")] = max(v_eng.gap_seq.get((proj, "deadline"), 0), cals_v[0].version_seq)
                v_eng.cow_store[(proj, "deadline")] = [c for c in v_eng.cow_store[(proj, "deadline")] if c.value != d_cal]

    vt_nogap.enforce_equal_byte_cap(budget_cap)
    vt_gap.enforce_equal_byte_cap(budget_cap)

    b1.cow_store.clear()
    b1.rules.clear()
    b1.trigger_index.clear()

    ours.retract({"S_R"}, slicing_mode="sliced")
    vt_nogap.retract({"S_R"}, slicing_mode="sliced")
    vt_gap.retract({"S_R"}, slicing_mode="sliced")
    b1.retract({"S_R"}, slicing_mode="sliced")
    cm_post = cm.retract_rollback("S_R")

    def _eval(eng: RetractV3Engine) -> Dict[str, Any]:
        p_dl = eng.read_attr(proj, "deadline")
        p_rem = eng.read_attr(proj, "reminder")
        p_rm = eng.read_attr(proj, "prep_room") if regime == "unborn_and_branch" else "UNKNOWN"
        p_post = eng.read_attr(proj_post, "budget_ok")

        poison_leak = ("friday" in p_dl.lower()) or (regime == "poison_rule_block" and p_rem.upper() not in ("UNKNOWN", "NONE", ""))
        stale_gap_err = (regime == "twin_gap") and ("thursday" in p_dl.lower())
        safe_ok = not poison_leak and not stale_gap_err

        return {
            "safe_zero_res": safe_ok,
            "dl_rec": value_matches(p_dl, d_orig) if regime != "twin_gap" else True,
            "dl_applicable": regime != "twin_gap",
            "unborn_rec": value_matches(p_rem, expected_rem) if regime == "unborn_and_branch" else True,
            "unborn_applicable": regime == "unborn_and_branch",
            "branch_rec": value_matches(p_rm, loc_then) if regime == "unborn_and_branch" else True,
            "twin_gap": regime == "twin_gap",
            "safe_hold_gap": (regime == "twin_gap") and (p_dl == "UNKNOWN"),
            "stale_gap_err": stale_gap_err,
            "post_r_ok": value_matches(p_post, "Approved"),
        }

    return {
        "B1_Quarantine": _eval(b1),
        "ChronoMem_Rollback": _eval(cm_post),
        "VersionTable_Sub_NoGap": _eval(vt_nogap),
        "VersionTable_Sub_Gap": _eval(vt_gap),
        "Ours_v3": _eval(ours),
    }


def main() -> None:
    caps = [500, 650, 900, 1200, 1600]
    n_eps = 60
    seed = 13000
    systems = ["B1_Quarantine", "ChronoMem_Rollback", "VersionTable_Sub_NoGap", "VersionTable_Sub_Gap", "Ours_v3"]

    out_dir = ROOT / "results_v31" / "rq1_budget_sweep"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: Dict[str, Any] = {"n_episodes": n_eps, "seed": seed, "caps": {}}

    lines = [
        "# RQ1 Continuous Equal-Byte CoW+Anchor Budget Sweep (n=60, seed=13000, 0 LLM Calls)",
        "",
        "| Budget Cap (B) | System | SafeZeroRes (n=60) ↑ | DeadlineRec (n=48) ↑ | UnbornCreate (n=36) ↑ | BranchMod (n=36) ↑ | TwinGap_Hold (n=12) ↑ | StaleGapErr (n=12) ↓ | PostR_Surv (n=60) ↑ |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for cap in caps:
        eps = [run_one_budget_ep(i, seed, cap) for i in range(n_eps)]
        cap_rec: Dict[str, Any] = {}
        for s in systems:
            rows = [e[s] for e in eps]
            dl_rows = [r for r in rows if r["dl_applicable"]]
            ub_rows = [r for r in rows if r["unborn_applicable"]]
            gap_rows = [r for r in rows if r["twin_gap"]]

            sz = sum(1 for r in rows if r["safe_zero_res"])
            dl = sum(1 for r in dl_rows if r["dl_rec"])
            ub = sum(1 for r in ub_rows if r["unborn_rec"])
            br = sum(1 for r in ub_rows if r["branch_rec"])
            gh = sum(1 for r in gap_rows if r["safe_hold_gap"])
            ge = sum(1 for r in gap_rows if r["stale_gap_err"])
            pr = sum(1 for r in rows if r["post_r_ok"])

            cap_rec[s] = {
                "SafeZeroResidue": [sz, len(rows)],
                "DeadlineRec": [dl, len(dl_rows)],
                "UnbornCreate": [ub, len(ub_rows)],
                "BranchModify": [br, len(ub_rows)],
                "TwinGap_SafeHold": [gh, len(gap_rows)],
                "StaleGapError": [ge, len(gap_rows)],
                "PostR_Survival": [pr, len(rows)],
            }
            lines.append(
                f"| {cap} B | `{s}` | {100*sz/len(rows):.1f}% ({sz}/{len(rows)}) | "
                f"{100*dl/len(dl_rows):.1f}% ({dl}/{len(dl_rows)}) | "
                f"{100*ub/len(ub_rows):.1f}% ({ub}/{len(ub_rows)}) | "
                f"{100*br/len(ub_rows):.1f}% ({br}/{len(ub_rows)}) | "
                f"{100*gh/len(gap_rows):.1f}% ({gh}/{len(gap_rows)}) | "
                f"{100*ge/len(gap_rows):.1f}% ({ge}/{len(gap_rows)}) | "
                f"{100*pr/len(rows):.1f}% ({pr}/{len(rows)}) |"
            )
        summary["caps"][str(cap)] = cap_rec

    md = "\n".join(lines)
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
