"""Finalized v3 Post-Compression Memory Revocation & Repair Engine."""
from retract_v3.engine import (
    PRINCIPAL_POLICY,
    ActionSpec,
    AndCond,
    AtomCond,
    AuthorizedRule,
    CoWEntry,
    CondNode,
    NotCond,
    OrCond,
    OutOfBandAnchor,
    RetractV3Engine,
    SlotRecord,
    SlowProseEntry,
    conjoin_dnf,
    disjoin_dnf,
    eval_dnf,
)
