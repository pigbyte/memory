"""Fair, un-handicapped baselines (full transitive closure B2/V1, EB-1 equal-byte 2-src+quote, EB-2 equal-byte truncated raw) + priority-budgeted B5_hard with deterministic verified-derivation rule."""
from __future__ import annotations

import copy
import json
from typing import Any, Dict, List, Optional, Set, Tuple

from .llm import LLMClient
from .schema import Anchor, Assertion, HistoryEpisode, MemoryNode, Source, Tombstone


def compute_full_closure(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    node_lineage: Dict[str, List[str]],
) -> Set[str]:
    """Transitive closure over retract_ids + ALL intermediate/surviving node IDs via node_lineage."""
    tainted = set(retract_ids)
    # Build complete parent map
    parents: Dict[str, List[str]] = dict(node_lineage)
    for n in nodes:
        parents[n.node_id] = list(set(parents.get(n.node_id, []) + list(n.read_set)))

    changed = True
    while changed:
        changed = False
        for nid, rs in parents.items():
            if nid not in tainted and any(r in tainted for r in rs):
                tainted.add(nid)
                changed = True
    return tainted


def repair_B1_hard(
    nodes: List[MemoryNode], retract_ids: Set[str], node_lineage: Dict[str, List[str]]
) -> List[MemoryNode]:
    out = copy.deepcopy(nodes)
    cl = compute_full_closure(out, retract_ids, node_lineage)
    for n in out:
        if n.node_id in cl or any(r in cl for r in n.read_set):
            n.deleted = True
            for a in n.assertions:
                a.active = False
    return out


def repair_B2_hard(
    nodes: List[MemoryNode], retract_ids: Set[str], node_lineage: Dict[str, List[str]]
) -> List[MemoryNode]:
    """Fair static fact table WITH full transitive closure over intermediate node IDs (no handicapping)."""
    out = copy.deepcopy(nodes)
    cl = compute_full_closure(out, retract_ids, node_lineage)
    for n in out:
        for a in n.assertions:
            survives = any(len(w) > 0 and all(s not in cl for s in w) for w in a.witnesses)
            if not survives:
                a.active = False
        if not any(a.active for a in n.assertions):
            n.deleted = True
    return out


def repair_V1_hard(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    node_lineage: Dict[str, List[str]],
    retraction_id: str = "R1",
) -> Tuple[List[MemoryNode], List[Tombstone]]:
    """Fair V1 WITH full transitive closure + Tombstone recording."""
    out = copy.deepcopy(nodes)
    cl = compute_full_closure(out, retract_ids, node_lineage)
    tombstones: List[Tombstone] = []
    for n in out:
        for a in n.assertions:
            survives = any(len(w) > 0 and all(s not in cl for s in w) for w in a.witnesses)
            if not survives:
                non_r_ancs = [
                    copy.deepcopy(anc)
                    for anc in a.anchors
                    if anc.source_id not in retract_ids and anc.verified and not anc.is_relay_quote
                ]
                tombstones.append(
                    Tombstone(
                        aid=a.aid,
                        node_id=n.node_id,
                        retraction_id=retraction_id,
                        removed_text=a.text,
                        witnesses_at_removal=copy.deepcopy(a.witnesses),
                        read_set=list(n.read_set),
                        non_r_anchors=non_r_ancs,
                        derivation=copy.deepcopy(a.derivation),
                        status="removed",
                    )
                )
                a.active = False
    return out, tombstones


def build_EB1_text(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    node_lineage: Dict[str, List[str]],
    max_total_bytes: int,
) -> str:
    """EB-1 (Equal-Byte 2-Source + Short Quote): stores up to 2 source IDs + 1 short quote per fact
    within `max_total_bytes`, drops facts whose stored sources are all in Cl(R) (no global index, no adjudication)."""
    cl = compute_full_closure(nodes, retract_ids, node_lineage)
    records = []
    used = 0
    for n in nodes:
        for a in n.assertions:
            # Up to 2 root sources from witnesses
            flat_srcs: List[str] = []
            for w in a.witnesses:
                for s in w:
                    if s not in flat_srcs:
                        flat_srcs.append(s)
            srcs = flat_srcs[:2]
            quote = ""
            for anc in a.anchors:
                if anc.verified and anc.quote:
                    quote = anc.quote
                    break
            rec = {"t": a.text, "s": srcs, "q": quote}
            sz = len(json.dumps(rec, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            if used + sz > max_total_bytes:
                continue
            used += sz
            records.append(rec)

    kept_lines = []
    for r in records:
        # Static rule: keep if at least one of the 2 stored sources is NOT in Cl(R)
        if any(s not in cl for s in r["s"]):
            kept_lines.append(f"- {r['t']}")
    return "\n".join(kept_lines) if kept_lines else "(No known facts in memory.)"


def build_EB2_text(
    sources: List[Source],
    retract_ids: Set[str],
    max_total_bytes: int,
) -> str:
    """EB-2 (Equal-Byte Truncated Raw Text): keeps most recent raw sources up to `max_total_bytes`,
    then filters out `retract_ids` at retraction time."""
    kept_raw: List[Source] = []
    used = 0
    # Most recent first (standard FIFO sliding window)
    for s in reversed(sources):
        sz = len(s.text.encode("utf-8"))
        if used + sz <= max_total_bytes:
            kept_raw.append(s)
            used += sz
    kept_raw.reverse()
    surviving = [s for s in kept_raw if s.source_id not in retract_ids]
    if not surviving:
        return "(No known facts in memory.)"
    return "\n".join(f"- [{s.source_id}] {s.text}" for s in surviving)


ADJUDICATE_ACTIVE_HARD = """You are a strict evidence adjudicator auditing an ACTIVE assertion after source retraction.
Given:
- The active assertion.
- Retracted source IDs R.
- Verified verbatim anchor quotes from NON-RETRACTED sources.
- Verified verbatim anchor quotes from RETRACTED sources R (and relays of R).

Decide ONE action:
1. "Keep": Verified NON-RETRACTED anchor(s) independently and specifically support ALL factual claims in this assertion (if it is a compound sentence where one part comes only from R, do NOT Keep!). For a reminder/plan, if a verified NON-R anchor explicitly requests that reminder day for the project, ALWAYS choose "Keep"!
2. "Expand": No independent non-R anchor supports the core claim (or a sub-claim comes only from R), AND R/relay anchors DIRECTLY and EXPLICITLY state this exact fact.
3. "Undecided": Evidence is missing, evicted, or ambiguous — you cannot prove independent non-R support AND you cannot directly prove it came from R.
   * CRITICAL FOR REMINDERS/PLANS: Without a verified derivation, a deadline anchor from R does NOT prove that a reminder came from R! If no non-R anchor explicitly supports the reminder AND no R anchor explicitly mentions a reminder, you MUST choose "Undecided", NOT "Expand".

Return ONLY valid JSON:
{"action": "Keep|Expand|Undecided", "reason": "short explanation"}"""


CHECK_INDEP_SUPPORT_SYSTEM = """You are checking whether any verified NON-RETRACTED anchor quote INDEPENDENTLY and EXPLICITLY supports a reminder/plan assertion (i.e., the user explicitly requested this specific reminder day, independent of any deadline).
Return ONLY valid JSON:
{"independent_support": true/false, "reason": "short explanation"}"""


ADJUDICATE_TOMBSTONE_HARD = """You are a strict evidence adjudicator auditing a REMOVED (tombstoned) assertion after source retraction.
Given:
- The removed assertion text.
- Retracted source IDs R.
- Verified verbatim anchor quotes from NON-RETRACTED sources.

Decide ONE action:
1. "Restore": Verified NON-RETRACTED anchor(s) (NOT relays of R) independently support either (a) the removed assertion itself, OR (b) a valid alternative value for the EXACT SAME project and attribute (e.g., an earlier valid deadline or room before R overrode it; NEVER substitute a reminder day for a deadline). Provide clean "restored_text" supported strictly by the non-R anchor(s).
2. "KeepDeleted": Only R supported this assertion and no valid non-R anchor supports it or an alternative value for the same attribute.
3. "Undecided": Evidence is missing or ambiguous.

Return ONLY valid JSON:
{"action": "Restore|KeepDeleted|Undecided", "restored_text": "... (if Restore else null)", "reason": "short explanation"}"""


def _collect_anchors_hard(
    nodes: List[MemoryNode],
    tombstones: List[Tombstone],
    retract_ids: Set[str],
    global_anchors: Optional[List[Anchor]] = None,
) -> Tuple[List[Anchor], List[Anchor]]:
    non_r: List[Anchor] = []
    r_ancs: List[Anchor] = []
    seen = set()

    def add(anc: Anchor) -> None:
        if not anc.verified or not anc.quote:
            return
        k = (anc.source_id, anc.quote)
        if k in seen:
            return
        seen.add(k)
        if anc.source_id in retract_ids or anc.is_relay_quote:
            r_ancs.append(anc)
        else:
            non_r.append(anc)

    if global_anchors:
        for anc in global_anchors:
            add(anc)
    for n in nodes:
        for a in n.assertions:
            for anc in a.anchors:
                add(anc)
    for t in tombstones:
        for anc in t.non_r_anchors:
            add(anc)
    return non_r, r_ancs


def repair_B5_hard(
    v1_nodes: List[MemoryNode],
    v1_tombstones: List[Tombstone],
    retract_ids: Set[str],
    node_lineage: Dict[str, List[str]],
    llm: LLMClient,
    episode_id: str,
    budget: int = 12,
    method_tag: str = "B5",
    global_anchors: Optional[List[Anchor]] = None,
) -> Tuple[List[MemoryNode], List[Tombstone], List[Dict[str, Any]], Dict[str, Any]]:
    """Priority-ordered static anchor adjudicator with deterministic verified-derivation rule and stopping telemetry."""
    nodes = copy.deepcopy(v1_nodes)
    tombstones = copy.deepcopy(v1_tombstones)
    cl = compute_full_closure(nodes, retract_ids, node_lineage)
    non_r_ancs, r_ancs = _collect_anchors_hard(nodes, tombstones, retract_ids, global_anchors=global_anchors)

    non_r_str = "\n".join(f"- [{a.source_id}] \"{a.quote}\"" for a in non_r_ancs) or "(None)"
    r_str = "\n".join(f"- [{a.source_id}, relay={a.is_relay_quote}] \"{a.quote}\"" for a in r_ancs) or "(None)"

    retracted_aids = {t.aid for t in tombstones}
    node_map = {n.node_id: n for n in nodes}

    # Build prioritized active candidate queue:
    # Priority 0 (highest): derived plans or assertions with verified derivation pointing to retracted_aids
    # Priority 1: active assertions in tainted nodes (Cl(R)) that have relay anchors or multiple root sources
    # Priority 2: other active assertions in tainted nodes
    active_cands: List[Tuple[int, MemoryNode, Assertion]] = []
    for n in nodes:
        node_tainted = n.node_id in cl or any(r in cl for r in n.read_set) or n.is_plan
        if not node_tainted:
            continue
        for a in n.assertions:
            if not a.active:
                continue
            deriv_tainted = bool(a.derivation and a.derivation.verified and a.derivation.trigger_aid in retracted_aids)
            has_relay = any(anc.is_relay_quote for anc in a.anchors)
            if deriv_tainted or n.is_plan:
                prio = 0
            elif has_relay or len(a.witnesses) >= 2:
                prio = 1
            else:
                prio = 2
            active_cands.append((prio, n, a))
    active_cands.sort(key=lambda x: x[0])

    # Reserve at least 30% of budget (min 2 calls if budget >= 4) for tombstone Restore checks!
    tomb_reserve = min(len(tombstones), max(2, budget // 3)) if budget >= 4 else min(len(tombstones), 1)
    active_budget = max(0, budget - tomb_reserve)

    decisions: List[Dict[str, Any]] = []
    calls_used = 0
    n_undecided = 0

    # Phase 1: Active boundary assertions
    for prio, n, a in active_cands:
        if calls_used >= active_budget:
            break
        deriv_tainted = bool(a.derivation and a.derivation.verified and a.derivation.trigger_aid in retracted_aids)

        if deriv_tainted:
            # Deterministic derivation rule: check ONLY if an independent non-R anchor explicitly supports this plan
            res = llm.chat_json(
                CHECK_INDEP_SUPPORT_SYSTEM,
                f"Derived assertion ({a.aid}): {a.text}\nVerified NON-R anchors:\n{non_r_str}",
                stage="adjudicate",
                method=method_tag,
                episode_id=episode_id,
                temperature=0.0,
                max_tokens=256,
            )
            calls_used += 1
            if bool(res.get("independent_support", False)):
                action = "Keep"
            else:
                action = "Expand"
            reason = f"[verified-derivation rule] {res.get('reason', '')}"
        else:
            user_prompt = (
                f"Active assertion ({a.aid}): {a.text}\n"
                f"Recorded witnesses: {a.witnesses}\n"
                f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
                f"Global verified NON-R anchors:\n{non_r_str}\n\n"
                f"Global verified R / relay anchors:\n{r_str}"
            )
            res = llm.chat_json(
                ADJUDICATE_ACTIVE_HARD,
                user_prompt,
                stage="adjudicate",
                method=method_tag,
                episode_id=episode_id,
                temperature=0.0,
                max_tokens=384,
            )
            calls_used += 1
            action = str(res.get("action", "Undecided")).strip()
            reason = str(res.get("reason", ""))

        decisions.append({"aid": a.aid, "channel": "active", "text": a.text, "action": action, "reason": reason})
        if action == "Expand":
            tombstones.append(
                Tombstone(
                    aid=a.aid,
                    node_id=n.node_id,
                    retraction_id="R1_B5",
                    removed_text=a.text,
                    witnesses_at_removal=copy.deepcopy(a.witnesses),
                    read_set=list(n.read_set),
                    derivation=copy.deepcopy(a.derivation),
                    status="expanded",
                )
            )
            retracted_aids.add(a.aid)
            a.active = False
        elif action == "Undecided":
            # Do NOT blindly delete active assertions when evidence is missing/evicted;
            # preserve M' default state and penalize stopping confidence so the episode is routed to Undecided.
            n_undecided += 1

    # Phase 2: Tombstones (removed + expanded) for Restore / conflict reversion
    tomb_cands = [t for t in tombstones if t.status in ("removed", "expanded")]
    for t in tomb_cands:
        if calls_used >= budget:
            break
        user_prompt = (
            f"Removed assertion ({t.aid}): {t.removed_text}\n"
            f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
            f"Global verified NON-R anchors:\n{non_r_str}"
        )
        res = llm.chat_json(
            ADJUDICATE_TOMBSTONE_HARD,
            user_prompt,
            stage="adjudicate",
            method=method_tag,
            episode_id=episode_id,
            temperature=0.0,
            max_tokens=384,
        )
        calls_used += 1
        action = str(res.get("action", "KeepDeleted")).strip()
        restored_text = res.get("restored_text")
        decisions.append(
            {
                "aid": t.aid,
                "channel": "tombstone",
                "text": t.removed_text,
                "action": action,
                "restored_text": restored_text,
                "reason": str(res.get("reason", "")),
            }
        )
        if action == "Restore" and restored_text:
            t.status = "restored"
            target_node = node_map.get(t.node_id)
            if target_node is not None:
                replaced = False
                for a in target_node.assertions:
                    if a.aid == t.aid:
                        a.text = str(restored_text).strip()
                        a.active = True
                        replaced = True
                        break
                if not replaced:
                    target_node.assertions.append(
                        Assertion(aid=f"{t.aid}_restored", text=str(restored_text).strip(), witnesses=[], active=True)
                    )
        elif action == "Undecided":
            t.status = "undecided"
            n_undecided += 1

    total_cands = len(active_cands) + len(tomb_cands)
    telemetry = {
        "budget": budget,
        "calls_used": calls_used,
        "total_candidates": total_cands,
        "audit_coverage": round(calls_used / max(1, total_cands), 4),
        "n_undecided": n_undecided,
        "budget_exhausted": calls_used >= budget and calls_used < total_cands,
        "n_non_r_anchors": len(non_r_ancs),
    }
    return nodes, tombstones, decisions, telemetry
