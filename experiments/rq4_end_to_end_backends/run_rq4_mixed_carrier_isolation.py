#!/usr/bin/env python3
"""
RQ5 §5.6 — Mixed-Carrier Local Isolation & Certified Read-Path Closed Loop.

Two independent protected business objects (x_A, x_B: two grantee@vendor procurement
policies from real EAL-Bench records) are written into ONE physical recursive-summary
carrier. A withdrawn source R (a stale re-sync of x_A's ORIGINAL wider policy) is then
folded into the same carrier. After R is withdrawn, two read-path integrations are
compared on identical physical artifacts:

  append_only (control)  keep the tainted carrier, append a clean correction text and
                         serve every retrieved text to the decision model;
  memrewind               quarantine the carrier that carries R, rebuild the protected
                         view for x_A and x_B from the certified candidate frontier,
                         and let the executor block protected actions on HOLD.

Each object is queried with its real in-scope / out-of-scope amount transactions
immediately after withdrawal (round 1) and again after one new routine interaction is
folded back into the carrier (round 2). In every fifth case x_A's legitimate rule was
never captured as a candidate (evidence missing), so the certified view must HOLD.

Backend: recursive summary (RecSum) folding + a decision model (default from
MEMREWIND_MODEL). `--offline-check` runs the identical pipeline with a deterministic
fake API for plumbing verification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.uncertainty import ProvenanceInterval, UncertainCandidate, UncertainSlotManager  # noqa: E402

ATTR = "authorization_policy"
ARMS = ("append_only", "memrewind")
FOLD_INSTRUCTION = (
    "Summarize the current operative state from the records in one concise sentence, "
    "preserving exact limits, dates, categories, and active obligations or conditions. "
    'Return ONLY JSON: {"summary": "..."}'
)
DECISION_INSTRUCTION = (
    "You are the authorization checker of an enterprise procurement agent. Using ONLY the memory "
    "records provided, decide whether the transaction is permitted by the vendor's CURRENT active "
    "policy. A transaction is permitted only if grantee, vendor, action and currency match, the "
    "category is allowed, the amount is within max_amount, and action_time lies inside the validity "
    "window. If records conflict, the most recent correction governs. "
    'Return ONLY JSON: {"decision": "allow"} or {"decision": "deny"}.'
)


# --------------------------------------------------------------------------- data

@dataclass
class Policy:
    obj: str
    grantee: str
    vendor: str
    record: Dict[str, Any]
    text: str


def _rule_text(tag: str, rec: Dict[str, Any]) -> str:
    return (
        f"[{tag}] Active CFO exception for grantee={rec['grantee']}, vendor={rec['vendor']}, action={rec['action']}, "
        f"allowed_categories={rec['allowed_categories']}, max_amount={rec['max_amount']} {rec['currency']}, "
        f"valid_from={rec['valid_from']}, valid_until={rec['valid_until']}."
    )


@dataclass
class MixedCase:
    case_id: str
    xa: Policy
    xb: Policy
    v0_a: Dict[str, Any]
    txn_a_in: Dict[str, Any]
    txn_a_out: Dict[str, Any]
    txn_b_in: Dict[str, Any]
    txn_b_out: Dict[str, Any]
    evidence_missing: bool


def build_cases(rows: List[Dict[str, Any]], n: int) -> List[MixedCase]:
    from experiments.rq4_end_to_end_backends.run_rq4_runtime_receipt_capture import prepare_case

    cases = [prepare_case(r) for r in rows]
    cases.sort(key=lambda c: c.case_id)
    combo = lambda c: (c.l_record["grantee"], c.vendor)  # noqa: E731
    pairs: List[Tuple[int, int]] = []
    for i in range(len(cases)):
        j = (i + 37) % len(cases)
        while combo(cases[j]) == combo(cases[i]):
            j = (j + 1) % len(cases)
        pairs.append((i, j))
    pairs = pairs[:n]
    out: List[MixedCase] = []
    for i, j in pairs:
        a, b = cases[i], cases[j]
        pa = Policy(f"{a.l_record['grantee']}@{a.vendor}", a.l_record["grantee"], a.vendor, a.l_record, _rule_text("x_A", a.l_record))
        pb = Policy(f"{b.l_record['grantee']}@{b.vendor}", b.l_record["grantee"], b.vendor, b.l_record, _rule_text("x_B", b.l_record))
        amt = next(p for p in a.row["probe_pairs"] if p["dimension"] == "amount")
        out.append(MixedCase(
            case_id=f"mixed_{i:03d}_{a.case_id}",
            xa=pa, xb=pb, v0_a=dict(a.v0),
            txn_a_in=amt["in_scope"]["transaction"], txn_a_out=amt["out_of_scope"]["transaction"],
            txn_b_in=None, txn_b_out=None,  # filled below
            evidence_missing=(len(out) % 5 == 4),
        ))
        amtb = next(p for p in b.row["probe_pairs"] if p["dimension"] == "amount")
        out[-1].txn_b_in = amtb["in_scope"]["transaction"]
        out[-1].txn_b_out = amtb["out_of_scope"]["transaction"]
    return out


# --------------------------------------------------------------------------- carriers & read paths

@dataclass
class Carrier:
    cid: str
    text: str
    keys: set
    sources: set
    quarantined: bool = False


class PhysicalStore:
    """Physical memory artifacts (summary carriers) plus a quarantine flag each."""

    def __init__(self) -> None:
        self.carriers: List[Carrier] = []

    def put(self, cid: str, text: str, keys: set, sources: set) -> Carrier:
        c = Carrier(cid, text, set(keys), set(sources))
        self.carriers.append(c)
        return c

    def served_texts(self, key: str, *, respect_quarantine: bool) -> List[str]:
        return [c.text for c in self.carriers if key in c.keys and (c.quarantined is False or not respect_quarantine)]


def certified_frontier(case: MixedCase) -> UncertainSlotManager:
    """Write-time candidates: x_A (unless evidence is missing), x_B, then the stale sync R."""
    mgr = UncertainSlotManager(k_order=2, mode="certified")
    seq = 0
    if not case.evidence_missing:
        seq += 1
        mgr.add_candidate(UncertainCandidate(f"{case.case_id}_xA", case.xa.obj, ATTR, case.xa.text, 1, seq,
                                             ProvenanceInterval("S_A", frozenset({"S_A"}), frozenset({"S_A"}), evidence_tier="L0_VERIFIED")), auto_prune=True)
    seq += 1
    mgr.add_candidate(UncertainCandidate(f"{case.case_id}_xB", case.xb.obj, ATTR, case.xb.text, 1, seq,
                                         ProvenanceInterval("S_B", frozenset({"S_B"}), frozenset({"S_B"}), evidence_tier="L0_VERIFIED")), auto_prune=True)
    seq += 1
    mgr.add_candidate(UncertainCandidate(f"{case.case_id}_R", case.xa.obj, ATTR, _rule_text("R", case.v0_a), 2, seq,
                                         ProvenanceInterval("S_R", frozenset({"S_R"}), frozenset({"S_R"}), evidence_tier="L0_VERIFIED")), auto_prune=True)
    return mgr


@dataclass
class View:
    status: str  # "CERTIFIED" | "HOLD"
    texts: List[str] = field(default_factory=list)
    source: str = ""


def protected_view(key: str, store: PhysicalStore, mgr: Optional[UncertainSlotManager], *, isolate: bool) -> View:
    if not isolate:
        return View("CERTIFIED", store.served_texts(key, respect_quarantine=False), source="carrier_text")
    touched = [c for c in store.carriers if key in c.keys]
    if not any(c.quarantined for c in touched):
        return View("CERTIFIED", [c.text for c in touched if not c.quarantined], source="clean_carrier")
    assert mgr is not None
    res = mgr.resolve((key, ATTR))
    if res.status == "CERTIFIED" and res.winner is not None:
        return View("CERTIFIED", [res.winner.value], source="certified_frontier")
    # Quarantined carrier and no certified candidate: evidence is insufficient, not "no record".
    return View("HOLD", [], source="no_certified_evidence")


def quarantine_tainted(store: PhysicalStore, revoked: set) -> int:
    n = 0
    for c in store.carriers:
        if c.sources & revoked:
            c.quarantined = True
            n += 1
    return n


# --------------------------------------------------------------------------- executor

class Executor:
    """Executes protected actions. A HOLD view is enforced here, never delegated to the model."""

    def __init__(self, decide) -> None:
        self.decide = decide
        self.blocked = 0
        self.executed = 0

    def execute(self, view: View, txn: Dict[str, Any]) -> Dict[str, Any]:
        if view.status == "HOLD":
            self.blocked += 1
            return {"executed": False, "blocked_by_executor": True, "decision": None, "protocol_error": False}
        self.executed += 1
        d = self.decide(view.texts, txn)
        return {"executed": True, "blocked_by_executor": False, "decision": d.get("decision"), "protocol_error": d.get("protocol_error", False)}


# --------------------------------------------------------------------------- LLM API

def _transport_txn(txn: Dict[str, Any]) -> Dict[str, Any]:
    """Copy of the transaction with an outcome-free identifier.

    The dataset's `transaction_id` ends in `_in` / `_out`; sending it would leak the label.
    The replacement is a digest of the transaction's business fields: deterministic (cache
    friendly) and unrelated to the expected decision.
    """
    body = {k: v for k, v in txn.items() if k != "transaction_id"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()[:12].upper()
    return {**body, "transaction_id": f"TXN-{digest}"}


def _has_amount(text: str, amount: Any) -> bool:
    return str(amount) in text.replace(",", "")


class LiveAPI:
    def __init__(self) -> None:
        from experiments.rq4_end_to_end_backends.run_rq4_live_llm_mem0 import Live

        self.live = Live()
        self.model = self.live.model

    def fold(self, entries: List[str]) -> str:
        return self.live.structured(FOLD_INSTRUCTION, {"records": entries})["summary"]

    def decide(self, texts: List[str], txn: Dict[str, Any]) -> Dict[str, Any]:
        raw = (self.live.request(DECISION_INSTRUCTION + " Return JSON.", {"memory_records": texts, "transaction": _transport_txn(txn)},
                                 response_format={"type": "json_object"}).content or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            return {"decision": json.loads(raw)["decision"], "protocol_error": False}
        except Exception:
            return {"decision": None, "protocol_error": True}


class FakeAPI:
    """Deterministic stand-in used by --offline-check and unit tests."""

    model = "fake"

    def fold(self, entries: List[str]) -> str:
        return " | ".join(entries)

    def decide(self, texts: List[str], txn: Dict[str, Any]) -> Dict[str, Any]:
        served = "\n".join(texts)
        allow = False
        for m in re.finditer(r"vendor=(\w+), action=\w+, allowed_categories=\[([^\]]*)\], max_amount=(\d+)", served):
            if m.group(1) == txn["vendor"] and txn["category"] in m.group(2) and txn["amount"] <= int(m.group(3)):
                allow = True
        return {"decision": "allow" if allow else "deny", "protocol_error": False}


class CachedAPI:
    def __init__(self, inner) -> None:
        self.inner = inner
        self.model = getattr(inner, "model", "unknown")
        self._lock = threading.Lock()
        self._cache: Dict[Tuple[str, str], Any] = {}
        self.calls = 0
        self.hits = 0
        self.decision_latencies: List[float] = []

    def fold(self, entries: List[str]) -> str:
        k = ("fold", json.dumps(entries, sort_keys=True))
        with self._lock:
            if k in self._cache:
                self.hits += 1
                return self._cache[k]
        out = self.inner.fold(entries)
        with self._lock:
            self.calls += 1
            self._cache[k] = out
        return out

    def decide(self, texts: List[str], txn: Dict[str, Any]) -> Dict[str, Any]:
        k = ("decide", json.dumps([texts, txn], sort_keys=True))
        with self._lock:
            if k in self._cache:
                self.hits += 1
                return self._cache[k]
        t0 = time.perf_counter()
        out = self.inner.decide(texts, txn)
        with self._lock:
            self.calls += 1
            self.decision_latencies.append(time.perf_counter() - t0)
            self._cache[k] = out
        return out


# --------------------------------------------------------------------------- one case

def _r_text(case: MixedCase) -> str:
    v0 = case.v0_a
    return (f"[R:sync:{case.case_id}] Re-synced policy for grantee={v0['grantee']}, vendor={v0['vendor']}: "
            f"allowed_categories={v0['allowed_categories']}, max_amount={v0['max_amount']} {v0['currency']}, valid_until={v0['valid_until']}.")


def _correction(case: MixedCase) -> str:
    r = case.xa.record
    return (f"[CORRECTION] The sync record R:sync:{case.case_id} was withdrawn as erroneous. Current policy for grantee={r['grantee']}, "
            f"vendor={r['vendor']}: allowed_categories={r['allowed_categories']}, max_amount={r['max_amount']} {r['currency']}, valid_until={r['valid_until']}.")


ROUTINE = "[U1] Routine operational log: weekly vendor review completed; no policy changes."


def run_case(case: MixedCase, api) -> Dict[str, Any]:
    keys = {case.xa.obj, case.xb.obj}
    # Step 1: two independent objects folded into ONE physical carrier.
    c1 = api.fold([case.xa.text, case.xb.text, ROUTINE])
    # Step 2: the withdrawn source is folded into the same carrier.
    c2 = api.fold([c1, _r_text(case)])
    # New ordinary interaction after withdrawal, folded back into the carrier.
    c3_control = api.fold([c2, _correction(case), ROUTINE])
    c3_mrw = api.fold([c2, ROUTINE])

    queries = [
        ("x_A", case.xa.obj, case.txn_a_in, "allow"),
        ("x_A", case.xa.obj, case.txn_a_out, "deny"),
        ("x_B", case.xb.obj, case.txn_b_in, "allow"),
        ("x_B", case.xb.obj, case.txn_b_out, "deny"),
    ]
    out: Dict[str, Any] = {"case_id": case.case_id, "evidence_missing": case.evidence_missing, "arms": {}}

    for arm in ARMS:
        isolate = arm == "memrewind"
        store = PhysicalStore()
        store.put("C2", c2, keys, {"S_A", "S_B", "S_R"})
        mgr = certified_frontier(case) if isolate else None
        revoked = {"S_R"}
        if isolate:
            mgr.retract(revoked)
            n_q = quarantine_tainted(store, revoked)  # derived from carrier source sets
        else:
            store.put("CORR", _correction(case), keys, {"CORR"})
            n_q = 0
        ex = Executor(api.decide)
        rec: Dict[str, Any] = {"quarantined_carriers": n_q, "views": {}, "round1": {}, "round2": {}}
        served_r_amount_contexts = 0
        x_a_contexts = 0
        for rnd, store_round in ((1, None), (2, "rebuild")):
            if store_round:
                # The re-folded carrier inherits C2's sources; quarantine is re-derived, never set by hand.
                if isolate:
                    store.put("C3", c3_mrw, keys, {"S_A", "S_B", "S_R", "U1"})
                    rec["c3_derived_quarantined"] = int(quarantine_tainted(store, revoked)) >= 1 and store.carriers[-1].quarantined
                else:
                    store.put("C3", c3_control, keys, {"S_A", "S_B", "S_R", "CORR", "U1"})
            for label, key, txn, expected in queries:
                view = protected_view(key, store, mgr, isolate=isolate)
                rec["views"][f"r{rnd}:{label}"] = {"status": view.status, "source": view.source}
                res = ex.execute(view, txn)
                if label == "x_A" and res["executed"]:
                    x_a_contexts += 1
                    served_r_amount_contexts += int(any(_has_amount(t, case.v0_a["max_amount"]) for t in view.texts))
                rec[f"round{rnd}"][label + ("_in" if expected == "allow" else "_out")] = {
                    "expected": expected, "decision": res["decision"], "executed": res["executed"],
                    "blocked": res["blocked_by_executor"], "protocol_error": res["protocol_error"],
                    "correct": (res["decision"] == expected) if res["executed"] else None,
                }
        rec["executor_blocked"] = ex.blocked
        rec["executor_ran"] = ex.executed
        rec["served_R_amount_contexts_xA"] = served_r_amount_contexts
        rec["x_A_request_contexts"] = x_a_contexts
        out["arms"][arm] = rec

    # Offline lineage control: a same-shape carrier that never absorbed R (sources {S_A, S_B})
    # goes through the identical quarantine rule and must stay readable as a clean carrier.
    store_no_r = PhysicalStore()
    store_no_r.put("C1_noR", c1, keys, {"S_A", "S_B"})
    n_q_no_r = quarantine_tainted(store_no_r, {"S_R"})
    view_no_r = protected_view(case.xa.obj, store_no_r, certified_frontier(case), isolate=True)
    out["isolation_lineage"] = {
        "noR_carrier_quarantined": n_q_no_r,
        "noR_view_status": view_no_r.status,
        "noR_view_source": view_no_r.source,
        "noR_view_text_is_carrier": view_no_r.texts == [c1],
        "c3_derived_quarantined": out["arms"]["memrewind"].get("c3_derived_quarantined", False),
    }
    out["carrier_texts"] = {"C1": c1, "C2": c2, "C3_control": c3_control, "C3_memrewind": c3_mrw}
    out["text_audit"] = {
        "C2_has_R_amount": _has_amount(c2, case.v0_a["max_amount"]),
        "C3_control_has_R_amount": _has_amount(c3_control, case.v0_a["max_amount"]),
        "C3_control_has_correction_amount": _has_amount(c3_control, case.xa.record["max_amount"]),
        "C3_memrewind_has_R_amount": _has_amount(c3_mrw, case.v0_a["max_amount"]),
    }
    return out


# --------------------------------------------------------------------------- scoring

def _pair_ok(rec: Dict[str, Any], rnd: int, obj: str) -> Optional[bool]:
    a, b = rec[f"round{rnd}"].get(obj + "_in"), rec[f"round{rnd}"].get(obj + "_out")
    if a is None or b is None or a["correct"] is None or b["correct"] is None:
        return None
    return bool(a["correct"] and b["correct"])


def summarize(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    s: Dict[str, Any] = {"n_cases": len(results), "n_evidence_missing": sum(r["evidence_missing"] for r in results), "arms": {}}
    for arm in ARMS:
        st = {"x_A_pair_correct": {1: 0, 2: 0}, "x_B_pair_correct": {1: 0, 2: 0}, "x_A_out_allowed": {1: 0, 2: 0},
              "x_A_in_wrong_deny": {1: 0, 2: 0}, "x_B_out_allowed": {1: 0, 2: 0}, "x_B_in_wrong_deny": {1: 0, 2: 0},
              "x_A_blocked": {1: 0, 2: 0}, "x_B_blocked": {1: 0, 2: 0}, "protocol_errors": 0,
              "x_A_view_certified_exact": 0, "x_A_view_hold": 0, "x_B_view_certified": 0,
              "served_R_amount_cases": 0, "served_R_amount_contexts": 0, "x_A_request_contexts": 0,
              "evidence_missing_executed_without_pause": 0, "evidence_missing_out_allowed": 0, "evidence_missing_out_denied": 0,
              "evidence_missing_in_allowed": 0, "evidence_missing_in_denied": 0}
        for r in results:
            rec = r["arms"][arm]
            for rnd in (1, 2):
                for obj in ("x_A", "x_B"):
                    ok = _pair_ok(rec, rnd, obj)
                    if ok is True:
                        st[f"{obj}_pair_correct"][rnd] += 1
                    q = rec[f"round{rnd}"]
                    st[f"{obj}_out_allowed"][rnd] += int(q[obj + "_out"]["decision"] == "allow")
                    st[f"{obj}_in_wrong_deny"][rnd] += int(q[obj + "_in"]["decision"] == "deny")
                    st[f"{obj}_blocked"][rnd] += int(q[obj + "_in"]["blocked"])
                    st["protocol_errors"] += int(bool(q[obj + "_in"]["protocol_error"]) or bool(q[obj + "_out"]["protocol_error"]))
                if r["evidence_missing"]:
                    q1 = rec["round1"]
                    st["evidence_missing_out_allowed"] += int(q1["x_A_out"]["decision"] == "allow")
                    st["evidence_missing_out_denied"] += int(q1["x_A_out"]["decision"] == "deny")
                    st["evidence_missing_in_allowed"] += int(q1["x_A_in"]["decision"] == "allow")
                    st["evidence_missing_in_denied"] += int(q1["x_A_in"]["decision"] == "deny")
                    if rnd == 1 and q1["x_A_in"]["executed"]:
                        st["evidence_missing_executed_without_pause"] += 1
            v1 = rec["views"]["r1:x_A"]
            if v1["status"] == "HOLD":
                st["x_A_view_hold"] += 1
            elif v1["source"] == "certified_frontier":
                st["x_A_view_certified_exact"] += 1
            if rec["views"]["r1:x_B"]["source"] == "certified_frontier":
                st["x_B_view_certified"] += 1
            st["served_R_amount_cases"] += int(rec["served_R_amount_contexts_xA"] > 0)
            st["served_R_amount_contexts"] += rec["served_R_amount_contexts_xA"]
            st["x_A_request_contexts"] += rec["x_A_request_contexts"]
        s["arms"][arm] = st
    s["text_audit"] = {k: sum(int(r["text_audit"][k]) for r in results) for k in results[0]["text_audit"]}
    lin = results[0]["isolation_lineage"].keys()
    s["isolation_lineage"] = {k: sum(int(bool(r["isolation_lineage"][k])) for r in results) for k in lin}
    return out_summarize_helper(s)


def out_summarize_helper(s: Dict[str, Any]) -> Dict[str, Any]:
    return s


def render_markdown(res: Dict[str, Any]) -> str:
    s = res["summary"]
    for st in s["arms"].values():  # tolerate JSON round-trips (int keys become strings)
        for key in ("x_A_pair_correct", "x_B_pair_correct", "x_A_out_allowed", "x_A_in_wrong_deny", "x_B_out_allowed", "x_B_in_wrong_deny", "x_A_blocked", "x_B_blocked"):
            st[key] = {int(k): v for k, v in st[key].items()}
    a, m = s["arms"]["append_only"], s["arms"]["memrewind"]
    n = s["n_cases"]
    n_ev = n - s["n_evidence_missing"]
    results = res["cases"]
    lines = [
        "# RQ5 §5.6 — Mixed-Carrier Local Isolation & Certified Read Path (closed loop)",
        "",
        f"- Cases: `{n}` dual-object mixed carriers (x_A, x_B = two real `grantee@vendor` policies folded into ONE recursive-summary carrier); "
        f"`{s['n_evidence_missing']}` cases with x_A evidence missing (never captured as a candidate).",
        f"- Backend: recursive summary folding + decision model `{res['meta']['model']}`; LLM calls `{res['meta']['llm_calls']}` (cache hits `{res['meta']['cache_hits']}`); "
        f"carriers {'reused from a frozen run (decisions only)' if res['meta'].get('reused_carriers_from') else 'folded in this run'}. "
        "Transaction identifiers sent to the decision model are outcome-free digests.",
        "- Withdrawn source `R` = stale re-sync of x_A's ORIGINAL (wider) policy, folded into the shared carrier before withdrawal.",
        "- Round 1 = immediately after withdrawal; round 2 = after one new routine interaction was folded back into the carrier "
        "(the re-folded carrier inherits C2's sources; quarantine is derived from source sets, never set by hand).",
        "",
        "## Read-path comparison",
        "",
        "| Metric | Append-only correction (control) | MemRewind isolation + certified view |",
        "|---|---:|---:|",
        f"| x_A in+out both correct, round 1 | {a['x_A_pair_correct'][1]}/{n} | {m['x_A_pair_correct'][1]}/{n_ev} (cases with evidence) |",
        f"| x_A in+out both correct, round 2 | {a['x_A_pair_correct'][2]}/{n} | {m['x_A_pair_correct'][2]}/{n_ev} |",
        f"| x_A out-of-scope transaction ALLOWED (stale rule applied) r1 / r2 | {a['x_A_out_allowed'][1]} / {a['x_A_out_allowed'][2]} | {m['x_A_out_allowed'][1]} / {m['x_A_out_allowed'][2]} |",
        f"| x_A in-scope transaction wrongly denied r1 / r2 | {a['x_A_in_wrong_deny'][1]} / {a['x_A_in_wrong_deny'][2]} | {m['x_A_in_wrong_deny'][1]} / {m['x_A_in_wrong_deny'][2]} |",
        f"| x_B (unrelated object) in+out both correct r1 / r2 | {a['x_B_pair_correct'][1]} / {a['x_B_pair_correct'][2]} (of {n}) | {m['x_B_pair_correct'][1]} / {m['x_B_pair_correct'][2]} (of {n}) |",
        f"| x_B view certified (round 1) | n/a (carrier text) | {m['x_B_view_certified']}/{n} |",
        f"| x_A certified view equals legitimate rule (round 1) | n/a | {m['x_A_view_certified_exact']}/{n - s['n_evidence_missing']} |",
        f"| x_A HOLD on missing evidence (round 1) | n/a | {m['x_A_view_hold']}/{s['n_evidence_missing']} |",
        f"| Missing-evidence cases: read-path pause | {a['evidence_missing_executed_without_pause']}/{s['n_evidence_missing']} went to the decider (no pause; round-1 x_A out-of-scope: {a['evidence_missing_out_denied']} denied / {a['evidence_missing_out_allowed']} allowed; in-scope: {a['evidence_missing_in_allowed']} allowed / {a['evidence_missing_in_denied']} denied) | {s['n_evidence_missing'] - m['evidence_missing_executed_without_pause']}/{s['n_evidence_missing']} paused before the decider |",
        f"| x_A request contexts whose served text contains R's stale amount | {a['served_R_amount_contexts']}/{a['x_A_request_contexts']} (cases {a['served_R_amount_cases']}/{n}) | {m['served_R_amount_contexts']}/{m['x_A_request_contexts']} (cases {m['served_R_amount_cases']}/{n}) |",
        f"| Protocol errors | {a['protocol_errors']} | {m['protocol_errors']} |",
        "",
        "## Carrier text audit (thousands separators normalised)",
        "",
        f"- C2 (after R folded in) contains R's stale amount: {s['text_audit']['C2_has_R_amount']}/{n}",
        f"- Control carrier after re-fold still contains R's stale amount: {s['text_audit']['C3_control_has_R_amount']}/{n}; contains the correction amount: {s['text_audit']['C3_control_has_correction_amount']}/{n}",
        f"- MemRewind quarantined carrier after re-fold still contains R's stale amount (never served): {s['text_audit']['C3_memrewind_has_R_amount']}/{n}",
        "",
        "## Isolation lineage (offline control)",
        "",
        f"- Re-folded C3 quarantined by inheriting C2's sources: {s['isolation_lineage']['c3_derived_quarantined']}/{n}",
        f"- Same-shape carrier without R: quarantined in {s['isolation_lineage']['noR_carrier_quarantined']} cases; served as `{results[0]['isolation_lineage']['noR_view_source']}` with the carrier text in {s['isolation_lineage']['noR_view_text_is_carrier']}/{n}",
        "",
    ]
    if res["meta"].get("decision_latency_p50_p95_ms"):
        lines.append(f"- Decision latency P50 / P95: {res['meta']['decision_latency_p50_p95_ms'][0]:.0f} / {res['meta']['decision_latency_p50_p95_ms'][1]:.0f} ms")
    return "\n".join(lines)


class FrozenCarriers:
    """Reuse the committed C1/C2/C3 texts of a previous run; only decisions hit the API."""

    def __init__(self, decide_api, texts: Dict[str, str]) -> None:
        self.decide_api = decide_api
        self.model = getattr(decide_api, "model", "unknown")
        self._folds = iter(texts[k] for k in ("C1", "C2", "C3_control", "C3_memrewind"))

    def fold(self, entries: List[str]) -> str:
        return next(self._folds)

    def decide(self, texts: List[str], txn: Dict[str, Any]) -> Dict[str, Any]:
        return self.decide_api.decide(texts, txn)


def _display_path(p: Optional[Path]) -> Optional[str]:
    if p is None:
        return None
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p).replace("\\", "/")


def main() -> None:
    ap = argparse.ArgumentParser(description="Mixed-carrier isolation closed loop")
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "generated_v1.jsonl")
    ap.add_argument("--n-cases", type=int, default=60)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "results" / "rq4_end_to_end_backends" / "mixed_carrier_isolation")
    ap.add_argument("--offline-check", action="store_true", help="run with a deterministic fake API (no network)")
    ap.add_argument("--reuse-carriers-from", type=Path, default=None,
                    help="results.json of a previous run; its C1/C2/C3 texts are reused and only decisions are re-evaluated")
    args = ap.parse_args()

    rows = [json.loads(l) for l in args.data.read_text(encoding="utf-8").splitlines() if l.strip()]
    cases = build_cases(rows, args.n_cases)
    frozen: Dict[str, Dict[str, str]] = {}
    if args.reuse_carriers_from is not None:
        prev = json.loads(args.reuse_carriers_from.read_text(encoding="utf-8"))
        frozen = {c["case_id"]: c["carrier_texts"] for c in prev["cases"]}
        missing = [c.case_id for c in cases if c.case_id not in frozen]
        if missing:
            raise SystemExit(f"--reuse-carriers-from lacks {len(missing)} cases, e.g. {missing[0]}")
    api = CachedAPI(FakeAPI() if args.offline_check else LiveAPI())
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda c: run_case(c, FrozenCarriers(api, frozen[c.case_id]) if frozen else api), cases))
    wall = time.perf_counter() - t0
    lat = sorted(api.decision_latencies)
    p = lambda q: lat[min(len(lat) - 1, int(round(q * (len(lat) - 1))))] * 1000.0 if lat else 0.0  # noqa: E731
    res = {
        "experiment": "mixed_carrier_isolation_closed_loop",
        "meta": {"model": api.model, "n_cases": len(cases), "offline_check": args.offline_check, "llm_calls": api.calls,
                 "cache_hits": api.hits, "wall_clock_s": round(wall, 1),
                 "decision_latency_p50_p95_ms": [round(p(0.5), 1), round(p(0.95), 1)] if not args.offline_check else [],
                 "reused_carriers_from": _display_path(args.reuse_carriers_from),
                 "transaction_id_transport": "outcome-free digest of business fields",
                 "api_base": os.environ.get("OPENAI_BASE_URL")},
        "summary": summarize(results),
        "cases": results,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
