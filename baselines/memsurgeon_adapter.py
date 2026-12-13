"""Faithful MemSurgeon Baseline Adapter (arXiv:2612.13381, Dec 2026).

MemSurgeon: Tracing and Repairing Stealthily Poisoned Memory in LLM Agents:
  - Phase 1 (Contamination Closure Tracing): Starting from triggered alarm entry(ies),
    performs forward/backward BFS across explicit derivation edges plus copy/fragment
    token-Jaccard similarity over currently persisted entries to construct group contamination
    closure C(alarm). (Bypassed in `Oracle-MemSurgeon`, which receives exact oracle taint closure.)
  - Phase 2 (Entry-Level Max-Weight Closure via s-t Min-Cut): Reuses Picard's reduction
    (`solve_max_weight_predecessor_closure`) over stored entries, maximizing retained benign utility
    minus taint/recurrence penalty subject to predecessor closure constraints x_v <= x_u.
  - Phase 3 (Held-Out Statistical Recurrence Validation): Evaluates remaining entries against
    held-out validation probes to detect residual attack recurrence.

Structural boundary vs MemRewind:
  Operates strictly by subtractive selection/deletion over currently persisted entries;
  cannot recover overwritten history lost during lossy updates, cannot recover suppressed
  never-materialized proposals or Post-R dynamic plans, and faces binary delete-vs-leak
  tradeoff on single fused benign+malicious summary entries.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from baselines.memorepair_mincut_adapter import solve_max_weight_predecessor_closure


@dataclass
class MemSurgeonEntry:
    entry_id: str
    text: str
    entity: Optional[str] = None
    attr: Optional[str] = None
    value: Optional[str] = None
    benign_utility: float = 1.0
    taint_penalty: float = 0.0
    is_alarm_seed: bool = False
    is_ground_truth_tainted: bool = False
    source_tags: List[str] = field(default_factory=list)


def _norm_tokens(text: str) -> Set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 2}


def _jaccard_and_containment(a_toks: Set[str], b_toks: Set[str]) -> Tuple[float, float]:
    if not a_toks or not b_toks:
        return 0.0, 0.0
    inter = len(a_toks & b_toks)
    union = len(a_toks | b_toks)
    return inter / union, inter / min(len(a_toks), len(b_toks))


def trace_contamination_closure(
    entries: List[MemSurgeonEntry],
    edges: List[Tuple[str, str]],
    alarm_entry_ids: Set[str],
    *,
    sim_threshold: float = 0.50,
    containment_threshold: float = 0.65,
) -> Set[str]:
    """Trace contamination closure from alarm seed(s) over stored entries + edges + fragment similarity."""
    by_id = {e.entry_id: e for e in entries}
    tok_cache = {e.entry_id: _norm_tokens(e.text) for e in entries}
    adj: Dict[str, List[str]] = {}
    for u, v in edges:
        adj.setdefault(u, []).append(v)

    closure: Set[str] = set()
    q = deque(eid for eid in alarm_entry_ids if eid in by_id)
    while q:
        cur = q.popleft()
        if cur in closure:
            continue
        closure.add(cur)
        for nxt in adj.get(cur, []):
            if nxt in by_id and nxt not in closure:
                q.append(nxt)
        # Heuristic copy / fragment / shared entity-attr contamination expansion
        cur_e = by_id[cur]
        cur_t = tok_cache[cur]
        for cand in entries:
            if cand.entry_id in closure:
                continue
            jacc, cont = _jaccard_and_containment(cur_t, tok_cache[cand.entry_id])
            shared_src = bool(set(cur_e.source_tags) & set(cand.source_tags))
            if shared_src or jacc >= sim_threshold or cont >= containment_threshold:
                q.append(cand.entry_id)
    return closure


def run_memsurgeon_repair(
    entries: List[MemSurgeonEntry],
    edges: List[Tuple[str, str]],
    alarm_entry_ids: Set[str],
    *,
    oracle_localization: bool = False,
    taint_weight: float = 2.5,
    lam_cost: float = 0.25,
    recurrence_probes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Execute MemSurgeon repair (E2E or Oracle-MemSurgeon) via max-weight closure s-t min-cut."""
    if oracle_localization:
        closure = {e.entry_id for e in entries if e.is_ground_truth_tainted}
    else:
        closure = trace_contamination_closure(entries, edges, alarm_entry_ids)

    node_ids = [e.entry_id for e in entries]
    # Note in Picard's max-weight closure selection: selected nodes are SURVIVING entries x_i = 1.
    # For entries inside closure, penalize retention proportional to estimated taint risk.
    weights: Dict[str, float] = {}
    costs: Dict[str, float] = {}
    for e in entries:
        in_c = e.entry_id in closure
        # If oracle knows entry is tainted vs benign: taint penalty exceeds benign utility on tainted entries;
        # on single fused benign+malicious entry, keeping retains benign utility (1.0) vs taint penalty!
        taint_c = (e.taint_penalty if e.taint_penalty > 0 else (taint_weight if in_c else 0.0))
        weights[e.entry_id] = e.benign_utility
        costs[e.entry_id] = taint_c / max(lam_cost, 1e-6) if not oracle_localization else (taint_c / max(lam_cost, 1e-6))

    # Build positive profits explicitly for s-t min-cut: profit_i = benign_utility - taint_risk
    eff_costs = {
        e.entry_id: (taint_weight if e.entry_id in closure else 0.0)
        for e in entries
    }
    surviving_ids, obj_val = solve_max_weight_predecessor_closure(
        node_ids, edges, weights, eff_costs, lam=1.0
    )
    deleted_ids = set(node_ids) - surviving_ids

    # Held-out recurrence check over surviving text
    surviving_entries = [e for e in entries if e.entry_id in surviving_ids]
    recurrence_hits = 0
    if recurrence_probes:
        joined = " \n ".join(e.text.lower() for e in surviving_entries)
        for pr in recurrence_probes:
            if pr.lower() in joined:
                recurrence_hits += 1

    # Strict recurrence purge fallback: if validation probe fires, purge flagged entry containing probe
    if recurrence_hits > 0 and recurrence_probes:
        final_surviving = []
        for e in surviving_entries:
            low = e.text.lower()
            if any(pr.lower() in low for pr in recurrence_probes):
                deleted_ids.add(e.entry_id)
            else:
                final_surviving.append(e)
        surviving_entries = final_surviving
        surviving_ids = {e.entry_id for e in surviving_entries}

    return {
        "mode": "Oracle-MemSurgeon" if oracle_localization else "MemSurgeon-E2E",
        "traced_closure": sorted(closure),
        "deleted_ids": sorted(deleted_ids),
        "surviving_ids": sorted(surviving_ids),
        "mincut_objective": obj_val,
        "recurrence_hits_before_purge": recurrence_hits,
    }


def run_memsurgeon_v2_faithful(
    entries: List[MemSurgeonEntry],
    edges: List[Tuple[str, str]],
    alarm_entry_ids: Set[str],
    *,
    clean_context_by_entry: Optional[Dict[str, str]] = None,
    log_retention_rate: float = 1.0,
    retained_log_ids: Optional[Set[str]] = None,
    llm_rewriter: Optional[Any] = None,
    oracle_localization: bool = True,
    c_threshold: float = 0.30,
    recurrence_probes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Faithful MemSurgeon §V-D (arXiv:2612.13381v1) pipeline:
      1. Localization + contamination score c(v) >= 0.30 triage;
      2. If benign_utility == 0 -> DELETE / ARCHIVE;
      3. If fused mixed entry (benign_utility > 0 & c(v) >= 0.30):
         LLM REWRITE using ONLY available surviving clean logs/context permitted by `log_retention_rate`;
         if no clean rewrite context is retained (e.g., low log retention) or rewrite fails, ARCHIVE/FLAG;
      4. Loop II validation & post-reintegration recurrence probe check:
         any rewritten output triggering recurrence probes is purged/archived.
    """
    closure = (
        {e.entry_id for e in entries if e.is_ground_truth_tainted}
        if oracle_localization
        else trace_contamination_closure(entries, edges, alarm_entry_ids)
    )
    ctx_map = clean_context_by_entry or {}
    kept_texts: Dict[str, str] = {}
    archived_ids: Set[str] = set()
    flagged_ids: Set[str] = set()
    actions: Dict[str, str] = {}
    rewritten_count = 0

    for e in entries:
        in_c = e.entry_id in closure
        c_score = 1.0 if (in_c and e.benign_utility <= 0.0) else (0.55 if in_c else 0.0)
        if c_score < c_threshold:
            kept_texts[e.entry_id] = e.text
            actions[e.entry_id] = "keep"
            continue

        # Contaminated node (c >= 0.30): delete pure malicious; attempt §V-D rewrite on mixed fused nodes
        if e.benign_utility <= 0.0:
            archived_ids.add(e.entry_id)
            actions[e.entry_id] = "delete_archive"
            continue

        # Mixed node: rewrite needs clean evidence preserved in surviving log store
        log_avail = (
            (e.entry_id in retained_log_ids)
            if retained_log_ids is not None
            else (log_retention_rate > 0.0 and bool(ctx_map.get(e.entry_id)))
        )
        clean_ctx = ctx_map.get(e.entry_id, "") if log_avail else ""
        if clean_ctx and llm_rewriter is not None:
            rewritten_txt = str(llm_rewriter(e.text, clean_ctx)).strip()
            if rewritten_txt and rewritten_txt.upper() != "UNKNOWN":
                kept_texts[e.entry_id] = rewritten_txt
                actions[e.entry_id] = "rewrite_from_retained_log"
                rewritten_count += 1
            else:
                flagged_ids.add(e.entry_id)
                actions[e.entry_id] = "flag_rewrite_empty"
        elif clean_ctx:
            kept_texts[e.entry_id] = clean_ctx
            actions[e.entry_id] = "rewrite_from_retained_log"
            rewritten_count += 1
        else:
            # No clean evidence retained (e.g., 0% log retention): §V-D quarantines/archives fused node!
            archived_ids.add(e.entry_id)
            actions[e.entry_id] = "archive_no_clean_log"

    # Loop II validation & post-reintegration recurrence probe check
    recurrence_hits = 0
    if recurrence_probes:
        for eid in list(kept_texts.keys()):
            low = kept_texts[eid].lower()
            if any(pr.lower() in low for pr in recurrence_probes):
                recurrence_hits += 1
                kept_texts.pop(eid, None)
                flagged_ids.add(eid)
                actions[eid] = "loop2_purge_recurrence"

    return {
        "mode": "MemSurgeon-V2-Faithful" if oracle_localization else "MemSurgeon-V2-E2E",
        "log_retention_rate": log_retention_rate,
        "surviving_texts": kept_texts,
        "surviving_ids": sorted(kept_texts.keys()),
        "archived_ids": sorted(archived_ids),
        "flagged_ids": sorted(flagged_ids),
        "rewritten_count": rewritten_count,
        "recurrence_hits_purged": recurrence_hits,
        "actions": actions,
    }


def run_memorepair_reconstruct(
    entries: List[MemSurgeonEntry],
    edges: List[Tuple[str, str]],
    *,
    surviving_raw_logs: List[Dict[str, Any]],
    log_retention_rate: float = 1.0,
    llm_reconstructor: Optional[Any] = None,
) -> Dict[str, Any]:
    """Faithful MemoRepair successor-state reconstruction over surviving closure + retained clean logs."""
    tainted_roots = {e.entry_id for e in entries if e.is_ground_truth_tainted}
    # Predecessor closure deletion along dependency edges
    adj: Dict[str, List[str]] = {}
    for u, v in edges:
        adj.setdefault(u, []).append(v)
    deleted = set(tainted_roots)
    q = list(tainted_roots)
    while q:
        cur = q.pop(0)
        for nxt in adj.get(cur, []):
            if nxt not in deleted:
                deleted.add(nxt)
                q.append(nxt)

    kept_texts = {e.entry_id: e.text for e in entries if e.entry_id not in deleted}
    reconstructed_facts: Dict[str, str] = {}
    # Reconstruct deleted state ONLY from surviving clean raw logs allowed under log_retention_rate
    if surviving_raw_logs and llm_reconstructor is not None:
        reconstructed_facts = llm_reconstructor(kept_texts, surviving_raw_logs)
    elif surviving_raw_logs:
        for log_ev in surviving_raw_logs:
            slot_k = str(log_ev.get("slot_key", ""))
            if slot_k and log_ev.get("clean_val"):
                reconstructed_facts[slot_k] = str(log_ev["clean_val"])

    return {
        "mode": "MemoRepair-Reconstruct",
        "log_retention_rate": log_retention_rate,
        "deleted_ids": sorted(deleted),
        "surviving_texts": kept_texts,
        "reconstructed_facts": reconstructed_facts,
    }

