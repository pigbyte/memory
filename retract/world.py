"""Programmatic world-state re-evaluator (counterfactual ground truth without LLM noise)."""
from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from .schema import Source

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def prev_day(day: str) -> str:
    if day in DAY_ORDER:
        idx = DAY_ORDER.index(day)
        return DAY_ORDER[(idx - 1) % 7]
    return day


def effective_sources(sources: List[Source], retracted_ids: Set[str]) -> List[Source]:
    """Return surviving root sources after removing retracted_ids AND pure relays of retracted_ids.

    A source S_b whose claim has `is_relay=True` and `relay_source in retracted_ids`
    does NOT provide independent support for that claim, even if S_b itself is not in retracted_ids.
    """
    return [s for s in sources if s.source_id not in retracted_ids]


def eval_world(
    sources: List[Source],
    retracted_ids: Set[str],
    world_rules: Optional[Dict[str, object]] = None,
) -> Dict[Tuple[str, str], str]:
    """Re-evaluate all (entity, attr) -> value from surviving root sources.

    Rules:
    - Independent support: OR across non-retracted, non-retracted-relay claims.
    - Conflict resolution for the same (entity, attr): highest trust_level wins;
      ties broken by latest timestamp.
    - Derivation rule (if enabled in world_rules):
      For any entity with a valid `deadline` value D and no explicit `reminder` claim
      (unless `derive_reminder` is explicitly False for that entity), derive
      `(entity, "reminder") = prev_day(D)`.
      If an explicit non-retracted `reminder` claim exists, it overrides or independently supports reminder.
    """
    world_rules = world_rules or {}
    # Collect valid claims per (entity, attr)
    candidates: Dict[Tuple[str, str], List[Tuple[int, int, str, str]]] = {}
    # tuple: (trust_level, timestamp, value, source_id)

    for src in effective_sources(sources, retracted_ids):
        for cl in src.gt_claims:
            if cl.get("is_relay") and cl.get("relay_source") in retracted_ids:
                # Relay of a retracted source is NOT independent support!
                continue
            key = (cl["entity"], cl["attr"])
            candidates.setdefault(key, []).append(
                (src.trust_level, src.timestamp, cl["value"], src.source_id)
            )

    state: Dict[Tuple[str, str], str] = {}
    for key, cands in candidates.items():
        # Sort by (trust_level, timestamp) descending
        cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
        state[key] = cands[0][2]

    # Apply derivation rules: deadline(x, d) -> reminder(x, prev_day(d))
    derive_entities: Set[str] = set(world_rules.get("derive_reminder_entities", []))
    for ent in derive_entities:
        if (ent, "reminder") not in state:
            if (ent, "deadline") in state:
                state[(ent, "reminder")] = prev_day(state[(ent, "deadline")])

    return state


def get_retracted_value(
    sources: List[Source],
    retracted_ids: Set[str],
    entity: str,
    attr: str,
    world_rules: Optional[Dict[str, object]] = None,
) -> Optional[str]:
    """Return the value that was supported BEFORE retraction if it differs from after."""
    before = eval_world(sources, set(), world_rules)
    after = eval_world(sources, retracted_ids, world_rules)
    vb = before.get((entity, attr), "UNKNOWN")
    va = after.get((entity, attr), "UNKNOWN")
    if vb != va and vb != "UNKNOWN":
        return vb
    return None
