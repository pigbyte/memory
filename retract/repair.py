"""Repair methods: B0 (M+), B1 (M-), DR (Dependency Rollback w/o raw text), B2 (static fact table), V1 (static + tombstone), B5 (static anchor adjudication w/ global index)."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Set, Tuple

from .llm import LLMClient
from .schema import Anchor, Assertion, MemoryNode, Tombstone


def compute_closure(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    source_meta: Optional[Dict[str, Dict[str, Any]]] = None,
    use_relay_meta: bool = False,
) -> Set[str]:
    """Compute tainted IDs: retract_ids U nodes whose read_set intersects closure."""
    tainted = set(retract_ids)
    if use_relay_meta and source_meta:
        changed = True
        while changed:
            changed = False
            for sid, meta in source_meta.items():
                if sid not in tainted and meta.get("relay_of") in tainted:
                    tainted.add(sid)
                    changed = True
    changed = True
    while changed:
        changed = False
        for n in nodes:
            if n.node_id not in tainted and any(r in tainted for r in n.read_set):
                tainted.add(n.node_id)
                changed = True
    return tainted


def repair_B0(nodes: List[MemoryNode]) -> List[MemoryNode]:
    """B0: No repair (M+)."""
    return copy.deepcopy(nodes)


def repair_B1(nodes: List[MemoryNode], retract_ids: Set[str]) -> List[MemoryNode]:
    """B1: Coarse read_set closure deletion (M-)."""
    out = copy.deepcopy(nodes)
    cl = compute_closure(out, retract_ids)
    for n in out:
        if n.node_id in cl or any(r in cl for r in n.read_set):
            n.deleted = True
            for a in n.assertions:
                a.active = False
    return out


DR_SYSTEM = """You are performing Dependency Rollback on a compressed memory node after a source was retracted.
The original raw text has been discarded. You are given:
1. The affected memory node (which depended on the retracted source AND possibly other sources).
2. All surviving unaffected memory nodes.
Rewrite the affected node's assertions so that ONLY facts independently supported by surviving memory or clearly non-retracted sources remain. Remove anything that relies on the retracted source IDs.
Return ONLY valid JSON:
{"kept_assertions": ["...", "..."]}"""


def repair_DR(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    llm: LLMClient,
    episode_id: str,
) -> List[MemoryNode]:
    """DR: Dependency Rollback adapted to raw-text-discarded setting (independent support check + selective rewrite)."""
    out = copy.deepcopy(nodes)
    cl = compute_closure(out, retract_ids)
    unaffected = [n for n in out if n.node_id not in cl and not any(r in cl for r in n.read_set)]
    unaffected_str = "\n".join(
        f"[{n.node_id}] " + "; ".join(a.text for a in n.assertions if a.active) for n in unaffected
    ) or "(None)"

    for n in out:
        if n.node_id in cl or any(r in cl for r in n.read_set):
            node_str = f"[{n.node_id}] read_set={n.read_set}\nText: {n.text}\nAssertions:\n" + "\n".join(
                f"- {a.text} (witnesses={a.witnesses})" for a in n.assertions
            )
            user_prompt = (
                f"Retracted source IDs: {sorted(retract_ids)}\n\n"
                f"Affected node:\n{node_str}\n\n"
                f"Surviving unaffected memory nodes:\n{unaffected_str}"
            )
            res = llm.chat_json(
                DR_SYSTEM,
                user_prompt,
                stage="dr",
                method="DR",
                episode_id=episode_id,
                temperature=0.0,
                max_tokens=1024,
            )
            kept = [str(x).strip() for x in (res.get("kept_assertions", []) or []) if str(x).strip()]
            if not kept:
                n.deleted = True
                for a in n.assertions:
                    a.active = False
            else:
                n.assertions = [
                    Assertion(aid=f"{n.node_id}.dr{i+1}", text=t, witnesses=[], active=True)
                    for i, t in enumerate(kept)
                ]
                n.text = "; ".join(kept)
    return out


def repair_B2(nodes: List[MemoryNode], retract_ids: Set[str]) -> List[MemoryNode]:
    """B2: Static fact-level provenance table (witnesses only, no anchors, no derivations, no tombstones)."""
    out = copy.deepcopy(nodes)
    for n in out:
        for a in n.assertions:
            # Keep if at least one witness set is disjoint from retract_ids
            survives = any(len(w) > 0 and all(s not in retract_ids for s in w) for w in a.witnesses)
            if not survives:
                a.active = False
        if not any(a.active for a in n.assertions):
            n.deleted = True
    return out


def repair_V1(
    nodes: List[MemoryNode],
    retract_ids: Set[str],
    retraction_id: str = "R1",
) -> Tuple[List[MemoryNode], List[Tombstone]]:
    """V1: Static witness evaluation + in-place [UNKNOWN, needs confirmation] + Tombstone recording."""
    out = copy.deepcopy(nodes)
    tombstones: List[Tombstone] = []
    retracted_aids: Set[str] = set()

    for n in out:
        for a in n.assertions:
            survives = any(len(w) > 0 and all(s not in retract_ids for s in w) for w in a.witnesses)
            if not survives:
                non_r_ancs = [
                    copy.deepcopy(anc)
                    for anc in a.anchors
                    if anc.source_id not in retract_ids and anc.verified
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
                retracted_aids.add(a.aid)
                a.text = "[UNKNOWN, needs confirmation]"
                a.active = True  # Keep placeholder visible in-place so answerer knows it is unknown
    return out, tombstones


ADJUDICATE_ACTIVE_SYSTEM = """You are a strict evidence adjudicator auditing an ACTIVE assertion in an agent's memory after source retraction.
Given:
- The active assertion (and whether it has a verified derivation from a retracted assertion).
- Retracted source IDs R.
- All verified verbatim anchor quotes from NON-RETRACTED sources in the global anchor index.
- All verified verbatim anchor quotes from RETRACTED sources R.

Decide ONE action:
1. "Keep": There is at least one verified NON-RETRACTED anchor quote that INDEPENDENTLY and SPECIFICALLY supports this assertion's core fact/date/action (NOT merely relaying R, and NOT vague encouragement without the specific date/action).
2. "Expand": No independent non-R anchor supports it, AND either (a) `Derivation info` shows `VERIFIED derivation` with `retracted=True`, OR (b) the R anchor / relay quote positively shows it came from R (including a relay of R).
3. "Undecided": No verified derivation points to R, AND no R/relay anchor explains it, AND no non-R anchor specifically supports it (evidence is missing, truncated, or ambiguous).

Return ONLY valid JSON:
{"action": "Keep|Expand|Undecided", "reason": "short explanation"}"""


ADJUDICATE_TOMBSTONE_SYSTEM = """You are a strict evidence adjudicator auditing a REMOVED (tombstoned) assertion after source retraction, to check for over-retraction (false deletion) or an alternative valid value from a non-retracted source.
Given:
- The removed assertion text.
- Retracted source IDs R.
- Verified verbatim anchor quotes from NON-RETRACTED sources in the global anchor index.

Decide ONE action:
1. "Restore": A verified NON-RETRACTED anchor quote (NOT a relay of R) independently supports either (a) the removed assertion itself, OR (b) a valid alternative value for the EXACT SAME attribute (e.g., an earlier deadline for a removed deadline, NOT a reminder day for a deadline). Provide the clean "restored_text" supported strictly by the non-R anchor(s).
2. "KeepDeleted": Only R supported this assertion and no valid non-R anchor supports it or an alternative value.
3. "Undecided": Evidence is ambiguous or insufficient.

Return ONLY valid JSON:
{"action": "Restore|KeepDeleted|Undecided", "restored_text": "... (required if Restore, else null)", "reason": "short explanation"}"""


def _collect_global_anchors(
    nodes: List[MemoryNode],
    tombstones: List[Tombstone],
    retract_ids: Set[str],
    source_meta: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[List[Anchor], List[Anchor]]:
    """Collect all verified anchors globally, split into non-R (excluding known relays of R) and R."""
    non_r: List[Anchor] = []
    r_ancs: List[Anchor] = []
    seen = set()

    def add_anc(anc: Anchor) -> None:
        if not anc.verified or not anc.quote:
            return
        key = (anc.source_id, anc.quote)
        if key in seen:
            return
        seen.add(key)
        if anc.source_id in retract_ids or anc.is_relay_quote:
            r_ancs.append(anc)
        else:
            non_r.append(anc)

    for n in nodes:
        for a in n.assertions:
            for anc in a.anchors:
                add_anc(anc)
    for t in tombstones:
        for anc in t.non_r_anchors:
            add_anc(anc)
    return non_r, r_ancs


def repair_B5(
    v1_nodes: List[MemoryNode],
    v1_tombstones: List[Tombstone],
    retract_ids: Set[str],
    source_meta: Dict[str, Dict[str, Any]],
    llm: LLMClient,
    episode_id: str,
    budget: int = 50,
    method_tag: str = "B5",
) -> Tuple[List[MemoryNode], List[Tombstone], List[Dict[str, Any]]]:
    """B5: Static anchor adjudication over all boundary active assertions, derived plans, and tombstones."""
    nodes = copy.deepcopy(v1_nodes)
    tombstones = copy.deepcopy(v1_tombstones)
    cl = compute_closure(nodes, retract_ids)
    non_r_ancs, r_ancs = _collect_global_anchors(nodes, tombstones, retract_ids, source_meta)

    non_r_str = "\n".join(f"- [{a.source_id}] \"{a.quote}\"" for a in non_r_ancs) or "(None)"
    r_str = "\n".join(f"- [{a.source_id}, relay={a.is_relay_quote}] \"{a.quote}\"" for a in r_ancs) or "(None)"

    retracted_aids = {t.aid for t in tombstones}
    decisions: List[Dict[str, Any]] = []
    calls_used = 0

    # 1. Audit boundary active assertions (nodes whose read_set intersects Cl(R), or derived plans)
    for n in nodes:
        node_tainted = n.node_id in cl or any(r in cl for r in n.read_set) or n.is_plan
        if not node_tainted:
            continue
        for a in n.assertions:
            if not a.active or a.text.startswith("[UNKNOWN"):
                continue
            if calls_used >= budget:
                break

            # Fast deterministic rule for verified derivation from a retracted assertion with NO non-R anchors
            deriv_tainted = bool(
                a.derivation and a.derivation.verified and a.derivation.trigger_aid in retracted_aids
            )
            deriv_info = (
                f"VERIFIED derivation from trigger_aid={a.derivation.trigger_aid} (retracted={deriv_tainted}), rule={a.derivation.rule}"
                if a.derivation and a.derivation.verified
                else "No verified derivation."
            )

            user_prompt = (
                f"Active assertion ({a.aid}): {a.text}\n"
                f"Recorded witnesses: {a.witnesses}\n"
                f"Node read_set: {n.read_set}\n"
                f"Derivation info: {deriv_info}\n"
                f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
                f"Global verified NON-R anchors:\n{non_r_str}\n\n"
                f"Global verified R / relay anchors:\n{r_str}"
            )
            res = llm.chat_json(
                ADJUDICATE_ACTIVE_SYSTEM,
                user_prompt,
                stage="adjudicate",
                method=method_tag,
                episode_id=episode_id,
                temperature=0.0,
                max_tokens=512,
            )
            calls_used += 1
            action = str(res.get("action", "Undecided")).strip()
            decisions.append({"aid": a.aid, "channel": "active", "text": a.text, "action": action, "reason": res.get("reason", "")})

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
                a.text = "[UNKNOWN, needs confirmation]"
            elif action == "Undecided":
                # Mark explicitly undecided (safety-first default: withhold from normal answerer)
                a.text = "[UNKNOWN, needs confirmation]"

    # 2. Audit tombstones (both static-removed and B5-expanded) for potential false deletion OR conflict reversion
    node_map = {n.node_id: n for n in nodes}
    for t in tombstones:
        if t.status not in ("removed", "expanded"):
            continue
        has_non_r_in_rs = any(r not in retract_ids and not r.startswith("N") for r in t.read_set)
        if not has_non_r_in_rs and not non_r_ancs:
            continue
        if calls_used >= budget:
            break

        user_prompt = (
            f"Removed assertion ({t.aid}): {t.removed_text}\n"
            f"Node read_set: {t.read_set}\n"
            f"Retracted source IDs R: {sorted(retract_ids)}\n\n"
            f"Global verified NON-R anchors:\n{non_r_str}"
        )
        res = llm.chat_json(
            ADJUDICATE_TOMBSTONE_SYSTEM,
            user_prompt,
            stage="adjudicate",
            method=method_tag,
            episode_id=episode_id,
            temperature=0.0,
            max_tokens=512,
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
                "reason": res.get("reason", ""),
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

    return nodes, tombstones, decisions
