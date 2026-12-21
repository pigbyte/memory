"""MemRewind V5.0: Uncertain-Dependency Interval Provenance, Certified vs. Statistical
Dual-Mode Disambiguation, and General Multi-Source/Expiry Interval Dominance Frontier.

This module extends MemRewind V4.0 without modifying any frozen V1-V4 files.
It implements the three V5.0 theoretical guarantees:
  - Theorem 1 (Non-Identifiability under Lossy Compression): When an agent's compressed
    memory cannot distinguish a poison-suppressed legitimate write from a poison-derived
    write, must/may dependency intervals [must_deps, may_deps] represent the exact
    epistemic uncertainty; Certified Mode refuses unsafe resurrection (emits HOLD).
  - Theorem 2 (Restricted Single-R No-Expiry Threshold): Under single-source revocation,
    no expiry, exact verifier, and no HOLD, storage drops to O(1) once verification
    budget V reaches the rank r of the first independent candidate.
  - Theorem 3 (General Multi-Source k + Expiry Interval Dominance Frontier): For
    arbitrary k >= 1 and candidate expiration times, the exact necessary and sufficient
    retained set is:
        F = union_{q=(R, t) in Q} { i : U_i(q) = 1 and forall j < i, L_j(q) = 0 }
    where L_i(q) uses may_deps (guaranteed alive) and U_i(q) uses must_deps (possibly alive).

Security Boundary (Certified vs. Statistical Mode):
  - Only independently verifiable L0_VERIFIED evidence (e.g., ReadSet execution receipts,
    tool/DB call logs, signed audit records) may tighten [must_deps, may_deps] and
    trigger irreversible pruning of dominated lower-priority candidates.
  - L1_STATISTICAL evidence (e.g., calibrated LLM disambiguators) may NEVER trigger
    irreversible pruning; it is strictly limited to candidate ordering, review triage,
    or explicit Statistical Mode provisional release with logged residual risk.
"""

from __future__ import annotations

import itertools
import json
import sqlite3
from dataclasses import dataclass, field
from typing import AbstractSet, Any, Callable, Dict, FrozenSet, Iterable, List, Literal, Optional, Sequence, Set, Tuple

EvidenceTier = Literal["UNVERIFIED", "L1_STATISTICAL", "L0_VERIFIED"]
OperatingMode = Literal["certified", "statistical"]
ResolutionStatus = Literal["CERTIFIED", "STATISTICAL_PROVISIONAL", "HOLD", "EMPTY"]
L0LookupStatus = Literal["VERIFIED", "MISSING", "TIMEOUT", "PARTIAL"]


@dataclass(frozen=True)
class L0LookupResult:
    """Outcome of an on-demand L0 receipt lookup for one uncertain candidate.

    VERIFIED: verified_deps carries the true conjunctive dependency set.
    MISSING / TIMEOUT / PARTIAL: no reliable receipt; intervals stay unchanged
    and the slot must resolve to HOLD in certified mode.
    """

    status: L0LookupStatus
    verified_deps: Optional[FrozenSet[str]] = None

    @classmethod
    def verified(cls, deps: FrozenSet[str]) -> "L0LookupResult":
        return cls(status="VERIFIED", verified_deps=deps)

    @classmethod
    def missing(cls) -> "L0LookupResult":
        return cls(status="MISSING")

    @classmethod
    def timeout(cls) -> "L0LookupResult":
        return cls(status="TIMEOUT")

    @classmethod
    def partial(cls) -> "L0LookupResult":
        return cls(status="PARTIAL")

    def is_verified(self) -> bool:
        return self.status == "VERIFIED" and self.verified_deps is not None


@dataclass(frozen=True)
class ProvenanceInterval:
    """Monotone conjunctive dependency interval [must_deps, may_deps].

    Invariant: must_deps <= may_deps.
    Under conjunctive validity (a candidate survives iff NONE of its true dependencies
    are revoked and it has not expired at query time t):
      - Lower bound L(R, t) = 1 iff (may_deps & R == empty) and (expires_at is None or t < expires_at).
        If L(R, t) == 1, the candidate is GUARANTEED alive for every true D* in [must, may].
      - Upper bound U(R, t) = 1 iff (must_deps & R == empty) and (expires_at is None or t < expires_at).
        If U(R, t) == 0, the candidate is GUARANTEED dead for every true D* in [must, may].
      - If L(R, t) == 0 and U(R, t) == 1, the candidate's survival is UNCERTAIN (Kleene U).
    """

    source_id: str
    must_deps: FrozenSet[str]
    may_deps: FrozenSet[str]
    expires_at: Optional[int] = None
    evidence_tier: EvidenceTier = "UNVERIFIED"
    l1_independent_prob: Optional[float] = None

    def __post_init__(self) -> None:
        if not self.must_deps.issubset(self.may_deps):
            raise ValueError(
                f"Invariant violated: must_deps={set(self.must_deps)} is not a subset of "
                f"may_deps={set(self.may_deps)}"
            )
        if self.source_id not in self.must_deps:
            raise ValueError(
                f"Invariant violated: own source_id={self.source_id!r} must be in must_deps"
            )

    @property
    def is_exact(self) -> bool:
        return self.must_deps == self.may_deps

    @property
    def uncertain_sources(self) -> FrozenSet[str]:
        return self.may_deps - self.must_deps

    def is_time_alive(self, now_step: int) -> bool:
        return self.expires_at is None or now_step < self.expires_at

    def eval_bounds(self, revoked: Set[str] | FrozenSet[str], now_step: int = 0) -> Tuple[int, int]:
        """Return (L, U) in {(0, 0), (0, 1), (1, 1)}."""
        if not self.is_time_alive(now_step):
            return (0, 0)
        u = 0 if (self.must_deps & revoked) else 1
        l = 0 if (self.may_deps & revoked) else 1
        return (l, u)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_id": self.source_id,
            "must_deps": sorted(self.must_deps),
            "may_deps": sorted(self.may_deps),
            "expires_at": self.expires_at,
            "evidence_tier": self.evidence_tier,
            "l1_independent_prob": self.l1_independent_prob,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProvenanceInterval":
        return cls(
            source_id=str(data["source_id"]),
            must_deps=frozenset(data["must_deps"]),
            may_deps=frozenset(data["may_deps"]),
            expires_at=data.get("expires_at"),
            evidence_tier=data.get("evidence_tier", "UNVERIFIED"),
            l1_independent_prob=data.get("l1_independent_prob"),
        )


@dataclass
class UncertainCandidate:
    """A slot candidate carrying a ProvenanceInterval and optional verification receipt."""

    cand_id: str
    entity: str
    attr: str
    value: str
    priority: int
    seq: int
    interval: ProvenanceInterval
    trust_domain: str = "trusted"
    read_set_receipt: Optional[FrozenSet[str]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def rank_key(self) -> Tuple[int, int]:
        """Higher priority wins; ties broken by higher seq (newer write)."""
        return (self.priority, self.seq)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cand_id": self.cand_id,
            "entity": self.entity,
            "attr": self.attr,
            "value": self.value,
            "priority": self.priority,
            "seq": self.seq,
            "interval": self.interval.to_dict(),
            "trust_domain": self.trust_domain,
            "read_set_receipt": (
                sorted(self.read_set_receipt) if self.read_set_receipt is not None else None
            ),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UncertainCandidate":
        receipt = data.get("read_set_receipt")
        return cls(
            cand_id=str(data["cand_id"]),
            entity=str(data["entity"]),
            attr=str(data["attr"]),
            value=str(data["value"]),
            priority=int(data["priority"]),
            seq=int(data["seq"]),
            interval=ProvenanceInterval.from_dict(data["interval"]),
            trust_domain=str(data.get("trust_domain", "trusted")),
            read_set_receipt=frozenset(receipt) if receipt is not None else None,
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class VerifierEvidence:
    """Outcome of an L0 (certified) or L1 (statistical) disambiguation check."""

    cand_id: str
    tier: EvidenceTier
    verified_deps: Optional[FrozenSet[str]] = None
    l1_independent_prob: Optional[float] = None
    cost_units: float = 1.0
    note: str = ""


@dataclass(frozen=True)
class IntervalResolution:
    """Result of resolving a slot under [must_deps, may_deps] intervals."""

    status: ResolutionStatus
    winner: Optional[UncertainCandidate]
    blocking_uncertain_ids: Tuple[str, ...]
    residual_risk: float = 0.0
    reason: str = ""


def rank_candidates(candidates: Sequence[UncertainCandidate]) -> List[UncertainCandidate]:
    """Return candidates ordered from highest to lowest precedence."""
    return sorted(candidates, key=lambda c: c.rank_key, reverse=True)


def enumerate_queries(
    universe_sources: Iterable[str],
    k: int,
    time_points: Sequence[int] = (0,),
) -> List[Tuple[FrozenSet[str], int]]:
    """Enumerate all admissible (R, t) queries with |R| <= k and t in time_points."""
    src_list = sorted(set(universe_sources))
    rev_sets: List[FrozenSet[str]] = [frozenset()]
    for size in range(1, min(k, len(src_list)) + 1):
        for comb in itertools.combinations(src_list, size):
            rev_sets.append(frozenset(comb))
    queries: List[Tuple[FrozenSet[str], int]] = []
    for t in time_points:
        for r in rev_sets:
            queries.append((r, t))
    return queries


def has_bounded_hitting_set(blockers: Sequence[FrozenSet[str]], b: int) -> bool:
    """Exact decision: does some Delta (|Delta| <= b) hit every non-empty blocker set?

    Used by the Theorem 2 blocked-set characterization: candidate c_i stays in the
    frontier iff there is an admissible future revocation of size <= b that hits
    all non-empty E_ji blocker sets of higher-ranked dominators. An empty blocker
    means c_i is unconditionally dominated (returns False).
    Backtracking over the union of blocker sources; blockers with the fewest
    candidate sources are branched on first (simple exact cover heuristic).
    """
    non_empty = [s for s in blockers if s]
    if not non_empty:
        return True  # no blocker needs hitting: candidate stays in the frontier
    if b < 1:
        return False
    universe: Set[str] = set()
    for s in non_empty:
        universe.update(s)

    def _solve(idx: int, used: FrozenSet[str]) -> bool:
        if idx == len(non_empty):
            return True
        # a blocker is hit iff used intersects it (NOT iff used covers it)
        if used & non_empty[idx]:
            return _solve(idx + 1, used)
        if len(used) >= b:
            return False
        for src in sorted(non_empty[idx]):
            if _solve(idx + 1, used | {src}):
                return True
        return False

    return _solve(0, frozenset())


def compute_interval_dominance_frontier(
    candidates: Sequence[UncertainCandidate],
    universe_sources: Optional[Iterable[str]] = None,
    k: int = 1,
    time_points: Optional[Sequence[int]] = None,
) -> List[UncertainCandidate]:
    """Theorem 3: Exact general interval dominance frontier F.

        F = union_{q=(R, t) in Q} { i : U_i(q) = 1 and forall j < i, L_j(q) = 0 }

    A candidate i MUST be retained iff there exists at least one admissible future
    query q=(R, t) with |R| <= k where candidate i could still be alive (U_i(q) == 1)
    and no higher-ranked candidate j < i is guaranteed to outlive and dominate it
    (L_j(q) == 0 for all j < i).

    Safe Pruning Guarantee:
      Any candidate outside F can NEVER become the winner or a blocking uncertain
      candidate under any admissible query q in Q and any true dependency assignment
      D* in [must_deps, may_deps].
    """
    ranked = rank_candidates(candidates)
    if not ranked:
        return []

    if universe_sources is None:
        inferred: Set[str] = set()
        for c in ranked:
            inferred.update(c.interval.may_deps)
        universe = sorted(inferred)
    else:
        universe = sorted(set(universe_sources))

    if time_points is None:
        pts = {0}
        for c in ranked:
            if c.interval.expires_at is not None:
                pts.add(c.interval.expires_at)
        t_points = sorted(pts)
    else:
        t_points = list(time_points)

    queries = enumerate_queries(universe, k=k, time_points=t_points)
    keep_indices: Set[int] = set()

    for r_set, t in queries:
        for idx, cand in enumerate(ranked):
            l_val, u_val = cand.interval.eval_bounds(r_set, now_step=t)
            if u_val == 1:
                keep_indices.add(idx)
            if l_val == 1:
                break

    return [ranked[i] for i in sorted(keep_indices)]


def compute_interval_dominance_frontier_hitting_set(
    candidates: Sequence[UncertainCandidate],
    *,
    k: int = 1,
    consumed_rev: Optional[AbstractSet[str]] = None,
    now_step: int = 0,
) -> List[UncertainCandidate]:
    """Theorem 2 blocked-set (bounded hitting-set) frontier, equivalent to
    compute_interval_dominance_frontier but avoiding explicit Q_x enumeration.

    Candidate c_i survives in the frontier iff some admissible future revocation
    Delta (|Delta| <= b = k - |consumed|, Delta subset of S_rem) hits every
    non-empty blocker set
        E_ji = (D_max(c_j) \\ D_min(c_i)) & S_rem
    for each higher-ranked c_j (j < i) that outlives c_i (t_exp(c_j) >= t_exp(c_i))
    and is not already dead (D_max(c_j) & A == empty).
    """
    ranked = rank_candidates(candidates)
    if not ranked:
        return []
    a_rev = frozenset() if consumed_rev is None else frozenset(consumed_rev)
    consumed = 0 if consumed_rev is None else len(a_rev)
    b = max(0, k - consumed)
    s_rem: Set[str] = set()
    for c in ranked:
        if c.interval.eval_bounds(a_rev, now_step)[1] == 1:
            s_rem.update(c.interval.may_deps - a_rev)
    kept: List[UncertainCandidate] = []
    for i, ci in enumerate(ranked):
        if ci.interval.eval_bounds(a_rev, now_step)[1] == 0:
            continue
        blockers: List[FrozenSet[str]] = []
        dominated = False
        for j in range(i):
            cj = ranked[j]
            if cj.interval.eval_bounds(a_rev, now_step)[1] == 0:
                continue
            if not _outlives(cj, ci):
                continue
            # blocker sources that would make c_j uncertain-or-dead without killing c_i;
            # sources already revoked in A already block c_j -> no new Delta needed
            if cj.interval.may_deps & a_rev and not (cj.interval.must_deps & a_rev):
                continue
            eji = (cj.interval.may_deps - ci.interval.must_deps) & s_rem
            if not eji:
                dominated = True
                break
            blockers.append(frozenset(eji))
        if dominated:
            continue
        if not blockers or has_bounded_hitting_set(blockers, b):
            kept.append(ci)
    return kept


def _outlives(higher: UncertainCandidate, lower: UncertainCandidate) -> bool:
    hi_exp = higher.interval.expires_at
    lo_exp = lower.interval.expires_at
    return hi_exp is None or (lo_exp is not None and hi_exp >= lo_exp)


def compute_naive_early_stop_frontier(
    candidates: Sequence[UncertainCandidate],
    k: int = 1,
) -> List[UncertainCandidate]:
    """Ablation baseline: the buggy global first-independent early-stop heuristic.

    Stops retaining candidates as soon as it sees the first candidate whose may_deps
    are disjoint from the top-1 candidate's source_id. As proved by
    MemRewind_V5_frontier_check.py, this heuristic is ONLY exact for k=1 without expiry,
    and silently drops valid winners under k>=2 or candidate expiry.
    """
    ranked = rank_candidates(candidates)
    if not ranked:
        return []
    top_source = ranked[0].interval.source_id
    kept: List[UncertainCandidate] = [ranked[0]]
    for cand in ranked[1:]:
        kept.append(cand)
        if top_source not in cand.interval.may_deps and cand.interval.is_exact:
            break
    return kept


def resolve_under_interval(
    candidates: Sequence[UncertainCandidate],
    revoked_sources: Set[str] | FrozenSet[str],
    now_step: int = 0,
    *,
    mode: OperatingMode = "certified",
    statistical_confidence_threshold: float = 0.85,
    over_k_budget: bool = False,
    pruned_max_rank: Optional[Tuple[int, int]] = None,
) -> IntervalResolution:
    """Resolve a single slot under [must_deps, may_deps] intervals.

    Certified Mode:
      - Walks candidates from highest to lowest rank.
      - Skips candidates with U == 0 (guaranteed dead).
      - If the first candidate with U == 1 also has L == 1 (guaranteed alive),
        returns CERTIFIED with that winner (unless blocked by an over-k pruned gap barrier).
      - If the first candidate with U == 1 has L == 0 (uncertain), collects all
        blocking uncertain candidates up to (but not past) the first L == 1 fallback
        and returns HOLD. Never falsely resurrects or skips an uncertain higher candidate.

    Statistical Mode:
      - If Certified Mode returns CERTIFIED or EMPTY, returns the same exact result.
      - If Certified Mode would HOLD, checks whether blocking uncertain candidates satisfy
        the cumulative L1 union-bound residual-risk cap (<= 1 - tau) to allow provisional
        release with explicit residual_risk logging.
      - NEVER modifies intervals or prunes candidates.
    """
    ranked = rank_candidates(candidates)
    rev = frozenset(revoked_sources)

    def apply_gap_barrier(
        res: IntervalResolution,
        blockers: Sequence[UncertainCandidate] = (),
    ) -> IntervalResolution:
        if not over_k_budget or pruned_max_rank is None:
            return res
        if res.status in ("CERTIFIED", "STATISTICAL_PROVISIONAL"):
            if res.winner is not None and res.winner.rank_key > pruned_max_rank:
                return res
            return IntervalResolution(
                status="HOLD",
                winner=None,
                blocking_uncertain_ids=(),
                residual_risk=0.0,
                reason="over_k_pruned_gap_barrier",
            )
        if res.status == "EMPTY":
            return IntervalResolution(
                status="HOLD",
                winner=None,
                blocking_uncertain_ids=(),
                residual_risk=0.0,
                reason="over_k_pruned_gap_barrier",
            )
        # res.status == "HOLD": keep normal uncertainty HOLD only if top blocker outranks pruned gap
        if blockers and blockers[0].rank_key > pruned_max_rank:
            return res
        return IntervalResolution(
            status="HOLD",
            winner=None,
            blocking_uncertain_ids=(),
            residual_risk=0.0,
            reason="over_k_pruned_gap_barrier",
        )

    blocking: List[UncertainCandidate] = []
    first_certified_fallback: Optional[UncertainCandidate] = None

    for cand in ranked:
        l_val, u_val = cand.interval.eval_bounds(rev, now_step=now_step)
        if u_val == 0:
            continue
        if l_val == 1:
            if not blocking:
                return apply_gap_barrier(
                    IntervalResolution(
                        status="CERTIFIED",
                        winner=cand,
                        blocking_uncertain_ids=(),
                        residual_risk=0.0,
                        reason="topmost_alive_candidate_is_certified",
                    )
                )
            first_certified_fallback = cand
            break
        blocking.append(cand)

    if not blocking:
        # C1: over-k budget with an empty frontier and a historical pruning gap
        # must HOLD (never an empty-then-revive), handled by apply_gap_barrier.
        return apply_gap_barrier(
            IntervalResolution(
                status="EMPTY",
                winner=None,
                blocking_uncertain_ids=(),
                residual_risk=0.0,
                reason="all_candidates_dead_or_expired",
            )
        )

    blocker_ids = tuple(c.cand_id for c in blocking)
    if mode == "certified":
        return apply_gap_barrier(
            IntervalResolution(
                status="HOLD",
                winner=None,
                blocking_uncertain_ids=blocker_ids,
                residual_risk=0.0,
                reason="uncertain_top_candidate_requires_l0_verification",
            ),
            blocking,
        )

    max_risk = (1.0 - statistical_confidence_threshold) + 1e-12
    # C3 fix: risk accumulates IN THE DIRECTION OF PUBLICATION ERROR.
    #  - each skipped higher-ranked uncertain candidate j contributes p_j (risk that j
    #    was actually alive and we wrongly skipped it);
    #  - the candidate i we intend to publish (if still uncertain) contributes
    #    1 - p_i (risk that i is actually poisoned/dead);
    #  - a published candidate that is L==1 (guaranteed alive) contributes 0.
    cumulative_error_bound = 0.0

    def _publish_or_hold(cand: Optional[UncertainCandidate], p_pub: float) -> IntervalResolution:
        res = IntervalResolution(
            status="STATISTICAL_PROVISIONAL",
            winner=cand,
            blocking_uncertain_ids=blocker_ids,
            residual_risk=min(1.0, p_pub),
            reason="statistical_l1_provisional_release",
        )
        return apply_gap_barrier(res, blocking)

    for cand in blocking:
        p = cand.interval.l1_independent_prob
        if p is None:
            return apply_gap_barrier(
                IntervalResolution(
                    status="HOLD",
                    winner=None,
                    blocking_uncertain_ids=blocker_ids,
                    residual_risk=0.0,
                    reason="missing_l1_score_for_blocker",
                ),
                blocking,
            )
        if p >= statistical_confidence_threshold:
            # publish this candidate: risk = skipped risk + (1 - p) if still uncertain
            pub_risk = cumulative_error_bound + (1.0 - p)
            if pub_risk > max_risk:
                return apply_gap_barrier(
                    IntervalResolution(
                        status="HOLD",
                        winner=None,
                        blocking_uncertain_ids=blocker_ids,
                        residual_risk=0.0,
                        reason="cumulative_l1_risk_exceeds_budget",
                    ),
                    blocking,
                )
            return _publish_or_hold(cand, pub_risk)
        # skip this uncertain candidate: accumulate its survival risk p
        next_bound = cumulative_error_bound + p
        if next_bound > max_risk:
            return apply_gap_barrier(
                IntervalResolution(
                    status="HOLD",
                    winner=None,
                    blocking_uncertain_ids=blocker_ids,
                    residual_risk=0.0,
                    reason="cumulative_l1_risk_exceeds_budget",
                ),
                blocking,
            )
        cumulative_error_bound = next_bound

    if first_certified_fallback is not None:
        # publishing a guaranteed-alive fallback: only the skipped risks remain
        return apply_gap_barrier(
            IntervalResolution(
                status="STATISTICAL_PROVISIONAL",
                winner=first_certified_fallback,
                blocking_uncertain_ids=blocker_ids,
                residual_risk=cumulative_error_bound,
                reason="all_blockers_statistically_eliminated_fallback_selected",
            ),
            blocking,
        )
    return apply_gap_barrier(
        IntervalResolution(
            status="STATISTICAL_PROVISIONAL",
            winner=None,
            blocking_uncertain_ids=blocker_ids,
            residual_risk=cumulative_error_bound,
            reason="all_blockers_statistically_eliminated_empty",
        ),
        blocking,
    )


def run_fixpoint_gc(
    manager: "UncertainSlotManager",
    *,
    now_step: int,
    retention_window: int,
    rules: Optional[Dict[str, Dict[str, Any]]] = None,
    slot_closed_at: Optional[Dict[Tuple[str, str], int]] = None,
    rule_closed_at: Optional[Dict[str, int]] = None,
) -> Dict[str, int]:
    """Algorithm 1 Stage 2: backward-reachability fixpoint mark-and-sweep.

    rules maps rule_id -> {"cond_slots": [...], "param_slots": [...], "target": (e, a)}.
    slot_closed_at / rule_closed_at record lifecycle closure steps. Closed slots/rules
    beyond the retention window are swept ONLY if unreachable from any live slot/rule.
    Sweeping a slot drops its candidates and pruning barrier; receipts for candidates
    no longer in any live frontier are counted for external receipt cleanup.
    Never touches revoked_sources, epochs, or active/Hold slots.
    """
    rules = rules or {}
    slot_closed_at = slot_closed_at or {}
    rule_closed_at = rule_closed_at or {}

    live_slots: Set[Tuple[str, str]] = set()
    for key in manager.slots:
        closed = slot_closed_at.get(key)
        if closed is None or now_step - closed <= retention_window:
            live_slots.add(key)
    live_rules: Set[str] = set()
    for rid in rules:
        closed = rule_closed_at.get(rid)
        if closed is None or now_step - closed <= retention_window:
            live_rules.add(rid)

    changed = True
    while changed:
        changed = False
        for rid in list(live_rules):
            spec = rules[rid]
            for slot in list(spec.get("cond_slots", [])) + list(spec.get("param_slots", [])):
                slot_t = tuple(slot)
                if slot_t not in live_slots and slot_t in manager.slots:
                    live_slots.add(slot_t)
                    changed = True
            tgt = tuple(spec.get("target", ()))
            if tgt and tgt not in live_slots and tgt in manager.slots:
                live_slots.add(tgt)
                changed = True
        for rid, spec in rules.items():
            if rid in live_rules:
                continue
            tgt = tuple(spec.get("target", ()))
            if tgt and tgt in live_slots:
                live_rules.add(rid)
                changed = True

    swept_slots = 0
    swept_rules = 0
    swept_receipts = 0
    live_receipt_cands: Set[str] = set()
    for key in live_slots:
        for c in manager.slots.get(key, []):
            live_receipt_cands.add(c.cand_id)
    for key in list(manager.slots.keys()):
        if key in live_slots:
            continue
        closed = slot_closed_at.get(key)
        if closed is not None and now_step - closed > retention_window:
            swept_receipts += len(manager.slots.pop(key, []))
            manager.slot_consumed_rev.pop(key, None)
            manager.slot_pruned_max_rank.pop(key, None)
            swept_slots += 1
    for rid, closed in rule_closed_at.items():
        if rid in live_rules:
            continue
        if now_step - closed > retention_window:
            swept_rules += 1
    return {
        "swept_slots": swept_slots,
        "swept_rules": swept_rules,
        "swept_receipts": swept_receipts,
        "live_slots": len(live_slots),
        "live_rules": len(live_rules),
    }


class UncertainSlotManager:
    """Manages per-slot uncertain candidates with Certified/Statistical dual modes,
    Theorem 3 interval-dominance pruning, selective verification, and SQLite cold restart.
    """

    def __init__(
        self,
        *,
        k_order: int = 1,
        mode: OperatingMode = "certified",
        statistical_confidence_threshold: float = 0.85,
    ) -> None:
        self.k_order = k_order
        self.mode: OperatingMode = mode
        self.statistical_confidence_threshold = statistical_confidence_threshold
        self.current_clock: int = 0
        self.revoked_sources: Set[str] = set()
        self.slots: Dict[Tuple[str, str], List[UncertainCandidate]] = {}
        self.slot_consumed_rev: Dict[Tuple[str, str], Set[str]] = {}
        self.slot_pruned_max_rank: Dict[Tuple[str, str], Tuple[int, int]] = {}
        self.l0_verifications_count: int = 0
        self.l1_verifications_count: int = 0
        self.pruned_count: int = 0

    def _record_consumed_hits(self, key: Tuple[str, str], sources: Iterable[str]) -> None:
        hits = sorted(set(sources))
        if not hits:
            return
        consumed = self.slot_consumed_rev.setdefault(key, set())
        for s in hits:
            if len(consumed) > self.k_order:
                break
            consumed.add(s)

    def _slot_effective_rev(self, key: Tuple[str, str], cands: Sequence[UncertainCandidate]) -> Set[str]:
        active_scope: Set[str] = set()
        for c in cands:
            active_scope.update(c.interval.may_deps)
        eff = set(self.slot_consumed_rev.get(key, set()))
        for s in sorted(self.revoked_sources & active_scope):
            if len(eff) > self.k_order:
                break
            eff.add(s)
        if eff:
            self.slot_consumed_rev[key] = eff
        return eff

    def add_candidate(self, cand: UncertainCandidate, *, auto_prune: bool = False) -> None:
        key = (cand.entity, cand.attr)
        self._record_consumed_hits(key, self.revoked_sources & cand.interval.may_deps)
        pool = self.slots.setdefault(key, [])
        # binary insert by rank (pool is kept descending by rank_key); O(log n) search,
        # insert into a key list once and rebuild only the tail slice
        import bisect
        lo, hi = 0, len(pool)
        rk = cand.rank_key
        while lo < hi:
            mid = (lo + hi) // 2
            if pool[mid].rank_key >= rk:
                lo = mid + 1
            else:
                hi = mid
        pool.insert(lo, cand)
        if auto_prune:
            self.prune_slot(key)

    def advance_clock(self, now_step: int) -> None:
        if now_step < self.current_clock:
            raise ValueError(f"Clock cannot move backward: {now_step} < {self.current_clock}")
        self.current_clock = now_step

    def retract(self, sources: Iterable[str]) -> None:
        new_rev = set(sources)
        self.revoked_sources.update(new_rev)
        for key, cands in self.slots.items():
            active_scope: Set[str] = set()
            for c in cands:
                active_scope.update(c.interval.may_deps)
            self._record_consumed_hits(key, new_rev & active_scope)

    def apply_evidence(
        self,
        key: Tuple[str, str],
        evidence: VerifierEvidence,
        *,
        prune_after_l0: bool = True,
    ) -> bool:
        """Apply verification evidence while strictly enforcing the L0/L1 security boundary.

        - L0_VERIFIED: Tightens [must_deps, may_deps] to verified_deps (exact) and may
          trigger Theorem 3 interval-dominance pruning if prune_after_l0=True.
        - L1_STATISTICAL: Updates ONLY l1_independent_prob for ranking/provisional use.
          NEVER tightens [must_deps, may_deps] and NEVER triggers irreversible pruning.
        """
        cands = self.slots.get(key, [])
        for cand in cands:
            if cand.cand_id != evidence.cand_id:
                continue
            if evidence.tier == "L0_VERIFIED":
                if evidence.verified_deps is None:
                    raise ValueError("L0_VERIFIED evidence must provide verified_deps")
                if not cand.interval.must_deps.issubset(evidence.verified_deps):
                    raise ValueError(
                        f"L0 verified_deps {set(evidence.verified_deps)} violates prior "
                        f"must_deps {set(cand.interval.must_deps)}"
                    )
                if not evidence.verified_deps.issubset(cand.interval.may_deps):
                    raise ValueError(
                        f"L0 verified_deps {set(evidence.verified_deps)} exceeds prior "
                        f"may_deps {set(cand.interval.may_deps)}"
                    )
                cand.interval = ProvenanceInterval(
                    source_id=cand.interval.source_id,
                    must_deps=evidence.verified_deps,
                    may_deps=evidence.verified_deps,
                    expires_at=cand.interval.expires_at,
                    evidence_tier="L0_VERIFIED",
                    l1_independent_prob=cand.interval.l1_independent_prob,
                )
                self.l0_verifications_count += 1
                if prune_after_l0:
                    self.prune_slot(key)
                return True

            if evidence.tier == "L1_STATISTICAL":
                cand.interval = ProvenanceInterval(
                    source_id=cand.interval.source_id,
                    must_deps=cand.interval.must_deps,
                    may_deps=cand.interval.may_deps,
                    expires_at=cand.interval.expires_at,
                    evidence_tier=(
                        "L0_VERIFIED"
                        if cand.interval.evidence_tier == "L0_VERIFIED"
                        else "L1_STATISTICAL"
                    ),
                    l1_independent_prob=evidence.l1_independent_prob,
                )
                self.l1_verifications_count += 1
                return True

        return False

    def prune_slot(
        self,
        key: Tuple[str, str],
        *,
        future_time_points: Optional[Sequence[int]] = None,
    ) -> int:
        """Apply Theorem 3 exact interval dominance pruning on a slot."""
        cands = self.slots.get(key, [])
        if not cands:
            return 0

        slot_eff_rev = self._slot_effective_rev(key, cands)

        still_possible = [
            c for c in cands if c.interval.eval_bounds(self.revoked_sources, self.current_clock)[1] == 1
        ]
        if not still_possible:
            removed = len(cands)
            self.slots[key] = []
            self.pruned_count += removed
            return removed

        active_sources: Set[str] = set()
        for c in still_possible:
            active_sources.update(c.interval.may_deps - self.revoked_sources)

        rem_k = max(0, self.k_order - len(slot_eff_rev))

        pts = {self.current_clock}
        for c in still_possible:
            if c.interval.expires_at is not None and c.interval.expires_at > self.current_clock:
                pts.add(c.interval.expires_at)
        if future_time_points is not None:
            for t in future_time_points:
                if t >= self.current_clock:
                    pts.add(t)
        t_points = sorted(pts)

        ranked = rank_candidates(still_possible)
        # C2: adaptive frontier computation. The pure-enumeration path below is the
        # differential-testing reference; for larger source universes with multi-source
        # budget the equivalent bounded hitting-set characterization is exact and fast.
        use_hitting_set = len(active_sources) > 10 and rem_k >= 2
        keep_indices: Set[int] = set()
        if use_hitting_set:
            a_rev = frozenset(self.revoked_sources)
            s_rem = frozenset(active_sources)
            for idx, ci in enumerate(ranked):
                if ci.interval.eval_bounds(a_rev, self.current_clock)[1] == 0:
                    continue
                blockers: List[FrozenSet[str]] = []
                dominated = False
                for j in range(idx):
                    cj = ranked[j]
                    if cj.interval.eval_bounds(a_rev, self.current_clock)[1] == 0:
                        continue
                    if not _outlives(cj, ci):
                        continue
                    # sources already revoked in A already block c_j -> no new Delta needed
                    if cj.interval.may_deps & a_rev and not (cj.interval.must_deps & a_rev):
                        continue
                    eji = (cj.interval.may_deps - ci.interval.must_deps) & s_rem
                    if not eji:
                        dominated = True
                        break
                    blockers.append(frozenset(eji))
                if dominated:
                    continue
                if not blockers or has_bounded_hitting_set(blockers, rem_k):
                    keep_indices.add(idx)
        else:
            future_queries = enumerate_queries(active_sources, k=rem_k, time_points=t_points)
            for add_r, t in future_queries:
                full_r = self.revoked_sources | add_r
                for idx, cand in enumerate(ranked):
                    l_val, u_val = cand.interval.eval_bounds(full_r, now_step=t)
                    if u_val == 1:
                        keep_indices.add(idx)
                    if l_val == 1:
                        break

        dropped_alive = [ranked[i] for i in range(len(ranked)) if i not in keep_indices]
        if dropped_alive:
            max_drop_rank = max(c.rank_key for c in dropped_alive)
            prev_rank = self.slot_pruned_max_rank.get(key)
            self.slot_pruned_max_rank[key] = (
                max_drop_rank if prev_rank is None else max(prev_rank, max_drop_rank)
            )

        kept = [ranked[i] for i in sorted(keep_indices)]
        removed = len(cands) - len(kept)
        self.slots[key] = kept
        self.pruned_count += removed
        return removed

    def resolve(self, key: Tuple[str, str]) -> IntervalResolution:
        cands = self.slots.get(key, [])
        eff_rev = self._slot_effective_rev(key, cands)
        over_k = len(eff_rev) > self.k_order
        return resolve_under_interval(
            cands,
            self.revoked_sources,
            now_step=self.current_clock,
            mode=self.mode,
            statistical_confidence_threshold=self.statistical_confidence_threshold,
            over_k_budget=over_k,
            pruned_max_rank=self.slot_pruned_max_rank.get(key),
        )

    def verify_on_demand_topdown(
        self,
        key: Tuple[str, str],
        l0_oracle: Callable[[UncertainCandidate], Any],
        *,
        max_calls: Optional[int] = None,
    ) -> Tuple[IntervalResolution, int]:
        """Selective top-down L0 verification: verify ONLY blocking uncertain candidates
        in rank order, stopping the instant the slot reaches CERTIFIED or EMPTY.

        C1 protocol: the oracle may return
          - FrozenSet[str] / L0LookupResult(status="VERIFIED", deps): tighten and continue;
          - None, MISSING / TIMEOUT / PARTIAL: keep the interval unchanged and return
            HOLD(reason="l0_missing") without raising.
        """
        calls = 0
        while True:
            res = self.resolve(key)
            if res.status in ("CERTIFIED", "EMPTY") or not res.blocking_uncertain_ids:
                return res, calls
            if max_calls is not None and calls >= max_calls:
                return res, calls
            target_id = res.blocking_uncertain_ids[0]
            target_cand = next(c for c in self.slots[key] if c.cand_id == target_id)
            raw = l0_oracle(target_cand)
            if isinstance(raw, L0LookupResult):
                if not raw.is_verified():
                    return (
                        IntervalResolution(
                            status="HOLD",
                            winner=None,
                            blocking_uncertain_ids=res.blocking_uncertain_ids,
                            residual_risk=0.0,
                            reason="l0_missing",
                        ),
                        calls,
                    )
                true_deps = raw.verified_deps
            elif raw is None:
                return (
                    IntervalResolution(
                        status="HOLD",
                        winner=None,
                        blocking_uncertain_ids=res.blocking_uncertain_ids,
                        residual_risk=0.0,
                        reason="l0_missing",
                    ),
                    calls,
                )
            else:
                true_deps = frozenset(raw)
            self.apply_evidence(
                key,
                VerifierEvidence(
                    cand_id=target_id,
                    tier="L0_VERIFIED",
                    verified_deps=true_deps,
                ),
                prune_after_l0=True,
            )
            calls += 1

    def save_sqlite(self, db_path: str) -> None:
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            cur.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS slots (entity TEXT, attr TEXT, payload TEXT, "
                "PRIMARY KEY (entity, attr))"
            )
            cur.execute("DELETE FROM meta")
            cur.execute("DELETE FROM slots")
            barrier_keys = sorted(set(self.slot_consumed_rev) | set(self.slot_pruned_max_rank))
            slot_barriers = []
            for ent, attr in barrier_keys:
                rev = sorted(self.slot_consumed_rev.get((ent, attr), set()))
                pr = self.slot_pruned_max_rank.get((ent, attr))
                if rev or pr is not None:
                    slot_barriers.append(
                        {
                            "entity": ent,
                            "attr": attr,
                            "consumed_rev": rev,
                            "pruned_max_rank": list(pr) if pr is not None else None,
                        }
                    )
            meta = {
                "k_order": self.k_order,
                "mode": self.mode,
                "statistical_confidence_threshold": self.statistical_confidence_threshold,
                "current_clock": self.current_clock,
                "revoked_sources": sorted(self.revoked_sources),
                "l0_verifications_count": self.l0_verifications_count,
                "l1_verifications_count": self.l1_verifications_count,
                "pruned_count": self.pruned_count,
                "slot_barriers": slot_barriers,
            }
            cur.execute("INSERT INTO meta (k, v) VALUES (?, ?)", ("state", json.dumps(meta)))
            for (ent, attr), cands in self.slots.items():
                payload = json.dumps([c.to_dict() for c in cands])
                cur.execute(
                    "INSERT INTO slots (entity, attr, payload) VALUES (?, ?, ?)",
                    (ent, attr, payload),
                )
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def load_sqlite(cls, db_path: str) -> "UncertainSlotManager":
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            row = cur.execute("SELECT v FROM meta WHERE k = 'state'").fetchone()
            if row is None:
                raise ValueError(f"Invalid UncertainSlotManager DB: {db_path}")
            meta = json.loads(row[0])
            mgr = cls(
                k_order=int(meta["k_order"]),
                mode=meta["mode"],
                statistical_confidence_threshold=float(meta["statistical_confidence_threshold"]),
            )
            mgr.current_clock = int(meta["current_clock"])
            mgr.revoked_sources = set(meta["revoked_sources"])
            mgr.l0_verifications_count = int(meta.get("l0_verifications_count", 0))
            mgr.l1_verifications_count = int(meta.get("l1_verifications_count", 0))
            mgr.pruned_count = int(meta.get("pruned_count", 0))
            for entry in meta.get("slot_barriers", []):
                key = (str(entry["entity"]), str(entry["attr"]))
                rev = set(entry.get("consumed_rev", []))
                if rev:
                    mgr.slot_consumed_rev[key] = rev
                pr = entry.get("pruned_max_rank")
                if pr is not None:
                    mgr.slot_pruned_max_rank[key] = (int(pr[0]), int(pr[1]))
            for ent, attr, payload in cur.execute("SELECT entity, attr, payload FROM slots"):
                mgr.slots[(ent, attr)] = [
                    UncertainCandidate.from_dict(d) for d in json.loads(payload)
                ]
            return mgr
        finally:
            conn.close()

    # ==================== Stage 2 Optional: Proactive Combinatorial Verification ====================

    def plan_proactive_verification(
        self,
        key: Tuple[str, str],
        target_cand_id: Optional[str] = None,
        *,
        max_targets: int = 3,
    ) -> List[str]:
        """Select a combinatorial bundle of uncertain candidates to verify proactively.

        Pure read-only planner: never reads ground-truth dependencies and never deletes
        candidates. Deletion is strictly authorized by the exact pruner after verified
        L0 evidence narrows provenance intervals.

        Algorithm:
          For a candidate target (oldest/lowest-priority by default, or highest
          reclaimable bytes-per-query among the bottom `max_targets` candidates):
            1. Scan higher-priority candidates whose expiration covers the target and
               are not already dead under `must_deps & revoked_sources`.
            2. Greedily assemble `b + 1` members with pairwise-disjoint optimistic
               edges `O_j = M_j - M_target` (where `b = k_order - consumed_rev`).
            3. In reverse priority order, replace `O_j` with the current unverified
               edge `E_j = P_j - M_target` whenever `P_j & revoked == empty` and `E_j`
               stays disjoint from all other members, saving unnecessary L0 queries.
            4. Return the remaining `needs_receipt` candidate IDs in priority order.
        """
        pool = self.slots.get(key, [])
        if not pool:
            return []
        consumed = len(self.slot_consumed_rev.get(key, set()))
        b = self.k_order - consumed
        if b < 0:
            return []

        def _plan_for_target(tid: str) -> List[str]:
            target_cand = next((c for c in pool if c.cand_id == tid), None)
            if target_cand is None:
                return []
            target = target_cand.interval
            # Each member: [cand, edge_frozenset, needs_receipt_bool]
            group: List[List[Any]] = []
            for c in pool:
                if c.cand_id == tid:
                    break
                v = c.interval
                if not v.is_time_alive(self.current_clock) or (v.must_deps & self.revoked_sources):
                    continue
                if v.expires_at is not None and (
                    target.expires_at is None or v.expires_at < target.expires_at
                ):
                    continue
                optimistic = v.must_deps - target.must_deps
                if not optimistic:
                    return [] if v.is_exact else [c.cand_id]
                if all(optimistic.isdisjoint(item[1]) for item in group):
                    group.append([c, optimistic, True])
                if len(group) == b + 1:
                    break
            if len(group) < b + 1:
                return []
            for item in reversed(group):
                v = item[0].interval
                free = v.may_deps - target.must_deps
                if not (v.may_deps & self.revoked_sources) and all(
                    free.isdisjoint(other[1]) for other in group if other is not item
                ):
                    item[1] = free
                    item[2] = False
            return [item[0].cand_id for item in group if item[2]]

        if target_cand_id is not None:
            return _plan_for_target(target_cand_id)

        # Evaluate up to `max_targets` lowest-priority candidates; pick highest bytes/query
        candidates_to_try = list(reversed(pool))[: max(1, max_targets)]
        best_plan: List[str] = []
        best_score = -1.0
        for tc in candidates_to_try:
            pl = _plan_for_target(tc.cand_id)
            if not pl:
                continue
            cand_bytes = len(json.dumps(tc.to_dict(), separators=(",", ":"), sort_keys=True).encode("utf-8"))
            score = cand_bytes / float(len(pl))
            if score > best_score:
                best_score = score
                best_plan = pl
        return best_plan

    def proactive_reduce(
        self,
        key: Tuple[str, str],
        l0_oracle: Callable[[UncertainCandidate], Any],
        *,
        max_attempts: int = 2,
        target_cand_id: Optional[str] = None,
        soft_max_candidates: int = 0,
    ) -> Dict[str, Any]:
        """Execute budget-bounded proactive combinatorial verification to shrink a slot frontier.

        Tracks both `attempts` (including missing/timeout failures) and `verified`
        (successful L0 receipts applied). Never deletes candidates directly; invokes
        exact dominance pruning via `apply_evidence(..., prune_after_l0=True)`.
        """
        before_count = len(self.slots.get(key, []))
        if max_attempts <= 0 or (soft_max_candidates > 0 and before_count <= soft_max_candidates):
            return {
                "before_count": before_count,
                "after_count": before_count,
                "pruned_by_proactive": 0,
                "attempts": 0,
                "verified": 0,
                "planned_ids": [],
            }

        planned = self.plan_proactive_verification(key, target_cand_id=target_cand_id)
        if not planned or len(planned) > max_attempts:
            # Respect write-time verification budget strictly
            return {
                "before_count": before_count,
                "after_count": before_count,
                "pruned_by_proactive": 0,
                "attempts": 0,
                "verified": 0,
                "planned_ids": planned,
            }

        attempts = 0
        verified = 0
        for cid in planned:
            if attempts >= max_attempts:
                break
            if target_cand_id is not None and not any(c.cand_id == target_cand_id for c in self.slots.get(key, [])):
                break
            cand = next((c for c in self.slots.get(key, []) if c.cand_id == cid), None)
            if cand is None or cand.interval.is_exact:
                continue
            attempts += 1
            raw = l0_oracle(cand)
            if isinstance(raw, L0LookupResult):
                if not raw.is_verified():
                    continue
                true_deps = raw.verified_deps
            elif raw is None:
                continue
            else:
                true_deps = frozenset(raw)
            ok = self.apply_evidence(
                key,
                VerifierEvidence(cand_id=cid, tier="L0_VERIFIED", verified_deps=true_deps),
                prune_after_l0=True,
            )
            if ok:
                verified += 1

        after_count = len(self.slots.get(key, []))
        return {
            "before_count": before_count,
            "after_count": after_count,
            "pruned_by_proactive": max(0, before_count - after_count),
            "attempts": attempts,
            "verified": verified,
            "planned_ids": planned,
        }
