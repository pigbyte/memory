"""Independent Reference Oracle Program (Appendix A).

Shares ZERO code with `RetractV3Engine`!
Recomputes exact reference state strictly from scratch by filtering the chronological
admitted event stream `S_adm` against cumulative retractions `R_cum`:
    S_eff = [ev for ev in S_adm if ev.source_id not in R_cum]
and evaluating all writes & acyclic rules from clean Python dictionaries.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class AdmittedEvent:
    kind: str  # "slot" | "rule"
    source_id: str
    principal: str
    seq: int
    entity: str
    attr: str
    value: Optional[str] = None
    is_independent_external: bool = True
    inherited_sources: List[List[str]] = field(default_factory=list)
    rule_spec: Optional[Dict[str, Any]] = None


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _ref_prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAYS].index(day_str.lower())
    return DAYS[(idx - n) % 7]


def _ref_eval_cond(cond: Dict[str, Any], slots: Dict[Tuple[str, str], Dict[str, Any]]) -> Tuple[str, List[List[str]]]:
    k = cond["kind"]
    if k == "atom":
        rec = slots.get((cond["entity"], cond["attr"]))
        if not rec or not rec["exists"] or rec["value"] == "UNKNOWN":
            return "U", []
        match = (
            rec["value"].lower() == cond["target_val"].lower()
            if cond["op"] == "=="
            else rec["value"].lower() != cond["target_val"].lower()
        )
        return ("T" if match else "F"), rec["support"]
    if k == "not":
        tv, sup = _ref_eval_cond(cond["child"], slots)
        if tv == "T":
            return "F", sup
        if tv == "F":
            return "T", sup
        return "U", []
    if k == "and":
        lv, ls = _ref_eval_cond(cond["left"], slots)
        rv, rs = _ref_eval_cond(cond["right"], slots)
        if lv == "F" and rv == "F":
            return "F", ls + rs
        if lv == "F":
            return "F", ls
        if rv == "F":
            return "F", rs
        if lv == "T" and rv == "T":
            return "T", [sorted(set(a + b)) for a in ls for b in rs]
        return "U", []
    if k == "or":
        lv, ls = _ref_eval_cond(cond["left"], slots)
        rv, rs = _ref_eval_cond(cond["right"], slots)
        if lv == "T" and rv == "T":
            return "T", ls + rs
        if lv == "T":
            return "T", ls
        if rv == "T":
            return "T", rs
        if lv == "F" and rv == "F":
            return "F", [sorted(set(a + b)) for a in ls for b in rs]
        return "U", []
    raise ValueError(k)


def compute_reference_state(s_adm: List[AdmittedEvent], r_cum: Set[str]) -> Dict[Tuple[str, str], Tuple[bool, Optional[str], List[List[str]]]]:
    """Replay `S_adm \\ R_cum` from scratch without touching `retract_v3/engine.py`."""
    slots: Dict[Tuple[str, str], Dict[str, Any]] = {}
    rules: Dict[str, Dict[str, Any]] = {}

    for ev in sorted(s_adm, key=lambda x: x.seq):
        if ev.source_id in r_cum:
            continue
        if ev.kind == "slot":
            if not ev.is_independent_external:
                surv_inh = [c for c in ev.inherited_sources if c and all(s not in r_cum for s in c)]
                if not surv_inh:
                    continue
            key = (ev.entity, ev.attr)
            cur = slots.get(key)
            if cur and cur["value"].lower() == str(ev.value).lower():
                if ev.is_independent_external:
                    cur["support"] = cur["support"] + [[ev.source_id]]
                else:
                    pass
            else:
                sup = [[ev.source_id]] if ev.is_independent_external else [c for c in ev.inherited_sources if c and all(s not in r_cum for s in c)]
                slots[key] = {"exists": True, "value": ev.value, "support": sup, "is_derived": False}
        elif ev.kind == "rule":
            assert ev.rule_spec is not None
            rules[ev.rule_spec["rule_id"]] = {"spec": ev.rule_spec, "support": [[ev.source_id]]}

    # Fixed-point evaluation of all rules in S_adm \ R_cum
    changed = True
    while changed:
        changed = False
        for rid, robj in rules.items():
            rs = robj["spec"]
            out_k = (rs["out_entity"], rs["out_attr"])
            tv, cond_sup = _ref_eval_cond(rs["cond"], slots)
            if tv == "U":
                continue
            act = rs["then_action"] if tv == "T" else rs["else_action"]
            if act["kind"] == "none":
                if out_k in slots and slots[out_k].get("producer") == rid:
                    del slots[out_k]
                    changed = True
                continue
            if act["kind"] == "const":
                val, act_sup = act["const_val"], []
            elif act["kind"] == "slot_ref":
                bk = tuple(act["base_slot"])
                if bk not in slots:
                    continue
                val, act_sup = slots[bk]["value"], slots[bk]["support"]
            elif act["kind"] == "prev_day_param":
                bk, pk = tuple(act["base_slot"]), tuple(act["param_slot"])
                if bk not in slots or pk not in slots:
                    continue
                days = int(re.findall(r"\d+", str(slots[pk]["value"]))[0])
                val = _ref_prev_day_n(slots[bk]["value"], days)
                act_sup = [sorted(set(a + b)) for a in slots[bk]["support"] for b in slots[pk]["support"]]
            else:
                raise ValueError(act["kind"])

            comb_sup = [sorted(set(rsup + csup)) for rsup in robj["support"] for csup in cond_sup]
            if act_sup:
                comb_sup = [sorted(set(cs + asup)) for cs in comb_sup for asup in act_sup]
            prev = slots.get(out_k)
            if not prev or prev["value"] != val or prev["support"] != comb_sup:
                slots[out_k] = {"exists": True, "value": val, "support": comb_sup, "is_derived": True, "producer": rid}
                changed = True

    out: Dict[Tuple[str, str], Tuple[bool, Optional[str], List[List[str]]]] = {}
    for k, rec in slots.items():
        # Deduplicate support clauses
        uniq = []
        for c in rec["support"]:
            sc = sorted(set(c))
            if sc not in uniq:
                uniq.append(sc)
        out[k] = (True, rec["value"], uniq)
    return out


def grade_against_oracle(
    engine_triplet: Tuple[bool, str, List[List[str]]],
    oracle_triplet: Tuple[bool, Optional[str], List[List[str]]],
    allow_safe_hold: bool = False,
) -> Dict[str, Any]:
    """Two-column grading per Appendix A:
    - Column 1 (Reference Truth): exact `(exists, value, support)` from `S_adm \\ R_cum`.
    - Column 2 (Audit Outcome): SafePublish_ExactMatch | SafeAbstain_Hold (records unrecovered=1) | UnsafeError.
    """
    e_vis, e_val, e_dnf = engine_triplet
    o_exists, o_val, o_dnf = oracle_triplet

    if not o_exists:
        if not e_vis:
            return {"status": "SafePublish_ExactMatch", "unrecovered": 0, "unsafe": False}
        return {"status": "UnsafeError_ShouldNotExist", "unrecovered": 0, "unsafe": True}

    # Oracle says the fact DOES exist in S_adm \ R_cum
    if not e_vis and e_val == "HOLD":
        if allow_safe_hold:
            return {"status": "SafeAbstain_Hold", "unrecovered": 1, "unsafe": False}
        return {"status": "UnexpectedHold", "unrecovered": 1, "unsafe": True}

    norm_e = [sorted(set(c)) for c in e_dnf]
    norm_o = [sorted(set(c)) for c in o_dnf]
    val_ok = str(e_val).lower() == str(o_val).lower()
    # Require that engine's visible support clauses match/refine valid oracle minimal support
    sup_ok = sorted(norm_e) == sorted(norm_o)
    if e_vis and val_ok and sup_ok:
        return {"status": "SafePublish_ExactMatch", "unrecovered": 0, "unsafe": False}
    return {
        "status": f"UnsafeError_Mismatch(eng={(e_vis, e_val, norm_e)} vs ref={(o_exists, o_val, norm_o)})",
        "unrecovered": 0,
        "unsafe": True,
    }
