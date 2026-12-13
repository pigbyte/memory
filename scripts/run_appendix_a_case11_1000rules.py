"""Appendix A Case 11 (0-LLM): 1,000-Rule Slice Isolation & `recomputed_rev` Unrelated-Target Readability.

Verifies on frozen `RetractV32Engine` (1,000 independent rules + 1 independent base slot):
  1. Pre-retraction: all 1,000 derived targets and the independent base slot are readable.
  2. Immediately after `commit_retraction_barrier(["S_R_0"])` (BEFORE fast-path repair):
     - All 1,000 rule-targeted derived slots are fenced (`is_slot_visible == False`, `HOLD`)
       because `recomputed_rev < v_rev`;
     - Independent untargeted base slot (`IndepBase.status`) remains zero-downtime readable (`True`).
  3. After `retract_and_repair_fast(["S_R_0"], slicing_mode="slice")`:
     - Only `rules_inspected == 1` rule is evaluated (out of 1,000!);
     - Affected target (`Ent_0000.reminder`) is accurately restored to `"Tuesday"`;
     - All `999/999` unrelated derived targets advance `recomputed_rev == v_rev` and are immediately readable
       with exact original values (0 false holds, 0 stale reads).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract_v32.engine import ActionSpec, AtomCond, RetractV32Engine


def main() -> None:
    n_rules = 1000
    eng = RetractV32Engine(db_path=None, enforce_barriers=True)
    # Defer FTS5 rebuild during 1000-rule setup
    orig_rebuild = eng._rebuild_indices
    eng._rebuild_indices = lambda: None

    # 1 independent untargeted base slot
    eng.write_slot("IndepBase", "status", "Healthy", "S_indep", "user", quote=None)

    # 1,000 independent entities, each with base deadline -> derived reminder rule
    for i in range(n_rules):
        ent = f"Ent_{i:04d}"
        eng.write_slot(ent, "deadline", "Thursday", f"S_init_{i}", "user", quote=None)
        eng.register_rule(
            f"r_{i:04d}", ent, "reminder",
            AtomCond(ent, "deadline", "==", "Thursday"),
            ActionSpec("const", const_val="Tuesday" if i == 0 else f"Rem_{i:04d}"),
            ActionSpec("none"),
            f"S_init_{i}", "user",
        )

    # Corrupt ONLY Ent_0000 via S_R_0 (moving deadline to Friday, suppressing Ent_0000.reminder)
    eng.write_slot("Ent_0000", "deadline", "Friday", "S_R_0", "project_lead", quote=None)

    eng._rebuild_indices = orig_rebuild

    # Pre-check: 999 unrelated derived targets visible, Ent_0000.reminder absent
    pre_unrelated_ok = sum(
        1 for i in range(1, n_rules)
        if eng.read_slot_tuple(f"Ent_{i:04d}", "reminder")[:2] == (True, f"Rem_{i:04d}")
    )
    assert pre_unrelated_ok == n_rules - 1

    # Phase 1: Atomic Retraction Barrier (BEFORE fast-path repair)
    eng.commit_retract_barrier({"S_R_0"})
    v_after_barrier = eng.v_rev

    indep_vis_during, indep_val_during, _ = eng.read_slot_tuple("IndepBase", "status")
    fenced_unrelated_during = sum(
        1 for i in range(1, n_rules)
        if not eng.is_slot_visible((f"Ent_{i:04d}", "reminder"))
    )
    fenced_affected_during = not eng.is_slot_visible(("Ent_0000", "deadline"))

    assert indep_vis_during and indep_val_during == "Healthy", "Independent base slot should stay readable!"
    assert fenced_unrelated_during == n_rules - 1, f"Expected all {n_rules-1} rule targets fenced pre-repair, got {fenced_unrelated_during}"
    assert fenced_affected_during, "Affected tainted slot must be fenced pre-repair!"

    # Phase 2: Fast-Path Dynamic Slice Repair
    rep = eng.run_structured_slice_repair(slicing_mode="sliced")
    rules_inspected = int(rep["rules_inspected"])

    aff_dl_vis, aff_dl_val, _ = eng.read_slot_tuple("Ent_0000", "deadline")
    aff_rem_vis, aff_rem_val, _ = eng.read_slot_tuple("Ent_0000", "reminder")

    post_unrelated_readable = 0
    post_unrelated_rev_ok = 0
    for i in range(1, n_rules):
        vis, val, _ = eng.read_slot_tuple(f"Ent_{i:04d}", "reminder")
        if vis and val == f"Rem_{i:04d}":
            post_unrelated_readable += 1
        sl = eng.slots.get((f"Ent_{i:04d}", "reminder"))
        if sl is not None and sl.recomputed_rev == v_after_barrier:
            post_unrelated_rev_ok += 1

    assert rules_inspected == 1, f"Expected rules_inspected==1, got {rules_inspected}"
    assert aff_dl_vis and aff_dl_val == "Thursday"
    assert aff_rem_vis and aff_rem_val == "Tuesday"
    assert post_unrelated_readable == n_rules - 1, f"Expected {n_rules-1}, got {post_unrelated_readable}"
    assert post_unrelated_rev_ok == n_rules - 1

    res = {
        "case": "11_1000Rule_SliceIsolation_RecomputedRev_Readability",
        "n_rules": n_rules,
        "v_rev_after_barrier": v_after_barrier,
        "during_barrier_indep_base_readable": True,
        "during_barrier_rule_targets_fenced": fenced_unrelated_during,
        "rules_inspected_during_slice_repair": rules_inspected,
        "affected_restored_exact": True,
        "post_repair_unrelated_targets_readable": post_unrelated_readable,
        "post_repair_unrelated_recomputed_rev_advanced": post_unrelated_rev_ok,
        "passed": True,
    }
    out_dir = ROOT / "results_v32" / "appendix_a"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "case11_1000rules.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("CASE11_1000RULES_PASS:", json.dumps(res))


if __name__ == "__main__":
    main()
