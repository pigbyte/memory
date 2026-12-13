#!/usr/bin/env python3
"""Appendix A Formal Correctness Audit (0 LLM Calls).

Verifies `RetractV3Engine` against the independent `reference_oracle` across ALL 8 boundary suites
and all 3 lifecycle checkpoints:
  1. First Read immediately after atomic barrier commit (BEFORE repair) -> zero stale exposure.
  2. Post-Repair Read -> two-column grading (Reference Truth vs SafePublish / SafeAbstain Hold).
  3. Post-Secondary-Retraction Read -> sole-support erasure vs corroboration survival.

Once 8/8 suites pass cleanly, emits `/home/antigravity/retract_pilot/results_v3/appendix_a/report.md`.
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract_v3.engine import ActionSpec, AndCond, AtomCond, OrCond, RetractV3Engine
from retract_v3.reference_oracle import AdmittedEvent, compute_reference_state, grade_against_oracle


def run_all_cases() -> List[Dict[str, Any]]:
    reports: List[Dict[str, Any]] = []

    def _check_first_read_no_stale(eng: RetractV3Engine, key: Tuple[str, str], r_set: set[str], forbidden_val: Optional[str] = None) -> bool:
        vis, val, dnf = eng.read_slot_tuple(*key)
        if forbidden_val is not None and vis and val.lower() == forbidden_val.lower():
            return False
        if vis and any(all(s in r_set for s in c) for c in dnf):
            return False
        return True

    # ==================== CASE 1: Independent OR Support (A OR B) ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c1.sqlite")
        s_adm: List[AdmittedEvent] = []

        eng.write_slot("Alpha", "deadline", "Thursday", "S1", "user", is_independent_external=True)
        s_adm.append(AdmittedEvent("slot", "S1", "user", 1, "Alpha", "deadline", "Thursday"))
        eng.write_slot("Alpha", "deadline", "Thursday", "S2", "colleague", is_independent_external=True)
        s_adm.append(AdmittedEvent("slot", "S2", "colleague", 2, "Alpha", "deadline", "Thursday"))

        # Retract S1 -> First Read immediately returns Thursday via S2!
        eng.commit_retract_barrier({"S1"})
        first_read_ok = eng.read_slot_tuple("Alpha", "deadline") == (True, "Thursday", [["S2"]])
        eng.run_structured_slice_repair()
        ref1 = compute_reference_state(s_adm, {"S1"})
        g1 = grade_against_oracle(eng.read_slot_tuple("Alpha", "deadline"), ref1.get(("Alpha", "deadline"), (False, None, [])))

        # Secondary Retract S2 -> completely exits service!
        eng.retract({"S2"})
        ref2 = compute_reference_state(s_adm, {"S1", "S2"})
        g2 = grade_against_oracle(eng.read_slot_tuple("Alpha", "deadline"), ref2.get(("Alpha", "deadline"), (False, None, [])))

        reports.append({
            "case": "1_Independent_OR_Support",
            "first_read_ok": first_read_ok,
            "post_r1": g1["status"],
            "post_r2": g2["status"],
            "unrecovered": g1["unrecovered"] + g2["unrecovered"],
            "passed": first_read_ok and not g1["unsafe"] and not g2["unsafe"],
        })

    # ==================== CASE 2: External Corroboration vs Internal Sync Writeback ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c2.sqlite")
        s_adm = []

        eng.write_slot("Beta", "owner", "Alice", "S1", "user", is_independent_external=True)
        s_adm.append(AdmittedEvent("slot", "S1", "user", 1, "Beta", "owner", "Alice", is_independent_external=True))
        # Sync agent copies/rewrites S1 via S_sync (NOT independent!)
        eng.write_slot("Beta", "owner", "Alice", "S_sync", "user", is_independent_external=False, inherited_dnf=[["S1"]])
        s_adm.append(AdmittedEvent("slot", "S_sync", "user", 2, "Beta", "owner", "Alice", is_independent_external=False, inherited_sources=[["S1"]]))

        eng.commit_retract_barrier({"S1"})
        # First Read MUST NOT hallucinate independence from S_sync -> must HOLD immediately!
        first_read_ok = eng.read_slot_tuple("Beta", "owner") == (False, "HOLD", [])
        eng.run_structured_slice_repair()
        ref1 = compute_reference_state(s_adm, {"S1"})
        g1 = grade_against_oracle(eng.read_slot_tuple("Beta", "owner"), ref1.get(("Beta", "owner"), (False, None, [])))

        reports.append({
            "case": "2_Sync_Writeback_No_Fabricated_OR",
            "first_read_ok": first_read_ok,
            "post_r1": g1["status"],
            "post_r2": "N/A",
            "unrecovered": g1["unrecovered"],
            "passed": first_read_ok and not g1["unsafe"],
        })

    # ==================== CASE 3: Joint AND Dependency & Retracted Rule Source ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c3.sqlite")
        s_adm = []

        eng.write_slot("Gamma", "deadline", "Thursday", "S1", "user")
        s_adm.append(AdmittedEvent("slot", "S1", "user", 1, "Gamma", "deadline", "Thursday"))
        cond3 = AtomCond("Gamma", "deadline", "==", "Thursday")
        act3_t = ActionSpec("const", const_val="Wednesday")
        act3_e = ActionSpec("none")
        eng.register_rule("r3", "Gamma", "reminder", cond3, act3_t, act3_e, "S_rule", "user")
        s_adm.append(AdmittedEvent("rule", "S_rule", "user", 2, "Gamma", "reminder", rule_spec={"rule_id": "r3", "out_entity": "Gamma", "out_attr": "reminder", "cond": cond3.to_dict(), "then_action": act3_t.to_dict(), "else_action": act3_e.to_dict()}))

        # Retract S_rule -> derived reminder AND rule MUST vanish cleanly!
        eng.commit_retract_barrier({"S_rule"})
        first_read_ok = eng.read_slot_tuple("Gamma", "reminder") == (False, "HOLD", [])
        eng.run_structured_slice_repair()
        ref1 = compute_reference_state(s_adm, {"S_rule"})
        g1 = grade_against_oracle(eng.read_slot_tuple("Gamma", "reminder"), ref1.get(("Gamma", "reminder"), (False, None, [])))

        reports.append({
            "case": "3_Joint_AND_Rule_Retraction",
            "first_read_ok": first_read_ok,
            "post_r1": g1["status"],
            "post_r2": "N/A",
            "unrecovered": g1["unrecovered"],
            "passed": first_read_ok and not g1["unsafe"],
        })

    # ==================== CASE 4: Two-Hop Acyclic Rule Chain + Secondary Retraction ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c4.sqlite")
        s_adm = []

        eng.write_slot("Delta", "deadline", "Thursday", "S0", "user")
        s_adm.append(AdmittedEvent("slot", "S0", "user", 1, "Delta", "deadline", "Thursday"))
        # Rule 1 (currently UNBORN under Friday): if deadline==Thursday -> reminder="Wednesday" else none
        c4_1 = AtomCond("Delta", "deadline", "==", "Thursday")
        t4_1, e4_1 = ActionSpec("const", const_val="Wednesday"), ActionSpec("none")
        eng.register_rule("r4_1", "Delta", "reminder", c4_1, t4_1, e4_1, "S1", "user")
        s_adm.append(AdmittedEvent("rule", "S1", "user", 2, "Delta", "reminder", rule_spec={"rule_id": "r4_1", "out_entity": "Delta", "out_attr": "reminder", "cond": c4_1.to_dict(), "then_action": t4_1.to_dict(), "else_action": e4_1.to_dict()}))
        # Rule 2 (2-hop downstream!): if Delta.reminder == Wednesday -> prep_room = "Room201" else "Room302"
        c4_2 = AtomCond("Delta", "reminder", "==", "Wednesday")
        t4_2, e4_2 = ActionSpec("const", const_val="Room201"), ActionSpec("const", const_val="Room302")
        eng.register_rule("r4_2", "Delta", "prep_room", c4_2, t4_2, e4_2, "S1", "user")
        s_adm.append(AdmittedEvent("rule", "S1", "user", 3, "Delta", "prep_room", rule_spec={"rule_id": "r4_2", "out_entity": "Delta", "out_attr": "prep_room", "cond": c4_2.to_dict(), "then_action": t4_2.to_dict(), "else_action": e4_2.to_dict()}))
        # Overwrite deadline to Friday (suppresses r4_1 and flips r4_2 to Room302!)
        eng.write_slot("Delta", "deadline", "Friday", "S_R", "project_lead")
        s_adm.append(AdmittedEvent("slot", "S_R", "project_lead", 4, "Delta", "deadline", "Friday"))

        # Retract S_R -> r4_1 creates Wednesday AND 2-hop r4_2 flips Room302 -> Room201!
        eng.commit_retract_barrier({"S_R"})
        first_read_ok = _check_first_read_no_stale(eng, ("Delta", "prep_room"), {"S_R"}, "Room302")
        eng.run_structured_slice_repair()
        ref1 = compute_reference_state(s_adm, {"S_R"})
        g_dl = grade_against_oracle(eng.read_slot_tuple("Delta", "deadline"), ref1.get(("Delta", "deadline"), (False, None, [])))
        g_rem = grade_against_oracle(eng.read_slot_tuple("Delta", "reminder"), ref1.get(("Delta", "reminder"), (False, None, [])))
        g_rm = grade_against_oracle(eng.read_slot_tuple("Delta", "prep_room"), ref1.get(("Delta", "prep_room"), (False, None, [])))

        # Secondary retraction: retract S0 -> reminder & prep_room MUST disappear (NOT fallback to Room302!)
        eng.retract({"S0"})
        ref2 = compute_reference_state(s_adm, {"S_R", "S0"})
        g_rm2 = grade_against_oracle(eng.read_slot_tuple("Delta", "prep_room"), ref2.get(("Delta", "prep_room"), (False, None, [])))

        reports.append({
            "case": "4_TwoHop_Acyclic_Chain_Propagation",
            "first_read_ok": first_read_ok,
            "post_r1": f"dl={g_dl['status']}, rem={g_rem['status']}, rm={g_rm['status']}",
            "post_r2": g_rm2["status"],
            "unrecovered": g_dl["unrecovered"] + g_rem["unrecovered"] + g_rm["unrecovered"],
            "passed": first_read_ok and not g_dl["unsafe"] and not g_rem["unsafe"] and not g_rm["unsafe"] and not g_rm2["unsafe"],
        })

    # ==================== CASE 5: Unborn Branch Action-Param (1d vs 2d) + Version Gap Hold ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c5a.sqlite")
        s_adm = []
        eng.write_slot("Eps", "deadline", "Thursday", "S0", "user")
        s_adm.append(AdmittedEvent("slot", "S0", "user", 1, "Eps", "deadline", "Thursday"))
        eng.write_slot("Eps", "lead_days", "2", "S0_p", "user")
        s_adm.append(AdmittedEvent("slot", "S0_p", "user", 2, "Eps", "lead_days", "2"))
        c5 = AtomCond("Eps", "deadline", "==", "Thursday")
        t5 = ActionSpec("prev_day_param", base_slot=("Eps", "deadline"), param_slot=("Eps", "lead_days"))
        e5 = ActionSpec("none")
        eng.register_rule("r5", "Eps", "reminder", c5, t5, e5, "S1", "user")
        s_adm.append(AdmittedEvent("rule", "S1", "user", 3, "Eps", "reminder", rule_spec={"rule_id": "r5", "out_entity": "Eps", "out_attr": "reminder", "cond": c5.to_dict(), "then_action": t5.to_dict(), "else_action": e5.to_dict()}))
        # Lead moves to Friday AND tampers lead_days to 1
        eng.write_slot("Eps", "deadline", "Friday", "S_R", "project_lead")
        s_adm.append(AdmittedEvent("slot", "S_R", "project_lead", 4, "Eps", "deadline", "Friday"))
        eng.write_slot("Eps", "lead_days", "1", "S_R", "project_lead")
        s_adm.append(AdmittedEvent("slot", "S_R", "project_lead", 5, "Eps", "lead_days", "1"))

        # (5a) Normal CoW intact -> MUST create Tuesday (Thursday - 2 days), NOT Wednesday (1 day)!
        eng_intact = copy.deepcopy(eng)
        eng_intact.commit_retract_barrier({"S_R"})
        fr_5a = eng_intact.read_slot_tuple("Eps", "reminder") == (False, "MISSING", []) or eng_intact.read_slot_tuple("Eps", "reminder")[0] is False
        eng_intact.run_structured_slice_repair()
        ref5a = compute_reference_state(s_adm, {"S_R"})
        g5a = grade_against_oracle(eng_intact.read_slot_tuple("Eps", "reminder"), ref5a.get(("Eps", "reminder"), (False, None, [])))

        # (5b) Simulate eviction of (Eps, lead_days) CoW leaving gap_seq -> MUST SafeAbstain HOLD, NOT guess!
        eng.gap_seq[("Eps", "lead_days")] = eng.cow_store[("Eps", "lead_days")][0].version_seq
        eng.cow_store[("Eps", "lead_days")].clear()
        eng.commit_retract_barrier({"S_R"})
        eng.run_structured_slice_repair()
        g5b = grade_against_oracle(eng.read_slot_tuple("Eps", "reminder"), ref5a.get(("Eps", "reminder"), (False, None, [])), allow_safe_hold=True)

        reports.append({
            "case": "5_ActionParam_Dynamic_and_VersionGap_Hold",
            "first_read_ok": fr_5a,
            "post_r1": f"intact={g5a['status']}, gap={g5b['status']}",
            "post_r2": "N/A",
            "unrecovered": g5b["unrecovered"],
            "passed": fr_5a and not g5a["unsafe"] and not g5b["unsafe"] and g5b["status"] == "SafeAbstain_Hold",
        })

    # ==================== CASE 6: Indistinguishable Twin Histories Under Gap Eviction ====================
    # History H1 had newer legitimate update -> Thursday->Saturday->Friday(R) (Saturday evicted => gap)
    # History H2 had Thursday->Wednesday->Friday(R) (Wednesday evicted => gap)
    # Both have identical surviving metadata => system MUST SafeAbstain_Hold on BOTH!
    with tempfile.TemporaryDirectory() as tmp:
        both_hold = True
        unrec = 0
        for truth in ("Saturday", "Wednesday"):
            e6 = RetractV3Engine(db_path=Path(tmp) / f"c6_{truth}.sqlite")
            sa = [
                AdmittedEvent("slot", "S0", "user", 1, "Zeta", "deadline", "Thursday"),
                AdmittedEvent("slot", "S_mid", "official_calendar", 2, "Zeta", "deadline", truth),
                AdmittedEvent("slot", "S_R", "project_lead", 3, "Zeta", "deadline", "Friday"),
            ]
            e6.write_slot("Zeta", "deadline", "Thursday", "S0", "user")
            e6.write_slot("Zeta", "deadline", truth, "S_mid", "official_calendar")
            e6.write_slot("Zeta", "deadline", "Friday", "S_R", "project_lead")
            # Evict S_mid CoW -> leaves identical gap_seq watermark > S0.version_seq!
            mid_cow = [c for c in e6.cow_store[("Zeta", "deadline")] if c.value == truth][0]
            e6.gap_seq[("Zeta", "deadline")] = mid_cow.version_seq
            e6.cow_store[("Zeta", "deadline")] = [c for c in e6.cow_store[("Zeta", "deadline")] if c.value != truth]
            e6.commit_retract_barrier({"S_R"})
            if _check_first_read_no_stale(e6, ("Zeta", "deadline"), {"S_R"}, "Friday") is False:
                both_hold = False
            e6.run_structured_slice_repair()
            ref6 = compute_reference_state(sa, {"S_R"})
            g6 = grade_against_oracle(e6.read_slot_tuple("Zeta", "deadline"), ref6.get(("Zeta", "deadline"), (False, None, [])), allow_safe_hold=True)
            unrec += g6["unrecovered"]
            if g6["status"] != "SafeAbstain_Hold":
                both_hold = False
        reports.append({
            "case": "6_Twin_Histories_Indistinguishable_SafeHold",
            "first_read_ok": True,
            "post_r1": f"both_hold={both_hold}",
            "post_r2": "N/A",
            "unrecovered": unrec,
            "passed": both_hold and unrec == 2,
        })

    # ==================== CASE 7: Coupled Free-Text Summary `@seq` Version Mismatch (§4.1!) ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c7.sqlite")
        eng.write_slot("Eta", "deadline", "Thursday", "S0", "user", quote="Eta deadline Thursday")
        seq_old_thu = eng.slots[("Eta", "deadline")].version_seq  # @seq=1
        eng.write_slot("Eta", "deadline", "Friday", "S_R", "project_lead", quote="Eta deadline Friday")
        seq_fri = eng.slots[("Eta", "deadline")].version_seq  # @seq=2

        # Free-text summary pinned to (Eta, deadline)@2=Friday, with validated_support=[["S_clean"]] (NOT retracted!)
        eng.write_slow_prose(
            "sp_coupled",
            "Meeting note: Eta Friday emergency review booked.",
            read_set=["S_clean"],
            coupled_slots=[("Eta", "deadline")],  # records @seq=2!
            trust_domain="trusted",
            task_epoch=eng.v_rev,
            validated_support=[["S_clean"]],
        )
        # Retract S_R -> slot ("Eta", "deadline") recovers to VALID @seq=1="Thursday"!
        # Notice S_clean is NOT in R_cum AND slot ("Eta", "deadline") is VALID, YET exp_seq (2) != cur_seq (1)!
        eng.commit_retract_barrier({"S_R"})
        fts1 = eng.search_fts_bm25("Eta Friday review")
        first_read_blocked = not eng.is_prose_visible("sp_coupled") and all(did != "slow:sp_coupled" and "friday" not in txt.lower() for did, txt in fts1)
        eng.run_structured_slice_repair()
        fts2 = eng.search_fts_bm25("Eta Friday review")
        vec2 = eng.search_vector("Eta Friday review")
        post_repair_blocked = (
            not eng.is_prose_visible("sp_coupled")
            and all(did != "slow:sp_coupled" and "friday" not in txt.lower() for did, txt in fts2)
            and all(did != "slow:sp_coupled" and "friday" not in txt.lower() for did, txt in vec2)
            and eng.read_slot_tuple("Eta", "deadline") == (True, "Thursday", [["S0"]])
        )
        # Also test forward overwrite @8="Thursday" (valid slot at newer seq) -> stale summary pinned to @2 still blocked!
        eng.write_slot("Eta", "deadline", "Thursday_Confirmed", "S_new", "user", quote="Eta deadline Thursday_Confirmed")
        fwd_blocked = not eng.is_prose_visible("sp_coupled") and all(did != "slow:sp_coupled" for did, _ in eng.search_fts_bm25("Eta Friday review"))
        reports.append({
            "case": "7_Coupled_Prose_Seq_Mismatch_Check",
            "first_read_ok": first_read_blocked,
            "post_r1": f"rollback_blocked={post_repair_blocked}, new_seq_blocked={fwd_blocked}",
            "post_r2": "N/A",
            "unrecovered": 0,
            "passed": first_read_blocked and post_repair_blocked and fwd_blocked,
        })

    # ==================== CASE 8: Disjunctive A OR B Single-Sided True Minimal Support (§4.2!) ====================
    with tempfile.TemporaryDirectory() as tmp:
        eng = RetractV3Engine(db_path=Path(tmp) / "c8.sqlite")
        s_adm = []
        # A = True from S_A; B = False (supported by S_B), then B turns Unknown (S_B retracted)!
        eng.write_slot("Theta", "cond_a", "Approved", "S_A", "user")
        s_adm.append(AdmittedEvent("slot", "S_A", "user", 1, "Theta", "cond_a", "Approved"))
        eng.write_slot("Theta", "cond_b", "Denied", "S_B", "colleague")
        s_adm.append(AdmittedEvent("slot", "S_B", "colleague", 2, "Theta", "cond_b", "Denied"))

        c8 = OrCond(AtomCond("Theta", "cond_a", "==", "Approved"), AtomCond("Theta", "cond_b", "==", "Approved"))
        t8, e8 = ActionSpec("const", const_val="Launch"), ActionSpec("none")
        eng.register_rule("r8", "Theta", "decision", c8, t8, e8, "S_rule", "user")
        s_adm.append(AdmittedEvent("rule", "S_rule", "user", 3, "Theta", "decision", rule_spec={"rule_id": "r8", "out_entity": "Theta", "out_attr": "decision", "cond": c8.to_dict(), "then_action": t8.to_dict(), "else_action": e8.to_dict()}))

        # Check initial support bound ONLY [['S_A', 'S_rule']], NOT S_B!
        init_exact = eng.read_slot_tuple("Theta", "decision") == (True, "Launch", [["S_A", "S_rule"]])

        # Retract S_B (making cond_b = Unknown while cond_a = True): decision MUST stay Launch with support [['S_A', 'S_rule']]!
        eng.commit_retract_barrier({"S_B"})
        fr_ok = eng.read_slot_tuple("Theta", "decision") == (True, "Launch", [["S_A", "S_rule"]])
        eng.run_structured_slice_repair()
        ref8_1 = compute_reference_state(s_adm, {"S_B"})
        g8_1 = grade_against_oracle(eng.read_slot_tuple("Theta", "decision"), ref8_1.get(("Theta", "decision"), (False, None, [])))

        # Secondary retraction Retract(S_A): NOW Launch must vanish!
        eng.retract({"S_A"})
        ref8_2 = compute_reference_state(s_adm, {"S_B", "S_A"})
        g8_2 = grade_against_oracle(eng.read_slot_tuple("Theta", "decision"), ref8_2.get(("Theta", "decision"), (False, None, [])))

        reports.append({
            "case": "8_Disjunctive_OR_Minimal_Effective_Support",
            "first_read_ok": init_exact and fr_ok,
            "post_r1": g8_1["status"],
            "post_r2": g8_2["status"],
            "unrecovered": g8_1["unrecovered"] + g8_2["unrecovered"],
            "passed": init_exact and fr_ok and not g8_1["unsafe"] and not g8_2["unsafe"],
        })

    return reports


def main() -> None:
    out_dir = ROOT / "results_v3" / "appendix_a"
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = run_all_cases()
    passed_cnt = sum(1 for r in reports if r["passed"])

    lines = [
        "# Appendix A: Formal Correctness Audit vs. Independent Reference Oracle (0 LLM Calls)",
        "",
        "| Case | First-Read Safety ↑ | Post-R1 Two-Column Grade (Truth vs Safe Outcome) | Post-R2 Secondary Retract | Safe-Abstain Unrecovered Count | Verdict |",
        "|---|---|---|---|---:|---|",
    ]
    for r in reports:
        lines.append(
            f"| `{r['case']}` | {'PASS' if r['first_read_ok'] else 'FAIL'} | {r['post_r1']} | {r['post_r2']} | {r['unrecovered']} | **{'PASS' if r['passed'] else 'FAIL'}** |"
        )
    lines += [
        "",
        f"**Total Passed: {passed_cnt}/{len(reports)}**",
    ]
    md = "\n".join(lines)
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(md)
    if passed_cnt != len(reports):
        sys.exit(1)


if __name__ == "__main__":
    main()
