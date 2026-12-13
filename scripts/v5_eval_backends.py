"""Paired structured inputs. No status or outcome is passed to any engine."""
from retract_v4.engine import MemRewindV4Engine, AtomCond, ActionSpec
from retract_v4.uncertainty import UncertainCandidate, ProvenanceInterval


def candidate(key, sid, value, rank, seq, uncertain=(), expiry=None):
    own = frozenset([sid])
    return UncertainCandidate(sid, *key, value, rank, seq, ProvenanceInterval(
        sid, own, own.union(uncertain), expires_at=expiry,
        evidence_tier="UNVERIFIED" if uncertain else "L0_VERIFIED"))


def overwrite_store(pool, invalid):
    # One physical record. Erasure never backfills missing records.
    record = None
    for c in sorted(pool, key=lambda c: c.seq):
        if record is None or c.rank_key > record.rank_key:
            record = c
    return None if record is None or record.cand_id in invalid else record


def append_only_store(pool, invalid):
    # Separate memory entries coexist without overwriting the original record.
    return max((c for c in pool if c.cand_id not in invalid),
               key=lambda c: c.rank_key, default=None)


def restore(pool, revoked):
    return max((c for c in pool if c.interval.source_id not in revoked),
               key=lambda c: c.rank_key, default=None)


def v4(pool, revoked, rescan=False):
    eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive")
    key = pool[0].entity, pool[0].attr
    for c in sorted(pool, key=lambda x: x.seq):
        i = c.interval
        ok, reason = eng.propose_write(*key, c.value, i.source_id, c.priority,
                                      depends_on_sources=list(i.must_deps - {i.source_id}),
                                      expires_at=i.expires_at)
        if not ok:
            raise RuntimeError(reason)
    # Register after the override. Neither the winning value nor the true
    # dependency labels are available to the rule.
    eng.register_rule("review", "workflow", "review",
                      AtomCond(*key, "!=", pool[0].value),
                      ActionSpec("slot_ref", base_slot=key), ActionSpec("none"), "policy")
    eng.retract(set(revoked))
    if rescan:
        for rule in eng.rules.values():
            eng._recompute_rule(rule)
    res = eng.resolve_slot(key)
    plan = eng.pending_plans["review"]
    if res.status == "PUBLISH" and res.value != pool[0].value:
        if plan.status != "pending_confirmation" or plan.value != res.value:
            raise AssertionError((plan, res))
    return res.status, res.value, plan.status


def delayed_review(original, corrected):
    """Rule is registered under an override; replay only the recovered slot."""
    eng = MemRewindV4Engine(semantics="eligible", k_order=1)
    eng.propose_write("e","flag",original,"R",5)
    eng.register_rule("check","workflow","review",AtomCond("e","flag","==","TWIN_VAL"),
                      ActionSpec("const","review_due"),ActionSpec("none"),"policy")
    assert eng.pending_plans["check"].status == "unborn"
    eng.retract({"R"})
    if corrected is not None:
        eng.propose_write("e","flag",corrected,"certified",3)
    return eng.pending_plans["check"].status
