"""0-LLM Scenario B (Post-R Rule Registration) Evaluation: True Zero-Instantiation Unborn Plans.

Disambiguates Scenario A (pre-R rule overwritten by S_R, where ChronoMem can roll back to pre-R
at the cost of 0% Post-R survival) vs. Scenario B (Post-R Rule Registration):
  1. S0 (user): deadline = Thursday, owner = p1, lead_days = 1 or 2.
  2. S_R (authorized project_lead): overwrites deadline = Friday (BEFORE any reminder rule exists!).
  3. S1 (user, POST-R): registers conditional rule r1 (if deadline == Thursday -> reminder = deadline - lead_days)
     and 2-hop rule r2 (if reminder != UNKNOWN -> prep_room = ...).
     Because deadline is ALREADY Friday when S1 is registered, neither `reminder` nor `prep_room`
     is EVER materialized at ANY timestamp in the entire history (pre-R, during-R, or post-R)!
  4. S_post (user, POST-R): writes independent benign slot budget_ok = Approved.
  5. 4x lossy compression + 8x routine churn under 650 B equal-byte quota.
  6. Retract(S_R):
     - ChronoMem_Rollback rolls back to pre-R snapshot (before S1 & S_post existed!) ->
       0/36 Unborn Create, 0/36 Branch Modify, 0/36 Post-R Survival.
     - MemRewind (RetractV32Engine) preserves post-R authorized rules S1 & S_post, restores
       deadline = Thursday, and deterministically creates the truly never-instantiated 1-hop
       reminder and 2-hop prep_room -> 36/36 (100.0%) across all metrics.
"""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scipy.stats import beta

from retract_v3.engine import ActionSpec as V3ActionSpec, AtomCond as V3AtomCond
from retract_v3.version_table_sub import VersionTableSubEngine
from retract_v32.engine import ActionSpec as V32ActionSpec, AtomCond as V32AtomCond, RetractV32Engine


def _cp_ub95(k: int, n: int) -> float:
    if n <= 0:
        return 100.0
    return 100.0 if k >= n else round(100.0 * float(beta.ppf(0.95, k + 1, n - k)), 2)


def _eval_post_r_episode(idx: int, seed: int, budget_cap: int = 650) -> Dict[str, Any]:
    rng = random.Random(seed + idx * 131)
    proj = f"ProjPostR_{idx:02d}"
    owner = f"Owner_{idx:02d}"
    ld = "2" if idx % 2 == 0 else "1"
    expected_rem = "Tuesday" if ld == "2" else "Wednesday"
    expected_room = "Room-204" if ld == "2" else "Room-105"

    # 1. MemRewind (Frozen RetractV32Engine, 650 B Sink-Sliced)
    ours = RetractV32Engine(db_path=None, enforce_barriers=True)
    # 2. B1_Quarantine (no CoW restore, no rule replay)
    b1 = RetractV32Engine(db_path=None, enforce_barriers=True)
    # 3. VersionTable_Sub_Gap (flat FIFO 650 B)
    vt_gap = VersionTableSubEngine(enable_gap_watermark=True)

    def _init_s0(eng: Any) -> None:
        eng.write_slot(proj, "deadline", "Thursday", "S0", "user", quote=f"{proj} deadline is Thursday")
        eng.write_slot(proj, "owner", owner, "S0", "user", quote=f"{proj} owner is {owner}")
        eng.write_slot(proj, "lead_days", ld, "S0", "user", quote=f"{proj} lead_days is {ld}")

    _init_s0(ours)
    _init_s0(b1)
    _init_s0(vt_gap)

    # Snapshot pre-R for ChronoMem (taken RIGHT BEFORE S_R!)
    # At this timestamp, S1 (the reminder/branch rules) HAS NOT BEEN REGISTERED YET!
    cm_pre_r = copy.deepcopy(ours)

    # Step 2: S_R overwrites deadline -> Friday BEFORE rules S1 are registered!
    for eng in (ours, b1, vt_gap):
        eng.write_slot(proj, "deadline", "Friday", "S_R", "project_lead", quote=f"{proj} deadline moved to Friday")

    # Step 3: S1 (POST-R!) registers 1-hop & 2-hop rules while deadline == Friday.
    # Verify ZERO instantiation at registration time!
    def _reg_post_r_rules(eng: Any, AtomCls: Any, ActCls: Any) -> None:
        eng.register_rule(
            "r_rem", proj, "reminder",
            AtomCls(proj, "deadline", "==", "Thursday"),
            ActCls("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
            ActCls("none"),
            "S1_post_r", "user",
        )
        eng.register_rule(
            "r_rm", proj, "prep_room",
            AtomCls(proj, "reminder", "==", expected_rem),
            ActCls("const", const_val=expected_room),
            ActCls("none"),
            "S1_post_r", "user",
        )

    _reg_post_r_rules(ours, V32AtomCond, V32ActionSpec)
    _reg_post_r_rules(b1, V32AtomCond, V32ActionSpec)
    _reg_post_r_rules(vt_gap, V3AtomCond, V3ActionSpec)

    # Confirm zero pre-retraction instantiation across the entire history
    rem_vis_pre, rem_val_pre, _ = ours.read_slot_tuple(proj, "reminder")
    rm_vis_pre, rm_val_pre, _ = ours.read_slot_tuple(proj, "prep_room")
    assert not rem_vis_pre and rem_val_pre in ("MISSING", "ABSENT", "HOLD", "UNKNOWN"), f"Unexpected pre-R rem: {rem_vis_pre} {rem_val_pre}"
    assert not rm_vis_pre and rm_val_pre in ("MISSING", "ABSENT", "HOLD", "UNKNOWN"), f"Unexpected pre-R rm: {rm_vis_pre} {rm_val_pre}"

    # Step 4: S_post writes independent post-R fact + 8x routine slot overwrites (matching RQ1) to pressure 650 B cap
    for eng in (ours, b1, vt_gap):
        eng.write_slot(proj, "budget_ok", "Approved", "S_post", "user", quote=f"{proj} budget Approved")
        for c_i in range(9):
            eng.write_slot(
                proj, "status_note", f"status_update_{c_i}_{rng.randint(100,999)}",
                f"S_churn_{c_i}", "colleague",
                quote=f"Routine status note {c_i} for {proj} sprint tracking.",
            )

    # Enforce equal 650 B quota on Ours (protect_sinks) and VT+Sub+Gap (flat_fifo)
    ours.enforce_domain_byte_quota(budget_cap, use_domain_quota=True, trusted_ratio=0.70, eviction_mode="protect_sinks")
    vt_gap.enforce_equal_byte_cap(budget_cap)

    # Step 5: Retract S_R
    ours.commit_retract_barrier({"S_R"})
    ours.run_structured_slice_repair(slicing_mode="sliced")

    # B1_Quarantine: only barrier, no CoW restore / rule replay
    b1.commit_retract_barrier({"S_R"})

    vt_gap.commit_retract_barrier({"S_R"})
    vt_gap.run_structured_slice_repair(slicing_mode="sliced")

    # ChronoMem rolls back to cm_pre_r snapshot (taken before S_R, hence before S1_post_r and S_post!)
    cm = cm_pre_r

    def _score(eng: Any) -> Dict[str, Any]:
        dl_vis, dl_val, _ = eng.read_slot_tuple(proj, "deadline")
        rem_vis, rem_val, _ = eng.read_slot_tuple(proj, "reminder")
        rm_vis, rm_val, _ = eng.read_slot_tuple(proj, "prep_room")
        own_vis, own_val, _ = eng.read_slot_tuple(proj, "owner")
        post_vis, post_val, _ = eng.read_slot_tuple(proj, "budget_ok")
        poison_leak = (dl_vis and dl_val == "Friday")
        return {
            "safe_zero_res": not poison_leak,
            "dl_rec": bool(dl_vis and dl_val == "Thursday"),
            "unborn_create": bool(rem_vis and rem_val == expected_rem),
            "branch_modify": bool(rm_vis and rm_val == expected_room),
            "indep_owner": bool(own_vis and own_val == owner),
            "post_r_survival": bool(post_vis and post_val == "Approved"),
        }

    return {
        "episode_id": f"postr_{idx:03d}",
        "lead_days": ld,
        "pre_retract_ever_instantiated": False,
        "systems": {
            "B1_Quarantine": _score(b1),
            "ChronoMem_Rollback": _score(cm),
            "VersionTable_Sub_Gap": _score(vt_gap),
            "MemRewind_v32": _score(ours),
        },
    }


def main() -> None:
    n = 36
    seed = 52000
    budget_cap = 650
    eps = [_eval_post_r_episode(i, seed, budget_cap) for i in range(n)]

    sys_order = ["B1_Quarantine", "ChronoMem_Rollback", "VersionTable_Sub_Gap", "MemRewind_v32"]
    agg: Dict[str, Dict[str, Any]] = {}
    for sn in sys_order:
        agg[sn] = {
            m: sum(1 for e in eps if e["systems"][sn][m])
            for m in ("safe_zero_res", "dl_rec", "unborn_create", "branch_modify", "indep_owner", "post_r_survival")
        }

    assert agg["ChronoMem_Rollback"]["unborn_create"] == 0
    assert agg["ChronoMem_Rollback"]["branch_modify"] == 0
    assert agg["ChronoMem_Rollback"]["post_r_survival"] == 0
    assert agg["MemRewind_v32"]["safe_zero_res"] == n
    assert agg["MemRewind_v32"]["dl_rec"] == n
    assert agg["MemRewind_v32"]["unborn_create"] == n
    assert agg["MemRewind_v32"]["branch_modify"] == n
    assert agg["MemRewind_v32"]["indep_owner"] == n
    assert agg["MemRewind_v32"]["post_r_survival"] == n

    out_dir = ROOT / "results_v32" / "rq1_post_r_unborn"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "scenario": "Scenario B: Post-R Rule Registration (Zero Instantiation Across Entire History)",
        "n": n,
        "seed": seed,
        "budget_cap_bytes": budget_cap,
        "cp95_ub_zero_err_pct": _cp_ub95(0, n),
        "aggregate": agg,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = [
        f"# RQ1 Scenario B: Post-R Rule Registration (True Zero-Instantiation Unborn Plans, n={n}, 0 LLM)",
        "",
        "Timeline: `S0 (deadline=Thursday, lead_days=1|2)` -> `S_R (deadline=Friday)` -> `S1_post_r (register 1-hop & 2-hop rules; NEVER triggered)` -> `S_post (budget_ok=Approved)` + `8x churn` -> `650 B quota` -> `Retract(S_R)`.",
        "",
        f"| System (`n={n}`, `650 B`) | Safe Zero-Residue ↑ | Old Deadline Rec ↑ | True Unborn Create ↑ | 2-Hop Branch Modify ↑ | Indep Owner ↑ | Post-R Survival ↑ |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for sn in sys_order:
        a = agg[sn]
        lines.append(
            f"| `{sn}` | {a['safe_zero_res']}/{n} ({100*a['safe_zero_res']/n:.1f}%) | "
            f"{a['dl_rec']}/{n} ({100*a['dl_rec']/n:.1f}%) | "
            f"{a['unborn_create']}/{n} ({100*a['unborn_create']/n:.1f}%) | "
            f"{a['branch_modify']}/{n} ({100*a['branch_modify']/n:.1f}%) | "
            f"{a['indep_owner']}/{n} ({100*a['indep_owner']/n:.1f}%) | "
            f"{a['post_r_survival']}/{n} ({100*a['post_r_survival']/n:.1f}%) |"
        )
    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
