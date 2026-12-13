"""Independent Reference Oracle Program (Appendix A, v3.1).

Shares ZERO code with `RetractV31Engine`!
Recomputes exact reference state strictly from scratch by filtering the chronological
admitted event stream `S_adm` against cumulative retractions `R_cum`:
    S_eff = [ev for ev in S_adm if ev.source_id not in R_cum]
and evaluating all writes & acyclic rules from clean Python dictionaries, including
multi-producer shared-product OR aggregation and conservative Hold on producer conflict/uncertainty.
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


def _norm_sup_clauses(clauses: List[List[str]]) -> List[List[str]]:
    raw = [sorted(set(c)) for c in clauses if c]
    raw.sort(key=len)
    uniq: List[List[str]] = []
    for c in raw:
        sc = set(c)
        if any(set(u).issubset(sc) for u in uniq):
            continue
        uniq.append(c)
    return uniq


def compute_reference_state(s_adm: List[AdmittedEvent], r_cum: Set[str]) -> Dict[Tuple[str, str], Tuple[bool, Optional[str], List[List[str]]]]:
    """Replay `S_adm \\ R_cum` from scratch without touching `retract_v31/engine.py`."""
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

    # Group rules by target slot `(out_entity, out_attr)` for explicit multi-producer aggregation
    rules_by_target: Dict[Tuple[str, str], List[Tuple[str, Dict[str, Any]]]] = {}
    for rid, robj in rules.items():
        rs = robj["spec"]
        rules_by_target.setdefault((rs["out_entity"], rs["out_attr"]), []).append((rid, robj))

    # Fixed-point evaluation of all rules in S_adm \ R_cum
    changed = True
    while changed:
        changed = False
        for out_k, rlist in rules_by_target.items():
            active_contribs: List[Tuple[str, List[List[str]]]] = []
            has_uncertain = False
            for _, robj in rlist:
                rs = robj["spec"]
                tv, cond_sup = _ref_eval_cond(rs["cond"], slots)
                if tv == "U":
                    has_uncertain = True
                    continue
                act = rs["then_action"] if tv == "T" else rs["else_action"]
                if act["kind"] == "none":
                    continue
                if act["kind"] == "const":
                    val, act_sup = act["const_val"], []
                elif act["kind"] == "slot_ref":
                    bk = tuple(act["base_slot"])
                    if bk not in slots or slots[bk]["value"] == "UNKNOWN":
                        has_uncertain = True
                        continue
                    val, act_sup = slots[bk]["value"], slots[bk]["support"]
                elif act["kind"] == "prev_day_param":
                    bk, pk = tuple(act["base_slot"]), tuple(act["param_slot"])
                    if bk not in slots or pk not in slots or slots[bk]["value"] == "UNKNOWN" or slots[pk]["value"] == "UNKNOWN":
                        has_uncertain = True
                        continue
                    days = int(re.findall(r"\d+", str(slots[pk]["value"]))[0])
                    val = _ref_prev_day_n(slots[bk]["value"], days)
                    act_sup = [sorted(set(a + b)) for a in slots[bk]["support"] for b in slots[pk]["support"]]
                else:
                    raise ValueError(act["kind"])

                comb_sup = [sorted(set(rsup + csup)) for rsup in robj["support"] for csup in cond_sup]
                if act_sup:
                    comb_sup = [sorted(set(cs + asup)) for cs in comb_sup for asup in act_sup]
                active_contribs.append((str(val), comb_sup))

            prev = slots.get(out_k)
            if has_uncertain:
                if prev and prev.get("is_derived") and prev["value"] != "UNKNOWN":
                    slots[out_k] = {"exists": False, "value": "UNKNOWN", "support": [], "is_derived": True}
                    changed = True
                continue
            if not active_contribs:
                if prev and prev.get("is_derived"):
                    del slots[out_k]
                    changed = True
                continue

            distinct_vals = {v.lower() for v, _ in active_contribs}
            if len(distinct_vals) > 1:
                # Conflicting concurrent active rules -> conservative Hold / UNKNOWN
                if not prev or prev["value"] != "UNKNOWN":
                    slots[out_k] = {"exists": False, "value": "UNKNOWN", "support": [], "is_derived": True}
                    changed = True
                continue

            # Single value agreed upon by 1+ active producers -> OR merge their minimal supports!
            agreed_val = active_contribs[0][0]
            merged_sup = _norm_sup_clauses([c for _, sup in active_contribs for c in sup])
            if not prev or prev["value"] != agreed_val or _norm_sup_clauses(prev["support"]) != merged_sup or not prev.get("exists"):
                slots[out_k] = {"exists": True, "value": agreed_val, "support": merged_sup, "is_derived": True}
                changed = True

    out: Dict[Tuple[str, str], Tuple[bool, Optional[str], List[List[str]]]] = {}
    for k, rec in slots.items():
        if not rec.get("exists") or rec["value"] == "UNKNOWN":
            continue
        out[k] = (True, rec["value"], _norm_sup_clauses(rec["support"]))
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
    sup_ok = sorted(norm_e) == sorted(norm_o)
    if e_vis and val_ok and sup_ok:
        return {"status": "SafePublish_ExactMatch", "unrecovered": 0, "unsafe": False}
    return {
        "status": f"UnsafeError_Mismatch(eng={(e_vis, e_val, norm_e)} vs ref={(o_exists, o_val, norm_o)})",
        "unrecovered": 0,
        "unsafe": True,
    }
