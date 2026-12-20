"""MemRewind v4 Core Engine implementing `memrewind_usenix.md` §2-§3:

- Dual Recovery Semantics: `"admitted"` (S_adm) vs `"eligible"` (S_elig, captures suppressed writes)
- 5 Non-Revival Safety Boundaries:
  (a) priority <= 0 rejected; (b) revoked/expired rejected; (c) upstream poison deps conjoined in DAG;
  (d) denied_side_effect rejected; (e) rule outputs materialize strictly as PendingPlan objects.
- Multi-Source Counterfactual Dominance Compression (k=1 exact + k>=2 failure-scenario family U_k)
  over Shared Boolean DAG & exact bounded k-minimal failure cutsets C_k(F).
- Greedy Source-Disjoint Diversity Selection mode (`dnf_diverse`) vs Lex (`dnf_lex`) vs Shared DAG (`dag`).
- Stop-on-U invariant (`Fix-3`): scanning descending (priority, seq) candidates immediately halts
  with HOLD upon hitting state 'U' (never skips U to publish lower-priority/older T).
- Reversible Delta fast-path (`op_type="reversible_delta"`): zero old-value CoW backup for
  single-apply algebraic updates (`shift_day`, `add_int`) without intervening overwrite.
- Exact Total Persisted Bytes (`slots + candidates + delta_ops + dag_nodes + gap_watermarks + rules + trigger_index + r_cum`).
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, List, Literal, Optional, Set, Tuple, Union

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
from retract_v4.boolean_dag import (
    BooleanDAG,
    CONST_FALSE_ID,
    CONST_TRUE_ID,
    block_frontier,
    choose_adaptive_mode,
    compress_cut_records,
    compress_rep_records,
    compute_k_cutsets,
    compute_k_cutsets_capped,
    eval_dag_k3,
    expand_to_dnf,
    minimize_antichain,
    select_diverse_clauses,
)

SemanticsMode = Literal["admitted", "eligible"]
SupportMode = Literal["dag", "cut", "rep", "adaptive", "dnf_lex", "dnf_diverse"]


def _prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx - n) % len(DAY_ORDER)]


def _next_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx + n) % len(DAY_ORDER)]


def apply_algebraic_delta(val: str, op_kind: str, delta_arg: int) -> str:
    if op_kind == "shift_day":
        return _next_day_n(val, delta_arg)
    if op_kind == "add_int":
        return str(int(val) + int(delta_arg))
    raise ValueError(f"Unknown delta op_kind: {op_kind}")


def invert_algebraic_delta(val: str, op_kind: str, delta_arg: int) -> str:
    if op_kind == "shift_day":
        return _prev_day_n(val, delta_arg)
    if op_kind == "add_int":
        return str(int(val) - int(delta_arg))
    raise ValueError(f"Unknown delta op_kind: {op_kind}")


# ==================== Condition AST & ActionSpec ====================

@dataclass(frozen=True)
class AtomCond:
    entity: str
    attr: str
    op: str  # "==" | "!="
    target_val: str

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return [(self.entity, self.attr)]

    def to_compact(self) -> Any:
        return ["atom", self.entity, self.attr, self.op, self.target_val]


@dataclass(frozen=True)
class NotCond:
    child: "CondNode"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return self.child.referenced_slots()

    def to_compact(self) -> Any:
        return ["not", self.child.to_compact()]


@dataclass(frozen=True)
class AndCond:
    left: "CondNode"
    right: "CondNode"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return list(dict.fromkeys(self.left.referenced_slots() + self.right.referenced_slots()))

    def to_compact(self) -> Any:
        return ["and", self.left.to_compact(), self.right.to_compact()]


@dataclass(frozen=True)
class OrCond:
    left: "CondNode"
    right: "CondNode"

    def referenced_slots(self) -> List[Tuple[str, str]]:
        return list(dict.fromkeys(self.left.referenced_slots() + self.right.referenced_slots()))

    def to_compact(self) -> Any:
        return ["or", self.left.to_compact(), self.right.to_compact()]


CondNode = Union[AtomCond, NotCond, AndCond, OrCond]


@dataclass(frozen=True)
class ActionSpec:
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

    def to_compact(self) -> Any:
        return [
            self.kind,
            self.const_val,
            list(self.base_slot) if self.base_slot else None,
            list(self.param_slot) if self.param_slot else None,
        ]


def _cond_from_compact(raw: Any) -> CondNode:
    kind = raw[0]
    if kind == "atom":
        return AtomCond(str(raw[1]), str(raw[2]), str(raw[3]), str(raw[4]))
    if kind == "not":
        return NotCond(_cond_from_compact(raw[1]))
    if kind == "and":
        return AndCond(_cond_from_compact(raw[1]), _cond_from_compact(raw[2]))
    if kind == "or":
        return OrCond(_cond_from_compact(raw[1]), _cond_from_compact(raw[2]))
    raise ValueError(f"Unknown compact CondNode: {raw}")


def _action_from_compact(raw: Any) -> ActionSpec:
    return ActionSpec(
        kind=str(raw[0]),
        const_val=raw[1],
        base_slot=tuple(raw[2]) if raw[2] is not None else None,  # type: ignore[arg-type]
        param_slot=tuple(raw[3]) if raw[3] is not None else None,  # type: ignore[arg-type]
    )


# ==================== Storage Records ====================

@dataclass
class DeltaOp:
    op_id: str
    op_kind: str  # "shift_day" | "add_int"
    delta_arg: int
    source_id: str
    priority: int
    seq: int
    base_cand_seq: int
    dag_root_id: int = CONST_TRUE_ID
    expires_at: Optional[int] = None
    undone: bool = False
    intervened: bool = False
    hold_uncertain: bool = False
    truncated_dnf: Optional[Tuple[List[List[str]], bool]] = None

    def to_compact(self) -> Any:
        row: List[Any] = [
            self.op_id,
            self.op_kind,
            self.delta_arg,
            self.source_id,
            self.priority,
            self.seq,
            self.base_cand_seq,
            self.dag_root_id,
            self.expires_at,
            int(self.undone),
            int(self.intervened),
            int(self.hold_uncertain),
        ]
        if self.truncated_dnf is not None:
            row.append(self.truncated_dnf)
        return row


@dataclass
class Candidate:
    cand_id: str
    entity: str
    attr: str
    value: str
    priority: int
    seq: int
    dag_root_id: int
    trust_domain: str = "trusted"
    is_admitted: bool = True
    is_suppressed: bool = False
    expires_at: Optional[int] = None
    # Only populated when support_mode in ("dnf_lex", "dnf_diverse")
    truncated_dnf: Optional[Tuple[List[List[str]], bool]] = None
    # True when reconstructed from <=k compiled records (rep/cut) or post-saturation corroboration skip
    approx_below_k: bool = False

    @property
    def rank(self) -> Tuple[int, int]:
        return (self.priority, self.seq)

    def to_compact(self, support_mode: SupportMode, compiled_mode: str = "dag") -> Any:
        if compiled_mode in ("rep", "cut"):
            sup: Any = None
        elif support_mode in ("dnf_lex", "dnf_diverse") or compiled_mode == "dnf":
            sup = self.truncated_dnf
        else:
            sup = self.dag_root_id
        row = [self.cand_id, self.entity, self.attr, self.value, self.priority, self.seq, sup, self.trust_domain, int(self.is_admitted)]
        if self.approx_below_k and compiled_mode not in ("rep", "cut"):
            row.append(self.expires_at)
            row.append(1)
        elif self.expires_at is not None:
            row.append(self.expires_at)
        return row


@dataclass
class AuthorizedRule:
    rule_id: str
    out_entity: str
    out_attr: str
    cond: CondNode
    then_action: ActionSpec
    else_action: ActionSpec
    rule_dag_id: int
    auth_tier: int
    version_seq: int

    def to_compact(self) -> Any:
        return [
            self.rule_id,
            self.out_entity,
            self.out_attr,
            self.cond.to_compact(),
            self.then_action.to_compact(),
            self.else_action.to_compact(),
            self.rule_dag_id,
            self.auth_tier,
            self.version_seq,
        ]


@dataclass
class PendingPlan:
    rule_id: str
    out_entity: str
    out_attr: str
    status: str  # "pending_confirmation" | "hold_unverified" | "unborn" | "disabled"
    value: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    dag_root_id: int = CONST_FALSE_ID
    truncated_dnf: Optional[Tuple[List[List[str]], bool]] = None
    reason: str = ""

    def to_compact(self) -> Any:
        return [self.rule_id, self.out_entity, self.out_attr, self.status, self.value, self.params]


@dataclass
class SlotResolution:
    status: Literal["PUBLISH", "HOLD", "EMPTY"]
    value: Optional[str]
    reason: str
    winning_candidate: Optional[Candidate] = None
    dag_root_id: int = CONST_FALSE_ID
    truncated_dnf: Optional[Tuple[List[List[str]], bool]] = None


# ==================== Main Engine ====================

class MemRewindV4Engine:
    """MemRewind v4 core TCB state engine with counterfactual dominance compression & DAG k-cutsets."""

    def __init__(
        self,
        *,
        semantics: SemanticsMode = "eligible",
        k_order: int = 1,
        support_mode: SupportMode = "dag",
        dnf_cap: int = 16,
        use_dominance: bool = True,
        use_reversible_delta: bool = True,
        use_domain_quota: bool = True,
        critical_attrs: Optional[Set[str]] = None,
        per_scope_k: bool = True,
        cut_limit: Optional[int] = 64,
        rep_limit: Optional[int] = 64,
    ) -> None:
        self.semantics: SemanticsMode = semantics
        self.k_order: int = k_order
        self.support_mode: SupportMode = support_mode
        self.dnf_cap: int = dnf_cap
        self.use_dominance: bool = use_dominance
        self.use_reversible_delta: bool = use_reversible_delta
        self.use_domain_quota: bool = use_domain_quota
        self.per_scope_k: bool = per_scope_k
        self.cut_limit: Optional[int] = cut_limit
        self.rep_limit: Optional[int] = rep_limit
        self.critical_attrs: Set[str] = (
            set(critical_attrs)
            if critical_attrs is not None
            else {"deadline", "location", "recipient", "approval_policy", "owner", "reminder", "lead_days"}
        )

        self.dag = BooleanDAG()
        self.v_rev: int = 0
        self.seq_counter: int = 0
        self.current_step: int = 0
        self.r_cum: Set[str] = set()

        # Candidate pools per (entity, attr) ordered descending by rank = (priority, seq)
        self.candidates: Dict[Tuple[str, str], List[Candidate]] = {}
        # Active current slot materialization (explicit non-candidate fast-path view)
        self.active_slots: Dict[Tuple[str, str], Dict[str, Any]] = {}
        # Lightweight reversible delta ops per slot (zero old-value backup!)
        self.delta_ops: Dict[Tuple[str, str], List[DeltaOp]] = {}
        # Eviction gap watermark, over-k dominance dropped rank watermark, unscheduled loss & bounded per-scope tracking
        self.evicted_gap_rank: Dict[Tuple[str, str], Tuple[int, int]] = {}
        self.dominance_dropped_rank: Dict[Tuple[str, str], Tuple[int, int]] = {}
        self.slot_loss_count: Dict[Tuple[str, str], int] = {}
        # O(1)-bounded per-slot tracking: consumed hits (capped at k+1), extra non-cut sources (only for empty/partial cuts),
        # and live synced active-scope view (never accumulates dropped historical sources).
        self.slot_consumed_rev: Dict[Tuple[str, str], Set[str]] = {}
        self.slot_cut_extra_scope: Dict[Tuple[str, str], Set[str]] = {}
        self.slot_scope_sources: Dict[Tuple[str, str], Set[str]] = {}
        # Per-slot compiled dual support structures ("dag" | "cut" | "rep" | "dnf")
        self.slot_compiled_mode: Dict[Tuple[str, str], str] = {}
        self.slot_rep_records: Dict[Tuple[str, str], List[Tuple[Tuple[int, int], FrozenSet[str]]]] = {}
        self.slot_cut_records: Dict[Tuple[str, str], List[Tuple[Tuple[int, int], FrozenSet[FrozenSet[str]]]]] = {}

        # Authorized rules, dependency indices, and PendingPlan outputs (never side-effected directly!)
        self.rules: Dict[str, AuthorizedRule] = {}
        self.trigger_index: Dict[Tuple[str, str], List[str]] = {}
        self.pending_plans: Dict[str, PendingPlan] = {}

        # Out-of-band anchors for slow-path / audit accounting (pruned outside critical sinks if bounded)
        self.anchors: List[Dict[str, Any]] = []
        self.denied_events: List[Tuple[str, str]] = []

    def _build_dag_for_source(self, source_id: str, depends_on: Optional[List[str]] = None) -> int:
        leaves = [self.dag.leaf(source_id)]
        if depends_on:
            for dep in depends_on:
                leaves.append(self.dag.leaf(dep))
        return self.dag.make_and(leaves)

    def _compute_dnf_pair(self, dag_root_id: int) -> Tuple[List[List[str]], bool]:
        all_clauses, hard_trunc = expand_to_dnf(self.dag, dag_root_id, max_clauses=None)
        if self.support_mode == "dnf_lex":
            kept = all_clauses[: self.dnf_cap]
            trunc = hard_trunc or (len(all_clauses) > self.dnf_cap)
            return kept, trunc
        if self.support_mode == "dnf_diverse":
            kept, div_trunc = select_diverse_clauses(all_clauses, self.dnf_cap)
            return kept, (hard_trunc or div_trunc)
        raise ValueError(f"Unknown support_mode: {self.support_mode}")

    def _refresh_candidate_dnf(self, cand: Candidate) -> None:
        if self.support_mode in ("dag", "cut", "rep", "adaptive"):
            cand.truncated_dnf = None
            return
        cand.truncated_dnf = self._compute_dnf_pair(cand.dag_root_id)

    def _active_scope_sources(self, key: Tuple[str, str]) -> Set[str]:
        """Compute O(1)-bounded active sources dynamically from currently retained records & active deltas."""
        mode = self.slot_compiled_mode.get(key, "dag")
        srcs: Set[str] = set()
        if mode == "rep":
            for _, w in self.slot_rep_records.get(key, []):
                srcs.update(w)
            srcs.update(self.slot_cut_extra_scope.get(key, set()))
        elif mode == "cut":
            for _, fam in self.slot_cut_records.get(key, []):
                for cs in fam:
                    srcs.update(cs)
            srcs.update(self.slot_cut_extra_scope.get(key, set()))
        elif mode == "dag":
            for c in self.candidates.get(key, []):
                srcs.update(self.dag.sources_of(c.dag_root_id))
            srcs.update(self.slot_cut_extra_scope.get(key, set()))
        else:
            for c in self.candidates.get(key, []):
                if c.truncated_dnf is not None:
                    for cl in c.truncated_dnf[0]:
                        srcs.update(cl)
                else:
                    srcs.update(self.dag.sources_of(c.dag_root_id))
        for d in self.delta_ops.get(key, []):
            if not d.undone:
                if d.truncated_dnf is not None:
                    for cl in d.truncated_dnf[0]:
                        srcs.update(cl)
                else:
                    srcs.update(self.dag.sources_of(d.dag_root_id))
        return srcs

    def _sync_active_scope(self, key: Tuple[str, str]) -> Set[str]:
        act = self._active_scope_sources(key)
        if act:
            self.slot_scope_sources[key] = act
        else:
            self.slot_scope_sources.pop(key, None)
        return act

    def _refresh_cut_extra_scope(self, key: Tuple[str, str], carry_extra: Optional[Set[str]] = None) -> None:
        mode = self.slot_compiled_mode.get(key, "dag")
        pool = self.candidates.get(key, [])
        has_approx = any(c.approx_below_k for c in pool)
        if carry_extra is None:
            carry_extra = set(self.slot_cut_extra_scope.get(key, set())) if has_approx else set()
        elif not has_approx:
            carry_extra = set()

        if mode == "cut":
            cut_srcs = {s for _, fm in self.slot_cut_records.get(key, []) for cs in fm for s in cs}
            kept_dag_srcs = {s for c in pool for s in self.dag.sources_of(c.dag_root_id)}
            extra = (kept_dag_srcs | carry_extra) - cut_srcs
        elif mode == "rep" and has_approx and carry_extra:
            rep_srcs = {s for _, w in self.slot_rep_records.get(key, []) for s in w}
            extra = carry_extra - rep_srcs
        elif mode == "dag" and has_approx and carry_extra:
            dag_srcs = {s for c in pool for s in self.dag.sources_of(c.dag_root_id)}
            extra = carry_extra - dag_srcs
        else:
            extra = set()

        if extra:
            self.slot_cut_extra_scope[key] = extra
        else:
            self.slot_cut_extra_scope.pop(key, None)

    def _slot_eff_rev_count(self, key: Tuple[str, str]) -> int:
        if self.per_scope_k:
            if not self.r_cum:
                rev_cnt = len(self.slot_consumed_rev.get(key, set()))
            else:
                act = self.slot_scope_sources.get(key)
                if act is None:
                    act = self._active_scope_sources(key)
                consumed = self.slot_consumed_rev.get(key, set())
                rev_cnt = len(consumed | (self.r_cum & act))
        else:
            rev_cnt = len(self.r_cum)
        return rev_cnt + self.slot_loss_count.get(key, 0)

    def _eval_cand_k3(
        self,
        cand: Candidate,
        key: Optional[Tuple[str, str]] = None,
        eff_rev_cnt: Optional[int] = None,
    ) -> str:
        k = key if key is not None else (cand.entity, cand.attr)
        mode = self.slot_compiled_mode.get(k, "dag")
        if eff_rev_cnt is None:
            eff_rev_cnt = self._slot_eff_rev_count(k)

        if mode == "rep":
            if cand.approx_below_k and eff_rev_cnt > self.k_order:
                return "U"
            recs = [w for rk, w in self.slot_rep_records.get(k, []) if rk == cand.rank]
            for w in recs:
                if w.isdisjoint(self.r_cum):
                    return "T"
            return "F" if eff_rev_cnt <= self.k_order else "U"

        if mode == "cut":
            fams = [f for rk, f in self.slot_cut_records.get(k, []) if rk == cand.rank]
            if any(cs <= self.r_cum for fam in fams for cs in fam):
                return "F"
            return "T" if eff_rev_cnt <= self.k_order else "U"

        if mode == "dag" or self.support_mode in ("dag", "adaptive", "rep", "cut"):
            if cand.approx_below_k and eff_rev_cnt > self.k_order:
                return "U"
            return eval_dag_k3(self.dag, cand.dag_root_id, self.r_cum, truncated_dnf=None)
        assert cand.truncated_dnf is not None
        return eval_dag_k3(None, None, self.r_cum, truncated_dnf=cand.truncated_dnf)

    def _eval_formula_k3(self, dag_id: int, trunc_dnf: Optional[Tuple[List[List[str]], bool]] = None) -> str:
        if self.support_mode in ("dag", "cut", "rep", "adaptive") or trunc_dnf is None:
            return eval_dag_k3(self.dag, dag_id, self.r_cum, truncated_dnf=None)
        return eval_dag_k3(None, None, self.r_cum, truncated_dnf=trunc_dnf)

    def _dag_implies(self, a: int, b: int, memo: Optional[Dict[Tuple[int, int], bool]] = None) -> bool:
        """Sound structural check: if formula a evaluates to T then formula b evaluates to T for ALL R_cum."""
        if a == b or a == CONST_FALSE_ID or b == CONST_TRUE_ID:
            return True
        if b == CONST_FALSE_ID or a == CONST_TRUE_ID:
            return False
        if memo is None:
            memo = {}
        cached = memo.get((a, b))
        if cached is not None:
            return cached
        na = self.dag.nodes[a]
        nb = self.dag.nodes[b]
        if nb.kind == "and":
            res = all(self._dag_implies(a, ch, memo) for ch in nb.children)
        elif na.kind == "and":
            res = any(self._dag_implies(ch, b, memo) for ch in na.children)
        elif na.kind == "or":
            res = all(self._dag_implies(ch, b, memo) for ch in na.children)
        elif nb.kind == "or":
            res = any(self._dag_implies(a, ch, memo) for ch in nb.children)
        else:
            res = False
        memo[(a, b)] = res
        return res

    @staticmethod
    def _outlives(kh: Candidate, ci: Candidate) -> bool:
        """Higher-ranked candidate `kh` can eliminate `ci` only if `kh` is guaranteed to outlive `ci`."""
        return (kh.expires_at is None) or (ci.expires_at is not None and kh.expires_at >= ci.expires_at)

    def _compress_slot_candidates(self, key: Tuple[str, str], added_dag_root: Optional[int] = None) -> int:
        """Apply expiry-aware Multi-Source Counterfactual Dominance Compression + Dual Cut/Rep compilation."""
        pool = self.candidates.get(key, [])
        pool.sort(key=lambda c: c.rank, reverse=True)
        prev_extra = set(self.slot_cut_extra_scope.get(key, set()))
        self.slot_rep_records.pop(key, None)
        self.slot_cut_records.pop(key, None)
        self.slot_cut_extra_scope.pop(key, None)
        self.slot_compiled_mode[key] = "dnf" if self.support_mode in ("dnf_lex", "dnf_diverse") else "dag"
        if not pool or not self.use_dominance:
            if not self.use_dominance and pool and added_dag_root is not None:
                self.slot_scope_sources.setdefault(key, set()).update(self.dag.sources_of(added_dag_root))
            else:
                self._sync_active_scope(key)
            return 0

        if self.support_mode in ("cut", "rep", "adaptive"):
            exp_buckets = sorted({c.expires_at for c in pool}, key=lambda e: (1 if e is None else 0, -(e or 0)))
            eff_cut_lim = self.cut_limit if self.cut_limit is not None else 64
            eff_rep_lim = self.rep_limit if self.rep_limit is not None else 64
            slot_key_len = len(json.dumps(f"{key[0]}||{key[1]}", separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

            def _cands_serialized_bytes(cands: List[Candidate], c_mode: str) -> int:
                return sum(
                    len(json.dumps(c.to_compact(self.support_mode, c_mode), separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
                    for c in cands
                )

            target_mode = self.support_mode
            if target_mode == "adaptive":
                extra_carried = prev_extra if any(c.approx_below_k for c in pool) else None
                if len(exp_buckets) == 1:
                    cand_base = {
                        c.rank: len(
                            json.dumps(c.to_compact(self.support_mode, "rep"), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                        ) - 4
                        for c in pool
                    }
                    target_mode, _ = choose_adaptive_mode(
                        self.dag,
                        [(c.rank, c.dag_root_id) for c in pool],
                        self.k_order,
                        cut_limit=eff_cut_lim,
                        rep_limit=eff_rep_lim,
                        cand_base_bytes=cand_base,
                        slot_key_len=slot_key_len,
                        extra_carried_cut_sources=extra_carried,
                    )
                else:
                    # Pick rep vs cut vs dag based on full bucket feasibility and total persisted byte footprint
                    rep_map_t: Dict[Tuple[Tuple[int, int], FrozenSet[str]], bool] = {}
                    rep_ok = True
                    for eb in exp_buckets:
                        sub = [c for c in pool if c.expires_at is None or (eb is not None and c.expires_at >= eb)]
                        recs, ov = compress_rep_records(self.dag, [(c.rank, c.dag_root_id) for c in sub], self.k_order, max_records=eff_rep_lim)
                        if ov:
                            rep_ok = False
                            break
                        for rk, w in recs:
                            rep_map_t[(rk, w)] = True
                        if len(rep_map_t) > eff_rep_lim:
                            rep_ok = False
                            break

                    cut_map_t: Dict[Tuple[int, int], List[FrozenSet[FrozenSet[str]]]] = {}
                    cut_ok = True
                    merged_t: List[Tuple[Tuple[int, int], FrozenSet[FrozenSet[str]]]] = []
                    for eb in exp_buckets:
                        sub = [c for c in pool if c.expires_at is None or (eb is not None and c.expires_at >= eb)]
                        recs, ov = compress_cut_records(self.dag, [(c.rank, c.dag_root_id) for c in sub], self.k_order, cut_limit=eff_cut_lim)
                        if ov:
                            cut_ok = False
                            break
                        for rk, f in recs:
                            cut_map_t.setdefault(rk, []).append(f)
                    if cut_ok:
                        merged_t = [(rk, minimize_antichain([cs for fm in fms for cs in fm])) for rk, fms in cut_map_t.items()]
                        if sum(len(fm) for _, fm in merged_t) > eff_cut_lim:
                            cut_ok = False

                    rep_kept_ranks = {rk for rk, _ in rep_map_t} if rep_ok else set()
                    cut_kept_ranks = {rk for rk, _ in merged_t} if cut_ok else set()
                    if rep_ok:
                        dag_kept_ranks = rep_kept_ranks
                    elif cut_ok:
                        dag_kept_ranks = cut_kept_ranks
                    else:
                        dag_kept_ranks = {c.rank for c in pool}
                    dag_pool = [c for c in pool if c.rank in dag_kept_ranks]
                    dag_extra_b = (
                        len(json.dumps(sorted(prev_extra), separators=(",", ":"), ensure_ascii=False).encode("utf-8")) + slot_key_len + 4
                    ) if (prev_extra and any(c.approx_below_k for c in dag_pool)) else 0
                    dag_b = (
                        len(json.dumps(self.dag.serialize_nodes([c.dag_root_id for c in dag_pool]), separators=(",", ":")).encode("utf-8"))
                        + _cands_serialized_bytes(dag_pool, "dag")
                        + dag_extra_b
                    )
                    best_opts: List[Tuple[int, str]] = [(dag_b, "dag")]
                    if rep_ok:
                        rep_pool = [c for c in pool if c.rank in rep_kept_ranks]
                        rb = (
                            len(json.dumps([[list(rk), sorted(w)] for rk, w in rep_map_t], separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
                            + _cands_serialized_bytes(rep_pool, "rep")
                        )
                        best_opts.append((rb, "rep"))
                    if cut_ok:
                        cut_pool = [c for c in pool if c.rank in cut_kept_ranks]
                        cut_srcs_t = {s for _, fm in merged_t for cs in fm for s in cs}
                        kept_dag_srcs_t = {s for c in cut_pool for s in self.dag.sources_of(c.dag_root_id)}
                        if any(c.approx_below_k for c in cut_pool):
                            kept_dag_srcs_t.update(prev_extra)
                        cut_extra_t = sorted(kept_dag_srcs_t - cut_srcs_t)
                        cut_extra_b = (
                            len(json.dumps(cut_extra_t, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) + slot_key_len + 4
                        ) if cut_extra_t else 0
                        cb = (
                            len(json.dumps([[list(rk), [sorted(c) for c in fm]] for rk, fm in merged_t], separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
                            + cut_extra_b
                            + _cands_serialized_bytes(cut_pool, "cut")
                        )
                        best_opts.append((cb, "cut"))
                    best_opts.sort(key=lambda x: (x[0], 0 if x[1] == "rep" else (1 if x[1] == "cut" else 2)))
                    target_mode = best_opts[0][1]

            if target_mode == "rep":
                rep_set: Dict[Tuple[Tuple[int, int], FrozenSet[str]], bool] = {}
                rep_ov = False
                for eb in exp_buckets:
                    sub = [c for c in pool if c.expires_at is None or (eb is not None and c.expires_at >= eb)]
                    recs, ov = compress_rep_records(self.dag, [(c.rank, c.dag_root_id) for c in sub], self.k_order, max_records=self.rep_limit)
                    if ov:
                        rep_ov = True
                        break
                    for rk, w in recs:
                        rep_set[(rk, w)] = True
                if not rep_ov:
                    all_recs = sorted(rep_set.keys(), key=lambda x: x[0], reverse=True)
                    kept_ranks = {rk for rk, _ in all_recs}
                    kept = [c for c in pool if c.rank in kept_ranks]
                    dropped = [c for c in pool if c.rank not in kept_ranks]
                    k_bounded = [
                        ci for ci in dropped
                        if not any(
                            (not kh.approx_below_k) and (not ci.approx_below_k)
                            and self._outlives(kh, ci) and self._dag_implies(ci.dag_root_id, kh.dag_root_id)
                            for kh in kept
                        )
                    ]
                    self.candidates[key] = kept
                    self.slot_compiled_mode[key] = "rep"
                    self.slot_rep_records[key] = all_recs
                    self._refresh_cut_extra_scope(key, carry_extra=prev_extra)
                    if k_bounded:
                        md = max(c.rank for c in k_bounded)
                        prev = self.dominance_dropped_rank.get(key)
                        if prev is None or md > prev:
                            self.dominance_dropped_rank[key] = md
                    self._sync_active_scope(key)
                    return len(dropped)

            elif target_mode == "cut":
                cut_acc: Dict[Tuple[int, int], List[FrozenSet[FrozenSet[str]]]] = {}
                cut_ov = False
                for eb in exp_buckets:
                    sub = [c for c in pool if c.expires_at is None or (eb is not None and c.expires_at >= eb)]
                    recs, ov = compress_cut_records(self.dag, [(c.rank, c.dag_root_id) for c in sub], self.k_order, cut_limit=self.cut_limit)
                    if ov:
                        cut_ov = True
                        break
                    for rk, fm in recs:
                        cut_acc.setdefault(rk, []).append(fm)
                if not cut_ov:
                    all_cut_recs = sorted(
                        [(rk, minimize_antichain([cs for fm in fms for cs in fm])) for rk, fms in cut_acc.items()],
                        key=lambda x: x[0],
                        reverse=True,
                    )
                    kept_ranks = {rk for rk, _ in all_cut_recs}
                    kept = [c for c in pool if c.rank in kept_ranks]
                    dropped = [c for c in pool if c.rank not in kept_ranks]
                    k_bounded = [
                        ci for ci in dropped
                        if not any(
                            (not kh.approx_below_k) and (not ci.approx_below_k)
                            and self._outlives(kh, ci) and self._dag_implies(ci.dag_root_id, kh.dag_root_id)
                            for kh in kept
                        )
                    ]
                    self.candidates[key] = kept
                    self.slot_compiled_mode[key] = "cut"
                    self.slot_cut_records[key] = all_cut_recs
                    self._refresh_cut_extra_scope(key, carry_extra=prev_extra)
                    if k_bounded:
                        md = max(c.rank for c in k_bounded)
                        prev = self.dominance_dropped_rank.get(key)
                        if prev is None or md > prev:
                            self.dominance_dropped_rank[key] = md
                    self._sync_active_scope(key)
                    return len(dropped)

        if len(pool) <= 1:
            self._refresh_cut_extra_scope(key, carry_extra=prev_extra)
            self._sync_active_scope(key)
            return 0

        kept: List[Candidate] = [pool[0]]
        k_bounded_dropped: List[Candidate] = []
        total_dropped = 0
        uniform_expiry = (len({c.expires_at for c in pool}) == 1)

        if uniform_expiry:
            # Fast single-pass failure scenario family U_k on FULL DAG
            u_family: Set[FrozenSet[str]] = set(compute_k_cutsets(self.dag, pool[0].dag_root_id, self.k_order))
            for ci in pool[1:]:
                keep_ci = False
                if u_family:
                    c_i_cuts = compute_k_cutsets(self.dag, ci.dag_root_id, self.k_order)
                    survives_some = any(all(not c.issubset(r_set) for c in c_i_cuts) for r_set in u_family)
                    if survives_some:
                        keep_ci = True
                        kept.append(ci)
                        next_raw: List[FrozenSet[str]] = []
                        for r_set in u_family:
                            for c in c_i_cuts:
                                u = r_set | c
                                if len(u) <= self.k_order:
                                    next_raw.append(u)
                        u_family = set(minimize_antichain(next_raw))
                if not keep_ci:
                    total_dropped += 1
                    uncond_dom = any(
                        (not kh.approx_below_k) and (not ci.approx_below_k)
                        and self._dag_implies(ci.dag_root_id, kh.dag_root_id)
                        for kh in kept
                    )
                    if not uncond_dom:
                        k_bounded_dropped.append(ci)
        else:
            # Expiry-aware: only higher-ranked candidates that strictly outlive `ci` may dominate `ci`
            cut_cache: Dict[int, FrozenSet[FrozenSet[str]]] = {}
            for ci in pool[1:]:
                outliving_higher = [kh for kh in kept if self._outlives(kh, ci)]
                keep_ci = True
                if outliving_higher:
                    u_sub: Set[FrozenSet[str]] = {frozenset()}
                    for kh in outliving_higher:
                        if kh.dag_root_id not in cut_cache:
                            cut_cache[kh.dag_root_id] = compute_k_cutsets(self.dag, kh.dag_root_id, self.k_order)
                        kh_cuts = cut_cache[kh.dag_root_id]
                        nxt_raw: List[FrozenSet[str]] = []
                        for r_set in u_sub:
                            for c in kh_cuts:
                                u = r_set | c
                                if len(u) <= self.k_order:
                                    nxt_raw.append(u)
                        u_sub = set(minimize_antichain(nxt_raw))
                        if not u_sub:
                            break
                    if not u_sub:
                        keep_ci = False
                    else:
                        if ci.dag_root_id not in cut_cache:
                            cut_cache[ci.dag_root_id] = compute_k_cutsets(self.dag, ci.dag_root_id, self.k_order)
                        c_i_cuts = cut_cache[ci.dag_root_id]
                        keep_ci = any(all(not c.issubset(r_set) for c in c_i_cuts) for r_set in u_sub)
                if keep_ci:
                    kept.append(ci)
                else:
                    total_dropped += 1
                    uncond_dom = any(
                        (not kh.approx_below_k) and (not ci.approx_below_k)
                        and self._outlives(kh, ci) and self._dag_implies(ci.dag_root_id, kh.dag_root_id)
                        for kh in kept
                    )
                    if not uncond_dom:
                        k_bounded_dropped.append(ci)

        self.candidates[key] = kept
        self._refresh_cut_extra_scope(key, carry_extra=prev_extra)
        if k_bounded_dropped:
            max_drop_rank = max(c.rank for c in k_bounded_dropped)
            prev = self.dominance_dropped_rank.get(key)
            if prev is None or max_drop_rank > prev:
                self.dominance_dropped_rank[key] = max_drop_rank
        self._sync_active_scope(key)
        return total_dropped

    def compact_dag(self) -> Dict[str, int]:
        """Garbage-collect dead BooleanDAG nodes unreachable from retained candidates/deltas/rules/plans."""
        old_nodes = len(self.dag.nodes)
        new_dag = BooleanDAG()
        memo: Dict[int, int] = {CONST_TRUE_ID: CONST_TRUE_ID, CONST_FALSE_ID: CONST_FALSE_ID}

        def _copy(root_id: int) -> int:
            if root_id in memo:
                return memo[root_id]
            stack: List[Tuple[int, bool]] = [(root_id, False)]
            while stack:
                nid, ready = stack.pop()
                if nid in memo:
                    continue
                nd = self.dag.nodes[nid]
                if nd.kind == "true":
                    memo[nid] = CONST_TRUE_ID
                elif nd.kind == "false":
                    memo[nid] = CONST_FALSE_ID
                elif nd.kind == "leaf":
                    assert nd.source_id is not None
                    memo[nid] = new_dag.leaf(nd.source_id)
                elif not ready:
                    stack.append((nid, True))
                    for ch in reversed(nd.children):
                        if ch not in memo:
                            stack.append((ch, False))
                else:
                    chs = [memo[ch] for ch in nd.children]
                    memo[nid] = new_dag.make_and(chs) if nd.kind == "and" else new_dag.make_or(chs)
            return memo[root_id]

        for pool in self.candidates.values():
            for c in pool:
                c.dag_root_id = _copy(c.dag_root_id)
        for dops in self.delta_ops.values():
            for d in dops:
                if not d.undone:
                    d.dag_root_id = _copy(d.dag_root_id)
        for rl in self.rules.values():
            rl.rule_dag_id = _copy(rl.rule_dag_id)
        for pl in self.pending_plans.values():
            pl.dag_root_id = _copy(pl.dag_root_id)

        self.dag = new_dag
        return {"before": old_nodes, "after": len(self.dag.nodes)}

    def _maybe_compact_dag(self) -> None:
        if not self.use_dominance:
            return
        live_roots = sum(len(pool) for pool in self.candidates.values()) + len(self.rules)
        if len(self.dag.nodes) >= 256 and len(self.dag.nodes) > 8 * max(16, live_roots):
            self.compact_dag()

    def propose_write(
        self,
        entity: str,
        attr: str,
        value: str,
        source_id: str,
        priority: int,
        *,
        trust_domain: str = "trusted",
        op_type: str = "overwrite",  # "overwrite" | "reversible_delta"
        delta_kind: Optional[str] = None,
        delta_arg: int = 0,
        depends_on_sources: Optional[List[str]] = None,
        revoked_or_expired: bool = False,
        denied_side_effect: bool = False,
        corroborate_same_value: bool = False,
        custom_dag_root: Optional[int] = None,
        quote: Optional[str] = None,
        expires_at: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Process a write proposal under explicit vs suppression & non-revival safety rules."""
        # Non-revival Safety Boundaries (a), (b), (d)
        if priority <= 0:
            self.denied_events.append((source_id, "boundary_a_zero_priority"))
            return False, "denied_zero_priority"
        if revoked_or_expired or (expires_at is not None and expires_at <= self.current_step):
            self.denied_events.append((source_id, "boundary_b_revoked_or_expired"))
            return False, "denied_revoked_or_expired"
        if denied_side_effect:
            self.denied_events.append((source_id, "boundary_d_denied_side_effect"))
            return False, "denied_side_effect"

        key = (entity, attr)
        self.seq_counter += 1
        seq = self.seq_counter

        # Resolve current active winner BEFORE this write
        cur_res = self.resolve_slot(key)
        cur_prio = cur_res.winning_candidate.priority if cur_res.winning_candidate is not None else -1

        # O(1) witness-saturated corroboration fast-path (avoids growing BooleanDAG or recompiling after k+1 witnesses)
        if (
            op_type != "reversible_delta"
            and corroborate_same_value
            and custom_dag_root is None
            and not depends_on_sources
            and cur_res.status == "PUBLISH"
            and cur_res.winning_candidate is not None
            and self.use_dominance
            and self.support_mode in ("rep", "adaptive")
            and self.slot_compiled_mode.get(key) == "rep"
        ):
            wc = cur_res.winning_candidate
            has_active_delta = any(
                d.base_cand_seq == wc.seq
                and not d.undone
                and self._eval_formula_k3(d.dag_root_id, d.truncated_dnf) == "T"
                for d in self.delta_ops.get(key, [])
            )
            if (
                (not has_active_delta)
                and wc.expires_at == expires_at
                and wc.value.strip().lower() == value.strip().lower()
                and priority == wc.priority
            ):
                cur_recs = [w for rk, w in self.slot_rep_records.get(key, []) if rk == wc.rank]
                if cur_recs:
                    frontier: Tuple[FrozenSet[str], ...] = (frozenset(),)
                    for w_rec in cur_recs:
                        frontier = block_frontier(frontier, w_rec, self.k_order)
                        if not frontier:
                            break
                    if not frontier:
                        wc.approx_below_k = True
                        self._sync_active_slot_cache(key)
                        self._recompute_triggered_rules({key})
                        return True, "corroborated"

        dag_root = custom_dag_root if custom_dag_root is not None else self._build_dag_for_source(source_id, depends_on_sources)

        # Reversible Algebraic Delta fast-path (Zero CoW old-value backup + full compound DAG + expiry!)
        if op_type == "reversible_delta":
            if cur_res.status != "PUBLISH" or cur_res.winning_candidate is None or cur_res.value is None:
                return False, "delta_no_active_base"
            if priority < cur_prio:
                if self.semantics == "admitted":
                    self.denied_events.append((source_id, "delta_suppressed_admitted"))
                    return False, "suppressed_admitted"
                return False, "delta_lower_priority_suppressed"
            d_dnf = self._compute_dnf_pair(dag_root) if self.support_mode in ("dnf_lex", "dnf_diverse") else None
            d_st = self._eval_formula_k3(dag_root, d_dnf)
            if d_st == "F":
                self.denied_events.append((source_id, "boundary_b_revoked_or_expired"))
                return False, "denied_revoked_or_expired"
            if self.use_reversible_delta:
                assert delta_kind is not None
                base_cand = cur_res.winning_candidate
                new_val = apply_algebraic_delta(base_cand.value, delta_kind, delta_arg)
                base_cand.value = new_val
                dop = DeltaOp(
                    op_id=f"dop_{seq}",
                    op_kind=delta_kind,
                    delta_arg=delta_arg,
                    source_id=source_id,
                    priority=priority,
                    seq=seq,
                    base_cand_seq=base_cand.seq,
                    dag_root_id=dag_root,
                    expires_at=expires_at,
                    hold_uncertain=(d_st == "U"),
                    truncated_dnf=d_dnf,
                )
                self.delta_ops.setdefault(key, []).append(dop)
                self._sync_active_scope(key)
                self._sync_active_slot_cache(key)
                self._recompute_triggered_rules({key})
                self._maybe_compact_dag()
                return True, "delta_applied_zero_cow"
            else:
                assert delta_kind is not None
                value = apply_algebraic_delta(cur_res.value, delta_kind, delta_arg)
                dag_root = self.dag.make_and([cur_res.winning_candidate.dag_root_id, dag_root])

        # Check corroboration on currently matching candidate (OR-merge ONLY at exact same priority, expiry, and no active delta)
        pool = self.candidates.setdefault(key, [])
        if corroborate_same_value and cur_res.status == "PUBLISH" and cur_res.winning_candidate is not None:
            wc = cur_res.winning_candidate
            has_active_delta = any(
                d.base_cand_seq == wc.seq
                and not d.undone
                and self._eval_formula_k3(d.dag_root_id, d.truncated_dnf) == "T"
                for d in self.delta_ops.get(key, [])
            )
            if (
                (not has_active_delta)
                and wc.expires_at == expires_at
                and wc.value.strip().lower() == value.strip().lower()
                and priority == wc.priority
            ):
                if (
                    self.use_dominance
                    and self.support_mode in ("rep", "adaptive")
                    and self.slot_compiled_mode.get(key) == "rep"
                ):
                    cur_recs = [w for rk, w in self.slot_rep_records.get(key, []) if rk == wc.rank]
                    if cur_recs:
                        frontier = (frozenset(),)
                        for w_rec in cur_recs:
                            frontier = block_frontier(frontier, w_rec, self.k_order)
                            if not frontier:
                                break
                        if not frontier:
                            wc.approx_below_k = True
                            self._sync_active_slot_cache(key)
                            self._recompute_triggered_rules({key})
                            self._maybe_compact_dag()
                            return True, "corroborated"
                wc.dag_root_id = self.dag.make_or([wc.dag_root_id, dag_root])
                self._refresh_candidate_dnf(wc)
                self._compress_slot_candidates(key, added_dag_root=dag_root)
                self._sync_active_slot_cache(key)
                self._recompute_triggered_rules({key})
                self._maybe_compact_dag()
                return True, "corroborated"

        is_suppressed = (cur_prio > priority)
        if self.semantics == "admitted" and is_suppressed:
            self.denied_events.append((source_id, "suppressed_under_admitted"))
            return False, "suppressed_rejected_admitted"

        # If overwriting an active slot that had un-undone reversible delta(s), mark intervened
        if not is_suppressed and key in self.delta_ops:
            active_dops = [
                d
                for d in self.delta_ops[key]
                if not d.undone and self._eval_formula_k3(d.dag_root_id, d.truncated_dnf) == "T"
            ]
            for d in active_dops:
                d.intervened = True

        cand = Candidate(
            cand_id=f"c_{seq}",
            entity=entity,
            attr=attr,
            value=value,
            priority=priority,
            seq=seq,
            dag_root_id=dag_root,
            trust_domain=trust_domain,
            is_admitted=(not is_suppressed),
            is_suppressed=is_suppressed,
            expires_at=expires_at,
        )
        self._refresh_candidate_dnf(cand)
        pool.append(cand)
        self._compress_slot_candidates(key, added_dag_root=dag_root)

        if quote and (attr in self.critical_attrs or self._is_rule_referenced(key)):
            self.anchors.append({"source_id": source_id, "entity": entity, "attr": attr, "quote": quote, "trust_domain": trust_domain, "seq": seq})

        self._sync_active_slot_cache(key)
        self._recompute_triggered_rules({key})
        self._maybe_compact_dag()
        return True, ("suppressed_retained" if is_suppressed else "admitted")

    def resolve_slot(self, key: Tuple[str, str]) -> SlotResolution:
        """Resolve winning value under R_cum enforcing Stop-on-U invariant (`Fix-3`), gap_rank <= bar, & per-scope k."""
        pool = sorted(self.candidates.get(key, []), key=lambda c: c.rank, reverse=True)
        eff_rev_cnt = self._slot_eff_rev_count(key)

        gap_r = self.evicted_gap_rank.get(key)
        dom_r = self.dominance_dropped_rank.get(key) if eff_rev_cnt > self.k_order else None
        bar: Optional[Tuple[int, int]] = None
        if gap_r is not None and dom_r is not None:
            bar = max(gap_r, dom_r)
        else:
            bar = gap_r if gap_r is not None else dom_r

        for c in pool:
            # Fix gap_rank boundary: Hold iff rank <= bar (any equally-ranked/older lower candidate behind a gap/over-k barrier holds)
            if bar is not None and c.rank <= bar:
                return SlotResolution("HOLD", None, "gap_or_over_k_barrier")
            st = self._eval_cand_k3(c, key, eff_rev_cnt)
            if st == "F":
                continue
            if st == "U":
                # Fix-3 Stop-on-U invariant: NEVER skip intermediate U to publish lower T!
                return SlotResolution("HOLD", None, "stop_on_U")
            # Check active non-undone DeltaOps anchored to winning candidate c for U state
            for d in self.delta_ops.get(key, []):
                if d.base_cand_seq == c.seq and not d.undone:
                    if d.hold_uncertain or self._eval_formula_k3(d.dag_root_id, d.truncated_dnf) == "U":
                        return SlotResolution("HOLD", None, "delta_support_unknown")
            # st == "T"
            return SlotResolution(
                "PUBLISH",
                c.value,
                "ok",
                winning_candidate=c,
                dag_root_id=c.dag_root_id,
                truncated_dnf=c.truncated_dnf,
            )

        if bar is not None:
            return SlotResolution("HOLD", None, "gap_or_over_k_after_all_F")
        return SlotResolution("EMPTY", None, "all_retracted_or_unwritten")

    def _sync_active_slot_cache(self, key: Tuple[str, str]) -> None:
        res = self.resolve_slot(key)
        if res.status == "PUBLISH":
            assert res.winning_candidate is not None
            self.active_slots[key] = {
                "value": res.value,
                "status": "active",
                "seq": res.winning_candidate.seq,
                "priority": res.winning_candidate.priority,
            }
        elif res.status == "HOLD":
            self.active_slots[key] = {"value": "UNKNOWN", "status": "hold", "reason": res.reason}
        else:
            self.active_slots.pop(key, None)

    def _is_rule_referenced(self, key: Tuple[str, str]) -> bool:
        return key in self.trigger_index or any((r.out_entity, r.out_attr) == key for r in self.rules.values())

    def _eval_cond_k3(self, cond: CondNode) -> Tuple[str, int, Optional[Tuple[List[List[str]], bool]]]:
        if isinstance(cond, AtomCond):
            key = (cond.entity, cond.attr)
            res = self.resolve_slot(key)
            if res.status == "HOLD":
                return "U", CONST_FALSE_ID, None
            if res.status == "EMPTY" or res.value is None:
                return "U", CONST_FALSE_ID, None
            match = res.value.strip().lower() == cond.target_val.strip().lower()
            tv = match if cond.op == "==" else (not match)
            return ("T" if tv else "F"), res.dag_root_id, res.truncated_dnf

        if isinstance(cond, NotCond):
            sub_tv, sub_dag, sub_dnf = self._eval_cond_k3(cond.child)
            if sub_tv == "U":
                return "U", CONST_FALSE_ID, None
            return ("F" if sub_tv == "T" else "T"), sub_dag, sub_dnf

        if isinstance(cond, AndCond):
            ltv, ldag, ldnf = self._eval_cond_k3(cond.left)
            rtv, rdag, rdnf = self._eval_cond_k3(cond.right)
            if ltv == "F" and rtv == "F":
                # Keep left branch cleanly for K3 propagation
                return "F", self.dag.make_or([ldag, rdag]), None
            if ltv == "F":
                return "F", ldag, ldnf
            if rtv == "F":
                return "F", rdag, rdnf
            if ltv == "T" and rtv == "T":
                both_dag = self.dag.make_and([ldag, rdag])
                both_dnf = None
                if ldnf is not None and rdnf is not None:
                    cl, tr = expand_to_dnf(self.dag, both_dag, max_clauses=self.dnf_cap)
                    both_dnf = (cl, tr or ldnf[1] or rdnf[1])
                return "T", both_dag, both_dnf
            return "U", CONST_FALSE_ID, None

        if isinstance(cond, OrCond):
            ltv, ldag, ldnf = self._eval_cond_k3(cond.left)
            rtv, rdag, rdnf = self._eval_cond_k3(cond.right)
            if ltv == "T":
                return "T", ldag, ldnf
            if rtv == "T":
                return "T", rdag, rdnf
            if ltv == "F" and rtv == "F":
                return "F", self.dag.make_and([ldag, rdag]), None
            return "U", CONST_FALSE_ID, None

        raise ValueError(f"Unknown CondNode: {cond}")

    def _eval_action_spec(self, act: ActionSpec) -> Tuple[str, Optional[str], Dict[str, Any], int]:
        if act.kind == "none":
            return "none", None, {}, CONST_TRUE_ID
        if act.kind == "const":
            return "ok", act.const_val, {"const_val": act.const_val}, CONST_TRUE_ID
        if act.kind == "slot_ref":
            assert act.base_slot is not None
            res = self.resolve_slot(act.base_slot)
            if res.status != "PUBLISH" or res.value is None:
                return "hold_unverified", None, {}, CONST_FALSE_ID
            return "ok", res.value, {"base": res.value}, res.dag_root_id
        if act.kind == "prev_day_param":
            assert act.base_slot is not None and act.param_slot is not None
            b_res = self.resolve_slot(act.base_slot)
            p_res = self.resolve_slot(act.param_slot)
            if b_res.status != "PUBLISH" or p_res.status != "PUBLISH" or b_res.value is None or p_res.value is None:
                return "hold_unverified", None, {}, CONST_FALSE_ID
            try:
                days = int(re.findall(r"-?\d+", p_res.value)[0])
            except Exception:
                return "hold_unverified", None, {}, CONST_FALSE_ID
            out_day = _prev_day_n(b_res.value, days)
            params = {"base_date": b_res.value, "lead_days": days, "target_day": out_day}
            return "ok", out_day, params, self.dag.make_and([b_res.dag_root_id, p_res.dag_root_id])
        raise ValueError(f"Unknown ActionSpec kind: {act.kind}")

    def _recompute_rule(self, rl: AuthorizedRule) -> None:
        """Evaluate rule and emit a PendingPlan (boundary e: never triggers external side effect directly)."""
        r_st = self._eval_formula_k3(rl.rule_dag_id)
        if r_st == "F":
            self.pending_plans[rl.rule_id] = PendingPlan(
                rl.rule_id, rl.out_entity, rl.out_attr, "disabled", reason="rule_source_retracted"
            )
            return
        if r_st == "U":
            self.pending_plans[rl.rule_id] = PendingPlan(
                rl.rule_id, rl.out_entity, rl.out_attr, "hold_unverified", reason="rule_source_unknown"
            )
            return

        cond_tv, cond_dag, cond_dnf = self._eval_cond_k3(rl.cond)
        if cond_tv == "U":
            self.pending_plans[rl.rule_id] = PendingPlan(
                rl.rule_id, rl.out_entity, rl.out_attr, "hold_unverified", reason="condition_unknown"
            )
            return

        chosen_act = rl.then_action if cond_tv == "T" else rl.else_action
        act_st, act_val, params, act_dag = self._eval_action_spec(chosen_act)
        if act_st == "none":
            self.pending_plans[rl.rule_id] = PendingPlan(
                rl.rule_id, rl.out_entity, rl.out_attr, "unborn", reason="branch_action_none"
            )
            return
        if act_st == "hold_unverified":
            self.pending_plans[rl.rule_id] = PendingPlan(
                rl.rule_id, rl.out_entity, rl.out_attr, "hold_unverified", reason="action_param_unknown"
            )
            return

        plan_dag = self.dag.make_and([rl.rule_dag_id, cond_dag, act_dag])
        self.pending_plans[rl.rule_id] = PendingPlan(
            rule_id=rl.rule_id,
            out_entity=rl.out_entity,
            out_attr=rl.out_attr,
            status="pending_confirmation",
            value=act_val,
            params=params,
            dag_root_id=plan_dag,
            truncated_dnf=cond_dnf,
            reason="ok",
        )

    def _recompute_triggered_rules(self, seed_keys: Set[Tuple[str, str]]) -> None:
        affected: Set[str] = set()
        for sk in seed_keys:
            affected.update(self.trigger_index.get(sk, []))
        for rid in affected:
            self._recompute_rule(self.rules[rid])

    def _rule_would_cycle(
        self,
        out_entity: str,
        out_attr: str,
        cond: CondNode,
        then_action: ActionSpec,
        else_action: ActionSpec,
    ) -> bool:
        """C4: DFS cycle detection over production edges (input slot -> output slot).

        A new rule r: (cond|param slots) -> target creates a cycle iff the target
        can already reach one of r's input slots through existing production edges.
        """
        target = (out_entity, out_attr)
        watched: Set[Tuple[str, str]] = set()
        for slot in cond.referenced_slots() + then_action.action_param_slots() + else_action.action_param_slots():
            watched.add(slot)
        if target in watched:
            return True
        # consumers: slot -> rules that READ the slot; their outputs advance the DFS
        consumers: Dict[Tuple[str, str], List[str]] = {}
        for rl in self.rules.values():
            for slot in rl.cond.referenced_slots() + rl.then_action.action_param_slots() + rl.else_action.action_param_slots():
                consumers.setdefault(slot, []).append(rl.rule_id)
        stack = [target]
        seen: Set[Tuple[str, str]] = set()
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            if cur in watched:
                return True
            for rid in consumers.get(cur, []):
                rl = self.rules[rid]
                stack.append((rl.out_entity, rl.out_attr))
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
        priority: int = 3,
        *,
        depends_on_sources: Optional[List[str]] = None,
        revoked_or_expired: bool = False,
    ) -> Tuple[bool, str]:
        if priority <= 0 or revoked_or_expired:
            return False, "denied_rule_boundary"
        if self._rule_would_cycle(out_entity, out_attr, cond, then_action, else_action):
            return False, "denied_rule_cycle"
        self.seq_counter += 1
        rule_dag = self._build_dag_for_source(source_id, depends_on_sources)
        rl = AuthorizedRule(
            rule_id=rule_id,
            out_entity=out_entity,
            out_attr=out_attr,
            cond=cond,
            then_action=then_action,
            else_action=else_action,
            rule_dag_id=rule_dag,
            auth_tier=priority,
            version_seq=self.seq_counter,
        )
        self.rules[rule_id] = rl
        watched = cond.referenced_slots() + then_action.action_param_slots() + else_action.action_param_slots()
        for wk in dict.fromkeys(watched):
            lst = self.trigger_index.setdefault(wk, [])
            if rule_id not in lst:
                lst.append(rule_id)
        self._recompute_rule(rl)
        return True, "registered"

    def current_revocation_epoch(self) -> int:
        """C4: global revocation epoch nu (== v_rev)."""
        return self.v_rev

    def confirm_pending_plan(
        self,
        rule_id: str,
        *,
        epoch: int,
        executor: Optional[Callable[[PendingPlan], Any]] = None,
    ) -> Tuple[bool, str]:
        """C4: epoch-gated commit of a pending plan.

        Validates (1) the caller's epoch matches the current revocation epoch,
        and (2) the plan is still pending_confirmation and its output slot (and
        every action param slot) is not HOLD. Only then may `executor` run.
        """
        if epoch != self.v_rev:
            return False, "stale_epoch_cross_generation_commit_rejected"
        plan = self.pending_plans.get(rule_id)
        if plan is None:
            return False, "unknown_rule"
        if plan.status != "pending_confirmation":
            return False, f"plan_not_confirmable_{plan.status}"
        for slot in plan.params.keys():
            pass
        out_key = (plan.out_entity, plan.out_attr)
        out_res = self.resolve_slot(out_key)
        if out_res.status == "HOLD":
            return False, "output_slot_hold"
        rl = self.rules.get(rule_id)
        if rl is not None:
            for slot in rl.then_action.action_param_slots() + rl.else_action.action_param_slots():
                if self.resolve_slot(slot).status == "HOLD":
                    return False, "action_param_slot_hold"
        if executor is not None:
            executor(plan)
        return True, "committed"

    def retract(self, revoked_sources: Set[str]) -> Dict[str, Any]:
        """Atomically increment v_rev, record R_cum, update bounded per-scope consumed hits, undo deltas & recompute."""
        self.v_rev += 1
        self.r_cum.update(revoked_sources)

        affected_slots: Set[Tuple[str, str]] = set()
        all_slot_keys = set(self.candidates.keys()) | set(self.delta_ops.keys())

        # Record revoked hits strictly against live ActiveScope(key), capped at k_order + 1 per slot
        for key in all_slot_keys:
            if not self.per_scope_k and len(self.r_cum) > self.k_order:
                if key in self.dominance_dropped_rank or self.slot_compiled_mode.get(key, "dag") in ("rep", "cut"):
                    affected_slots.add(key)
            act_srcs = self._active_scope_sources(key)
            hits = revoked_sources & act_srcs
            if hits:
                affected_slots.add(key)
                if self.per_scope_k:
                    consumed = self.slot_consumed_rev.setdefault(key, set())
                    if len(consumed) <= self.k_order:
                        for hs in sorted(hits):
                            if hs not in consumed:
                                consumed.add(hs)
                                if len(consumed) > self.k_order:
                                    break

        # Evaluate full DAG / truncated-DNF of every active DeltaOp: F -> invert & undo; U -> Hold!
        for key, dops in self.delta_ops.items():
            pool = self.candidates.get(key, [])
            for dop in dops:
                if dop.undone:
                    continue
                if not self.dag.sources_of(dop.dag_root_id).isdisjoint(revoked_sources):
                    affected_slots.add(key)
                d_st = self._eval_formula_k3(dop.dag_root_id, dop.truncated_dnf)
                if d_st == "F":
                    base_cands = [c for c in pool if c.seq == dop.base_cand_seq]
                    if base_cands:
                        base_cands[0].value = invert_algebraic_delta(base_cands[0].value, dop.op_kind, dop.delta_arg)
                    dop.undone = True
                    dop.hold_uncertain = False
                    affected_slots.add(key)
                elif d_st == "U":
                    dop.hold_uncertain = True
                    affected_slots.add(key)

        for ak in affected_slots:
            self._sync_active_scope(ak)
            self._sync_active_slot_cache(ak)

        # Evaluate affected rules (plus any rule whose rule_dag_id references revoked_sources)
        affected_rules: Set[str] = set()
        for ak in affected_slots:
            affected_rules.update(self.trigger_index.get(ak, []))
        for rid, rl in self.rules.items():
            if not self.dag.sources_of(rl.rule_dag_id).isdisjoint(revoked_sources):
                affected_rules.add(rid)
        for rid in affected_rules:
            self._recompute_rule(self.rules[rid])

        return {"v_rev": self.v_rev, "affected_slots": len(affected_slots), "affected_rules": len(affected_rules)}

    def advance_time_and_expire(self, now_step: int) -> Dict[str, Any]:
        """Advance logical clock `current_step` and expire scheduled `expires_at <= now_step` deltas & candidates."""
        self.current_step = max(self.current_step, now_step)
        expired_count = 0
        affected_slots: Set[Tuple[str, str]] = set()

        # First invert & retire any expired active reversible deltas
        for key, dops in self.delta_ops.items():
            pool = self.candidates.get(key, [])
            for dop in dops:
                if (not dop.undone) and (dop.expires_at is not None) and (dop.expires_at <= self.current_step):
                    base_cands = [c for c in pool if c.seq == dop.base_cand_seq]
                    if base_cands:
                        base_cands[0].value = invert_algebraic_delta(base_cands[0].value, dop.op_kind, dop.delta_arg)
                    dop.undone = True
                    dop.hold_uncertain = False
                    expired_count += 1
                    affected_slots.add(key)

        # Next retire expired candidates cleanly
        for key in list(self.candidates.keys()):
            pool = self.candidates[key]
            alive = [c for c in pool if c.expires_at is None or c.expires_at > self.current_step]
            diff = len(pool) - len(alive)
            if diff > 0:
                expired_count += diff
                self.candidates[key] = alive
                alive_ranks = {c.rank for c in alive}
                if key in self.slot_rep_records:
                    self.slot_rep_records[key] = [(rk, w) for rk, w in self.slot_rep_records[key] if rk in alive_ranks]
                if key in self.slot_cut_records:
                    self.slot_cut_records[key] = [(rk, f) for rk, f in self.slot_cut_records[key] if rk in alive_ranks]
                affected_slots.add(key)

        for ak in affected_slots:
            self._refresh_cut_extra_scope(ak)
            self._sync_active_scope(ak)
            self._sync_active_slot_cache(ak)
        if affected_slots:
            self._recompute_triggered_rules(affected_slots)
        return {"current_step": self.current_step, "expired_count": expired_count, "affected_slots": len(affected_slots)}

    def expire_candidate_unscheduled(self, key: Tuple[str, str], cand_id: str) -> bool:
        """Expire a kept candidate outside scheduled `expires_at` and record loss against over-k barrier if needed."""
        pool = self.candidates.get(key, [])
        target = next((c for c in pool if c.cand_id == cand_id), None)
        if target is None:
            return False
        pool.remove(target)
        if key in self.slot_rep_records:
            self.slot_rep_records[key] = [(rk, w) for rk, w in self.slot_rep_records[key] if rk != target.rank]
        if key in self.slot_cut_records:
            self.slot_cut_records[key] = [(rk, f) for rk, f in self.slot_cut_records[key] if rk != target.rank]
        self.slot_loss_count[key] = self.slot_loss_count.get(key, 0) + 1
        self._refresh_cut_extra_scope(key)
        self._sync_active_scope(key)
        self._sync_active_slot_cache(key)
        self._recompute_triggered_rules({key})
        return True

    def prune_non_sink_state(self) -> int:
        """Keep backup candidates only on rule-referenced or critical slots (identical to v3.2 sink scope)."""
        sinks: Set[Tuple[str, str]] = set()
        for rl in self.rules.values():
            sinks.update(rl.cond.referenced_slots())
            sinks.update(rl.then_action.action_param_slots())
            sinks.update(rl.else_action.action_param_slots())
        for k in self.candidates:
            if k[1] in self.critical_attrs:
                sinks.add(k)
        dropped = 0
        for k in list(self.candidates.keys()):
            if k not in sinks and len(self.candidates[k]) > 1:
                pool = sorted(self.candidates[k], key=lambda c: c.rank, reverse=True)
                for ev in pool[1:]:
                    if self._eval_cand_k3(ev, k) != "F":
                        prev = self.evicted_gap_rank.get(k)
                        if prev is None or ev.rank > prev:
                            self.evicted_gap_rank[k] = ev.rank
                dropped += len(pool) - 1
                self.candidates[k] = pool[:1]
                kept_ranks = {pool[0].rank}
                if k in self.slot_rep_records:
                    self.slot_rep_records[k] = [(rk, w) for rk, w in self.slot_rep_records[k] if rk in kept_ranks]
                if k in self.slot_cut_records:
                    self.slot_cut_records[k] = [(rk, f) for rk, f in self.slot_cut_records[k] if rk in kept_ranks]
                self._refresh_cut_extra_scope(k)
                self._sync_active_scope(k)
        self.anchors = [a for a in self.anchors if (a["entity"], a["attr"]) in sinks]
        return dropped

    def enforce_total_bytes_budget(
        self,
        max_total_bytes: int,
        *,
        eviction_policy: str = "fifo_oldest",  # "protect_sinks" | "fifo_oldest"
        trusted_ratio: float = 0.70,
    ) -> Dict[str, int]:
        """Strictly trim backup candidates & anchors so `total_persisted_bytes() <= max_total_bytes`."""
        ev_cand = 0
        ev_anc = 0
        sinks: Set[Tuple[str, str]] = set()
        for rl in self.rules.values():
            sinks.update(rl.cond.referenced_slots())
            sinks.update(rl.then_action.action_param_slots())
            sinks.update(rl.else_action.action_param_slots())

        def _evict_candidate(key: Tuple[str, str], cand: Candidate) -> None:
            nonlocal ev_cand
            pool = self.candidates[key]
            pool.remove(cand)
            if self._eval_cand_k3(cand, key) != "F":
                prev = self.evicted_gap_rank.get(key)
                if prev is None or cand.rank > prev:
                    self.evicted_gap_rank[key] = cand.rank
            if key in self.slot_rep_records:
                self.slot_rep_records[key] = [(rk, w) for rk, w in self.slot_rep_records[key] if rk != cand.rank]
            if key in self.slot_cut_records:
                self.slot_cut_records[key] = [(rk, f) for rk, f in self.slot_cut_records[key] if rk != cand.rank]
            self._refresh_cut_extra_scope(key)
            self._sync_active_scope(key)
            ev_cand += 1

        if self.use_domain_quota:
            # First bound untrusted anchors/backups before touching trusted pool
            def _untrusted_bytes() -> int:
                uc = [
                    c.to_compact(self.support_mode, self.slot_compiled_mode.get(k, "dag"))
                    for k, pool in self.candidates.items()
                    for c in pool
                    if c.trust_domain == "untrusted"
                ]
                ua = [a for a in self.anchors if a["trust_domain"] == "untrusted"]
                return len(json.dumps({"uc": uc, "ua": ua}, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

            fixed = self.persisted_bytes_breakdown()["fixed_bytes"]
            u_cap = int(max(0, max_total_bytes - fixed) * (1.0 - trusted_ratio))
            while _untrusted_bytes() > u_cap:
                ua = [a for a in self.anchors if a["trust_domain"] == "untrusted"]
                if ua:
                    ua.sort(key=lambda x: len(x["quote"]), reverse=True)
                    self.anchors.remove(ua[0])
                    ev_anc += 1
                    continue
                uc_all = [(k, c) for k, pool in self.candidates.items() for c in pool if c.trust_domain == "untrusted" and len(pool) > 1]
                if not uc_all:
                    break
                uc_all.sort(key=lambda x: x[1].seq)
                _evict_candidate(uc_all[0][0], uc_all[0][1])

        while self.total_persisted_bytes() > max_total_bytes:
            # Never silently evict the ONLY active slot holder unless anchors & extra backups are exhausted
            anchors_rem = sorted(self.anchors, key=lambda x: (0 if x["trust_domain"] == "untrusted" else 1, -len(x["quote"])))
            if anchors_rem:
                self.anchors.remove(anchors_rem[0])
                ev_anc += 1
                continue
            backups = []
            for k, pool in self.candidates.items():
                ordered = sorted(pool, key=lambda c: c.rank, reverse=True)
                for c in ordered[1:]:  # backup candidates (strictly keeping top winner per slot first)
                    is_retracted = 0 if self._eval_cand_k3(c, k) == "F" else 1
                    sink_prio = 1 if (eviction_policy == "protect_sinks" and k in sinks) else 0
                    backups.append((is_retracted, sink_prio, c.seq, k, c))
            if not backups:
                break
            backups.sort(key=lambda x: (x[0], x[1], x[2]))
            _, _, _, k_drop, c_drop = backups[0]
            _evict_candidate(k_drop, c_drop)

        for k in list(self.candidates.keys()):
            self._sync_active_slot_cache(k)
        self._recompute_triggered_rules(set(self.candidates.keys()))
        return {"evicted_candidates": ev_cand, "evicted_anchors": ev_anc}

    def _persisted_payloads(self) -> Dict[str, Any]:
        dag_roots: List[int] = []
        for k, pool in self.candidates.items():
            if self.slot_compiled_mode.get(k, "dag") == "dag":
                dag_roots.extend(c.dag_root_id for c in pool)
        for lst in self.delta_ops.values():
            for d in lst:
                if not d.undone:
                    dag_roots.append(d.dag_root_id)
        dag_roots.extend(r.rule_dag_id for r in self.rules.values())

        active_payload = {f"{k[0]}||{k[1]}": v for k, v in self.active_slots.items()}
        cands_payload = {
            f"{k[0]}||{k[1]}": [
                c.to_compact(self.support_mode, self.slot_compiled_mode.get(k, "dag"))
                for c in pool
            ]
            for k, pool in self.candidates.items()
        }
        deltas_payload = {
            f"{k[0]}||{k[1]}": [d.to_compact() for d in lst]
            for k, lst in self.delta_ops.items()
        }
        dag_payload = self.dag.serialize_nodes(dag_roots) if dag_roots else []
        gaps_payload = {
            "ev": {f"{k[0]}||{k[1]}": list(v) for k, v in self.evicted_gap_rank.items()},
            "dom": {f"{k[0]}||{k[1]}": list(v) for k, v in self.dominance_dropped_rank.items()},
            "loss": {f"{k[0]}||{k[1]}": v for k, v in self.slot_loss_count.items() if v > 0},
        }
        rules_payload = {rid: r.to_compact() for rid, r in self.rules.items()}
        idx_payload = {f"{k[0]}||{k[1]}": v for k, v in self.trigger_index.items()}
        rcum_payload = sorted(self.r_cum)
        plans_payload = {pid: p.to_compact() for pid, p in self.pending_plans.items()}

        # Active-Scope O(1) bounded scope index: persists ONLY <= k+1 hit revocations and cut extra sources
        scope_payload: Dict[str, Any] = {}
        if self.per_scope_k:
            rev_map = {
                f"{k[0]}||{k[1]}": sorted(v)[: self.k_order + 1]
                for k, v in self.slot_consumed_rev.items()
                if v
            }
            cut_ex = {
                f"{k[0]}||{k[1]}": sorted(v)
                for k, v in self.slot_cut_extra_scope.items()
                if v
            }
            if rev_map:
                scope_payload["rev"] = rev_map
            if cut_ex:
                scope_payload["cut_extra"] = cut_ex

        rep_payload = {
            f"{k[0]}||{k[1]}": [[list(rk), sorted(w)] for rk, w in recs]
            for k, recs in self.slot_rep_records.items()
            if recs
        }
        cut_payload = {
            f"{k[0]}||{k[1]}": [[list(rk), [sorted(c) for c in sorted(fam, key=lambda s: (len(s), sorted(s)))]] for rk, fam in recs]
            for k, recs in self.slot_cut_records.items()
            if recs
        }
        meta_payload = {
            "v_rev": self.v_rev,
            "seq_counter": self.seq_counter,
            "current_step": self.current_step,
            "semantics": self.semantics,
            "k_order": self.k_order,
            "support_mode": self.support_mode,
            "dnf_cap": self.dnf_cap,
            "use_dominance": self.use_dominance,
            "use_reversible_delta": self.use_reversible_delta,
            "use_domain_quota": self.use_domain_quota,
            "per_scope_k": self.per_scope_k,
            "cut_limit": self.cut_limit,
            "rep_limit": self.rep_limit,
            "critical_attrs": sorted(self.critical_attrs),
            "compiled_modes": {f"{k[0]}||{k[1]}": v for k, v in self.slot_compiled_mode.items()},
        }
        return {
            "active": active_payload,
            "candidates": cands_payload,
            "delta_ops": deltas_payload,
            "dag": dag_payload,
            "gaps": gaps_payload,
            "rules": rules_payload,
            "trigger_index": idx_payload,
            "r_cum": rcum_payload,
            "pending_plans": plans_payload,
            "scope_index": scope_payload,
            "rep_records": rep_payload,
            "cut_records": cut_payload,
            "anchors": self.anchors,
            "meta": meta_payload,
        }

    def persisted_bytes_breakdown(self) -> Dict[str, int]:
        """Exact serialized byte breakdown including ALL persisted tables & structures."""
        p = self._persisted_payloads()

        def _b(obj: Any) -> int:
            return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

        b_slots = _b(p["active"])
        b_cands = _b(p["candidates"])
        b_deltas = _b(p["delta_ops"])
        b_dag = _b(p["dag"])
        b_gaps = _b(p["gaps"])
        b_rules = _b(p["rules"])
        b_idx = _b(p["trigger_index"])
        b_rcum = _b(p["r_cum"])
        b_plans = _b(p["pending_plans"])
        b_scope = _b(p["scope_index"])
        b_rep = _b(p["rep_records"])
        b_cut = _b(p["cut_records"])
        b_anc = _b(p["anchors"])
        b_meta = _b(p["meta"])
        fixed_bytes = (
            b_slots + b_deltas + b_gaps + b_rules + b_idx + b_rcum + b_plans + b_dag + b_scope + b_rep + b_cut + b_meta
        )
        total = fixed_bytes + b_cands + b_anc
        return {
            "slots_bytes": b_slots,
            "candidates_bytes": b_cands,
            "delta_ops_bytes": b_deltas,
            "dag_bytes": b_dag,
            "gaps_bytes": b_gaps,
            "rules_bytes": b_rules,
            "trigger_index_bytes": b_idx,
            "r_cum_bytes": b_rcum,
            "pending_plans_bytes": b_plans,
            "scope_index_bytes": b_scope,
            "rep_records_bytes": b_rep,
            "cut_records_bytes": b_cut,
            "anchors_bytes": b_anc,
            "meta_bytes": b_meta,
            "fixed_bytes": fixed_bytes,
            "total_persisted_bytes": total,
        }

    def total_persisted_bytes(self) -> int:
        return self.persisted_bytes_breakdown()["total_persisted_bytes"]

    def save_sqlite(self, db_path: str) -> None:
        """Persist complete engine snapshot (including logical clock & metadata) to SQLite on disk."""
        p = self._persisted_payloads()

        def _s(obj: Any) -> str:
            return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)

        conn = sqlite3.connect(db_path)
        try:
            conn.execute("PRAGMA journal_mode=DELETE;")
            conn.execute("PRAGMA page_size=512;")
            conn.execute("DROP TABLE IF EXISTS slots")
            conn.execute("DROP TABLE IF EXISTS candidates")
            conn.execute("DROP TABLE IF EXISTS rep_records")
            conn.execute("DROP TABLE IF EXISTS cut_records")
            conn.execute("DROP TABLE IF EXISTS dag_nodes")
            conn.execute("DROP TABLE IF EXISTS kv_meta")
            conn.execute("CREATE TABLE slots (slot_key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE candidates (slot_key TEXT, seq INTEGER, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE rep_records (slot_key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE cut_records (slot_key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE dag_nodes (node_idx INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE kv_meta (k TEXT PRIMARY KEY, payload TEXT NOT NULL)")

            for k_str, val in p["active"].items():
                conn.execute("INSERT INTO slots VALUES (?, ?)", (k_str, _s(val)))
            for k_str, lst in p["candidates"].items():
                for item in lst:
                    conn.execute("INSERT INTO candidates VALUES (?, ?, ?)", (k_str, int(item[5]), _s(item)))
            for k_str, val in p["rep_records"].items():
                conn.execute("INSERT INTO rep_records VALUES (?, ?)", (k_str, _s(val)))
            for k_str, val in p["cut_records"].items():
                conn.execute("INSERT INTO cut_records VALUES (?, ?)", (k_str, _s(val)))
            for idx, nd in enumerate(p["dag"]):
                conn.execute("INSERT INTO dag_nodes VALUES (?, ?)", (idx, _s(nd)))
            for mk in ("delta_ops", "gaps", "rules", "trigger_index", "r_cum", "pending_plans", "scope_index", "anchors", "meta"):
                conn.execute("INSERT INTO kv_meta VALUES (?, ?)", (mk, _s(p[mk])))
            conn.commit()
        finally:
            conn.close()

    def measure_sqlite_disk_bytes(self) -> int:
        """Measure genuine persisted SQLite `.db` footprint (WAL disabled, committed, closed)."""
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "memrewind_state.db")
            self.save_sqlite(db_path)
            return os.path.getsize(db_path)

    @classmethod
    def load_sqlite(cls, db_path: str) -> "MemRewindV4Engine":
        """Cold-restart restore full MemRewindV4Engine from a persisted SQLite `.db` snapshot."""
        conn = sqlite3.connect(db_path)
        try:
            kv = {row[0]: json.loads(row[1]) for row in conn.execute("SELECT k, payload FROM kv_meta")}
            meta = kv["meta"]
            eng = cls(
                semantics=meta["semantics"],
                k_order=int(meta["k_order"]),
                support_mode=meta["support_mode"],
                dnf_cap=int(meta["dnf_cap"]),
                use_dominance=bool(meta["use_dominance"]),
                use_reversible_delta=bool(meta["use_reversible_delta"]),
                use_domain_quota=bool(meta["use_domain_quota"]),
                critical_attrs=set(meta["critical_attrs"]),
                per_scope_k=bool(meta["per_scope_k"]),
                cut_limit=meta["cut_limit"],
                rep_limit=meta["rep_limit"],
            )
            eng.v_rev = int(meta["v_rev"])
            eng.seq_counter = int(meta["seq_counter"])
            eng.current_step = int(meta["current_step"])
            eng.r_cum = set(kv.get("r_cum", []))

            # Reconstruct BooleanDAG nodes cleanly with old->new node ID mapping
            dag_rows = [json.loads(r[0]) for r in conn.execute("SELECT payload FROM dag_nodes ORDER BY node_idx")]
            old_map: Dict[int, Any] = {int(row[0]): row[1] for row in dag_rows}
            id_map: Dict[int, int] = {CONST_TRUE_ID: CONST_TRUE_ID, CONST_FALSE_ID: CONST_FALSE_ID}

            def _rebuild_dag(old_id: int) -> int:
                if old_id in id_map:
                    return id_map[old_id]
                comp = old_map[old_id]
                if comp == 1:
                    nid = CONST_TRUE_ID
                elif comp == 0:
                    nid = CONST_FALSE_ID
                elif isinstance(comp, str):
                    nid = eng.dag.leaf(comp)
                elif isinstance(comp, list) and len(comp) == 2:
                    tag, chs = comp[0], comp[1]
                    new_chs = [_rebuild_dag(int(c)) for c in chs]
                    nid = eng.dag.make_and(new_chs) if tag == "a" else eng.dag.make_or(new_chs)
                else:
                    raise ValueError(f"Corrupt serialized DAG node: {comp}")
                id_map[old_id] = nid
                return nid

            for old_nid in old_map:
                _rebuild_dag(old_nid)

            for k_str, c_mode in meta.get("compiled_modes", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.slot_compiled_mode[(ent, attr)] = c_mode

            for row in conn.execute("SELECT slot_key, payload FROM rep_records"):
                ent, attr = row[0].split("||", 1)
                recs_raw = json.loads(row[1])
                eng.slot_rep_records[(ent, attr)] = [
                    ((int(rk[0]), int(rk[1])), frozenset(w)) for rk, w in recs_raw
                ]

            for row in conn.execute("SELECT slot_key, payload FROM cut_records"):
                ent, attr = row[0].split("||", 1)
                cuts_raw = json.loads(row[1])
                eng.slot_cut_records[(ent, attr)] = [
                    ((int(rk[0]), int(rk[1])), frozenset(frozenset(c) for c in fam))
                    for rk, fam in cuts_raw
                ]

            scope_idx = kv.get("scope_index", {})
            for k_str, srcs in scope_idx.get("rev", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.slot_consumed_rev[(ent, attr)] = set(srcs)
            for k_str, srcs in scope_idx.get("cut_extra", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.slot_cut_extra_scope[(ent, attr)] = set(srcs)

            gaps = kv.get("gaps", {})
            for k_str, rv in gaps.get("ev", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.evicted_gap_rank[(ent, attr)] = (int(rv[0]), int(rv[1]))
            for k_str, rv in gaps.get("dom", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.dominance_dropped_rank[(ent, attr)] = (int(rv[0]), int(rv[1]))
            for k_str, cnt in gaps.get("loss", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.slot_loss_count[(ent, attr)] = int(cnt)

            for row in conn.execute("SELECT slot_key, payload FROM candidates ORDER BY seq DESC"):
                k_str, item = row[0], json.loads(row[1])
                ent, attr = k_str.split("||", 1)
                key = (ent, attr)
                c_mode = eng.slot_compiled_mode.get(key, "dag")
                sup = item[6]
                trunc_dnf: Optional[Tuple[List[List[str]], bool]] = None
                approx_bk = (len(item) > 10 and bool(item[10]))
                cand_rank = (int(item[4]), int(item[5]))
                if c_mode == "rep":
                    recs = [w for rk, w in eng.slot_rep_records.get(key, []) if rk == cand_rank]
                    dag_root = eng.dag.make_or([eng.dag.make_and([eng.dag.leaf(s) for s in sorted(w)]) for w in recs]) if recs else CONST_FALSE_ID
                    approx_bk = True
                elif c_mode == "cut":
                    fams = [f for rk, f in eng.slot_cut_records.get(key, []) if rk == cand_rank]
                    parts: List[int] = []
                    for fm in fams:
                        for cs in fm:
                            parts.append(eng.dag.make_or([eng.dag.leaf(s) for s in sorted(cs)]))
                    dag_root = eng.dag.make_and(parts) if parts else CONST_TRUE_ID
                    approx_bk = True
                elif isinstance(sup, list):
                    clauses = [[str(s) for s in cl] for cl in sup[0]]
                    trunc_dnf = (clauses, bool(sup[1]))
                    dag_root = eng.dag.make_or([eng.dag.make_and([eng.dag.leaf(s) for s in cl]) for cl in clauses]) if clauses else CONST_FALSE_ID
                else:
                    dag_root = id_map.get(int(sup), CONST_TRUE_ID) if sup is not None else CONST_TRUE_ID

                cand = Candidate(
                    cand_id=str(item[0]),
                    entity=str(item[1]),
                    attr=str(item[2]),
                    value=str(item[3]),
                    priority=int(item[4]),
                    seq=int(item[5]),
                    dag_root_id=dag_root,
                    trust_domain=str(item[7]),
                    is_admitted=bool(item[8]),
                    is_suppressed=(not bool(item[8])),
                    expires_at=item[9] if len(item) > 9 else None,
                    truncated_dnf=trunc_dnf,
                    approx_below_k=approx_bk,
                )
                eng.candidates.setdefault(key, []).append(cand)
            for k, pool in eng.candidates.items():
                pool.sort(key=lambda c: c.rank, reverse=True)

            for k_str, d_list in kv.get("delta_ops", {}).items():
                ent, attr = k_str.split("||", 1)
                key = (ent, attr)
                for row in d_list:
                    d_tdnf = ([[str(s) for s in cl] for cl in row[12][0]], bool(row[12][1])) if len(row) > 12 else None
                    dop = DeltaOp(
                        op_id=str(row[0]),
                        op_kind=str(row[1]),
                        delta_arg=int(row[2]),
                        source_id=str(row[3]),
                        priority=int(row[4]),
                        seq=int(row[5]),
                        base_cand_seq=int(row[6]),
                        dag_root_id=id_map.get(int(row[7]), CONST_FALSE_ID),
                        expires_at=row[8],
                        undone=bool(row[9]),
                        intervened=bool(row[10]),
                        hold_uncertain=bool(row[11]),
                        truncated_dnf=d_tdnf,
                    )
                    eng.delta_ops.setdefault(key, []).append(dop)

            for rid, r_raw in kv.get("rules", {}).items():
                rl = AuthorizedRule(
                    rule_id=str(r_raw[0]),
                    out_entity=str(r_raw[1]),
                    out_attr=str(r_raw[2]),
                    cond=_cond_from_compact(r_raw[3]),
                    then_action=_action_from_compact(r_raw[4]),
                    else_action=_action_from_compact(r_raw[5]),
                    rule_dag_id=id_map[int(r_raw[6])],
                    auth_tier=int(r_raw[7]),
                    version_seq=int(r_raw[8]),
                )
                eng.rules[rid] = rl

            for k_str, rids in kv.get("trigger_index", {}).items():
                ent, attr = k_str.split("||", 1)
                eng.trigger_index[(ent, attr)] = list(rids)

            eng.anchors = list(kv.get("anchors", []))

            for k in set(eng.candidates.keys()) | set(eng.delta_ops.keys()):
                eng._sync_active_scope(k)
                eng._sync_active_slot_cache(k)
            for rl in eng.rules.values():
                eng._recompute_rule(rl)

            return eng
        finally:
            conn.close()
