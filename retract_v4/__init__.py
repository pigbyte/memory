"""MemRewind v4: Counterfactual Dominance Compression, Shared Boolean DAG / k-Cutsets,
Dual Recovery Semantics (Admitted vs Eligible), and Reversible Delta Fast-Path.
"""

from retract_v4.boolean_dag import (
    BooleanDAG,
    block_frontier,
    choose_adaptive_mode,
    compress_cut_records,
    compress_rep_records,
    compute_k_cutsets,
    compute_k_cutsets_capped,
    eval_dag_k3,
    expand_to_dnf,
    extract_certificate,
    minimize_antichain,
    select_diverse_clauses,
)
from retract_v4.engine import (
    ActionSpec,
    AtomCond,
    AndCond,
    Candidate,
    DeltaOp,
    MemRewindV4Engine,
    NotCond,
    OrCond,
    PendingPlan,
)
from retract_v4.oracle import FullHistoryOracle

__all__ = [
    "BooleanDAG",
    "block_frontier",
    "choose_adaptive_mode",
    "compress_cut_records",
    "compress_rep_records",
    "compute_k_cutsets",
    "compute_k_cutsets_capped",
    "eval_dag_k3",
    "expand_to_dnf",
    "extract_certificate",
    "minimize_antichain",
    "select_diverse_clauses",
    "ActionSpec",
    "AtomCond",
    "AndCond",
    "Candidate",
    "DeltaOp",
    "MemRewindV4Engine",
    "NotCond",
    "OrCond",
    "PendingPlan",
    "FullHistoryOracle",
]
