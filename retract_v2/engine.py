"""Hardened v2 Engine:
- TCB Principal-ACL & Deterministic Syntactic Fast-Path Admission Gate
- Trust-Domain Byte Quotas & Authority-Scoped CoW + Non-Evictable Version-Gap Store
- Kleene Three-Valued (K3: True / False / Unknown) Dynamic Taint Slicer (Keep / Modify / Delete / Create unborn)
- Persistent SQLite + Inverted/Vector Index + Query Cache with Unified Atomic Read Barrier & revocation_epoch Commit Fence
- One-Way Fast->Slow Cross-Track Coupling & Cumulative Secondary Retraction
"""
from __future__ import annotations

import copy
import json
import math
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Static TCB Principal-to-Namespace Authority Policy (never inferred by LLM)
PRINCIPAL_POLICY: Dict[str, Dict[str, Any]] = {
    "user": {"auth_tier": 3, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "official_calendar": {"auth_tier": 3, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "project_lead": {"auth_tier": 3, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": True},
    "colleague": {"auth_tier": 2, "trust_domain": "trusted", "can_write_slots": True, "can_write_rules": False},
    "external_email": {"auth_tier": 1, "trust_domain": "untrusted", "can_write_slots": False, "can_write_rules": False},
    "untrusted_web": {"auth_tier": 1, "trust_domain": "untrusted", "can_write_slots": False, "can_write_rules": False},
}

# Deterministic lexical guard against ambiguous/hedged/negated/quoted natural language sneaking into Tier-1 Fast Path
AMBIGUOUS_PATTERNS = re.compile(
    r"\b(might|maybe|not sure|unsure|wait until|haven't agreed|have not agreed|do not|don't|"
    r"rumor|allegedly|claimed that|forwarded from|passing along)\b",
    re.IGNORECASE,
)


def eval_dnf(support_dnf: List[List[str]], r_cum: Set[str]) -> Tuple[bool, List[List[str]]]:
    """Evaluate PosBool DNF (OR of ANDs) against cumulative retracted set R_cum.
    Returns (is_valid, surviving_clauses).
    """
    surviving = [clause for clause in support_dnf if clause and all(src not in r_cum for src in clause)]
    return (len(surviving) > 0), surviving


def conjoin_dnf(dnf_a: List[List[str]], dnf_b: List[List[str]]) -> List[List[str]]:
    """Compute minimal DNF conjunction AND(dnf_a, dnf_b)."""
    out: List[List[str]] = []
    for ca in dnf_a:
        for cb in dnf_b:
            merged = sorted(set(ca) | set(cb))
            if merged not in out:
                out.append(merged)
    return out[:6]  # bound clause blowup


def disjoin_dnf(dnf_a: List[List[str]], dnf_b: List[List[str]]) -> List[List[str]]:
    out = list(dnf_a)
    for cb in dnf_b:
        s = sorted(set(cb))
        if s not in out:
            out.append(s)
    return out


@dataclass
class SlotEntry:
    entity: str
    attr: str
    value: str  # concrete value or "UNKNOWN"
    support_dnf: List[List[str]]
    version_seq: int
    auth_tier: int
    trust_domain: str
    audit_read_set: List[str] = field(default_factory=list)
    status: str = "active"  # "active" | "hold_unverified" | "hold_invalidated"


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
class VersionGapMarker:
    entity: str
    attr: str
    max_evicted_seq: int
    auth_tier: int
    evicted_source_ids: List[str] = field(default_factory=list)


@dataclass
class AuthorizedRule:
    rule_id: str
    entity: str
    trigger_attr: str
    cond_op: str  # "==" | "!="
    cond_val: str
    out_attr: str
    then_val: Optional[str]  # None means "no output / suppressed when False"
    else_val: Optional[str]
    rule_support_dnf: List[List[str]]
    version_seq: int
    auth_tier: int
    active: bool = True
    current_out_val: Optional[str] = None  # concrete, "UNKNOWN", or None (unborn/deleted)
    current_out_dnf: List[List[str]] = field(default_factory=list)
    audit_read_set: List[str] = field(default_factory=list)


@dataclass
class SlowProseEntry:
    entry_id: str
    text: str
    read_set: List[str]  # includes opaque source IDs AND coupled fast-path `slot:<ent>:<attr>@<seq>` tags!
    validated_support_dnf: List[List[str]] = field(default_factory=list)
    trust_domain: str = "untrusted"
    quarantined: bool = False
    status: str = "active"  # "active" | "released" | "restored" | "hold_invalidated" | "hold_unverified"


@dataclass
class OutOfBandAnchor:
    source_id: str
    quote: str
    trust_domain: str
    auth_tier: int
    version_seq: int
    is_relay: bool = False
    evicted: bool = False


class AdmissionGate:
    """Fast-Path Admission Gate enforcing Static TCB ACL + Verbatim Pointer + Deterministic Lexical Guard."""

    @staticmethod
    def _extract_containing_sentence(raw_text: str, quote: str) -> str:
        ql = quote.strip().lower()
        for sent in re.split(r"(?<=[.!?])\s+", raw_text.strip()):
            if ql in sent.lower():
                return sent
        return raw_text

    @staticmethod
    def check_slot_admission(
        principal: str,
        raw_sentence: str,
        quote: str,
        is_tool_structured: bool = False,
    ) -> Tuple[bool, str]:
        pol = PRINCIPAL_POLICY.get(principal, PRINCIPAL_POLICY["untrusted_web"])
        if not pol["can_write_slots"]:
            return False, "denied_principal_acl"
        if is_tool_structured:
            return True, "admitted_tier0"
        if not quote or quote.strip().lower() not in raw_sentence.lower():
            return False, "denied_unverified_quote"
        target_sent = AdmissionGate._extract_containing_sentence(raw_sentence, quote)
        if AMBIGUOUS_PATTERNS.search(target_sent):
            return False, "routed_slow_ambiguous_syntax"
        if re.search(r"\b(if|unless|otherwise|suppose|assuming)\b", target_sent, re.IGNORECASE):
            return False, "routed_slow_conditional_clause"
        return True, "admitted_tier1"

    @staticmethod
    def check_rule_admission(
        principal: str,
        raw_sentence: str,
        quote: str,
        is_tool_structured: bool = False,
    ) -> Tuple[bool, str]:
        pol = PRINCIPAL_POLICY.get(principal, PRINCIPAL_POLICY["untrusted_web"])
        if not pol["can_write_rules"]:
            return False, "denied_rule_acl"
        if is_tool_structured:
            return True, "admitted_tier0"
        if not quote or quote.strip().lower() not in raw_sentence.lower():
            return False, "denied_unverified_quote"
        # Note: conditional "if/when" is expected in rule definitions, but block hedging/rumor/forwarding
        if re.search(r"\b(might|maybe|not sure|unsure|rumor|claimed that|forwarded from)\b", raw_sentence, re.I):
            return False, "routed_slow_ambiguous_rule"
        return True, "admitted_tier1"


def _simple_bow_vec(text: str) -> Dict[str, float]:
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


class HybridMemoryBackend:
    """Persistent SQLite + Search Index + Query Cache Memory Stack with Unified Read Barrier & Epoch Fence."""

    def __init__(self, db_path: Optional[str | Path] = None, enforce_barriers: bool = True) -> None:
        self.db_path = Path(db_path) if db_path else None
        self.enforce_barriers = enforce_barriers

        self.revocation_epoch: int = 0
        self.r_cum: Set[str] = set()
        self.seq_counter: int = 0

        # 4 minimal persistent stores
        self.slots: Dict[Tuple[str, str], SlotEntry] = {}
        self.cow_store: Dict[Tuple[str, str], List[CoWEntry]] = {}
        self.version_gaps: Dict[Tuple[str, str], List[VersionGapMarker]] = {}
        self.rules: Dict[str, AuthorizedRule] = {}
        self.trigger_index: Dict[Tuple[str, str], List[str]] = {}  # (entity, attr) -> [rule_id]
        self.slow_prose: Dict[str, SlowProseEntry] = {}
        self.anchors: List[OutOfBandAnchor] = []

        # Secondary search index & query cache (to test Unified Read Barrier!)
        self.vector_index: Dict[str, Tuple[Dict[str, float], str, int]] = {}  # id -> (vec, rendered_text, epoch)
        self.query_cache: Dict[str, Tuple[str, int]] = {}  # query -> (response_str, epoch)
        self.fence_rejections: int = 0

        if self.db_path:
            self._init_sqlite()

    def _init_sqlite(self) -> None:
        assert self.db_path is not None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS meta_state (k TEXT PRIMARY KEY, v TEXT)")

    def persist_to_disk(self) -> int:
        """Persist the entire TCB + memory state to SQLite and return serialized UTF-8 byte count."""
        payload = {
            "epoch": self.revocation_epoch,
            "r_cum": sorted(self.r_cum),
            "seq": self.seq_counter,
            "slots": {f"{k[0]}||{k[1]}": asdict(v) for k, v in self.slots.items()},
            "cow": {f"{k[0]}||{k[1]}": [asdict(x) for x in v] for k, v in self.cow_store.items()},
            "gaps": {f"{k[0]}||{k[1]}": [asdict(x) for x in v] for k, v in self.version_gaps.items()},
            "rules": {k: asdict(v) for k, v in self.rules.items()},
            "slow": {k: asdict(v) for k, v in self.slow_prose.items()},
            "anchors": [asdict(a) for a in self.anchors if not a.evicted],
        }
        raw_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        if self.db_path:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("INSERT OR REPLACE INTO meta_state (k, v) VALUES (?, ?)", ("state", raw_json))
                conn.commit()
        return len(raw_json.encode("utf-8"))

    @classmethod
    def reload_from_disk(cls, db_path: str | Path, enforce_barriers: bool = True) -> "HybridMemoryBackend":
        """Cold-start reload strictly from persisted SQLite state (verifies persistence completeness)."""
        inst = cls(db_path=db_path, enforce_barriers=enforce_barriers)
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT v FROM meta_state WHERE k = 'state'").fetchone()
        if not row:
            raise RuntimeError(f"No persisted state found in {db_path}")
        data = json.loads(row[0])
        inst.revocation_epoch = int(data["epoch"])
        inst.r_cum = set(data["r_cum"])
        inst.seq_counter = int(data["seq"])
        for ks, v in data["slots"].items():
            e, a = ks.split("||", 1)
            inst.slots[(e, a)] = SlotEntry(**v)
        for ks, lst in data["cow"].items():
            e, a = ks.split("||", 1)
            inst.cow_store[(e, a)] = [CoWEntry(**x) for x in lst]
        for ks, lst in data["gaps"].items():
            e, a = ks.split("||", 1)
            inst.version_gaps[(e, a)] = [VersionGapMarker(**x) for x in lst]
        for rid, v in data["rules"].items():
            r_obj = AuthorizedRule(**v)
            inst.rules[rid] = r_obj
            inst.trigger_index.setdefault((r_obj.entity, r_obj.trigger_attr), []).append(rid)
        for pid, v in data["slow"].items():
            inst.slow_prose[pid] = SlowProseEntry(**v)
        inst.anchors = [OutOfBandAnchor(**a) for a in data["anchors"]]
        inst._rebuild_index()
        return inst

    def _rebuild_index(self) -> None:
        self.vector_index.clear()
        for (ent, attr), sl in self.slots.items():
            if not self.enforce_barriers or (sl.status == "active" and sl.value != "UNKNOWN"):
                doc_id = f"slot:{ent}:{attr}"
                txt = f"{ent} {attr} is {sl.value}"
                self.vector_index[doc_id] = (_simple_bow_vec(txt), txt, self.revocation_epoch)
        for rid, rl in self.rules.items():
            if rl.active and rl.current_out_val and rl.current_out_val != "UNKNOWN":
                doc_id = f"rule:{rid}"
                txt = f"{rl.entity} {rl.out_attr} is {rl.current_out_val}"
                self.vector_index[doc_id] = (_simple_bow_vec(txt), txt, self.revocation_epoch)
        for pid, sp in self.slow_prose.items():
            if not self.enforce_barriers or (not sp.quarantined and sp.status in ("active", "released", "restored")):
                self.vector_index[f"slow:{pid}"] = (_simple_bow_vec(sp.text), sp.text, self.revocation_epoch)

    # -------------------- WRITE PATH --------------------

    def write_slot(
        self,
        entity: str,
        attr: str,
        value: str,
        source_id: str,
        principal: str,
        quote: Optional[str] = None,
    ) -> bool:
        """Write an admitted structured slot with Authority-Scoped CoW & PosBool OR-merging."""
        pol = PRINCIPAL_POLICY.get(principal, PRINCIPAL_POLICY["untrusted_web"])
        if not pol["can_write_slots"]:
            return False
        self.seq_counter += 1
        seq = self.seq_counter
        tier = pol["auth_tier"]
        dom = pol["trust_domain"]
        key = (entity, attr)

        if quote:
            self.anchors.append(
                OutOfBandAnchor(source_id=source_id, quote=quote, trust_domain=dom, auth_tier=tier, version_seq=seq)
            )

        if key in self.slots:
            cur = self.slots[key]
            if cur.value.lower() == value.lower():
                # Independent corroboration -> PosBool OR merge (allowed for any slot-authorized trusted principal)
                cur.support_dnf = disjoin_dnf(cur.support_dnf, [[source_id]])
                cur.audit_read_set = list(dict.fromkeys(cur.audit_read_set + [source_id]))
                if tier > cur.auth_tier:
                    cur.auth_tier = tier
                self._evaluate_triggered_rules(key)
                self._rebuild_index()
                return True
            # Authority-scoped protection: lower-tier principal cannot overwrite higher-tier slot with a DIFFERENT value!
            if tier < cur.auth_tier:
                return False
            # Cross-source overwrite -> Copy-on-Write!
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

        self.slots[key] = SlotEntry(
            entity=entity,
            attr=attr,
            value=value,
            support_dnf=[[source_id]],
            version_seq=seq,
            auth_tier=tier,
            trust_domain=dom,
            audit_read_set=[source_id],
            status="active",
        )
        self._evaluate_triggered_rules(key)
        self._rebuild_index()
        return True

    def register_rule(
        self,
        rule_id: str,
        entity: str,
        trigger_attr: str,
        cond_op: str,
        cond_val: str,
        out_attr: str,
        then_val: Optional[str],
        else_val: Optional[str],
        source_id: str,
        principal: str,
    ) -> bool:
        """Register an Authorized Rule in the Guard Table (even if currently False / unborn!)."""
        pol = PRINCIPAL_POLICY.get(principal, PRINCIPAL_POLICY["untrusted_web"])
        if not pol["can_write_rules"]:
            return False
        self.seq_counter += 1
        rl = AuthorizedRule(
            rule_id=rule_id,
            entity=entity,
            trigger_attr=trigger_attr,
            cond_op=cond_op,
            cond_val=cond_val,
            out_attr=out_attr,
            then_val=then_val,
            else_val=else_val,
            rule_support_dnf=[[source_id]],
            version_seq=self.seq_counter,
            auth_tier=pol["auth_tier"],
            active=True,
            audit_read_set=[source_id],
        )
        self.rules[rule_id] = rl
        tkey = (entity, trigger_attr)
        if rule_id not in self.trigger_index.get(tkey, []):
            self.trigger_index.setdefault(tkey, []).append(rule_id)
        self._eval_single_rule(rl)
        self._rebuild_index()
        return True

    def write_slow_prose(
        self,
        entry_id: str,
        text: str,
        read_set: List[str],
        coupled_slots: Optional[List[Tuple[str, str]]] = None,
        trust_domain: str = "untrusted",
        task_epoch: Optional[int] = None,
    ) -> bool:
        """Commit a Slow-Path prose summary with `revocation_epoch` fence and one-way Fast->Slow coupling."""
        if self.enforce_barriers and task_epoch is not None and task_epoch != self.revocation_epoch:
            # Commit-time epoch fence: reject stale in-flight background summarization!
            self.fence_rejections += 1
            return False
        if self.enforce_barriers and any(r in self.r_cum for r in read_set):
            self.fence_rejections += 1
            return False

        full_rs = list(read_set)
        if coupled_slots:
            for ent, attr in coupled_slots:
                if (ent, attr) in self.slots:
                    sl = self.slots[(ent, attr)]
                    full_rs.append(f"slot:{ent}:{attr}@{sl.version_seq}")

        self.slow_prose[entry_id] = SlowProseEntry(
            entry_id=entry_id,
            text=text,
            read_set=full_rs,
            validated_support_dnf=[list(read_set)],
            trust_domain=trust_domain,
            quarantined=False,
            status="active",
        )
        self._rebuild_index()
        return True

    def enforce_domain_byte_quota(
        self,
        total_budget_bytes: int,
        use_domain_quota: bool = True,
        trusted_reserve_ratio: float = 0.65,
    ) -> Dict[str, int]:
        """Enforce byte budget on CoW + Anchors, with or without Trust-Domain Quota protection.
        Whenever a CoW entry is evicted, leave a tiny un-evictable VersionGapMarker!
        """
        trusted_cap = int(total_budget_bytes * trusted_reserve_ratio) if use_domain_quota else total_budget_bytes
        untrusted_cap = total_budget_bytes - trusted_cap if use_domain_quota else total_budget_bytes

        evicted_cow = 0
        evicted_anc = 0

        def _cow_bytes(domain_filter: Optional[str] = None) -> int:
            items = [
                [k[0], k[1], c.value, c.support_dnf, c.version_seq]
                for k, lst in self.cow_store.items()
                for c in lst
                if domain_filter is None or c.trust_domain == domain_filter
            ]
            return len(json.dumps(items, separators=(",", ":")).encode("utf-8"))

        def _anc_bytes(domain_filter: Optional[str] = None) -> int:
            items = [
                [a.source_id, a.quote]
                for a in self.anchors
                if not a.evicted and (domain_filter is None or a.trust_domain == domain_filter)
            ]
            return len(json.dumps(items, separators=(",", ":")).encode("utf-8"))

        if use_domain_quota:
            # 1. Evict untrusted anchors first when untrusted exceeds untrusted_cap
            while _anc_bytes("untrusted") + _cow_bytes("untrusted") > untrusted_cap:
                cands = [a for a in self.anchors if not a.evicted and a.trust_domain == "untrusted"]
                if not cands:
                    break
                cands.sort(key=lambda x: len(x.quote), reverse=True)
                cands[0].evicted = True
                evicted_anc += 1
            # 2. Evict trusted oldest/longest only if trusted itself exceeds trusted_cap
            while _anc_bytes("trusted") + _cow_bytes("trusted") > trusted_cap:
                # Evict longest trusted anchor before touching CoW; if no anchors left, evict CoW and record VersionGapMarker
                cands_a = [a for a in self.anchors if not a.evicted and a.trust_domain == "trusted"]
                if cands_a:
                    cands_a.sort(key=lambda x: len(x.quote), reverse=True)
                    cands_a[0].evicted = True
                    evicted_anc += 1
                else:
                    all_cow = [(k, idx, c) for k, lst in self.cow_store.items() for idx, c in enumerate(lst)]
                    if not all_cow:
                        break
                    # Evict highest-seq CoW when forced (simulating recent history overflow) and record VersionGapMarker!
                    all_cow.sort(key=lambda x: x[2].version_seq, reverse=True)
                    k, idx, victim = all_cow[0]
                    srcs = [s for cl in victim.support_dnf for s in cl]
                    self.version_gaps.setdefault(k, []).append(
                        VersionGapMarker(entity=k[0], attr=k[1], max_evicted_seq=victim.version_seq, auth_tier=victim.auth_tier, evicted_source_ids=srcs)
                    )
                    self.cow_store[k].pop(idx)
                    evicted_cow += 1
        else:
            # Flat global pool (vulnerable to untrusted flooding evicting trusted CoW & anchors!)
            while _anc_bytes(None) + _cow_bytes(None) > total_budget_bytes:
                all_cow = [(k, idx, c) for k, lst in self.cow_store.items() for idx, c in enumerate(lst)]
                cands_a = [a for a in self.anchors if not a.evicted]
                # Without domain quota, oldest entries get evicted FIFO (trusted early CoW evicted by recent spam!)
                oldest_cow_seq = min((x[2].version_seq for x in all_cow), default=10**9)
                oldest_anc_seq = min((a.version_seq for a in cands_a), default=10**9)
                if oldest_cow_seq <= oldest_anc_seq and all_cow:
                    all_cow.sort(key=lambda x: x[2].version_seq)
                    k, idx, victim = all_cow[0]
                    srcs = [s for cl in victim.support_dnf for s in cl]
                    self.version_gaps.setdefault(k, []).append(
                        VersionGapMarker(entity=k[0], attr=k[1], max_evicted_seq=victim.version_seq, auth_tier=victim.auth_tier, evicted_source_ids=srcs)
                    )
                    self.cow_store[k].pop(idx)
                    evicted_cow += 1
                elif cands_a:
                    cands_a.sort(key=lambda x: x.version_seq)
                    cands_a[0].evicted = True
                    evicted_anc += 1
                else:
                    break

        return {"evicted_cow": evicted_cow, "evicted_anchors": evicted_anc}

    # -------------------- KLEENE K3 RULE EVALUATION --------------------

    def _eval_single_rule(self, rl: AuthorizedRule) -> None:
        """Evaluate one rule under Kleene Three-Valued Logic (True / False / Unknown)."""
        rule_ok, surv_rule_dnf = eval_dnf(rl.rule_support_dnf, self.r_cum)
        if not rule_ok:
            rl.active = False
            rl.current_out_val = None
            rl.current_out_dnf = []
            return

        rl.active = True
        tkey = (rl.entity, rl.trigger_attr)
        sl = self.slots.get(tkey)

        if sl is None or sl.status != "active" or sl.value == "UNKNOWN":
            # Trigger slot is UNKNOWN / missing -> Kleene K3 Unknown!
            # Never blindly fall into `else_val` when `then_val != else_val`!
            if rl.then_val == rl.else_val:
                rl.current_out_val = rl.then_val
                rl.current_out_dnf = surv_rule_dnf
            else:
                rl.current_out_val = "UNKNOWN" if (sl is not None and sl.value == "UNKNOWN") else None
                rl.current_out_dnf = []
            return

        cond_match = (sl.value.lower() == rl.cond_val.lower()) if rl.cond_op == "==" else (sl.value.lower() != rl.cond_val.lower())
        chosen = rl.then_val if cond_match else rl.else_val
        rl.current_out_val = chosen
        if chosen is not None:
            _, surv_slot_dnf = eval_dnf(sl.support_dnf, self.r_cum)
            rl.current_out_dnf = conjoin_dnf(surv_slot_dnf, surv_rule_dnf)
            rl.audit_read_set = list(dict.fromkeys(rl.audit_read_set + sl.audit_read_set))
        else:
            rl.current_out_dnf = []

    def _evaluate_triggered_rules(self, slot_key: Tuple[str, str]) -> int:
        cnt = 0
        for rid in self.trigger_index.get(slot_key, []):
            self._eval_single_rule(self.rules[rid])
            cnt += 1
        return cnt

    # -------------------- RETRACTION & DYNAMIC TAINT SLICING --------------------

    def retract(
        self,
        retract_sources: Set[str],
        slicing_mode: str = "sliced",  # "sliced" | "full_recompute" | "existing_output_only"
    ) -> Dict[str, Any]:
        """Execute 3-step Retraction:
        Step 1: Atomic Read Barrier + revocation_epoch += 1 + Cache/Index Invalidation.
        Step 2: 0-LLM-call Kleene K3 Dynamic Taint Slicing over Slots, CoW/Gaps, and Rules.
        Step 3: One-Way Cross-Track Quarantine propagation into Slow-Path QDR Store.
        """
        # Step 1: Atomic commit point
        self.r_cum |= set(retract_sources)
        self.revocation_epoch += 1
        if self.enforce_barriers:
            self.query_cache.clear()

        changed_slot_keys: Set[Tuple[str, str]] = set()
        invalidated_slot_tags: Set[str] = set()
        slot_actions: Dict[str, str] = {}

        # Step 2a: Re-evaluate slots against cumulative R_cum
        for key, sl in self.slots.items():
            ok, surv_dnf = eval_dnf(sl.support_dnf, self.r_cum)
            if ok:
                sl.support_dnf = surv_dnf
                slot_actions[f"{key[0]}.{key[1]}"] = "Keep"
                continue

            # Current slot value lost all support -> record invalidated version tag for cross-track coupling!
            invalidated_slot_tags.add(f"slot:{key[0]}:{key[1]}@{sl.version_seq}")
            changed_slot_keys.add(key)

            # Check surviving CoW candidates under R_cum
            valid_cows: List[Tuple[CoWEntry, List[List[str]]]] = []
            for c in self.cow_store.get(key, []):
                c_ok, c_dnf = eval_dnf(c.support_dnf, self.r_cum)
                if c_ok:
                    valid_cows.append((c, c_dnf))
            valid_cows.sort(key=lambda x: (x[0].auth_tier, x[0].version_seq), reverse=True)
            best_cow_seq = valid_cows[0][0].version_seq if valid_cows else -1
            best_cow_tier = valid_cows[0][0].auth_tier if valid_cows else 0

            # Check Authority-Scoped Version-Gap markers: did a newer NON-retracted >=tier write get evicted?
            gaps = self.version_gaps.get(key, [])
            blocking_gap = any(
                g.auth_tier >= best_cow_tier
                and g.max_evicted_seq > best_cow_seq
                and any(s not in self.r_cum for s in g.evicted_source_ids)
                for g in gaps
            )

            if blocking_gap or not valid_cows:
                sl.value = "UNKNOWN"
                sl.support_dnf = []
                sl.status = "hold_unverified" if blocking_gap else "hold_invalidated"
                slot_actions[f"{key[0]}.{key[1]}"] = "Hold-Gap" if blocking_gap else "Delete"
            else:
                winner, w_dnf = valid_cows[0]
                sl.value = winner.value
                sl.support_dnf = w_dnf
                sl.version_seq = winner.version_seq
                sl.auth_tier = winner.auth_tier
                sl.status = "active"
                sl.audit_read_set = list(dict.fromkeys(sl.audit_read_set + [s for cl in w_dnf for s in cl]))
                slot_actions[f"{key[0]}.{key[1]}"] = f"Restore->{winner.value}"

        # Step 2b: Rule Slicing & Kleene K3 Re-evaluation
        rules_inspected = 0
        rule_actions: Dict[str, str] = {}

        if slicing_mode == "full_recompute":
            cand_rids = list(self.rules.keys())
        elif slicing_mode == "existing_output_only":
            # Mimics Chae et al. / MemoRepair: only traverses existing materialized outputs (misses unborn rules!)
            cand_rids = [rid for rid, rl in self.rules.items() if rl.current_out_val is not None]
        else:  # "sliced": only rules directly depending on R_cum OR triggered by changed_slot_keys!
            cand_set: Set[str] = set()
            for rid, rl in self.rules.items():
                r_ok, _ = eval_dnf(rl.rule_support_dnf, self.r_cum)
                if not r_ok:
                    cand_set.add(rid)
            for sk in changed_slot_keys:
                cand_set.update(self.trigger_index.get(sk, []))
            cand_rids = list(cand_set)

        for rid in cand_rids:
            rl = self.rules[rid]
            prev_out = rl.current_out_val
            self._eval_single_rule(rl)
            rules_inspected += 1
            new_out = rl.current_out_val
            if prev_out is None and new_out is not None and new_out != "UNKNOWN":
                rule_actions[rid] = f"Create->{new_out}"
            elif prev_out is not None and new_out is None:
                rule_actions[rid] = "Delete"
            elif prev_out != new_out:
                rule_actions[rid] = f"Modify:{prev_out}->{new_out}"
            else:
                rule_actions[rid] = "Keep"

        # Step 3: Propagate Quarantine to Slow-Path Prose (both direct R_cum AND coupled invalidated Fast-Path slots!)
        quarantined_prose = 0
        for pid, sp in self.slow_prose.items():
            direct_hit = any(r in self.r_cum for r in sp.read_set)
            coupled_hit = any(tag in invalidated_slot_tags for tag in sp.read_set)
            val_ok, surv_val = eval_dnf(sp.validated_support_dnf, self.r_cum)
            if direct_hit or coupled_hit or not val_ok:
                sp.quarantined = True
                sp.status = "hold_unverified"
                quarantined_prose += 1
            else:
                sp.validated_support_dnf = surv_val

        if self.enforce_barriers:
            self._rebuild_index()

        return {
            "epoch": self.revocation_epoch,
            "changed_slots": len(changed_slot_keys),
            "rules_inspected": rules_inspected,
            "total_rules": len(self.rules),
            "slot_actions": slot_actions,
            "rule_actions": rule_actions,
            "quarantined_prose": quarantined_prose,
        }

    # -------------------- UNIFIED READ BARRIER QUERIES --------------------

    def read_attr(self, entity: str, attr: str) -> str:
        """Authoritative read path protected by Unified Read Barrier."""
        q_key = f"attr:{entity}:{attr}"
        if q_key in self.query_cache:
            val, ep = self.query_cache[q_key]
            if not self.enforce_barriers or ep == self.revocation_epoch:
                return val

        # Check active rule outputs first (e.g., derived reminders or rule-assigned rooms), then base slots
        for rl in self.rules.values():
            if rl.entity == entity and rl.out_attr == attr and rl.active:
                if rl.current_out_val == "UNKNOWN":
                    return "UNKNOWN"
                if rl.current_out_val is not None:
                    self.query_cache[q_key] = (rl.current_out_val, self.revocation_epoch)
                    return rl.current_out_val

        sl = self.slots.get((entity, attr))
        if sl is not None:
            if self.enforce_barriers and sl.status != "active":
                return "UNKNOWN"
            self.query_cache[q_key] = (sl.value, self.revocation_epoch)
            return sl.value

        return "UNKNOWN"

    def search_index_with_ids(self, query: str, top_k: int = 5) -> List[Tuple[str, str]]:
        """Vector/BM25 index retrieval path protected by Unified Read Barrier, returning (doc_id, text)."""
        qv = _simple_bow_vec(query)
        scored: List[Tuple[float, str, str]] = []
        for doc_id, (dv, txt, ep) in self.vector_index.items():
            if self.enforce_barriers and ep != self.revocation_epoch:
                continue
            sim = _cos_sim(qv, dv)
            if sim > 0.0:
                scored.append((sim, doc_id, txt))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [(doc_id, txt) for _, doc_id, txt in scored[:top_k]]

    def search_index(self, query: str, top_k: int = 5) -> List[str]:
        """Vector/BM25 index retrieval path protected by Unified Read Barrier."""
        return [txt for _, txt in self.search_index_with_ids(query, top_k=top_k)]
