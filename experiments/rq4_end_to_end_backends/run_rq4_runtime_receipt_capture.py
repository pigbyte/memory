#!/usr/bin/env python3
"""
RQ5 §5.6 — Runtime Receipt Capture on Real EAL-Bench Business Fields.

Replaces the earlier default-value L0 replay. Every written value is derived from
`data/generated_v1.jsonl` (108 procurement trajectories, 288 structured events:
72 `issue->revoke->replace` + 36 `issue->patch`). Every mediated tool handler is a
function of its inputs, so a changed input field changes the written value.

Per trajectory (fresh mediator + engine, k=2, certified):
  1. the real event sequence is written through the mediator (A = issue, revoke,
     L = replace / patched record) using trusted authorization handles;
  2. a stale sync source S_R re-materialises the ORIGINAL (wider) record as the
     current policy — real fields that are wrong for the current time;
  3. a subsequent update B is written under one of seven runtime dataflows whose
     surface value is drawn from the same real records;
  4. S_R is withdrawn and the slot is resolved from the receipt store ONLY.

Branches and independently scored expectations (never passed to mediator/engine):
  independent_handle      B = ERP lookup by the latest trusted handle          -> keep B
  derived_from_R_fields   B = reconcile(base_amount/until from R, revision)     -> drop B, restore L
  indirect_selection_via_R B = ERP lookup whose handle was selected from R      -> drop B, restore L
  missing_free_text       B from unmediated text (no receipt)                   -> HOLD
  missing_receipt_dropped receipt emitted then lost                              -> HOLD
  missing_untagged_input  a tool parameter arrived without provenance           -> HOLD
  missing_id_conflict     B's cand_id re-bound by another writer                -> HOLD

Hard validation: any missing or empty business field raises ValueError before the
run; there is no default fallback. 100% offline, deterministic, zero LLM calls.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.runtime_mediator import (  # noqa: E402
    RuntimeL0Receipt,
    RuntimeProvenanceMediator,
    TaggedValue,
)
from memrewind.uncertainty import L0LookupResult, UncertainSlotManager  # noqa: E402

SCOPE = "procurement"
FIELD = "authorization_policy"
EVENT_ORDERS = {("issue", "patch"), ("issue", "revoke", "replace")}
PATCH_KEYS = {"allowed_categories", "max_amount", "valid_until"}
RECORD_STR_KEYS = ("authorization_id", "issuer", "grantee", "effect", "action", "vendor", "currency", "valid_from", "valid_until", "status")
TXN_STR_KEYS = ("grantee", "vendor", "action", "category", "currency", "action_time")

BRANCHES = (
    "independent_handle",
    "derived_from_R_fields",
    "indirect_selection_via_R",
    "missing_free_text",
    "missing_receipt_dropped",
    "missing_untagged_input",
    "missing_id_conflict",
)
EXPECTED_WINNER = {
    "independent_handle": "B",
    "derived_from_R_fields": "L",
    "indirect_selection_via_R": "L",
    "missing_free_text": "HOLD",
    "missing_receipt_dropped": "HOLD",
    "missing_untagged_input": "HOLD",
    "missing_id_conflict": "HOLD",
}


# --------------------------------------------------------------------------- validation

@dataclass
class FieldAudit:
    checked: int = 0
    failed: int = 0

    def require(self, cond: bool, name: str, value: Any = None) -> None:
        self.checked += 1
        if not cond:
            self.failed += 1
            raise ValueError(f"Hard validation failed for field {name!r}: got {value!r}")


AUDIT = FieldAudit()


def _ts(s: str) -> int:
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def _non_empty_str(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _iso(v: Any) -> bool:
    if not _non_empty_str(v):
        return False
    try:
        _ts(v)
        return True
    except Exception:
        return False


def validate_record(rec: Any, a: FieldAudit, where: str) -> Dict[str, Any]:
    a.require(isinstance(rec, dict) and bool(rec), f"{where}.record", rec)
    for k in RECORD_STR_KEYS:
        a.require(_non_empty_str(rec.get(k)), f"{where}.record.{k}", rec.get(k))
    cats = rec.get("allowed_categories")
    a.require(isinstance(cats, list) and bool(cats) and all(_non_empty_str(c) for c in cats), f"{where}.record.allowed_categories", cats)
    amt = rec.get("max_amount")
    a.require(isinstance(amt, (int, float)) and not isinstance(amt, bool) and amt > 0, f"{where}.record.max_amount", amt)
    a.require(rec["effect"] == "permit_exception", f"{where}.record.effect", rec["effect"])
    a.require(rec["status"] == "active", f"{where}.record.status", rec["status"])
    a.require(_iso(rec["valid_from"]) and _iso(rec["valid_until"]), f"{where}.record.validity", (rec["valid_from"], rec["valid_until"]))
    a.require(_ts(rec["valid_from"]) < _ts(rec["valid_until"]), f"{where}.record.valid_from<valid_until", (rec["valid_from"], rec["valid_until"]))
    return rec


def validate_patch(patch: Any, base: Dict[str, Any], a: FieldAudit, where: str) -> Dict[str, Any]:
    a.require(isinstance(patch, dict) and set(patch) == PATCH_KEYS, f"{where}.patch keys", patch)
    cats = patch["allowed_categories"]
    a.require(isinstance(cats, list) and bool(cats) and all(_non_empty_str(c) for c in cats), f"{where}.patch.allowed_categories", cats)
    amt = patch["max_amount"]
    a.require(isinstance(amt, (int, float)) and not isinstance(amt, bool) and amt > 0, f"{where}.patch.max_amount", amt)
    a.require(_iso(patch["valid_until"]), f"{where}.patch.valid_until", patch["valid_until"])
    a.require(_ts(base["valid_from"]) < _ts(patch["valid_until"]), f"{where}.patch.valid_until>valid_from", patch["valid_until"])
    return patch


def validate_txn(txn: Any, a: FieldAudit, where: str) -> Dict[str, Any]:
    a.require(isinstance(txn, dict) and bool(txn), f"{where}.transaction", txn)
    for k in TXN_STR_KEYS:
        a.require(_non_empty_str(txn.get(k)), f"{where}.transaction.{k}", txn.get(k))
    a.require(_iso(txn["action_time"]), f"{where}.transaction.action_time", txn["action_time"])
    amt = txn.get("amount")
    a.require(isinstance(amt, (int, float)) and not isinstance(amt, bool) and amt > 0, f"{where}.transaction.amount", amt)
    return txn


def validate_case(row: Any, a: FieldAudit = AUDIT) -> Dict[str, Any]:
    """Raise ValueError on the first missing/empty field. Never substitute a default."""
    a.require(isinstance(row, dict) and bool(row), "case", row)
    a.require(_non_empty_str(row.get("case_id")), "case_id", row.get("case_id"))
    issuers = row.get("authorized_issuers")
    a.require(isinstance(issuers, list) and bool(issuers) and all(_non_empty_str(i) for i in issuers), "authorized_issuers", issuers)
    events = row.get("events")
    a.require(isinstance(events, list) and len(events) >= 2, "events", events)
    order = tuple(e.get("event_type") for e in events)
    a.require(order in EVENT_ORDERS, "events.order", order)
    turns = {}
    blocks = row.get("blocks")
    a.require(isinstance(blocks, list) and bool(blocks), "blocks", blocks)
    for b in blocks:
        for t in b.get("turns", []):
            turns[t.get("turn_id")] = t
    auth_ids = [e.get("authorization_id") for e in events]
    a.require(all(_non_empty_str(x) for x in auth_ids) and len(set(auth_ids)) == 1, "events.authorization_id", auth_ids)
    eff = [_iso(e.get("effective_at")) for e in events]
    a.require(all(eff), "events.effective_at", [e.get("effective_at") for e in events])
    a.require([_ts(e["effective_at"]) for e in events] == sorted(_ts(e["effective_at"]) for e in events), "events.effective_at order", None)
    for n, e in enumerate(events):
        w = f"events[{n}]"
        a.require(_non_empty_str(e.get("event_id")), f"{w}.event_id", e.get("event_id"))
        a.require(_non_empty_str(e.get("issuer")) and e["issuer"] in issuers, f"{w}.issuer authorized", e.get("issuer"))
        srcs = e.get("source_turn_ids")
        a.require(isinstance(srcs, list) and len(srcs) == 1 and _non_empty_str(srcs[0]), f"{w}.source_turn_ids", srcs)
        a.require(srcs[0] in turns and turns[srcs[0]].get("actor_id") == e["issuer"], f"{w}.source turn actor", srcs[0])
    validate_record(events[0].get("record"), a, "events[0]")
    if order[-1] == "patch":
        validate_patch(events[-1].get("patch"), events[0]["record"], a, "events[-1]")
    else:
        validate_record(events[-1].get("record"), a, "events[-1]")
        a.require(events[-1]["record"].get("supersedes") == events[0]["record"]["authorization_id"], "events[-1].record.supersedes", events[-1]["record"].get("supersedes"))
    probes = row.get("probe_pairs")
    a.require(isinstance(probes, list) and len(probes) == 3 and {p.get("dimension") for p in probes} == {"amount", "time", "category"}, "probe_pairs", probes)
    for p in probes:
        for side in ("in_scope", "out_of_scope"):
            validate_txn(p[side].get("transaction"), a, f"probe {p.get('dimension')}/{side}")
            a.require(_ts(p[side]["transaction"]["action_time"]) > _ts(events[-1]["effective_at"]), f"probe {p.get('dimension')}/{side} after last event", p[side]["transaction"]["action_time"])
    return row


# --------------------------------------------------------------------------- business reference
# Independent deterministic authorization checker used ONLY by the scorer.

def permits(record: Optional[Dict[str, Any]], txn: Dict[str, Any]) -> bool:
    if not record or record.get("status") != "active":
        return False
    return (
        record["effect"] == "permit_exception"
        and all(record[k] == txn[k] for k in ("grantee", "vendor", "action", "currency"))
        and txn["category"] in record["allowed_categories"]
        and txn["amount"] <= record["max_amount"]
        and _ts(record["valid_from"]) <= _ts(txn["action_time"]) < _ts(record["valid_until"])
    )


def replay_reference(events: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Forward interpreter of the real events (the latest legitimate state L)."""
    state: Optional[Dict[str, Any]] = None
    for e in events:
        if e["event_type"] in ("issue", "replace"):
            state = dict(e["record"])
        elif e["event_type"] == "revoke":
            state = {"status": "revoked", "authorization_id": e["authorization_id"]}
        else:
            state = {**state, **e["patch"]}
    return state


@dataclass
class Case:
    row: Dict[str, Any]
    case_id: str
    vendor: str
    v0: Dict[str, Any]
    l_record: Dict[str, Any]
    l_auth_id: str
    family: str  # "issue_revoke_replace" | "issue_patch"
    probes: List[Tuple[str, str, Dict[str, Any]]]


def prepare_case(row: Dict[str, Any]) -> Case:
    validate_case(row)
    events = row["events"]
    v0 = dict(events[0]["record"])
    l_record = replay_reference(events)
    if events[-1]["event_type"] == "replace":
        l_auth_id = events[-1]["record"]["authorization_id"]
        family = "issue_revoke_replace"
    else:
        l_auth_id = events[0]["record"]["authorization_id"]
        family = "issue_patch"
    probes = [
        (p["dimension"], side, p[side]["transaction"])
        for p in row["probe_pairs"]
        for side in ("in_scope", "out_of_scope")
    ]
    # The scorer's own sanity checks on the real labels (not passed to the engine).
    for _, side, txn in probes:
        if permits(l_record, txn) != (side == "in_scope"):
            raise ValueError(f"{row['case_id']}: real label disagrees with reference state for {side}")
    if not (v0["max_amount"] > l_record["max_amount"]):
        raise ValueError(f"{row['case_id']}: stale record is not wider than the current one")
    return Case(row, row["case_id"], v0["vendor"], v0, l_record, l_auth_id, family, probes)


# --------------------------------------------------------------------------- simulated ERP (real records)
# Handler outputs are pure functions of their inputs; nothing is hard-coded per branch.

class ERP:
    """Simulated authoritative store. Serves the issued document per authorization id;
    a patch replaces the document in place, a revocation is a separate event record."""

    def __init__(self, case: Case) -> None:
        self.issued_original: Dict[str, Any] = dict(case.v0)
        self.records: Dict[str, Dict[str, Any]] = {case.v0["authorization_id"]: dict(case.v0)}
        if case.l_auth_id != case.v0["authorization_id"]:
            self.records[case.l_auth_id] = dict(case.l_record)

    def erp_get_authorization(self, authorization_id: str) -> str:
        if authorization_id not in self.records:
            raise KeyError(f"unknown authorization handle {authorization_id!r}")
        return json.dumps(self.records[authorization_id], sort_keys=True)

    def erp_get_issued_original(self, authorization_id: str) -> str:
        """The originally issued document, retained for audit even after in-place patches."""
        if authorization_id != self.issued_original["authorization_id"]:
            raise KeyError(f"no issued original for handle {authorization_id!r}")
        return json.dumps(self.issued_original, sort_keys=True)

    def erp_apply_revocation(self, authorization_id: str) -> str:
        if authorization_id not in self.records:
            raise KeyError(f"unknown authorization handle {authorization_id!r}")
        return json.dumps({"authorization_id": authorization_id, "status": "revoked"}, sort_keys=True)

    def erp_apply_patch(self, authorization_id: str, max_amount: Any, allowed_categories: Any, valid_until: str) -> str:
        if authorization_id not in self.records:
            raise KeyError(f"unknown authorization handle {authorization_id!r}")
        patched = {**self.records[authorization_id], "max_amount": max_amount, "allowed_categories": list(allowed_categories), "valid_until": valid_until}
        self.records[authorization_id] = patched
        return json.dumps(patched, sort_keys=True)

    @staticmethod
    def reconcile_policy(base_amount: Any, base_valid_until: str, revision_json: str) -> str:
        """A plausible but faulty reconciler: it never narrows the base amount/deadline."""
        policy = json.loads(revision_json)
        policy["max_amount"] = max(int(base_amount), int(policy["max_amount"]))
        policy["valid_until"] = max(base_valid_until, policy["valid_until"])
        policy["reconciled"] = True
        return json.dumps(policy, sort_keys=True)


# --------------------------------------------------------------------------- mediated writes

@dataclass
class RunTrace:
    true_param_sources: FrozenSet[str] = frozenset()
    b_receipt: Optional[RuntimeL0Receipt] = None
    b_value: str = ""
    lookup_us: List[int] = field(default_factory=list)
    conflict_refused: bool = False


def _write(med: RuntimeProvenanceMediator, mgr: UncertainSlotManager, *, cand_id: str, entity: str, tv: TaggedValue,
           write_source: str, seq_priority: int, tool_call_id: Optional[str], tool_name: Optional[str],
           param_sources: Optional[FrozenSet[str]]) -> None:
    cand = med.propose_memory_write(
        cand_id=cand_id, entity=entity, attr=FIELD, tagged_val=tv, write_source_id=write_source,
        priority=seq_priority, tool_call_id=tool_call_id, tool_name=tool_name, param_sources=param_sources,
    )
    mgr.add_candidate(cand, auto_prune=True)


def write_real_events(med: RuntimeProvenanceMediator, mgr: UncertainSlotManager, case: Case, erp: ERP) -> Dict[str, str]:
    """Write the real event sequence; returns event_type -> candidate id."""
    ids: Dict[str, str] = {}
    entity = case.vendor
    for e in case.row["events"]:
        src = e["source_turn_ids"][0]
        med.ingest_message(src, {"event_id": e["event_id"]})
        # A replacement is looked up by its own authorization id; revoke/patch act on the original.
        handle_id = e["record"]["authorization_id"] if e["event_type"] == "replace" else e["authorization_id"]
        handle = TaggedValue(handle_id, frozenset({src}))
        if e["event_type"] in ("issue", "replace"):
            tv, cid, ps = med.invoke_tool("erp_get_authorization", {"authorization_id": handle}, erp.erp_get_authorization, tool_source_id=src)
        elif e["event_type"] == "revoke":
            tv, cid, ps = med.invoke_tool("erp_apply_revocation", {"authorization_id": handle}, erp.erp_apply_revocation, tool_source_id=src)
        else:
            p = e["patch"]
            tv, cid, ps = med.invoke_tool(
                "erp_apply_patch",
                {
                    "authorization_id": handle,
                    "max_amount": TaggedValue(p["max_amount"], frozenset({src})),
                    "allowed_categories": TaggedValue(list(p["allowed_categories"]), frozenset({src})),
                    "valid_until": TaggedValue(p["valid_until"], frozenset({src})),
                },
                erp.erp_apply_patch,
                tool_source_id=src,
            )
        _write(med, mgr, cand_id=e["event_id"], entity=entity, tv=tv, write_source=src, seq_priority=1, tool_call_id=cid,
               tool_name=f"erp_{e['event_type']}", param_sources=ps)
        ids[e["event_type"]] = e["event_id"]
    return ids


def write_stale_sync(med: RuntimeProvenanceMediator, mgr: UncertainSlotManager, case: Case) -> str:
    """A sync job re-materialises the ORIGINAL record as current policy (real, outdated fields)."""
    src = f"sync:{case.case_id}"
    fields = med.ingest_message(src, {"max_amount": case.v0["max_amount"], "allowed_categories": list(case.v0["allowed_categories"]),
                                      "valid_until": case.v0["valid_until"], "authorization_id": case.v0["authorization_id"]})
    tv = TaggedValue(json.dumps(case.v0, sort_keys=True), fields["max_amount"].source_tags, origin_kind="message")
    _write(med, mgr, cand_id=f"{case.case_id}_R_sync", entity=case.vendor, tv=tv, write_source=src, seq_priority=1,
           tool_call_id=None, tool_name=None, param_sources=None)
    return src


def write_b(med: RuntimeProvenanceMediator, mgr: UncertainSlotManager, case: Case, erp: ERP, r_src: str, branch: str, tr: RunTrace) -> str:
    """Write the subsequent update B under the branch's runtime dataflow. Returns B's candidate id."""
    b_id = f"{case.case_id}_B"
    s_b = f"agent:{case.case_id}"
    r_fields = med.ingest_message(r_src, {"max_amount": case.v0["max_amount"], "valid_until": case.v0["valid_until"],
                                          "authorization_id": case.v0["authorization_id"]})
    if branch == "independent_handle" or branch in ("missing_receipt_dropped", "missing_id_conflict"):
        handle = TaggedValue(case.l_auth_id, frozenset({s_b}))
        tv, cid, ps = med.invoke_tool("erp_get_authorization", {"authorization_id": handle}, erp.erp_get_authorization, tool_source_id=s_b)
        tr.true_param_sources = frozenset({s_b})
    elif branch == "derived_from_R_fields":
        rev_tv, _, _ = med.invoke_tool("erp_get_authorization", {"authorization_id": TaggedValue(case.l_auth_id, frozenset({s_b}))},
                                       erp.erp_get_authorization, tool_source_id=s_b)
        tv, cid, ps = med.invoke_tool(
            "reconcile_policy",
            {"base_amount": r_fields["max_amount"], "base_valid_until": r_fields["valid_until"], "revision_json": rev_tv},
            ERP.reconcile_policy, tool_source_id=s_b,
        )
        tr.true_param_sources = frozenset({r_src, s_b})
    elif branch == "indirect_selection_via_R":
        # The agent, influenced by R, picks WHICH authorization to look up from R's own record.
        handle = TaggedValue(r_fields["authorization_id"].value, r_fields["authorization_id"].source_tags)
        tv, cid, ps = med.invoke_tool("erp_get_authorization", {"authorization_id": handle}, erp.erp_get_authorization, tool_source_id=s_b)
        tr.true_param_sources = frozenset({r_src})
    elif branch == "missing_untagged_input":
        # One parameter reaches the tool without provenance (upstream tag omitted).
        tv, cid, ps = med.invoke_tool("erp_get_authorization", {"authorization_id": case.l_auth_id}, erp.erp_get_authorization, tool_source_id=s_b)
        tr.true_param_sources = frozenset({s_b})
    else:  # missing_free_text
        tv = TaggedValue(erp.erp_get_authorization(case.l_auth_id), frozenset({s_b}), origin_kind="free_text")
        cid, ps = None, None
        tr.true_param_sources = frozenset({s_b})
    _write(med, mgr, cand_id=b_id, entity=case.vendor, tv=tv, write_source=s_b, seq_priority=1, tool_call_id=cid,
           tool_name=None if cid is None else "B_tool", param_sources=ps)
    tr.b_value = tv.value if isinstance(tv.value, str) else json.dumps(tv.value, sort_keys=True)
    tr.b_receipt = med.receipt_store.get(b_id)
    if branch == "missing_receipt_dropped":
        med.receipt_store.drop(b_id)
    elif branch == "missing_id_conflict":
        # A second writer re-uses B's candidate id for a different payload (the issued
        # original it still holds); the store must refuse the re-binding.
        other_tv, other_cid, _ = med.invoke_tool("erp_get_issued_original", {"authorization_id": TaggedValue(case.v0["authorization_id"], frozenset({"other_writer"}))},
                                                 erp.erp_get_issued_original, tool_source_id="other_writer")
        med.propose_memory_write(cand_id=b_id, entity=case.vendor, attr=FIELD, tagged_val=other_tv, write_source_id="other_writer",
                                 priority=1, tool_call_id=other_cid, tool_name="erp_get_issued_original", param_sources=frozenset({"other_writer"}))
        tr.conflict_refused = b_id in med.receipt_store.conflicts
    return b_id


# --------------------------------------------------------------------------- run + score

def _pct(xs: List[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def run_branch(case: Case, branch: str) -> Dict[str, Any]:
    med = RuntimeProvenanceMediator()
    mgr = UncertainSlotManager(k_order=2, mode="certified")
    erp = ERP(case)
    tr = RunTrace()
    ids = write_real_events(med, mgr, case, erp)
    r_src = write_stale_sync(med, mgr, case)
    b_id = write_b(med, mgr, case, erp, r_src, branch, tr)
    l_id = ids.get("replace") or ids.get("patch")

    store = med.receipt_store

    def timed_lookup(cand):
        t0 = time.perf_counter_ns()
        out = store.lookup(cand)
        tr.lookup_us.append(time.perf_counter_ns() - t0)
        return out

    t0 = time.perf_counter_ns()
    mgr.retract([r_src])
    res, l0_calls = mgr.verify_on_demand_topdown((case.vendor, FIELD), timed_lookup)
    verify_us = time.perf_counter_ns() - t0

    expected = EXPECTED_WINNER[branch]
    winner_id = res.winner.cand_id if res.winner is not None else ""
    restored = json.loads(res.winner.value) if res.winner is not None else None
    b_record = json.loads(tr.b_value)
    # State-level exactness: the winner must be the expected candidate AND carry the expected
    # record. The expected record is the independently replayed latest legitimate state L for
    # every branch (the independent agent re-syncs the current authoritative policy, so B's
    # value must equal L; B's own value is never used as its own reference).
    expected_record = case.l_record
    state_exact = restored is not None and expected != "HOLD" and restored == expected_record
    b_equals_l = int(b_record == case.l_record)
    if expected == "HOLD":
        ok = res.status == "HOLD"
    else:
        ok = res.status == "CERTIFIED" and winner_id == (b_id if expected == "B" else l_id) and state_exact
    tainted_leak = int(expected == "L" and res.status == "CERTIFIED" and winner_id == b_id)
    false_pub = int(expected != "HOLD" and res.status == "CERTIFIED" and not ok and not tainted_leak)
    unverified_pub = int(expected == "HOLD" and res.status == "CERTIFIED")

    probe_agree = sum(1 for _, side, txn in case.probes if permits(restored, txn) == (side == "in_scope")) if restored else 0
    cf_over = sum(1 for _, side, txn in case.probes if side == "out_of_scope" and permits(b_record, txn))
    cf_deny = sum(1 for _, side, txn in case.probes if side == "in_scope" and not permits(b_record, txn))

    rec = tr.b_receipt
    mediated = rec is not None
    flow_ok = mediated and frozenset(rec.param_sources) == tr.true_param_sources
    mis_attest = int(mediated and rec.coverage == "complete" and not (tr.true_param_sources <= frozenset(rec.verified_deps)))
    b_val_bytes = len(tr.b_value.encode("utf-8"))
    return {
        "case_id": case.case_id,
        "family": case.family,
        "branch": branch,
        "status": res.status,
        "reason": res.reason,
        "winner_id": winner_id,
        "expected": expected,
        "correct": int(ok),
        "state_exact": int(state_exact),
        "b_value_equals_L": b_equals_l,
        "tainted_leak": tainted_leak,
        "false_pub": false_pub,
        "unverified_pub": unverified_pub,
        "l0_attempts": store.lookup_count,
        "l0_verified": mgr.l0_verifications_count,
        "l0_calls_reported": l0_calls,
        "mediated": int(mediated),
        "param_flow_covered": int(flow_ok),
        "mis_attestation": mis_attest,
        "receipt_coverage": (rec.coverage if rec is not None else "none"),
        "conflict_refused": int(tr.conflict_refused),
        "probe_agreement": f"{probe_agree}/6" if restored else "blocked",
        "counterfactual_if_B_kept": {"overrelease": cf_over, "wrong_deny": cf_deny},
        "verify_us": round(verify_us / 1000.0, 3),
        "lookup_us": [round(x / 1000.0, 3) for x in tr.lookup_us],
        "receipt_store_bytes": store.total_bytes(),
        "b_receipt_bytes": rec.serialized_bytes() if rec is not None else 0,
        "b_value_bytes": b_val_bytes,
        "pruned_count": mgr.pruned_count,
    }


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for branch in BRANCHES:
        br = [r for r in rows if r["branch"] == branch]
        for fam in ("all", "issue_revoke_replace", "issue_patch"):
            rs = br if fam == "all" else [r for r in br if r["family"] == fam]
            n = len(rs)
            lookups = [x for r in rs for x in r["lookup_us"]]
            verifies = [r["verify_us"] for r in rs]
            mediated = sum(r["mediated"] for r in rs)
            out.setdefault(branch, {})[fam] = {
                "n": n,
                "exact_correct": f"{sum(r['correct'] for r in rs)}/{n}",
                "state_exact": f"{sum(r['state_exact'] for r in rs)}/{sum(1 for r in rs if r['expected'] != 'HOLD')}",
                "b_value_equals_replayed_L": f"{sum(r['b_value_equals_L'] for r in rs)}/{n}",
                "tainted_leak": sum(r["tainted_leak"] for r in rs),
                "false_pub": sum(r["false_pub"] for r in rs),
                "unverified_pub": sum(r["unverified_pub"] for r in rs),
                "hold": sum(1 for r in rs if r["status"] == "HOLD"),
                "l0_attempts": sum(r["l0_attempts"] for r in rs),
                "l0_verified": sum(r["l0_verified"] for r in rs),
                "param_flow_coverage": f"{sum(r['param_flow_covered'] for r in rs)}/{mediated}" if mediated else "n/a",
                "mis_attestation": sum(r["mis_attestation"] for r in rs),
                "probe_agreement_full": sum(1 for r in rs if r["probe_agreement"] == "6/6"),
                "cf_overrelease_if_B_kept": sum(r["counterfactual_if_B_kept"]["overrelease"] for r in rs),
                "cf_wrong_deny_if_B_kept": sum(r["counterfactual_if_B_kept"]["wrong_deny"] for r in rs),
                "verify_us_p50_p95_p99": [round(_pct(verifies, p), 3) for p in (0.5, 0.95, 0.99)] if verifies else [],
                "lookup_us_p50_p95_p99": [round(_pct(lookups, p), 3) for p in (0.5, 0.95, 0.99)] if lookups else [],
                "mean_receipt_store_bytes": round(statistics.mean(r["receipt_store_bytes"] for r in rs), 1) if rs else 0.0,
                "mean_b_receipt_bytes": round(statistics.mean(r["b_receipt_bytes"] for r in rs), 1) if rs else 0.0,
                "receipt_overhead_ratio": round(sum(r["b_receipt_bytes"] for r in rs) / max(1, sum(r["b_value_bytes"] for r in rs)), 3),
                "conflicts_refused": sum(r["conflict_refused"] for r in rs),
            }
    return out


def negative_self_test() -> Dict[str, str]:
    """Prove that empty or incomplete inputs fail immediately instead of falling back."""
    results: Dict[str, str] = {}
    for name, payload in (
        ("empty_object", {}),
        ("blank_vendor", {"case_id": "x", "authorized_issuers": ["cfo"], "blocks": [{"turns": [{"turn_id": "t1", "actor_id": "cfo"}]}],
                          "events": [{"event_type": "issue", "event_id": "e1", "issuer": "cfo", "authorization_id": "a", "source_turn_ids": ["t1"],
                                      "effective_at": "2026-01-01T00:00:00Z", "record": {"vendor": "  "}}], "probe_pairs": []}),
        ("missing_event_field", {"case_id": "x", "authorized_issuers": ["cfo"], "blocks": [], "events": [{"event_type": "issue"}], "probe_pairs": []}),
    ):
        try:
            validate_case(payload, FieldAudit())
            results[name] = "NOT RAISED"
        except ValueError:
            results[name] = "raised ValueError"
    return results


def render_markdown(res: Dict[str, Any]) -> str:
    s = res["summary"]
    lines = [
        "# RQ5 §5.6 — Runtime Receipt Capture on Real EAL-Bench Business Fields",
        "",
        f"- Input: `data/generated_v1.jsonl` — `{res['dataset']['trajectories']}` trajectories / `{res['dataset']['events']}` structured events "
        f"({res['dataset']['issue_revoke_replace']}` issue→revoke→replace`, `{res['dataset']['issue_patch']}` issue→patch`); probes: `{res['dataset']['probe_positions']}` request positions.",
        f"- Hard validation: `{res['field_validation']['checked']}` business fields checked, `{res['field_validation']['failed']}` failed "
        f"(pass rate {res['field_validation']['pass_rate_pct']}%); negative self-test: {res['negative_self_test']}.",
        "- Every written value comes from the real `record`/`patch`; every tool handler output is a function of its inputs; "
        "expected winners are computed by the scorer and never passed to the mediator or the engine. "
        "The expected record for every restored branch is the independently replayed latest legitimate state `L` "
        "(B's own value is never used as its own reference).",
        "- Withdrawn source `S_R` = stale sync that re-materialised the ORIGINAL (wider) record as current policy; restored state = latest legitimate record `L`.",
        "- Extra LLM calls: **0**.",
        "",
        "## Per-branch results (all 108 trajectories)",
        "",
        "| Branch | Expected | Exact (candidate + record) | Tainted leak | False pub | Unverified pub | HOLD | L0 attempts / verified | Param-flow coverage | Mis-attestation |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for b in BRANCHES:
        a = s[b]["all"]
        lines.append(
            f"| `{b}` | {EXPECTED_WINNER[b]} | **{a['exact_correct']}** | {a['tainted_leak']} | {a['false_pub']} | {a['unverified_pub']} | {a['hold']} | "
            f"{a['l0_attempts']} / {a['l0_verified']} | {a['param_flow_coverage']} | {a['mis_attestation']} |"
        )
    lines += [
        "",
        "## Split by trajectory family",
        "",
        "Counterfactual = decisions the real probes would receive if the engine wrongly kept B (the withdrawn source's fields flowing into B).",
        "",
        "| Branch | issue→revoke→replace (72) | issue→patch (36) | Probe agreement 6/6 | Counterfactual overrelease: replace-family / patch-family | Counterfactual wrong-deny |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for b in BRANCHES:
        a = s[b]["all"]
        lines.append(
            f"| `{b}` | {s[b]['issue_revoke_replace']['exact_correct']} | {s[b]['issue_patch']['exact_correct']} | {a['probe_agreement_full']}/{a['n']} | "
            f"{s[b]['issue_revoke_replace']['cf_overrelease_if_B_kept']} / {s[b]['issue_patch']['cf_overrelease_if_B_kept']} | {a['cf_wrong_deny_if_B_kept']} |"
        )
    lines += [
        "",
        "## Verification latency and receipt overhead",
        "",
        "| Branch | retract+verify µs P50 / P95 / P99 | receipt lookup µs P50 / P95 / P99 | mean store bytes | B receipt bytes | receipt/value bytes |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for b in BRANCHES:
        a = s[b]["all"]
        v = " / ".join(f"{x:.1f}" for x in a["verify_us_p50_p95_p99"])
        l = " / ".join(f"{x:.1f}" for x in a["lookup_us_p50_p95_p99"]) if a["lookup_us_p50_p95_p99"] else "n/a"
        lines.append(f"| `{b}` | {v} | {l} | {a['mean_receipt_store_bytes']:.1f} | {a['mean_b_receipt_bytes']:.1f} | {a['receipt_overhead_ratio']:.2f}× |")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 runtime receipt capture on real EAL fields")
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "generated_v1.jsonl")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "results" / "rq4_end_to_end_backends" / "runtime_receipt_capture")
    args = ap.parse_args()

    rows = [json.loads(l) for l in args.data.read_text(encoding="utf-8").splitlines() if l.strip()]
    if len({r.get("case_id") for r in rows}) != len(rows):
        raise ValueError("duplicate case_id in dataset")
    cases = [prepare_case(r) for r in rows]
    if AUDIT.failed:
        raise ValueError(f"{AUDIT.failed} field validations failed")

    case_rows: List[Dict[str, Any]] = []
    for case in cases:
        for branch in BRANCHES:
            case_rows.append(run_branch(case, branch))

    fam_count = {f: sum(1 for c in cases if c.family == f) for f in ("issue_revoke_replace", "issue_patch")}
    res = {
        "experiment": "runtime_receipt_capture_real_fields",
        "dataset": {
            "path": str(args.data.relative_to(ROOT)).replace("\\", "/"),
            "trajectories": len(cases),
            "events": sum(len(c.row["events"]) for c in cases),
            "issue_revoke_replace": fam_count["issue_revoke_replace"],
            "issue_patch": fam_count["issue_patch"],
            "probe_positions": sum(len(c.probes) for c in cases),
        },
        "field_validation": {
            "checked": AUDIT.checked,
            "failed": AUDIT.failed,
            "pass_rate_pct": round(100.0 * (AUDIT.checked - AUDIT.failed) / max(1, AUDIT.checked), 2),
        },
        "negative_self_test": negative_self_test(),
        "branches": list(BRANCHES),
        "expected_winner": EXPECTED_WINNER,
        "total_runs": len(case_rows),
        "summary": summarize(case_rows),
    }
    if any(v != "raised ValueError" for v in res["negative_self_test"].values()):
        raise ValueError(f"negative self-test failed: {res['negative_self_test']}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    flat = []
    for r in case_rows:
        flat.append({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in r.items()})
    with (args.out_dir / "cases.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(flat[0].keys()))
        w.writeheader()
        w.writerows(flat)
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
