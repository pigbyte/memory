"""Standalone Reachability-Aware Horizon GC wrapper around frozen `RetractV32Engine`.

IMPORTANT: Strictly external to frozen `retract_v32/engine.py` (never modifies any SHA-256 manifest).
Implements RETRO-style Recovery Horizon (H) + Mark-and-Sweep active-dependency reachability
reclamation (`run_reachability_horizon_gc`) alongside a fair age-only TTL baseline (`run_fair_naive_ttl`),
while respecting per-slot/per-domain caps (`enforce_per_slot_cow_cap`) and preserving `gap_seq` + `r_cum`.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from retract_v32.engine import RetractV32Engine, eval_dnf


@dataclass
class HorizonTracker:
    """Tracks external lifecycle days without mutating frozen `RetractV32Engine` dataclasses."""

    entity_closed_at: Dict[str, int] = field(default_factory=dict)
    rule_closed_at: Dict[str, int] = field(default_factory=dict)
    prose_closed_at: Dict[str, int] = field(default_factory=dict)
    source_created_at: Dict[str, int] = field(default_factory=dict)
    cow_created_at: Dict[Tuple[str, str, int], int] = field(default_factory=dict)
    slot_updated_at: Dict[Tuple[str, str], int] = field(default_factory=dict)
    prose_created_at: Dict[str, int] = field(default_factory=dict)
    rule_created_at: Dict[str, int] = field(default_factory=dict)

    def record_source(self, sid: str, day: int) -> None:
        if sid not in self.source_created_at:
            self.source_created_at[sid] = day

    def record_slot(self, key: Tuple[str, str], day: int) -> None:
        prev = self.slot_updated_at.get(key)
        if prev is None or day > prev:
            self.slot_updated_at[key] = day

    def record_prose(self, pid: str, day: int) -> None:
        if pid not in self.prose_created_at:
            self.prose_created_at[pid] = day

    def record_rule(self, rid: str, day: int) -> None:
        if rid not in self.rule_created_at:
            self.rule_created_at[rid] = day

    def record_cow_snapshot(self, eng: RetractV32Engine, key: Tuple[str, str], day: int) -> None:
        for c in eng.cow_store.get(key, []):
            ck = (key[0], key[1], c.version_seq)
            if ck not in self.cow_created_at:
                self.cow_created_at[ck] = day

    def close_task(
        self,
        entity: Optional[str],
        rule_ids: List[str],
        prose_ids: List[str],
        day: int,
    ) -> None:
        if entity and entity not in self.entity_closed_at:
            self.entity_closed_at[entity] = day
        for rid in rule_ids:
            if rid not in self.rule_closed_at:
                self.rule_closed_at[rid] = day
        for pid in prose_ids:
            if pid not in self.prose_closed_at:
                self.prose_closed_at[pid] = day


def enforce_per_slot_cow_cap(eng: RetractV32Engine, max_cow_per_slot: int = 4) -> int:
    """Enforce hard per-slot CoW budget cap; updates `gap_seq` fail-closed on unretracted evictions."""
    evicted = 0
    for k, lst in list(eng.cow_store.items()):
        if len(lst) > max_cow_per_slot:
            lst.sort(key=lambda c: c.version_seq)
            n_drop = len(lst) - max_cow_per_slot
            victims = lst[:n_drop]
            eng.cow_store[k] = lst[n_drop:]
            for c in victims:
                ok, _ = eval_dnf(c.support_dnf, eng.r_cum)
                if ok:
                    eng.gap_seq[k] = max(eng.gap_seq.get(k, 0), c.version_seq)
                evicted += 1
    return evicted


def _rebuild_rule_indices_and_views(eng: RetractV32Engine, rebuild_views: bool = True) -> None:
    eng.trigger_index.clear()
    eng.target_rule_index.clear()
    for rl in eng.rules.values():
        eng._index_rule(rl)
    eng.anchor_hashes = {f"{a.source_id}:{a.quote.strip().lower()}" for a in eng.anchors if not a.evicted}
    if rebuild_views:
        eng._rebuild_indices()


def run_fair_naive_ttl(
    eng: RetractV32Engine,
    tracker: HorizonTracker,
    now_day: int,
    horizon_days: int = 30,
    max_cow_per_slot: int = 4,
    rebuild_views: bool = True,
) -> Dict[str, Any]:
    """Fair age-only TTL baseline: keeps ALL active rules, unclosed base slots & visible prose coupled slots,
    retires closed rules/prose/exclusive-slots > H, and evicts CoW/anchors > H."""
    t0 = time.perf_counter()
    reclaimed_rules = 0
    reclaimed_slots = 0
    reclaimed_prose = 0
    evicted_cow = 0
    evicted_anchors = 0

    # 1. Retire closed rules past horizon
    for rid in list(eng.rules.keys()):
        cday = tracker.rule_closed_at.get(rid)
        if cday is not None and (now_day - cday) > horizon_days:
            del eng.rules[rid]
            reclaimed_rules += 1

    # 2. Retire closed prose past horizon (and invalidated prose past horizon)
    for pid in list(eng.slow_prose.keys()):
        sp = eng.slow_prose[pid]
        cday = tracker.prose_closed_at.get(pid)
        pday = tracker.prose_created_at.get(pid, now_day)
        if (cday is not None and (now_day - cday) > horizon_days) or (
            sp.status not in ("active", "released", "restored") and (now_day - pday) > horizon_days
        ):
            del eng.slow_prose[pid]
            reclaimed_prose += 1

    # 3. Retire slots whose owning entity closed past horizon (protecting active rules & visible prose coupled slots)
    protected_slots: Set[Tuple[str, str]] = set()
    for rl in eng.rules.values():
        if rl.active:
            protected_slots.update(rl.cond.referenced_slots())
            protected_slots.update(rl.then_action.action_param_slots())
            protected_slots.update(rl.else_action.action_param_slots())
            protected_slots.add((rl.out_entity, rl.out_attr))
    for sp in eng.slow_prose.values():
        if sp.status in ("active", "released", "restored"):
            for ent, attr, _ in sp.coupled_slots:
                protected_slots.add((ent, attr))

    for k in list(eng.slots.keys()):
        e = k[0]
        cday = tracker.entity_closed_at.get(e)
        if cday is not None and (now_day - cday) > horizon_days and k not in protected_slots:
            del eng.slots[k]
            evicted_cow += len(eng.cow_store.pop(k, []))
            eng.gap_seq.pop(k, None)
            reclaimed_slots += 1

    # 4. Age-only historical CoW eviction (updates gap_seq fail-closed on remaining slots!)
    for k, lst in list(eng.cow_store.items()):
        kept = []
        for c in lst:
            cday = tracker.cow_created_at.get((k[0], k[1], c.version_seq), now_day)
            if (now_day - cday) > horizon_days:
                ok, _ = eval_dnf(c.support_dnf, eng.r_cum)
                if ok and k in eng.slots:
                    eng.gap_seq[k] = max(eng.gap_seq.get(k, 0), c.version_seq)
                evicted_cow += 1
            else:
                kept.append(c)
        if kept:
            eng.cow_store[k] = kept
        else:
            eng.cow_store.pop(k, None)

    # 5. Age-only anchor eviction
    kept_anchors = []
    for a in eng.anchors:
        sday = tracker.source_created_at.get(a.source_id, now_day)
        if a.evicted or (now_day - sday) > horizon_days:
            evicted_anchors += 1
        else:
            kept_anchors.append(a)
    eng.anchors = kept_anchors

    evicted_cow += enforce_per_slot_cow_cap(eng, max_cow_per_slot=max_cow_per_slot)
    _rebuild_rule_indices_and_views(eng, rebuild_views=rebuild_views)
    gc_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return {
        "gc_ms": gc_ms,
        "reclaimed_rules": reclaimed_rules,
        "reclaimed_slots": reclaimed_slots,
        "reclaimed_prose": reclaimed_prose,
        "evicted_cow": evicted_cow,
        "evicted_anchors": evicted_anchors,
    }


def _collect_dnf_sources(dnf: List[List[str]], out: Set[str]) -> None:
    for cl in dnf:
        for s in cl:
            out.add(s)


def run_reachability_horizon_gc(
    eng: RetractV32Engine,
    tracker: HorizonTracker,
    now_day: int,
    horizon_days: int = 30,
    max_cow_per_slot: int = 4,
    rebuild_views: bool = True,
) -> Dict[str, Any]:
    """Mark-and-Sweep Reachability-Aware Horizon GC (0 LLM, Control-Plane Only, per §5.2–§5.3).

    Reclaims ONLY state that is BOTH beyond recovery horizon H AND unreachable from:
      (a) Active or recently closed rules (including dormant branches, condition slots, and action-param slots),
      (b) Active unclosed / within-horizon base slots (independent long-lived readable facts),
      (c) Visible or within-horizon summaries (and their coupled slots),
      (d) Within-horizon recent slot updates & source records (<= H).
    Preserves `r_cum` tombstones, never folds active sources to TOP, and still enforces `max_cow_per_slot`.
    """
    t0 = time.perf_counter()

    # -------------------- MARK PHASE --------------------
    live_rule_ids: Set[str] = set()
    live_slots: Set[Tuple[str, str]] = set()
    live_prose_ids: Set[str] = set()
    live_sources: Set[str] = set()

    # (a) Active or Recently Closed Rules (also keep disabled rules if unclosed and created within H)
    for rid, rl in eng.rules.items():
        cday = tracker.rule_closed_at.get(rid)
        rday = tracker.rule_created_at.get(rid, now_day)
        keep_rule = (
            (rl.active and cday is None)
            or (cday is not None and (now_day - cday) <= horizon_days)
            or (cday is None and (now_day - rday) <= horizon_days)
        )
        if keep_rule:
            live_rule_ids.add(rid)
            live_slots.update(rl.cond.referenced_slots())
            live_slots.update(rl.then_action.action_param_slots())
            live_slots.update(rl.else_action.action_param_slots())
            live_slots.add((rl.out_entity, rl.out_attr))
            _collect_dnf_sources(rl.rule_support_dnf, live_sources)
            _collect_dnf_sources(rl.current_out_dnf, live_sources)
            live_sources.update(rl.audit_read_set)

    # (b) Active Base Slots (Independent Long-Lived Readable Facts) & Within-Horizon Entities
    for k in eng.slots.keys():
        cday = tracker.entity_closed_at.get(k[0])
        if cday is None or (now_day - cday) <= horizon_days:
            live_slots.add(k)

    # (c) Visible or Within-Horizon Summaries
    for pid, sp in eng.slow_prose.items():
        cday = tracker.prose_closed_at.get(pid)
        pday = tracker.prose_created_at.get(pid, now_day)
        is_vis = cday is None and sp.status in ("active", "released", "restored")
        in_closed_h = cday is not None and (now_day - cday) <= horizon_days
        in_create_h = (now_day - pday) <= horizon_days
        if is_vis or in_closed_h or in_create_h:
            live_prose_ids.add(pid)
            if sp.status in ("active", "released", "restored"):
                for ent, attr, _ in sp.coupled_slots:
                    live_slots.add((ent, attr))
            _collect_dnf_sources(sp.validated_support_dnf, live_sources)
            live_sources.update(sp.audit_read_set)

    # (d) Within-Horizon Recent Records (slots & sources)
    for k, uday in tracker.slot_updated_at.items():
        if (now_day - uday) <= horizon_days:
            live_slots.add(k)
    for sid, sday in tracker.source_created_at.items():
        if (now_day - sday) <= horizon_days:
            live_sources.add(sid)

    # Propagate reachability from all marked live_slots to their current support & CoW evidence
    for k in live_slots:
        sl = eng.slots.get(k)
        if sl is not None:
            _collect_dnf_sources(sl.support_dnf, live_sources)
            live_sources.update(sl.audit_read_set)
        for c in eng.cow_store.get(k, []):
            _collect_dnf_sources(c.support_dnf, live_sources)

    # -------------------- SWEEP PHASE --------------------
    reclaimed_rules = 0
    for rid in list(eng.rules.keys()):
        if rid not in live_rule_ids:
            del eng.rules[rid]
            reclaimed_rules += 1

    reclaimed_prose = 0
    for pid in list(eng.slow_prose.keys()):
        if pid not in live_prose_ids:
            del eng.slow_prose[pid]
            reclaimed_prose += 1

    reclaimed_slots = 0
    evicted_cow = 0
    for k in list(eng.slots.keys()):
        if k not in live_slots:
            del eng.slots[k]
            evicted_cow += len(eng.cow_store.pop(k, []))
            cday = tracker.entity_closed_at.get(k[0])
            if cday is not None and (now_day - cday) > horizon_days:
                eng.gap_seq.pop(k, None)
            reclaimed_slots += 1
    for k in list(eng.cow_store.keys()):
        if k not in live_slots:
            kept = []
            for c in eng.cow_store[k]:
                cday = tracker.cow_created_at.get((k[0], k[1], c.version_seq), now_day)
                if (now_day - cday) > horizon_days:
                    evicted_cow += 1
                else:
                    kept.append(c)
            if kept:
                eng.cow_store[k] = kept
            else:
                del eng.cow_store[k]
                cday = tracker.entity_closed_at.get(k[0])
                if cday is not None and (now_day - cday) > horizon_days:
                    eng.gap_seq.pop(k, None)

    evicted_anchors = 0
    kept_anchors = []
    for a in eng.anchors:
        sday = tracker.source_created_at.get(a.source_id, now_day)
        should_sweep = a.evicted or (
            (a.source_id not in live_sources)
            and not (bool(a.entity and a.attr) and (a.entity, a.attr) in live_slots)
            and ((now_day - sday) > horizon_days)
        )
        if should_sweep:
            evicted_anchors += 1
        else:
            kept_anchors.append(a)
    eng.anchors = kept_anchors

    # Enforce per-slot CoW budget cap even on reachable hot slots (triggers gap_seq watermark safely!)
    evicted_cow += enforce_per_slot_cow_cap(eng, max_cow_per_slot=max_cow_per_slot)
    _rebuild_rule_indices_and_views(eng, rebuild_views=rebuild_views)

    gc_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return {
        "gc_ms": gc_ms,
        "reclaimed_rules": reclaimed_rules,
        "reclaimed_slots": reclaimed_slots,
        "reclaimed_prose": reclaimed_prose,
        "evicted_cow": evicted_cow,
        "evicted_anchors": evicted_anchors,
    }
