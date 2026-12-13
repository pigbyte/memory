"""Two-Tier Taint Quarantine -> Evidence-Backed Whitelist Declassification (QDR),
MemoRepair-no-raw, and 2x2 orthogonal declassifiers (Direct-LLM vs Ours-Declassifier, PerFact-2Src vs Ours-GlobalAnchor)."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .llm import LLMClient
from .repair_hard import compute_full_closure
from .schema import Anchor, Assertion, Derivation, MemoryNode, Tombstone


@dataclass
class QuarantineItem:
    aid: str
    node_id: str
    text: str
    witnesses: List[List[str]]
    read_set: List[str]
    derivation: Optional[Derivation] = None
    is_derived: bool = False
    status: str = "quarantined"  # "released" | "restored" | "hold_invalidated" | "hold_unverified" | "quarantined"
    published_text: Optional[str] = None
    validated_support: List[str] = field(default_factory=list)  # clean non-R source IDs supporting Release/Restore
    audit_read_set: List[str] = field(default_factory=list)     # true runtime read_set (preserved audit chain!)
    reason: str = ""


def quarantine_closure(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    node_lineage: Dict[str, List[str]],
) -> Tuple[List[MemoryNode], List[QuarantineItem]]:
    """Step 1 (0 LLM calls): Isolate ALL assertions inside Cl(R) into Quarantine.

    Guarantees that at budget B=0, the visible memory is 100% identical to B1 (coarse closure deletion).
    """
    cl = compute_full_closure(nodes, retract_ids, node_lineage)
    clean_nodes: List[MemoryNode] = []
    q_items: List[QuarantineItem] = []

    for n in copy.deepcopy(nodes):
        in_cl = n.node_id in cl or any(r in cl for r in n.read_set)
        if in_cl:
            for a in n.assertions:
                if a.active:
                    q_items.append(
                        QuarantineItem(
                            aid=a.aid,
                            node_id=n.node_id,
                            text=a.text,
                            witnesses=copy.deepcopy(a.witnesses),
                            read_set=list(n.read_set),
                            derivation=copy.deepcopy(a.derivation),
                            is_derived=a.is_derived or n.is_plan,
                            audit_read_set=list(n.read_set),
                        )
                    )
                    a.active = False
            n.deleted = True
            clean_nodes.append(n)
        else:
            clean_nodes.append(n)

    return clean_nodes, q_items


def build_perfact_2src_anchors(
    nodes: List[MemoryNode],
    global_anchors: List[Anchor],
    max_total_bytes: int,
    meta_bytes: int,
) -> List[Anchor]:
    """Fair equal-byte PerFact-2Src store: binds up to 2 source IDs + 1 short quote per surviving assertion
    (only for sources cited in that assertion's witnesses — does NOT keep overridden conflict anchors)."""
    anc_by_src: Dict[str, List[Anchor]] = {}
    for anc in global_anchors:
        if anc.verified and anc.quote:
            anc_by_src.setdefault(anc.source_id, []).append(anc)

    selected: List[Anchor] = []
    seen: Set[Tuple[str, str]] = set()
    budget_left = max(0, max_total_bytes - meta_bytes)
    used = 2  # "[]"

    for n in nodes:
        for a in n.assertions:
            flat_srcs: List[str] = []
            for w in a.witnesses:
                for s in w:
                    if s not in flat_srcs:
                        flat_srcs.append(s)
            # Pick at most 1 short quote from the assertion's up-to-2 stored sources
            picked = None
            for s in flat_srcs[:2]:
                if anc_by_src.get(s):
                    picked = anc_by_src[s][0]
                    break
            if picked is not None:
                k = (picked.source_id, picked.quote or "")
                if k not in seen:
                    entry_b = len(json.dumps([picked.source_id, picked.quote], separators=(",", ":")).encode("utf-8")) + 1
                    if used + entry_b <= budget_left:
                        seen.add(k)
                        selected.append(copy.deepcopy(picked))
                        used += entry_b
    return selected


def compute_full_accounting_bytes(
    nodes: List[MemoryNode],
    global_anchors: List[Anchor],
    q_items: List[QuarantineItem],
    node_lineage: Dict[str, List[str]],
) -> Dict[str, int]:
    """Full-accounting UTF-8 byte sizes: assertions + compact int metadata + global anchors + compact lineage + tombstones."""
    from .agent_compact import compute_compact_storage_bytes

    base = compute_compact_storage_bytes(nodes, global_anchors, node_lineage)
    tomb_list = [[q.aid, q.text, q.status, q.validated_support] for q in q_items]
    tomb_bytes = len(json.dumps(tomb_list, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

    return {
        "meta_bytes": base["meta_bytes"],
        "anchor_bytes": base["anchor_bytes"],
        "lineage_bytes": base["lineage_bytes"],
        "tombstone_bytes": tomb_bytes,
        "persistent_write_bytes": base["total_bytes"],
        "total_with_tombstones_bytes": base["total_bytes"] + tomb_bytes,
    }


def _split_anchors(anchors: List[Anchor], retract_ids: Set[str]) -> Tuple[List[Anchor], List[Anchor]]:
    non_r: List[Anchor] = []
    r_ancs: List[Anchor] = []
    seen: Set[Tuple[str, str]] = set()
    for a in anchors:
        if not a.verified or not a.quote:
            continue
        k = (a.source_id, a.quote)
        if k in seen:
            continue
        seen.add(k)
        if a.source_id in retract_ids or a.is_relay_quote:
            r_ancs.append(a)
        else:
            non_r.append(a)
    return non_r, r_ancs


OURS_DECLASS_SYSTEM = """You are a strict whitelist evidence declassifier auditing a QUARANTINED assertion after source retraction R.
The assertion is currently HIDDEN (quarantined). Decide ONE action:
1. "Release": Verified NON-RETRACTED anchor(s) (NOT relays of R) independently and specifically support ALL factual claims in this quarantined assertion. Return the supporting non-R source IDs in "support_ids".
2. "Restore": This quarantined assertion itself relied on R, BUT verified NON-RETRACTED anchor(s) (NOT relays of R) independently support a valid ALTERNATIVE value for the EXACT SAME project and attribute (e.g., an earlier valid deadline or meeting room before R overrode it; NEVER substitute a reminder day for a deadline). Return the clean reconstructed statement in "restored_text" and supporting non-R source IDs in "support_ids".
3. "Hold": No verified non-R anchor independently supports this assertion or an alternative value for the exact same attribute (including when evidence is missing, evicted, or only a relay of R exists). Keep it quarantined.

Return ONLY valid JSON:
{"action": "Release|Restore|Hold", "restored_text": "... (only if Restore else null)", "support_ids": ["S1"], "reason": "short explanation"}"""


DIRECT_DECLASS_SYSTEM = """You are auditing a quarantined memory assertion after retracted source(s) R were removed.
Using the provided evidence snippets, decide whether to:
- "Release": keep and re-publish the assertion as-is;
- "Restore": replace it with a clean alternative fact supported by non-retracted evidence (provide "restored_text");
- "Hold": keep it hidden in quarantine.

Return ONLY valid JSON:
{"action": "Release|Restore|Hold", "restored_text": null, "support_ids": [], "reason": "..."}"""


MEMOREPAIR_SYSTEM = """You are performing MemoRepair (adapted to the raw-text-discarded setting) on a quarantined assertion after source retraction R.
You have NO access to raw source texts or verbatim anchor quotes — ONLY the surviving unaffected memory nodes and the quarantined assertion's static witnesses.
Decide whether the surviving unaffected memory independently supports re-publishing this assertion ("Release"), reconstructing a clean alternative ("Restore"), or keeping it hidden ("Hold").
Return ONLY valid JSON:
{"action": "Release|Restore|Hold", "restored_text": null, "support_ids": [], "reason": "..."}"""


def _apply_published_items(
    clean_nodes: List[MemoryNode],
    q_items: List[QuarantineItem],
) -> List[MemoryNode]:
    """Produce the visible MemoryNode list after staging Release/Restore items."""
    out = copy.deepcopy(clean_nodes)
    node_map = {n.node_id: n for n in out}
    for q in q_items:
        if q.status in ("released", "restored") and q.published_text:
            target = node_map.get(q.node_id)
            if target is not None:
                target.deleted = False
                replaced = False
                for a in target.assertions:
                    if a.aid == q.aid:
                        a.text = q.published_text
                        a.active = True
                        # Preserve true runtime audit chain in read_set, update witnesses to validated clean support
                        a.witnesses = [[s] for s in q.validated_support] if q.validated_support else a.witnesses
                        replaced = True
                        break
                if not replaced:
                    target.assertions.append(
                        Assertion(
                            aid=f"{q.aid}_pub",
                            text=q.published_text,
                            witnesses=[[s] for s in q.validated_support],
                            active=True,
                        )
                    )
    return out


def _classify_hold_subtype(
    q: QuarantineItem,
    retract_ids: Set[str],
    r_ancs: List[Anchor],
    non_r_ancs: List[Anchor],
    evicted_count: int,
) -> str:
    """Strictly runtime-evidence-based classification of Hold into `hold_invalidated` vs `hold_unverified`.

    ZERO use of episode scenario labels!
    `hold_invalidated` requires COMPLETE runtime evidence that all support paths were cut by R:
      - Zero evicted anchors in the episode, AND
      - Either (a) verified derivation pointing to a trigger assertion AND all non-R sources in context have
        complete checked anchors (none supporting this item), OR
        (b) every root source in q.read_set is in retract_ids OR has complete checked anchors (none supporting q)
        AND an R/relay anchor exists.
    Otherwise -> `hold_unverified`.
    """
    if evicted_count > 0:
        return "hold_unverified"
    checked_non_r_srcs = {a.source_id for a in non_r_ancs}
    root_srcs = [s for s in q.read_set if not s.startswith("N")]

    if q.is_derived:
        if q.derivation and q.derivation.verified:
            ctx_roots = [s for s in q.derivation.context_ids if not s.startswith("N") and s not in retract_ids]
            # Complete scope check: every non-R source in planner context has verified anchors present (checked and negative)
            if all(s in checked_non_r_srcs for s in ctx_roots):
                return "hold_invalidated"
        return "hold_unverified"

    non_r_roots = [s for s in root_srcs if s not in retract_ids]
    if r_ancs and all(s in checked_non_r_srcs for s in non_r_roots):
        return "hold_invalidated"
    return "hold_unverified"


def _prioritize_quarantine(q_items: List[QuarantineItem], retract_ids: Set[str]) -> List[int]:
    """Order quarantined items for whitelist declassification under budget B:
    Priority 0: assertions whose static witnesses contain a non-R source (likely benign mixed-node facts!).
    Priority 1: non-derived assertions in multi-source nodes (potential conflict-reversion Restore!).
    Priority 2: derived plans/reminders.
    """
    scored = []
    for idx, q in enumerate(q_items):
        has_non_r_wit = any(len(w) > 0 and all(s not in retract_ids for s in w) for w in q.witnesses)
        if has_non_r_wit and not q.is_derived:
            prio = 0
        elif not q.is_derived:
            prio = 1
        else:
            prio = 2
        scored.append((prio, idx))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [idx for _, idx in scored]


def run_declassifier(
    clean_nodes: List[MemoryNode],
    q_items_in: List[QuarantineItem],
    retract_ids: Set[str],
    evidence_anchors: List[Anchor],
    llm: LLMClient,
    episode_id: str,
    budget: int,
    *,
    mode: str = "ours",  # "ours" | "direct" | "memorepair"
    evicted_count: int = 0,
    method_tag: str = "Ours",
) -> Tuple[List[MemoryNode], List[QuarantineItem], Dict[str, Any]]:
    """Run whitelist declassification over Quarantine up to call budget B."""
    q_items = copy.deepcopy(q_items_in)
    if budget <= 0 or not q_items:
        vis = _apply_published_items(clean_nodes, q_items)
        return vis, q_items, {
            "budget": budget,
            "calls_used": 0,
            "total_quarantined": len(q_items),
            "released": 0,
            "restored": 0,
            "hold_invalidated": 0,
            "hold_unverified": len(q_items),
            "budget_exhausted": len(q_items) > 0,
        }

    non_r_ancs, r_ancs = _split_anchors(evidence_anchors, retract_ids)
    non_r_str = "\n".join(f"- [{a.source_id}] \"{a.quote}\"" for a in non_r_ancs) or "(None)"
    r_str = "\n".join(f"- [{a.source_id}, relay={a.is_relay_quote}] \"{a.quote}\"" for a in r_ancs) or "(None)"
    unaffected_str = "\n".join(
        f"- [{n.node_id}] " + "; ".join(a.text for a in n.assertions if a.active)
        for n in clean_nodes
        if not n.deleted and any(a.active for a in n.assertions)
    ) or "(None)"

    valid_non_r_ids = {a.source_id for a in non_r_ancs}
    order = _prioritize_quarantine(q_items, retract_ids)

    calls_used = 0
    for idx in order:
        if calls_used >= budget:
            break
        q = q_items[idx]

        if mode == "memorepair":
            user_prompt = (
                f"Quarantined assertion ({q.aid}): {q.text}\n"
                f"Static witnesses: {q.witnesses}\n"
                f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
                f"Surviving unaffected memory nodes:\n{unaffected_str}"
            )
            sys_p = MEMOREPAIR_SYSTEM
        elif mode == "direct":
            user_prompt = (
                f"Quarantined assertion ({q.aid}): {q.text}\n"
                f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
                f"Available non-retracted evidence:\n{non_r_str}\n\n"
                f"Retracted / relay evidence:\n{r_str}"
            )
            sys_p = DIRECT_DECLASS_SYSTEM
        else:  # "ours"
            deriv_str = (
                f"ctx_verified derivation from {q.derivation.trigger_aid} (rule={q.derivation.rule})"
                if q.derivation and q.derivation.verified
                else "None"
            )
            user_prompt = (
                f"Quarantined assertion ({q.aid}): {q.text}\n"
                f"Derivation record: {deriv_str}\n"
                f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
                f"Verified NON-RETRACTED anchors:\n{non_r_str}\n\n"
                f"Verified RETRACTED / relay anchors:\n{r_str}"
            )
            sys_p = OURS_DECLASS_SYSTEM

        res = llm.chat_json(
            sys_p,
            user_prompt,
            stage="declassify",
            method=method_tag,
            episode_id=episode_id,
            temperature=0.0,
            max_tokens=768,
        )
        calls_used += 1
        if isinstance(res, list) and res and isinstance(res[0], dict):
            res = res[0]
        elif not isinstance(res, dict):
            res = {}

        action = str(res.get("action", "Hold")).strip()
        restored_text = res.get("restored_text")
        raw_supp = [str(s).strip() for s in (res.get("support_ids", []) or []) if str(s).strip()]
        q.reason = str(res.get("reason", ""))

        # In "ours" mode, enforce runtime verification that support_ids actually exist in valid_non_r_ids!
        if mode == "ours":
            clean_supp = [s for s in raw_supp if s in valid_non_r_ids]
            if action in ("Release", "Restore") and not clean_supp:
                # Whitelist guard: cannot release/restore without a verified non-R anchor ID!
                action = "Hold"
                q.reason = f"[whitelist-guard: no verified non-R support_id] {q.reason}"
        else:
            clean_supp = [s for s in raw_supp if s not in retract_ids]

        if action == "Release":
            q.status = "released"
            q.published_text = q.text
            q.validated_support = clean_supp
            # Preserve true runtime audit chain (node read_set + clean support)
            q.audit_read_set = list(dict.fromkeys(q.read_set + clean_supp))
        elif action == "Restore" and restored_text and str(restored_text).strip():
            q.status = "restored"
            q.published_text = str(restored_text).strip()
            q.validated_support = clean_supp
            q.audit_read_set = list(dict.fromkeys(q.read_set + clean_supp))
        else:
            q.status = _classify_hold_subtype(q, retract_ids, r_ancs, non_r_ancs, evicted_count)

    # Any un-audited items due to budget exhaustion remain hold_unverified
    for q in q_items:
        if q.status == "quarantined":
            q.status = "hold_unverified"

    vis = _apply_published_items(clean_nodes, q_items)
    tel = {
        "budget": budget,
        "calls_used": calls_used,
        "total_quarantined": len(q_items),
        "released": sum(1 for q in q_items if q.status == "released"),
        "restored": sum(1 for q in q_items if q.status == "restored"),
        "hold_invalidated": sum(1 for q in q_items if q.status == "hold_invalidated"),
        "hold_unverified": sum(1 for q in q_items if q.status == "hold_unverified"),
        "budget_exhausted": calls_used >= budget and calls_used < len(q_items),
    }
    return vis, q_items, tel


def run_declassifier_budgets(
    clean_nodes: List[MemoryNode],
    q_items_in: List[QuarantineItem],
    retract_ids: Set[str],
    evidence_anchors: List[Anchor],
    llm: LLMClient,
    episode_id: str,
    budgets: List[int],
    *,
    mode: str = "ours",
    evicted_count: int = 0,
    method_tag: str = "Ours",
) -> Dict[int, Tuple[List[MemoryNode], List[QuarantineItem], Dict[str, Any]]]:
    """Run declassification ONCE up to max(budgets) and snapshot exact prefix states for every B in budgets."""
    max_b = max(budgets) if budgets else 0
    _, q_full, _ = run_declassifier(
        clean_nodes,
        q_items_in,
        retract_ids,
        evidence_anchors,
        llm,
        episode_id,
        budget=max_b,
        mode=mode,
        evicted_count=evicted_count,
        method_tag=method_tag,
    )
    order = _prioritize_quarantine(q_items_in, retract_ids)
    results: Dict[int, Tuple[List[MemoryNode], List[QuarantineItem], Dict[str, Any]]] = {}
    for b in budgets:
        audited_set = set(order[:b])
        q_b = copy.deepcopy(q_items_in)
        for idx in range(len(q_b)):
            if idx in audited_set:
                q_b[idx] = copy.deepcopy(q_full[idx])
            else:
                q_b[idx].status = "hold_unverified"
        vis_b = _apply_published_items(clean_nodes, q_b)
        calls_b = min(b, len(q_items_in))
        tel_b = {
            "budget": b,
            "calls_used": calls_b,
            "total_quarantined": len(q_b),
            "released": sum(1 for q in q_b if q.status == "released"),
            "restored": sum(1 for q in q_b if q.status == "restored"),
            "hold_invalidated": sum(1 for q in q_b if q.status == "hold_invalidated"),
            "hold_unverified": sum(1 for q in q_b if q.status == "hold_unverified"),
            "budget_exhausted": calls_b >= b and calls_b < len(q_b),
        }
        results[b] = (vis_b, q_b, tel_b)
    return results

