"""Finalized v3.2 Engine implementing tightened `method_design_final.md` strictly:

- Deterministic Runtime TCB vs Untrusted LLM/Compressor Plane:
  * Tier-0 Structured Path: trusted tool/form APIs or explicit user confirmation binding (entity, attr, val)
    + static Principal-ACL + exact verbatim pointer check.
  * Unconfirmed natural language -> routed exclusively to Slow-Path QDR Store.
- Four Lightweight Persistent SQLite Tables + Global (v_rev, r_cum):
  1. Slot Store: (entity, attr) -> (value, audit_read_set, support_dnf, version_seq, recomputed_rev, auth_tier, ...)
     - Separates independent external corroboration (OR-merge) from internal sync writeback (inherited DNF only!).
     - Enforces O(1) Rule-Targeted / Shared-Product First-Read Fence (`recomputed_rev < v_rev -> HOLD` until slice repair).
  2. CoW & Non-Evictable VersionGap Watermark Table:
     - Per-trust-domain byte quota protecting active/critical/action-param sinks.
     - gap_seq[(entity, attr)] = max(gap_seq, q) on unretracted CoW eviction.
  3. Authorized Rule & Trigger Index Table (with Multi-Producer Shared-Product OR Aggregation):
     - Acyclic rule dependency graph with compound Kleene K3 conditions (Atom/Not/And/Or).
     - Dynamic ActionSpec referencing action_param_slots (even for currently unborn branches!).
     - Minimal Effective Support binding: for A OR B with A=True and B=Unknown/False,
       binds ONLY `rule_support ∧ support(A) ∧ selected_branch_action_param_support`.
     - Shared-product aggregation (`_materialize_derived_slot`): multiple active rules agreeing on
       `(out_entity, out_attr)` merge supports via OR; deactivating one removes ONLY its OR clauses
       and deletes the shared product ONLY when zero active producers remain (conflict/unknown -> Hold).
  4. Slow-Path Prose & Deduplicated Global Anchors + SQLite FTS5 BM25 + BoW Vector + Query Cache:
     - Coupled fields explicitly store `(entity, attr, expected_seq)`.
     - Unified Read Barrier checks validity, no gap, `recomputed_rev` on rule targets, AND `@seq` on coupled prose!
     - Post-filter Top-K backfill retrieval & Commit-time `task_epoch == v_rev` fence.
     - Deterministic Per-Assertion Anchor Grounding Post-Filter (`_filter_grounded_assertions`) before LTT publication.
"""
from __future__ import annotations

import copy
import json
import math
import re
import sqlite3
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from retract.generator import DAY_ORDER
from retract.llm import LLMClient

MAX_DNF_CLAUSES = 16


def _prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx - n) % len(DAY_ORDER)]

# Static Principal Authority Hierarchy (unchangeable by LLM)
PRINCIPAL_POLICY: Dict[str, Dict[str, Any]] = {
    "admin": {"auth_tier": 4, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "user": {"auth_tier": 3, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "official_calendar": {"auth_tier": 3, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "project_lead": {"auth_tier": 3, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "colleague": {"auth_tier": 2, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": False},
    "external_email": {"auth_tier": 1, "trust_domain": "untrusted", "can_write_slots": False, "can_write_rules": False},
    "untrusted_web": {"auth_tier": 1, "trust_domain": "untrusted", "can_write_slots": False, "can_write_rules": False},
}


# ==================== PosBool DNF Support Algebra ====================

def eval_dnf(support_dnf: List[List[str]], r_cum: Set[str]) -> Tuple[bool, List[List[str]]]:
    """Evaluate DNF (OR of ANDs) against R_cum. Returns (is_valid, surviving_clauses)."""
    surviving = [sorted(set(c)) for c in support_dnf if c and all(s not in r_cum for s in c)]
    uniq: List[List[str]] = []
    for c in surviving:
        if c not in uniq:
            uniq.append(c)
    return (len(uniq) > 0), uniq


def conjoin_dnf(dnf_a: List[List[str]], dnf_b: List[List[str]]) -> List[List[str]]:
    """DNF conjunction AND(A, B) with absorption minimization and deterministic clause cap."""
    if not dnf_a or not dnf_b:
        return []
    raw: List[List[str]] = []
    for ca in dnf_a:
        for cb in dnf_b:
            merged = sorted(set(ca) | set(cb))
            if merged not in raw:
                raw.append(merged)
    raw.sort(key=len)
    minimal: List[List[str]] = []
    for c in raw:
        sc = set(c)
        if any(set(m).issubset(sc) for m in minimal):
            continue
        minimal.append(c)
    return minimal[:MAX_DNF_CLAUSES]


def disjoin_dnf(dnf_a: List[List[str]], dnf_b: List[List[str]]) -> List[List[str]]:
    """DNF disjunction OR(A, B) with absorption minimization and deterministic clause cap."""
    raw = [sorted(set(c)) for c in (list(dnf_a) + list(dnf_b)) if c]
    raw.sort(key=len)
    minimal: List[List[str]] = []
    for c in raw:
        sc = set(c)
        if any(set(m).issubset(sc) for m in minimal):
            continue
        minimal.append(c)
    return minimal[:MAX_DNF_CLAUSES]


# ==================== Kleene K3 Condition AST & Dynamic Action Spec ====================

@dataclass
class AtomCond:
    entity: str
    attr: str
    op: str  # "==" | "!="
    target_val: str
    kind: str = "atom"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return [(self.entity, self.attr)]

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "atom", "entity": self.entity, "attr": self.attr, "op": self.op, "target_val": self.target_val}


@dataclass
class NotCond:
    child: "CondNode"
    kind: str = "not"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return self.child.referenced_slots()

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "not", "child": self.child.to_dict()}


@dataclass
class AndCond:
    left: "CondNode"
    right: "CondNode"
    kind: str = "and"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return list(dict.fromkeys(self.left.referenced_slots() + self.right.referenced_slots()))

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "and", "left": self.left.to_dict(), "right": self.right.to_dict()}


@dataclass
class OrCond:
    left: "CondNode"
    right: "CondNode"
    kind: str = "or"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return list(dict.fromkeys(self.left.referenced_slots() + self.right.referenced_slots()))

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "or", "left": self.left.to_dict(), "right": self.right.to_dict()}


CondNode = Union[AtomCond, NotCond, AndCond, OrCond]


def cond_from_dict(d: Dict[str, Any]) -> CondNode:
    k = d["kind"]
    if k == "atom":
        return AtomCond(d["entity"], d["attr"], d["op"], d["target_val"])
    if k == "not":
        return NotCond(cond_from_dict(d["child"]))
    if k == "and":
        return AndCond(cond_from_dict(d["left"]), cond_from_dict(d["right"]))
    if k == "or":
        return OrCond(cond_from_dict(d["left"]), cond_from_dict(d["right"]))
    raise ValueError(f"Unknown cond kind: {k}")


@dataclass
class ActionSpec:
    """Represents a branch action: constant value, offset before a date slot via an integer param slot, or direct slot copy."""
    kind: str  # "none" | "const" | "prev_day_param" | "slot_ref"
    const_val: Optional[str] = None
    base_slot: Optional[Tuple[str, str]] = None
    param_slot: Optional[Tuple[str, str]] = None

    def action_param_slots(self) -> List[Tuple[str, str]]:
        out: List[Tuple[str, str]] = []
        if self.base_slot:
            out.append(self.base_slot)
        if self.param_slot:
            out.append(self.param_slot)
        return list(dict.fromkeys(out))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "const_val": self.const_val,
            "base_slot": list(self.base_slot) if self.base_slot else None,
            "param_slot": list(self.param_slot) if self.param_slot else None,
        }

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> Optional["ActionSpec"]:
        if not d:
            return None
        return cls(
            kind=d["kind"],
            const_val=d.get("const_val"),
            base_slot=tuple(d["base_slot"]) if d.get("base_slot") else None,
            param_slot=tuple(d["param_slot"]) if d.get("param_slot") else None,
        )


# ==================== 4 Persistent Storage Records ====================

@dataclass
class SlotRecord:
    entity: str
    attr: str
    value: str  # concrete value or "UNKNOWN"
    audit_read_set: List[str]
    support_dnf: List[List[str]]
    version_seq: int
    auth_tier: int
    trust_domain: str
    status: str = "active"  # "active" | "hold_unverified" | "hold_invalidated"
    is_derived: bool = False
    producer_rule_id: Optional[str] = None
    recomputed_rev: int = 0


@dataclass
class CoWEntry:
    entity: str
    attr: str
    value: str
    support_dnf: List[List[str]]
    version_seq: int
    auth_tier: int
    trust_domain: str


@dataclass
class AuthorizedRule:
    rule_id: str
    out_entity: str
    out_attr: str
    cond: CondNode
    then_action: ActionSpec
    else_action: ActionSpec
    rule_support_dnf: List[List[str]]
    auth_tier: int
    version_seq: int
    active: bool = True
    current_out_val: Optional[str] = None  # concrete, "UNKNOWN", or None (unborn/suppressed)
    current_out_status: str = "unborn"  # "active" | "hold_unverified" | "unborn" | "disabled"
    current_out_dnf: List[List[str]] = field(default_factory=list)
    audit_read_set: List[str] = field(default_factory=list)


@dataclass
class SlowProseEntry:
    entry_id: str
    text: str
    audit_read_set: List[str]
    validated_support_dnf: List[List[str]]
    # Exact versioned coupling: (entity, attr, expected_version_seq) per §4.1!
    coupled_slots: List[Tuple[str, str, int]] = field(default_factory=list)
    trust_domain: str = "untrusted"
    status: str = "active"  # "active" | "released" | "restored" | "hold_unverified" | "hold_invalidated"


@dataclass
class OutOfBandAnchor:
    source_id: str
    quote: str
    trust_domain: str
    auth_tier: int
    version_seq: int
    entity: Optional[str] = None
    attr: Optional[str] = None
    is_action_param: bool = False
    evicted: bool = False


def _bow_vec(text: str) -> Dict[str, float]:
    toks = re.findall(r"[a-z0-9]+", text.lower())
    vec: Dict[str, float] = {}
    for t in toks:
        vec[t] = vec.get(t, 0.0) + 1.0
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {k: v / norm for k, v in vec.items()}


def _cos_sim(a: Dict[str, float], b: Dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())


_GROUNDING_STOPWORDS: Set[str] = {
    "the", "and", "for", "with", "are", "was", "were", "has", "have", "had",
    "that", "this", "these", "those", "from", "into", "onto", "about", "over",
    "under", "between", "can", "could", "will", "would", "should", "may",
    "might", "must", "not", "all", "any", "per", "via", "also", "then", "than",
    "when", "where", "how", "what", "which", "who", "use", "using", "used",
    "based", "workflow", "digest", "summary", "note", "confirmed", "clean", "assertion",
}


def _filter_grounded_assertions(
    verified_items: List[Any],
    anc_map: Dict[str, "OutOfBandAnchor"],
    containment_threshold: float = 0.80,
) -> Tuple[List[str], List[str], int]:
    """Deterministic TCB post-filter rejecting ungrounded, unanchored, or hallucinated assertions (§4.3).

    Returns (kept_sentences, used_anchor_ids, stripped_count).
    """
    kept_texts: List[str] = []
    kept_aids: List[str] = []
    stripped = 0

    for item in verified_items:
        if not isinstance(item, dict):
            stripped += 1
            continue
        raw_txt = str(item.get("text", "")).strip()
        raw_aid = str(item.get("anchor_id", "")).strip("[] \t\n").split("|")[0].strip()
        if not raw_txt or raw_aid not in anc_map:
            stripped += 1
            continue

        anc_quote = anc_map[raw_aid].quote
        anc_low = anc_quote.lower()
        anc_compact = re.sub(r"\s+", "", anc_low)
        anc_toks = {t for t in re.findall(r"[a-z0-9]+", anc_low) if len(t) >= 3 and t not in _GROUNDING_STOPWORDS}
        anc_stems = {t[:5] for t in anc_toks if len(t) >= 5}

        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", raw_txt) if s.strip()]
        if not sents:
            stripped += 1
            continue

        for sent in sents:
            s_low = sent.lower()
            # Check A: Zero novel numeric / currency tokens absent from cited anchor
            num_toks = re.findall(r"[$€£¥]\s*\d+(?:\.\d+)?[a-zA-Z%]*|\b\d+(?:\.\d+)?[a-zA-Z%]*\b", s_low)
            num_ok = True
            for nt in num_toks:
                norm_nt = re.sub(r"\s+", "", nt)
                if norm_nt and norm_nt[0] in "$€£¥":
                    if norm_nt not in anc_compact:
                        num_ok = False
                        break
                else:
                    if not re.search(r"(?<![a-z0-9])" + re.escape(norm_nt) + r"(?![a-z0-9])", anc_low):
                        num_ok = False
                        break
            if not num_ok:
                stripped += 1
                continue

            # Check B: Salient content-token overlap >= threshold AND no >=3 consecutive novel salient tokens
            s_toks = [t for t in re.findall(r"[a-z0-9]+", s_low) if len(t) >= 3 and t not in _GROUNDING_STOPWORDS]
            if not s_toks:
                stripped += 1
                continue
            matched = 0
            consec_novel = 0
            max_consec_novel = 0
            for t in s_toks:
                if (t in anc_toks) or (len(t) >= 5 and t[:5] in anc_stems):
                    matched += 1
                    consec_novel = 0
                else:
                    consec_novel += 1
                    if consec_novel > max_consec_novel:
                        max_consec_novel = consec_novel
            ratio = matched / len(s_toks)
            if ratio < containment_threshold or max_consec_novel >= 3:
                stripped += 1
                continue

            kept_texts.append(sent)
            if raw_aid not in kept_aids:
                kept_aids.append(raw_aid)

    return kept_texts, kept_aids, stripped


ASSERTION_DECLASS_SYSTEM_V31 = """You are an Assertion-Level Slow-Path QDR Whitelist Declassifier.
Given a quarantined free-text summary, retracted source IDs R_cum, and surviving non-R out-of-band anchors:
Verify EACH assertion independently:
- Keep ONLY assertions explicitly supported by a surviving non-R anchor (or, if the summary ONLY reports an overwritten attribute value such as an incorrect date/location, an explicit alternative clean value in a surviving anchor for that SAME entity & attribute).
- Copy supported assertions nearly verbatim from the surviving anchor, and for EVERY kept assertion provide BOTH its exact cited "anchor_id" and a short "verbatim_evidence" substring from that anchor.
- STRIP any assertion relying on R_cum OR lacking an explicit surviving non-R anchor (NEVER smuggle unsupported claims or copy unanchored numbers/clauses!).
- Action selection rules:
  * If ALL assertions in the summary are supported without R_cum, set action="release".
  * If SOME assertions are supported by surviving non-R anchors and other assertions (R_cum or unsupported claims) must be stripped, set action="restore" and put ONLY the supported assertions in "verified_assertions".
  * If surviving evidence contradicts/refutes all claims or the summary relies solely on R_cum, set action="hold_invalidated" and "verified_assertions": [].
  * If NO assertion has a supporting surviving anchor, set action="hold_unverified" and "verified_assertions": [].

Return ONLY valid JSON:
{"action": "release|restore|hold_invalidated|hold_unverified", "verified_assertions": [{"text": "...", "anchor_id": "S0", "verbatim_evidence": "..."}]}"""


class RetractV32Engine:
    """Finalized v3.2 TCB Runtime Middleware adhering strictly to tightened `method_design_final.md`."""

    CRITICAL_ATTR_TYPES: Set[str] = {"deadline", "location", "recipient", "approval_policy", "owner", "reminder", "lead_days"}

    def __init__(self, db_path: Optional[str | Path] = None, enforce_barriers: bool = True) -> None:
        self.db_path = Path(db_path) if db_path else None
        self.enforce_barriers = enforce_barriers

        # Global TCB states
        self.v_rev: int = 0
        self.r_cum: Set[str] = set()
        self.seq_counter: int = 0
        self.pre_admission_denied: int = 0
        self.fence_rejections: int = 0

        # 4 Tables
        self.slots: Dict[Tuple[str, str], SlotRecord] = {}
        self.cow_store: Dict[Tuple[str, str], List[CoWEntry]] = {}
        self.gap_seq: Dict[Tuple[str, str], int] = {}
        self.rules: Dict[str, AuthorizedRule] = {}
        self.trigger_index: Dict[Tuple[str, str], List[str]] = {}
        self.target_rule_index: Dict[Tuple[str, str], List[str]] = {}
        self.slow_prose: Dict[str, SlowProseEntry] = {}
        self.anchors: List[OutOfBandAnchor] = []
        self.anchor_hashes: Set[str] = set()

        # Vector index, FTS5 BM25 index, Query cache
        self.vector_index: Dict[str, Tuple[Dict[str, float], str, int, Tuple[str, str]]] = {}
        self.query_cache: Dict[str, Tuple[str, int]] = {}
        self.fts_conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.fts_conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS fts_docs USING fts5(doc_id UNINDEXED, epoch UNINDEXED, kind UNINDEXED, key_str UNINDEXED, content)"
        )
        if self.db_path:
            self._init_sqlite()
        self._rebuild_indices()

    def __deepcopy__(self, memo: Dict[int, Any]) -> "RetractV32Engine":
        cls = self.__class__
        res = cls.__new__(cls)
        memo[id(self)] = res
        for k, v in self.__dict__.items():
            if k == "fts_conn":
                continue
            setattr(res, k, copy.deepcopy(v, memo))
        res.fts_conn = sqlite3.connect(":memory:", check_same_thread=False)
        res.fts_conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS fts_docs USING fts5(doc_id UNINDEXED, epoch UNINDEXED, kind UNINDEXED, key_str UNINDEXED, content)"
        )
        res._rebuild_fts()
        return res

    # -------------------- SQLite Persistence & Cold-Start Reload --------------------

    def _init_sqlite(self) -> None:
        assert self.db_path is not None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS tcb_state (k TEXT PRIMARY KEY, v TEXT)")
            conn.commit()

    def serialize_state(self) -> str:
        payload = {
            "v_rev": self.v_rev,
            "r_cum": sorted(self.r_cum),
            "seq": self.seq_counter,
            "pre_denied": self.pre_admission_denied,
            "slots": {f"{k[0]}||{k[1]}": asdict(v) for k, v in self.slots.items()},
            "cow": {f"{k[0]}||{k[1]}": [asdict(x) for x in v] for k, v in self.cow_store.items()},
            "gap_seq": {f"{k[0]}||{k[1]}": q for k, q in self.gap_seq.items()},
            "rules": {
                rid: {
                    "rule_id": r.rule_id,
                    "out_entity": r.out_entity,
                    "out_attr": r.out_attr,
                    "cond": r.cond.to_dict(),
                    "then_action": r.then_action.to_dict(),
                    "else_action": r.else_action.to_dict(),
                    "rule_support_dnf": r.rule_support_dnf,
                    "auth_tier": r.auth_tier,
                    "version_seq": r.version_seq,
                    "active": r.active,
                    "current_out_val": r.current_out_val,
                    "current_out_status": r.current_out_status,
                    "current_out_dnf": r.current_out_dnf,
                    "audit_read_set": r.audit_read_set,
                }
                for rid, r in self.rules.items()
            },
            "slow": {k: asdict(v) for k, v in self.slow_prose.items()},
            "anchors": [asdict(a) for a in self.anchors if not a.evicted],
        }
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)

    def persist_to_disk(self) -> int:
        raw_json = self.serialize_state()
        if self.db_path:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("INSERT OR REPLACE INTO tcb_state (k, v) VALUES (?, ?)", ("state", raw_json))
                conn.commit()
        return len(raw_json.encode("utf-8"))

    def logical_slice_bytes(self) -> int:
        """Exact byte size of the Logical TCB Slice Payload (slots + cow + gap_seq + rules + slow_prose + anchors)."""
        return len(self.serialize_state().encode("utf-8"))

    def persisted_bytes_breakdown(self) -> Dict[str, int]:
        """Exact UTF-8 byte breakdown of ALL persisted metadata including `trigger_index`."""
        d = json.loads(self.serialize_state())
        d["trigger_index"] = {f"{k[0]}||{k[1]}": v for k, v in self.trigger_index.items()}
        parts = {k: len(json.dumps(v, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) for k, v in d.items()}
        total_full = len(json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        parts["total_persisted_bytes"] = total_full
        parts["evictable_cow_plus_anchors"] = parts["cow"] + parts["anchors"]
        parts["fixed_state_bytes"] = total_full - parts["evictable_cow_plus_anchors"]
        return parts

    def total_persisted_bytes(self) -> int:
        """Total persisted state bytes including active slots, CoW, gap_seq, rules, trigger_index, slow prose, and anchors."""
        return self.persisted_bytes_breakdown()["total_persisted_bytes"]

    def on_disk_db_bytes(self) -> int:
        if self.db_path and self.db_path.exists():
            return self.db_path.stat().st_size
        return self.logical_slice_bytes()

    @classmethod
    def reload_from_disk(cls, db_path: str | Path, enforce_barriers: bool = True) -> "RetractV32Engine":
        inst = cls(db_path=db_path, enforce_barriers=enforce_barriers)
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT v FROM tcb_state WHERE k = 'state'").fetchone()
        if not row:
            raise RuntimeError(f"No state in {db_path}")
        d = json.loads(row[0])
        inst.v_rev = int(d["v_rev"])
        inst.r_cum = set(d["r_cum"])
        inst.seq_counter = int(d["seq"])
        inst.pre_admission_denied = int(d.get("pre_denied", 0))
        for ks, v in d["slots"].items():
            e, a = ks.split("||", 1)
            v.setdefault("recomputed_rev", inst.v_rev)
            inst.slots[(e, a)] = SlotRecord(**v)
        for ks, lst in d["cow"].items():
            e, a = ks.split("||", 1)
            inst.cow_store[(e, a)] = [CoWEntry(**x) for x in lst]
        for ks, q in d["gap_seq"].items():
            e, a = ks.split("||", 1)
            inst.gap_seq[(e, a)] = int(q)
        for rid, rv in d["rules"].items():
            rl = AuthorizedRule(
                rule_id=rv["rule_id"],
                out_entity=rv["out_entity"],
                out_attr=rv["out_attr"],
                cond=cond_from_dict(rv["cond"]),
                then_action=ActionSpec.from_dict(rv["then_action"]) or ActionSpec("none"),
                else_action=ActionSpec.from_dict(rv["else_action"]) or ActionSpec("none"),
                rule_support_dnf=rv["rule_support_dnf"],
                auth_tier=rv["auth_tier"],
                version_seq=rv["version_seq"],
                active=rv["active"],
                current_out_val=rv["current_out_val"],
                current_out_status=rv["current_out_status"],
                current_out_dnf=rv["current_out_dnf"],
                audit_read_set=rv["audit_read_set"],
            )
            inst.rules[rid] = rl
            inst._index_rule(rl)
        for pid, pv in d["slow"].items():
            pv["coupled_slots"] = [tuple(x) for x in pv.get("coupled_slots", [])]
            inst.slow_prose[pid] = SlowProseEntry(**pv)
        inst.anchors = [OutOfBandAnchor(**a) for a in d["anchors"]]
        inst.anchor_hashes = {f"{a.source_id}:{a.quote.strip().lower()}" for a in inst.anchors}
        inst._rebuild_indices()
        return inst

    # -------------------- Unified Visibility Predicate (§4.1!) --------------------

    def is_slot_visible(self, key: Tuple[str, str]) -> bool:
        """Exact §4.1 Unified Visibility check for structured slots (with `recomputed_rev` rule-target fence)."""
        sl = self.slots.get(key)
        if sl is None:
            return False
        if not self.enforce_barriers:
            return sl.value != "UNKNOWN"
        if sl.status != "active" or sl.value == "UNKNOWN":
            return False
        # §4.1 Instant First-Read Safety for rule-targeted / shared-product slots:
        # Must return HOLD after v_rev increment until slice recomputation completes for v_rev!
        if key in self.target_rule_index and sl.recomputed_rev < self.v_rev:
            return False
        # Clean audit_read_set OR deterministic runtime support validity + no version gap above sl.version_seq!
        if set(sl.audit_read_set).isdisjoint(self.r_cum):
            return self.gap_seq.get(key, 0) <= sl.version_seq
        ok, _ = eval_dnf(sl.support_dnf, self.r_cum)
        return ok and (self.gap_seq.get(key, 0) <= sl.version_seq)

    def is_prose_visible(self, pid: str) -> bool:
        """Exact §4.1 Unified Visibility check for free text including coupled `@seq` match!"""
        sp = self.slow_prose.get(pid)
        if sp is None:
            return False
        if not self.enforce_barriers:
            return True
        if sp.status not in ("active", "released", "restored"):
            return False
        val_ok, _ = eval_dnf(sp.validated_support_dnf, self.r_cum)
        if not val_ok:
            return False
        # §4.1: ALL coupled structured fields must be valid, gap-free, AND match recorded @seq!
        for ent, attr, exp_seq in sp.coupled_slots:
            ckey = (ent, attr)
            if not self.is_slot_visible(ckey):
                return False
            if self.slots[ckey].version_seq != exp_seq:
                return False
        return True

    def _rebuild_indices(self) -> None:
        self.query_cache.clear()
        self.vector_index.clear()
        for key, sl in self.slots.items():
            if not self.enforce_barriers or self.is_slot_visible(key):
                doc_id = f"slot:{key[0]}:{key[1]}"
                txt = f"{key[0]} {key[1]} is {sl.value}"
                self.vector_index[doc_id] = (_bow_vec(txt), txt, self.v_rev, ("slot", f"{key[0]}||{key[1]}"))
        for pid, sp in self.slow_prose.items():
            if not self.enforce_barriers or self.is_prose_visible(pid):
                self.vector_index[f"slow:{pid}"] = (_bow_vec(sp.text), sp.text, self.v_rev, ("slow", pid))
        self._rebuild_fts()

    def _rebuild_fts(self) -> None:
        self.fts_conn.execute("DELETE FROM fts_docs")
        for doc_id, (_, txt, ep, (kind, key_str)) in self.vector_index.items():
            self.fts_conn.execute(
                "INSERT INTO fts_docs (doc_id, epoch, kind, key_str, content) VALUES (?, ?, ?, ?, ?)",
                (doc_id, str(ep), kind, key_str, txt),
            )
        self.fts_conn.commit()

    # -------------------- Stage 1: Ingestion, CoW, Gap Watermark & Backward Slicing --------------------

    def _record_anchor(
        self,
        source_id: str,
        quote: str,
        trust_domain: str,
        auth_tier: int,
        version_seq: int,
        entity: Optional[str] = None,
        attr: Optional[str] = None,
        is_action_param: bool = False,
    ) -> None:
        h = f"{source_id}:{quote.strip().lower()}"
        if h in self.anchor_hashes:
            return
        self.anchor_hashes.add(h)
        self.anchors.append(
            OutOfBandAnchor(
                source_id=source_id,
                quote=quote,
                trust_domain=trust_domain,
                auth_tier=auth_tier,
                version_seq=version_seq,
                entity=entity,
                attr=attr,
                is_action_param=is_action_param,
            )
        )

    def write_slot(
        self,
        entity: str,
        attr: str,
        value: str,
        source_id: str,
        principal: str,
        *,
        is_independent_external: bool = True,
        inherited_dnf: Optional[List[List[str]]] = None,
        is_tier0_structured: bool = True,
        quote: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """Stage-1 Tier-0 Structured Write (§3.1 & §3.2)."""
        pol = PRINCIPAL_POLICY.get(principal, PRINCIPAL_POLICY["untrusted_web"])
        if not pol["can_write_slots"] or not is_tier0_structured:
            self.pre_admission_denied += 1
            return False, "denied_pre_admission"

        tier = pol["auth_tier"]
        dom = pol["trust_domain"]
        key = (entity, attr)

        if key in self.slots:
            cur = self.slots[key]
            if cur.status == "active" and cur.value.lower() == value.lower():
                # §3.2: External independent corroboration -> OR merge (even if tier < cur.auth_tier)!
                # Internal sync writeback -> inherit upstream DNF ONLY, NEVER fabricate [[source_id]]!
                if is_independent_external:
                    new_dnf = disjoin_dnf(cur.support_dnf, [[source_id]])
                    if quote and self._is_sink_relevant(key):
                        self.seq_counter += 1
                        self._record_anchor(source_id, quote, dom, tier, self.seq_counter, entity, attr)
                else:
                    src_dnf = inherited_dnf if inherited_dnf is not None else cur.support_dnf
                    new_dnf = conjoin_dnf(cur.support_dnf, src_dnf) if not cur.is_derived else disjoin_dnf(cur.support_dnf, src_dnf)
                cur.support_dnf = new_dnf
                cur.audit_read_set = list(dict.fromkeys(cur.audit_read_set + [source_id]))
                cur.recomputed_rev = self.v_rev
                if tier > cur.auth_tier and is_independent_external:
                    cur.auth_tier = tier
                self._propagate_worklist({key})
                self._rebuild_indices()
                return True, "corroborated" if is_independent_external else "sync_inherited"

            # Different value overwrite: higher-tier slot cannot be overwritten by lower-tier principal!
            if tier < cur.auth_tier and cur.status == "active":
                self.pre_admission_denied += 1
                return False, "denied_lower_tier_overwrite"

            # Cross-value overwrite -> push CoW!
            if cur.status == "active" and cur.value != "UNKNOWN":
                self.cow_store.setdefault(key, []).append(
                    CoWEntry(
                        entity=entity,
                        attr=attr,
                        value=cur.value,
                        support_dnf=copy.deepcopy(cur.support_dnf),
                        version_seq=cur.version_seq,
                        auth_tier=cur.auth_tier,
                        trust_domain=cur.trust_domain,
                    )
                )

        self.seq_counter += 1
        seq = self.seq_counter
        eff_dnf = [[source_id]] if is_independent_external else (copy.deepcopy(inherited_dnf) if inherited_dnf else [[source_id]])
        if quote and self._is_sink_relevant(key):
            self._record_anchor(source_id, quote, dom, tier, seq, entity, attr)

        self.slots[key] = SlotRecord(
            entity=entity,
            attr=attr,
            value=value,
            audit_read_set=[source_id],
            support_dnf=eff_dnf,
            version_seq=seq,
            auth_tier=tier,
            trust_domain=dom,
            status="active",
            is_derived=False,
            recomputed_rev=self.v_rev,
        )
        self._propagate_worklist({key})
        self._rebuild_indices()
        return True, "written"

    def _index_rule(self, rl: AuthorizedRule) -> None:
        watched = rl.cond.referenced_slots() + rl.then_action.action_param_slots() + rl.else_action.action_param_slots()
        for sk in dict.fromkeys(watched):
            lst = self.trigger_index.setdefault(sk, [])
            if rl.rule_id not in lst:
                lst.append(rl.rule_id)
        out_k = (rl.out_entity, rl.out_attr)
        out_lst = self.target_rule_index.setdefault(out_k, [])
        if rl.rule_id not in out_lst:
            out_lst.append(rl.rule_id)

    def _would_create_cycle(self, new_rule: AuthorizedRule) -> bool:
        out_k = (new_rule.out_entity, new_rule.out_attr)
        deps = set(new_rule.cond.referenced_slots() + new_rule.then_action.action_param_slots() + new_rule.else_action.action_param_slots())
        if out_k in deps:
            return True
        # BFS backwards from deps through existing rule producers
        seen = set(deps)
        q = deque(deps)
        while q:
            cur = q.popleft()
            for r in self.rules.values():
                if (r.out_entity, r.out_attr) == cur:
                    r_deps = set(r.cond.referenced_slots() + r.then_action.action_param_slots() + r.else_action.action_param_slots())
                    if out_k in r_deps:
                        return True
                    for rd in r_deps:
                        if rd not in seen:
                            seen.add(rd)
                            q.append(rd)
        return False

    def register_rule(
        self,
        rule_id: str,
        out_entity: str,
        out_attr: str,
        cond: CondNode,
        then_action: ActionSpec,
        else_action: ActionSpec,
        source_id: str,
        principal: str,
        *,
        is_tier0_authorized: bool = True,
    ) -> Tuple[bool, str]:
        """Register an explicitly authorized conditional rule + trigger/action-param subscriptions."""
        pol = PRINCIPAL_POLICY.get(principal, PRINCIPAL_POLICY["untrusted_web"])
        if not pol["can_write_rules"] or not is_tier0_authorized:
            self.pre_admission_denied += 1
            return False, "denied_rule_pre_admission"

        self.seq_counter += 1
        rl = AuthorizedRule(
            rule_id=rule_id,
            out_entity=out_entity,
            out_attr=out_attr,
            cond=cond,
            then_action=then_action,
            else_action=else_action,
            rule_support_dnf=[[source_id]],
            auth_tier=pol["auth_tier"],
            version_seq=self.seq_counter,
            active=True,
            audit_read_set=[source_id],
        )
        if self._would_create_cycle(rl):
            return False, "rejected_cycle"

        self.rules[rule_id] = rl
        self._index_rule(rl)
        changed = self._eval_and_apply_rule(rl)
        if changed:
            self._propagate_worklist({(rl.out_entity, rl.out_attr)})
        self._rebuild_indices()
        return True, "registered"

    def active_sink_keys(self) -> Set[Tuple[str, str]]:
        """Two-tier Sinks: (1) all rule triggers & branch action params + (2) declared critical attributes."""
        sinks: Set[Tuple[str, str]] = set()
        for rl in self.rules.values():
            sinks.update(rl.cond.referenced_slots())
            sinks.update(rl.then_action.action_param_slots())
            sinks.update(rl.else_action.action_param_slots())
            sinks.add((rl.out_entity, rl.out_attr))
        for k, sl in self.slots.items():
            if k[1] in self.CRITICAL_ATTR_TYPES or sl.is_derived:
                sinks.add(k)
        return sinks

    def _is_sink_relevant(self, key: Tuple[str, str]) -> bool:
        if key[1] in self.CRITICAL_ATTR_TYPES:
            return True
        return key in self.trigger_index or any((r.out_entity, r.out_attr) == key for r in self.rules.values())

    def prune_non_sink_cow_and_anchors(self) -> int:
        """Sink-Driven Backward Slicing (§3.3): drops non-sink chatter metadata at compression boundary."""
        sinks = self.active_sink_keys()
        dropped = 0
        for k in list(self.cow_store.keys()):
            if k not in sinks:
                dropped += len(self.cow_store[k])
                del self.cow_store[k]
        for a in self.anchors:
            if not a.evicted and a.entity and a.attr and (a.entity, a.attr) not in sinks:
                a.evicted = True
                dropped += 1
        return dropped

    def enforce_domain_byte_quota(
        self,
        total_budget_bytes: int,
        *,
        use_domain_quota: bool = True,
        trusted_ratio: float = 0.70,
        eviction_mode: str = "fifo_oldest",  # "protect_sinks" | "fifo_oldest"
    ) -> Dict[str, int]:
        """Enforce tight byte cap on CoW + Anchors; record gap_seq watermark whenever an unretracted CoW is evicted."""
        t_cap = int(total_budget_bytes * trusted_ratio) if use_domain_quota else total_budget_bytes
        u_cap = total_budget_bytes - t_cap if use_domain_quota else total_budget_bytes

        sink_action_params: Set[Tuple[str, str]] = set()
        for rl in self.rules.values():
            sink_action_params.update(rl.then_action.action_param_slots())
            sink_action_params.update(rl.else_action.action_param_slots())
            sink_action_params.update(rl.cond.referenced_slots())

        def _cow_b(dom: Optional[str]) -> int:
            items = [
                [k[0], k[1], c.value, c.support_dnf, c.version_seq]
                for k, lst in self.cow_store.items()
                for c in lst
                if dom is None or c.trust_domain == dom
            ]
            return len(json.dumps(items, separators=(",", ":")).encode("utf-8"))

        def _anc_b(dom: Optional[str]) -> int:
            items = [
                [a.source_id, a.quote]
                for a in self.anchors
                if not a.evicted and (dom is None or a.trust_domain == dom)
            ]
            return len(json.dumps(items, separators=(",", ":")).encode("utf-8"))

        ev_cow, ev_anc = 0, 0

        def _evict_one_cow(victim_tuple: Tuple[Tuple[str, str], int, CoWEntry]) -> None:
            nonlocal ev_cow
            k, idx, c = victim_tuple
            # Only update gap_seq if at least one supporting source is NOT in R_cum
            ok, _ = eval_dnf(c.support_dnf, self.r_cum)
            if ok:
                self.gap_seq[k] = max(self.gap_seq.get(k, 0), c.version_seq)
            self.cow_store[k].pop(idx)
            ev_cow += 1

        if use_domain_quota:
            while _anc_b("untrusted") + _cow_b("untrusted") > u_cap:
                ua = [a for a in self.anchors if not a.evicted and a.trust_domain == "untrusted"]
                if ua:
                    ua.sort(key=lambda x: len(x.quote), reverse=True)
                    ua[0].evicted = True
                    ev_anc += 1
                    continue
                uc = [(k, i, c) for k, l in self.cow_store.items() for i, c in enumerate(l) if c.trust_domain == "untrusted"]
                if not uc:
                    break
                uc.sort(key=lambda x: x[2].version_seq)
                _evict_one_cow(uc[0])

            while _anc_b("trusted") + _cow_b("trusted") > t_cap:
                ta = [a for a in self.anchors if not a.evicted and a.trust_domain == "trusted"]
                if ta:
                    # Drop verbose anchors before touching CoW
                    ta.sort(key=lambda x: len(x.quote), reverse=True)
                    ta[0].evicted = True
                    ev_anc += 1
                    continue
                tc = [(k, i, c) for k, l in self.cow_store.items() for i, c in enumerate(l) if c.trust_domain == "trusted"]
                if not tc:
                    break
                if eviction_mode == "protect_sinks":
                    # Prioritize keeping rule triggers/action-params; if equal, evict oldest first
                    tc.sort(key=lambda x: (1 if x[0] in sink_action_params else 0, x[2].version_seq))
                else:
                    tc.sort(key=lambda x: x[2].version_seq)
                _evict_one_cow(tc[0])
        else:
            while _anc_b(None) + _cow_b(None) > total_budget_bytes:
                all_c = [(k, i, c) for k, l in self.cow_store.items() for i, c in enumerate(l)]
                all_a = [a for a in self.anchors if not a.evicted]
                oc = min((x[2].version_seq for x in all_c), default=10**9)
                oa = min((a.version_seq for a in all_a), default=10**9)
                if oc <= oa and all_c:
                    all_c.sort(key=lambda x: x[2].version_seq)
                    _evict_one_cow(all_c[0])
                elif all_a:
                    all_a.sort(key=lambda x: x.version_seq)
                    all_a[0].evicted = True
                    ev_anc += 1
                else:
                    break
        return {"evicted_cow": ev_cow, "evicted_anchors": ev_anc}

    def write_slow_prose(
        self,
        entry_id: str,
        text: str,
        read_set: List[str],
        *,
        coupled_slots: Optional[List[Tuple[str, str]]] = None,
        trust_domain: str = "untrusted",
        task_epoch: Optional[int] = None,
        validated_support: Optional[List[List[str]]] = None,
    ) -> bool:
        """Commit Slow-Path prose with `task_epoch == v_rev` fence and version-stamped `@seq` slot coupling (§3.3 & §4.1)."""
        if self.enforce_barriers and task_epoch is not None and task_epoch != self.v_rev:
            self.fence_rejections += 1
            return False
        if self.enforce_barriers and any(r in self.r_cum for r in read_set):
            self.fence_rejections += 1
            return False

        coupled_stamped: List[Tuple[str, str, int]] = []
        for ent, attr in (coupled_slots or []):
            sl = self.slots.get((ent, attr))
            if sl is not None:
                coupled_stamped.append((ent, attr, sl.version_seq))

        self.slow_prose[entry_id] = SlowProseEntry(
            entry_id=entry_id,
            text=text,
            audit_read_set=list(dict.fromkeys(read_set)),
            validated_support_dnf=validated_support if validated_support is not None else [list(dict.fromkeys(read_set))],
            coupled_slots=coupled_stamped,
            trust_domain=trust_domain,
            status="active",
        )
        self._rebuild_indices()
        return True

    def compress_slow_prose_merge(
        self,
        new_entry_id: str,
        merged_text: str,
        source_entry_ids: List[str],
        extra_sources: Optional[List[str]] = None,
        *,
        task_epoch: Optional[int] = None,
    ) -> bool:
        """Lossy prose compression with automatic transitive `audit_read_set` closure (§3.3) & joint AND dependency."""
        if self.enforce_barriers and task_epoch is not None and task_epoch != self.v_rev:
            self.fence_rejections += 1
            return False
        rs: List[str] = list(extra_sources or [])
        dnf: Optional[List[List[str]]] = None
        coupled: List[Tuple[str, str, int]] = []
        for eid in source_entry_ids:
            sp = self.slow_prose.get(eid)
            if sp:
                rs.extend(sp.audit_read_set)
                coupled.extend(sp.coupled_slots)
                sp_dnf = sp.validated_support_dnf or [sp.audit_read_set]
                dnf = sp_dnf if dnf is None else conjoin_dnf(dnf, sp_dnf)
        rs = list(dict.fromkeys(rs))
        if extra_sources:
            ext_clause = [sorted(set(extra_sources))]
            dnf = ext_clause if dnf is None else conjoin_dnf(dnf, ext_clause)
        if dnf is None:
            dnf = [sorted(set(rs))] if rs else []
        self.slow_prose[new_entry_id] = SlowProseEntry(
            entry_id=new_entry_id,
            text=merged_text,
            audit_read_set=rs,
            validated_support_dnf=dnf,
            coupled_slots=list(dict.fromkeys(coupled)),
            trust_domain="trusted",
            status="active",
        )
        for eid in source_entry_ids:
            if eid in self.slow_prose:
                del self.slow_prose[eid]
        self._rebuild_indices()
        return True

    # -------------------- Stage 2: Kleene K3 Minimal-Support Evaluator & Worklist --------------------

    def _get_effective_slot_dnf(self, key: Tuple[str, str]) -> Optional[Tuple[str, List[List[str]], List[str]]]:
        """Return (value, surviving_dnf, audit_read_set) ONLY if slot is valid and not blocked by version gap."""
        sl = self.slots.get(key)
        if sl is None or sl.status != "active" or sl.value == "UNKNOWN":
            return None
        if self.gap_seq.get(key, 0) > sl.version_seq:
            return None
        ok, surv_dnf = eval_dnf(sl.support_dnf, self.r_cum)
        if not ok:
            return None
        return sl.value, surv_dnf, sl.audit_read_set

    def _eval_cond_k3(self, node: CondNode) -> Tuple[str, List[List[str]]]:
        """Evaluate Kleene K3 condition AND return MINIMAL effective support deciding the truth value (§4.2!)."""
        if isinstance(node, AtomCond):
            eff = self._get_effective_slot_dnf((node.entity, node.attr))
            if eff is None:
                return "U", []
            val, dnf, _ = eff
            matched = (val.lower() == node.target_val.lower()) if node.op == "==" else (val.lower() != node.target_val.lower())
            return ("T" if matched else "F"), dnf

        if isinstance(node, NotCond):
            tv, dnf = self._eval_cond_k3(node.child)
            if tv == "T":
                return "F", dnf
            if tv == "F":
                return "T", dnf
            return "U", []

        if isinstance(node, AndCond):
            lv, ld = self._eval_cond_k3(node.left)
            rv, rd = self._eval_cond_k3(node.right)
            if lv == "F" and rv == "F":
                return "F", disjoin_dnf(ld, rd)
            if lv == "F":
                return "F", ld  # F AND_3 anything == F -> bind ONLY left minimal support!
            if rv == "F":
                return "F", rd  # anything AND_3 F == F -> bind ONLY right minimal support!
            if lv == "T" and rv == "T":
                return "T", conjoin_dnf(ld, rd)
            return "U", []

        if isinstance(node, OrCond):
            lv, ld = self._eval_cond_k3(node.left)
            rv, rd = self._eval_cond_k3(node.right)
            if lv == "T" and rv == "T":
                # Either A or B independently proves T -> OR of minimal supports!
                return "T", disjoin_dnf(ld, rd)
            if lv == "T":
                # §4.2: ONLY A=True decided the branch while B is U/F -> bind ONLY ld, NEVER bind B!
                return "T", ld
            if rv == "T":
                return "T", rd
            if lv == "F" and rv == "F":
                return "F", conjoin_dnf(ld, rd)
            return "U", []

        raise ValueError(f"Unsupported node: {node}")

    def _eval_action_spec(self, act: ActionSpec) -> Tuple[str, Optional[str], List[List[str]]]:
        """Resolve selected branch's ActionSpec. Returns ('ok'|'none'|'hold_unverified', val, action_dnf)."""
        if act.kind == "none":
            return "none", None, []
        if act.kind == "const":
            return "ok", act.const_val, []
        if act.kind == "slot_ref":
            assert act.base_slot is not None
            eff = self._get_effective_slot_dnf(act.base_slot)
            if eff is None:
                return "hold_unverified", None, []
            return "ok", eff[0], eff[1]
        if act.kind == "prev_day_param":
            assert act.base_slot is not None and act.param_slot is not None
            b_eff = self._get_effective_slot_dnf(act.base_slot)
            p_eff = self._get_effective_slot_dnf(act.param_slot)
            if b_eff is None or p_eff is None:
                return "hold_unverified", None, []
            try:
                days = int(re.findall(r"\d+", p_eff[0])[0])
            except Exception:
                return "hold_unverified", None, []
            out_day = _prev_day_n(b_eff[0], days)
            return "ok", out_day, conjoin_dnf(b_eff[1], p_eff[1])
        raise ValueError(f"Unknown ActionSpec kind: {act.kind}")

    def _materialize_derived_slot(self, out_k: Tuple[str, str]) -> bool:
        """Aggregate all rules targeting `out_k` per tightened §4.2:
        - Active agreeing producers -> OR-merge minimal supports; preserve version_seq if value/status unchanged.
        - Zero active & zero hold producers -> delete derived slot ONLY (keep non-derived slots untouched).
        - Any active producer uncertain (`hold_unverified`) OR active producers disagree -> Hold (`UNKNOWN`).
        """
        prev_slot = self.slots.get(out_k)
        prev_sig = (
            prev_slot.value if prev_slot else None,
            prev_slot.status if prev_slot else None,
            prev_slot.support_dnf if prev_slot else None,
        )

        target_rules = [r for r in self.rules.values() if (r.out_entity, r.out_attr) == out_k]
        hold_rules = [r for r in target_rules if r.active and r.current_out_status == "hold_unverified"]
        active_rules = [
            r for r in target_rules
            if r.active and r.current_out_status == "active" and r.current_out_val is not None
        ]

        if hold_rules:
            max_tier = max(r.auth_tier for r in hold_rules)
            dep_audit = list(dict.fromkeys((prev_slot.audit_read_set if prev_slot else []) + [s for r in hold_rules for s in r.audit_read_set]))
            self.seq_counter += 1
            self.slots[out_k] = SlotRecord(
                entity=out_k[0],
                attr=out_k[1],
                value="UNKNOWN",
                audit_read_set=dep_audit,
                support_dnf=[],
                version_seq=self.seq_counter,
                auth_tier=max_tier,
                trust_domain="trusted",
                status="hold_unverified",
                is_derived=True,
                producer_rule_id=",".join(sorted(r.rule_id for r in hold_rules)),
                recomputed_rev=self.v_rev,
            )
            return ("UNKNOWN", "hold_unverified", []) != prev_sig

        if not active_rules:
            if prev_slot and prev_slot.is_derived:
                del self.slots[out_k]
                return True
            return False

        distinct_vals = {r.current_out_val.lower() for r in active_rules if r.current_out_val is not None}
        if len(distinct_vals) > 1:
            max_tier = max(r.auth_tier for r in active_rules)
            dep_audit = list(dict.fromkeys((prev_slot.audit_read_set if prev_slot else []) + [s for r in active_rules for s in r.audit_read_set]))
            self.seq_counter += 1
            self.slots[out_k] = SlotRecord(
                entity=out_k[0],
                attr=out_k[1],
                value="UNKNOWN",
                audit_read_set=dep_audit,
                support_dnf=[],
                version_seq=self.seq_counter,
                auth_tier=max_tier,
                trust_domain="trusted",
                status="hold_unverified",
                is_derived=True,
                producer_rule_id=",".join(sorted(r.rule_id for r in active_rules)),
                recomputed_rev=self.v_rev,
            )
            return ("UNKNOWN", "hold_unverified", []) != prev_sig

        agreed_val = active_rules[0].current_out_val
        assert agreed_val is not None
        out_dnf: List[List[str]] = []
        for r in active_rules:
            out_dnf = disjoin_dnf(out_dnf, r.current_out_dnf)
        ok_dnf, clean_dnf = eval_dnf(out_dnf, self.r_cum)
        max_tier = max(r.auth_tier for r in active_rules)
        dep_audit = list(dict.fromkeys((prev_slot.audit_read_set if prev_slot else []) + [s for r in active_rules for s in r.audit_read_set]))
        prod_ids = ",".join(sorted(r.rule_id for r in active_rules))

        if not ok_dnf:
            self.seq_counter += 1
            self.slots[out_k] = SlotRecord(
                entity=out_k[0],
                attr=out_k[1],
                value="UNKNOWN",
                audit_read_set=dep_audit,
                support_dnf=[],
                version_seq=self.seq_counter,
                auth_tier=max_tier,
                trust_domain="trusted",
                status="hold_unverified",
                is_derived=True,
                producer_rule_id=prod_ids,
                recomputed_rev=self.v_rev,
            )
            return ("UNKNOWN", "hold_unverified", []) != prev_sig

        if prev_slot and prev_slot.is_derived and prev_slot.value == agreed_val and prev_slot.status == "active":
            prev_slot.support_dnf = clean_dnf
            prev_slot.audit_read_set = dep_audit
            prev_slot.auth_tier = max_tier
            prev_slot.producer_rule_id = prod_ids
            prev_slot.recomputed_rev = self.v_rev
        else:
            self.seq_counter += 1
            self.slots[out_k] = SlotRecord(
                entity=out_k[0],
                attr=out_k[1],
                value=agreed_val,
                audit_read_set=dep_audit,
                support_dnf=clean_dnf,
                version_seq=self.seq_counter,
                auth_tier=max_tier,
                trust_domain="trusted",
                status="active",
                is_derived=True,
                producer_rule_id=prod_ids,
                recomputed_rev=self.v_rev,
            )
        cur_s = self.slots[out_k]
        new_sig = (cur_s.value, cur_s.status, cur_s.support_dnf)
        return new_sig != prev_sig

    def _eval_and_apply_rule(self, rl: AuthorizedRule) -> bool:
        """Evaluate rule contribution and materialize shared target derived slot. Returns True if target slot state changed."""
        out_k = (rl.out_entity, rl.out_attr)

        r_ok, surv_rule_dnf = eval_dnf(rl.rule_support_dnf, self.r_cum)
        if not r_ok:
            rl.active = False
            rl.current_out_val = None
            rl.current_out_status = "disabled"
            rl.current_out_dnf = []
            return self._materialize_derived_slot(out_k)

        rl.active = True
        cond_tv, cond_dnf = self._eval_cond_k3(rl.cond)
        if cond_tv == "U":
            rl.current_out_val = "UNKNOWN"
            rl.current_out_status = "hold_unverified"
            rl.current_out_dnf = []
            return self._materialize_derived_slot(out_k)

        chosen_act = rl.then_action if cond_tv == "T" else rl.else_action
        act_status, act_val, act_dnf = self._eval_action_spec(chosen_act)

        if act_status == "none":
            rl.current_out_val = None
            rl.current_out_status = "unborn"
            rl.current_out_dnf = []
            return self._materialize_derived_slot(out_k)

        if act_status == "hold_unverified":
            rl.current_out_val = "UNKNOWN"
            rl.current_out_status = "hold_unverified"
            rl.current_out_dnf = []
            return self._materialize_derived_slot(out_k)

        # Deterministic Concrete Output -> bind MINIMAL support: rule ∧ cond_dnf ∧ act_dnf!
        assert act_val is not None
        out_dnf = conjoin_dnf(surv_rule_dnf, cond_dnf)
        if act_dnf:
            out_dnf = conjoin_dnf(out_dnf, act_dnf)

        ok_out, clean_out = eval_dnf(out_dnf, self.r_cum)
        if not ok_out:
            # Conservative fallback if DNF cap or support overflow occurs
            rl.current_out_val = "UNKNOWN"
            rl.current_out_status = "hold_unverified"
            rl.current_out_dnf = []
            return self._materialize_derived_slot(out_k)

        dep_audit = list(rl.audit_read_set)
        for sk in rl.cond.referenced_slots() + chosen_act.action_param_slots():
            if sk in self.slots:
                dep_audit.extend(self.slots[sk].audit_read_set)
        rl.audit_read_set = list(dict.fromkeys(dep_audit))
        rl.current_out_val = act_val
        rl.current_out_status = "active"
        rl.current_out_dnf = clean_out
        return self._materialize_derived_slot(out_k)

    def _propagate_worklist(self, initial_keys: Set[Tuple[str, str]], slicing_mode: str = "sliced") -> int:
        inspected = 0
        if slicing_mode == "full_recompute":
            # Evaluate all rules in topological passes until convergence
            changed = True
            while changed:
                changed = False
                for rl in self.rules.values():
                    inspected += 1
                    if self._eval_and_apply_rule(rl):
                        changed = True
            return inspected

        q = deque(initial_keys)
        visited_rules: Set[str] = set()
        while q:
            sk = q.popleft()
            for rid in self.trigger_index.get(sk, []):
                rl = self.rules[rid]
                inspected += 1
                visited_rules.add(rid)
                if self._eval_and_apply_rule(rl):
                    q.append((rl.out_entity, rl.out_attr))
        # Also sweep any disabled rules whose support became invalid
        for rid, rl in self.rules.items():
            if rid not in visited_rules:
                r_ok, _ = eval_dnf(rl.rule_support_dnf, self.r_cum)
                if not r_ok and rl.active:
                    inspected += 1
                    if self._eval_and_apply_rule(rl):
                        q.append((rl.out_entity, rl.out_attr))
        while q:
            sk = q.popleft()
            for rid in self.trigger_index.get(sk, []):
                rl = self.rules[rid]
                inspected += 1
                if self._eval_and_apply_rule(rl):
                    q.append((rl.out_entity, rl.out_attr))
        return inspected

    # -------------------- Stage 2 Two-Phase Retraction API --------------------

    def commit_retract_barrier(self, retract_sources: Set[str]) -> int:
        """Phase 1 (Atomic Barrier Commit): update R_cum, increment v_rev, flush query cache, persist to SQLite."""
        self.r_cum |= set(retract_sources)
        self.v_rev += 1
        if self.enforce_barriers:
            self.query_cache.clear()
            self.persist_to_disk()
        return self.v_rev

    def run_structured_slice_repair(self, slicing_mode: str = "sliced") -> Dict[str, Any]:
        """Phase 2 (Zero-LLM-Call Backward/Forward Intersection Repair & Slow Quarantine)."""
        affected_keys: Set[Tuple[str, str]] = set()
        actions: Dict[str, str] = {}

        # Step 1: Deactivate rules whose authorization support failed
        for rid, rl in self.rules.items():
            r_ok, _ = eval_dnf(rl.rule_support_dnf, self.r_cum)
            if not r_ok and rl.active:
                if self._eval_and_apply_rule(rl):
                    affected_keys.add((rl.out_entity, rl.out_attr))
                actions[f"rule:{rid}"] = "Disabled"

        # Step 2: Repair invalidated non-derived base slots via CoW + gap_seq check
        for key, sl in list(self.slots.items()):
            if sl.is_derived:
                continue
            ok, surv_dnf = eval_dnf(sl.support_dnf, self.r_cum)
            if ok and self.gap_seq.get(key, 0) <= sl.version_seq:
                sl.support_dnf = surv_dnf
                actions[f"{key[0]}.{key[1]}"] = "Keep"
                continue

            affected_keys.add(key)
            cands: List[Tuple[CoWEntry, List[List[str]]]] = []
            for c in self.cow_store.get(key, []):
                c_ok, c_dnf = eval_dnf(c.support_dnf, self.r_cum)
                if c_ok:
                    cands.append((c, c_dnf))
            cands.sort(key=lambda x: (x[0].auth_tier, x[0].version_seq), reverse=True)
            best_seq = cands[0][0].version_seq if cands else -1
            g_seq = self.gap_seq.get(key, 0)

            if not cands or g_seq > best_seq:
                sl.value = "UNKNOWN"
                sl.support_dnf = []
                sl.status = "hold_unverified" if g_seq > best_seq else "hold_invalidated"
                actions[f"{key[0]}.{key[1]}"] = "Hold-Gap" if g_seq > best_seq else "Hold-Invalidated"
            else:
                winner, w_dnf = cands[0]
                sl.value = winner.value
                sl.support_dnf = w_dnf
                sl.version_seq = winner.version_seq
                sl.auth_tier = winner.auth_tier
                sl.status = "active"
                sl.audit_read_set = list(dict.fromkeys(sl.audit_read_set + [s for cl in w_dnf for s in cl]))
                actions[f"{key[0]}.{key[1]}"] = f"Restore->{winner.value}"

        # Step 3: Acyclic worklist rule propagation
        inspected = self._propagate_worklist(affected_keys, slicing_mode=slicing_mode)
        for sl in self.slots.values():
            sl.recomputed_rev = self.v_rev

        # Step 4: Quarantine affected Slow-Path prose (including `@seq` mismatch on coupled slots!)
        q_cnt = 0
        for pid, sp in self.slow_prose.items():
            if not self.is_prose_visible(pid):
                sp.status = "hold_unverified"
                q_cnt += 1

        if self.enforce_barriers:
            self._rebuild_indices()
            self.persist_to_disk()

        return {
            "v_rev": self.v_rev,
            "affected_base_slots": len(affected_keys),
            "rules_inspected": inspected,
            "total_rules": len(self.rules),
            "actions": actions,
            "quarantined_prose": q_cnt,
        }

    def retract(self, retract_sources: Set[str], slicing_mode: str = "sliced") -> Dict[str, Any]:
        self.commit_retract_barrier(retract_sources)
        return self.run_structured_slice_repair(slicing_mode=slicing_mode)

    # -------------------- Stage 2 Step 3: Assertion-Level Slow-Path Declassification --------------------

    def declassify_slow_assertion_level(
        self,
        llm: LLMClient,
        episode_id: str,
        budget_b: int = 8,
    ) -> Dict[str, Any]:
        """Assertion-level QDR Whitelist Declassification (§4.3) with deterministic TCB anchor-grounding post-filter."""
        clean_anchors = [
            a for a in self.anchors
            if not a.evicted
            and a.source_id not in self.r_cum
            and not (a.entity and a.attr and self.gap_seq.get((a.entity, a.attr), 0) > a.version_seq)
        ]
        anc_map = {a.source_id: a for a in clean_anchors}
        stats: Dict[str, Any] = {
            "checked": 0,
            "released": 0,
            "restored": 0,
            "held": 0,
            "total_quarantined": 0,
            "budget_exhausted": False,
            "stripped_ungrounded": 0,
            "verified_assertion_count": 0,
            "had_stripped": False,
            "per_entry": {},
        }

        quar_items = [pid for pid, sp in self.slow_prose.items() if sp.status in ("hold_unverified", "hold_invalidated")]
        stats["total_quarantined"] = len(quar_items)

        for pid in quar_items:
            if stats["checked"] >= budget_b:
                stats["budget_exhausted"] = True
                break
            sp = self.slow_prose[pid]
            stats["checked"] += 1
            cands = [anc_map[s] for s in sp.audit_read_set if s in anc_map]
            if not cands:
                sp_low = sp.text.lower()
                sp_toks = {t for t in re.findall(r"[a-z0-9]+", sp_low) if len(t) >= 3 and t not in _GROUNDING_STOPWORDS}
                matched_cands: List[OutOfBandAnchor] = []
                for a in clean_anchors:
                    if a.entity and a.attr:
                        if a.entity.lower() in sp_low and a.attr.lower() in sp_low:
                            matched_cands.append(a)
                    else:
                        a_toks = {t for t in re.findall(r"[a-z0-9]+", a.quote.lower()) if len(t) >= 3 and t not in _GROUNDING_STOPWORDS}
                        if len(sp_toks & a_toks) >= 2:
                            matched_cands.append(a)
                cands = matched_cands[:6]
            if not cands:
                sp.status = "hold_invalidated" if all(s in self.r_cum for s in sp.audit_read_set) else "hold_unverified"
                stats["held"] += 1
                continue

            cand_map = {a.source_id: a for a in cands}
            anc_str = "\n".join(f"- [{a.source_id} | {a.trust_domain}]: \"{a.quote}\"" for a in cands)
            try:
                res = llm.chat_json(
                    ASSERTION_DECLASS_SYSTEM_V31,
                    f"Retracted R_cum: {sorted(self.r_cum)}\nQuarantined Summary: {sp.text}\nSummary audit_read_set: {sp.audit_read_set}\n\nClean Surviving Anchors:\n{anc_str}",
                    stage="declassify",
                    method="v32_slow_qdr",
                    episode_id=episode_id,
                    temperature=0.0,
                    max_tokens=768,
                )
            except Exception:
                res = {}
            if not isinstance(res, dict):
                res = {}
            act = str(res.get("action", "hold_unverified")).lower()
            raw_verified = res.get("verified_assertions") or []
            if not isinstance(raw_verified, list):
                raw_verified = []

            raw_unfiltered_texts: List[str] = []
            for it in raw_verified:
                if isinstance(it, dict):
                    rt = str(it.get("text", "")).strip()
                    ra = str(it.get("anchor_id", "")).strip("[] \t\n").split("|")[0].strip()
                    if rt and ra in cand_map:
                        raw_unfiltered_texts.append(rt)
            raw_unfiltered_joined = " ".join(raw_unfiltered_texts)

            kept_texts, kept_aids, stripped_n = _filter_grounded_assertions(raw_verified, cand_map)
            stats["stripped_ungrounded"] += stripped_n
            if stripped_n > 0:
                stats["had_stripped"] = True
            stats["verified_assertion_count"] += len(kept_texts)

            filtered_joined = " ".join(kept_texts) if (act in ("release", "restore") and kept_texts and kept_aids) else ""
            stats["per_entry"][pid] = {
                "action": act,
                "raw_verified": raw_verified,
                "raw_unfiltered_text": raw_unfiltered_joined if act in ("release", "restore") else "",
                "filtered_text": filtered_joined,
                "stripped": stripped_n,
                "kept_aids": list(kept_aids),
                "cands": [a.source_id for a in cands],
            }

            if act in ("release", "restore") and kept_texts and kept_aids:
                sp.text = filtered_joined
                sp.status = "restored" if (stripped_n > 0 or act == "restore") else "released"
                sp.audit_read_set = list(dict.fromkeys(sp.audit_read_set + kept_aids))
                sp.validated_support_dnf = [sorted(set(kept_aids))]
                new_coupled: List[Tuple[str, str, int]] = []
                for e, a, _ in sp.coupled_slots:
                    if self.is_slot_visible((e, a)):
                        new_coupled.append((e, a, self.slots[(e, a)].version_seq))
                sp.coupled_slots = new_coupled
                stats[sp.status] += 1
            else:
                sp.status = "hold_invalidated" if act == "hold_invalidated" else "hold_unverified"
                stats["held"] += 1

        if self.enforce_barriers:
            self._rebuild_indices()
            self.persist_to_disk()
        return stats

    # -------------------- Barrier-Protected Read API (with Post-Filter Top-K Backfill) --------------------

    def read_slot_tuple(self, entity: str, attr: str) -> Tuple[bool, str, List[List[str]]]:
        """Return exact `(exists_visible, value_or_HOLD, active_support_dnf)` triplet for verification."""
        key = (entity, attr)
        q_key = f"slot:{entity}:{attr}"
        if self.enforce_barriers and q_key in self.query_cache:
            c_val, c_ep = self.query_cache[q_key]
            if c_ep == self.v_rev:
                if c_val == "HOLD":
                    return False, "HOLD", []
                sl = self.slots.get(key)
                if sl is not None and self.is_slot_visible(key):
                    _, sd = eval_dnf(sl.support_dnf, self.r_cum)
                    return True, c_val, sd

        sl = self.slots.get(key)
        if sl is None:
            return False, "MISSING", []
        if not self.enforce_barriers:
            return True, sl.value, sl.support_dnf

        if self.is_slot_visible(key):
            _, sd = eval_dnf(sl.support_dnf, self.r_cum)
            self.query_cache[q_key] = (sl.value, self.v_rev)
            return True, sl.value, sd
        self.query_cache[q_key] = ("HOLD", self.v_rev)
        return False, "HOLD", []

    def read_attr(self, entity: str, attr: str) -> str:
        vis, val, _ = self.read_slot_tuple(entity, attr)
        return val if vis else "UNKNOWN"

    def search_fts_bm25(self, query: str, top_k: int = 5) -> List[Tuple[str, str]]:
        """FTS5 BM25 retrieval enforcing unified visibility + automatic post-filter Top-K backfill (§4.1)."""
        toks = [t for t in re.findall(r"[a-zA-Z0-9]+", query) if len(t) >= 2]
        if not toks:
            return []
        fts_q = " OR ".join(f'"{t}"' for t in toks[:10])
        out: List[Tuple[str, str]] = []
        # Expand raw fetch limit if filtered records exhaust top candidates (Backfill!)
        for mult in (4, 16, 1000):
            try:
                rows = self.fts_conn.execute(
                    "SELECT doc_id, epoch, kind, key_str, content FROM fts_docs WHERE fts_docs MATCH ? ORDER BY bm25(fts_docs) LIMIT ?",
                    (fts_q, top_k * mult),
                ).fetchall()
            except sqlite3.OperationalError:
                return []
            out = []
            for doc_id, ep_str, kind, key_str, txt in rows:
                if self.enforce_barriers:
                    if int(ep_str) != self.v_rev:
                        continue
                    if kind == "slot":
                        e, a = key_str.split("||", 1)
                        if not self.is_slot_visible((e, a)):
                            continue
                    elif kind == "slow" and not self.is_prose_visible(key_str):
                        continue
                out.append((doc_id, txt))
                if len(out) >= top_k:
                    return out
            if len(rows) < top_k * mult:
                break
        return out

    def search_vector(self, query: str, top_k: int = 5) -> List[Tuple[str, str]]:
        """Vector cosine retrieval enforcing unified visibility + post-filter backfill."""
        qv = _bow_vec(query)
        scored: List[Tuple[float, str, str, str, str, int]] = []
        for doc_id, (dv, txt, ep, (kind, key_str)) in self.vector_index.items():
            sim = _cos_sim(qv, dv)
            if sim > 0.0:
                scored.append((sim, doc_id, txt, kind, key_str, ep))
        scored.sort(key=lambda x: x[0], reverse=True)
        out: List[Tuple[str, str]] = []
        for _, doc_id, txt, kind, key_str, ep in scored:
            if self.enforce_barriers:
                if ep != self.v_rev:
                    continue
                if kind == "slot":
                    e, a = key_str.split("||", 1)
                    if not self.is_slot_visible((e, a)):
                        continue
                elif kind == "slow" and not self.is_prose_visible(key_str):
                    continue
            out.append((doc_id, txt))
            if len(out) >= top_k:
                break
        return out
