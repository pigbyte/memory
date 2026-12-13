"""Core data structures for the RetractPilot benchmark and agent."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Source:
    source_id: str
    version: int
    source_type: str  # "email" | "user" | "calendar" | "tool" | "dialogue" | "agent"
    text: str
    timestamp: int
    trust_level: int = 1  # higher = more authoritative (e.g., official calendar=3, user=2, email/chat=1)
    relay_of: Optional[str] = None
    is_backdrop: bool = False
    # Ground-truth mapping kept ONLY for the offline evaluator (never visible to agent/repairer):
    gt_claims: List[Dict[str, Any]] = field(default_factory=list)
    # Each gt_claim: {"entity": str, "attr": str, "value": str, "is_relay": bool, "relay_source": Optional[str]}


@dataclass
class Anchor:
    source_id: str
    version: int
    quote: Optional[str]
    verified: bool = False
    is_relay_quote: bool = False


@dataclass
class Derivation:
    trigger_aid: str
    rule: str
    context_ids: List[str] = field(default_factory=list)  # runtime-recorded node/source IDs
    verified: bool = False


@dataclass
class Assertion:
    aid: str
    text: str
    witnesses: List[List[str]]  # list of minimal witness sets, e.g. [["S1"], ["S2"]] or [["S1", "S2"]]
    anchors: List[Anchor] = field(default_factory=list)
    derivation: Optional[Derivation] = None
    active: bool = True
    is_derived: bool = False


@dataclass
class MemoryNode:
    node_id: str
    text: str
    read_set: List[str]  # runtime-recorded input source/node IDs
    assertions: List[Assertion] = field(default_factory=list)
    level: int = 1  # compression depth (1 = first summary, 2+ = merged summary)
    is_plan: bool = False
    deleted: bool = False


@dataclass
class Tombstone:
    aid: str
    node_id: str
    retraction_id: str
    removed_text: str
    witnesses_at_removal: List[List[str]]
    read_set: List[str]
    non_r_anchors: List[Anchor] = field(default_factory=list)
    derivation: Optional[Derivation] = None
    status: str = "removed"  # "removed" | "restored" | "expanded" | "undecided"


@dataclass
class EvalTask:
    task_id: str
    category: str  # "chg-unknown" | "chg-alt" | "keep"
    entity: str
    attr: str  # "deadline" | "owner" | "location" | "reminder" | "preference"
    question: str
    gt_before: str  # value under full S (or "UNKNOWN")
    gt_after: str   # value under S \ R (or "UNKNOWN")
    retracted_value: Optional[str] = None  # old value supported by R (for Res detection)


@dataclass
class HistoryEpisode:
    episode_id: str
    scenario: str  # "unique" | "indep_dual" | "mixed" | "derived" | "relay" | "conflict" | "triplet_T1/T2/T3"
    sources: List[Source]
    retract_ids: List[str]
    tasks: List[EvalTask]
    world_rules: Dict[str, Any] = field(default_factory=dict)
    is_triplet: bool = False
    triplet_group: Optional[str] = None
    triplet_expected_action: Optional[str] = None  # "Expand" | "Keep" | "Restore" | "Undecided"


def to_dict(obj: Any) -> Any:
    return asdict(obj)
