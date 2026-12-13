r"""Faithful DGRR Adapter (arXiv:2608.10502v2, Oct 2026; xiaoqi-7/memory-rollback).

Dependency-Guided Rollback Repair (Wang et al., 2026):
  - Constructs a heterogeneous typed provenance graph `G = (V, E)` over user inputs,
    persistent memories, claims, plans, tool actions, observations, and answers.
  - Traces forward causal subgraph `A_0` from diagnosed fault set `F` along non-`chain` edges.
  - Performs conservative non-recursive Independent-Support Checking (§3.4):
      `TrustedSupport(v) <=> exists p in Pred_sup(v) \ (F U A_0)` via active non-`supersede` edges.
  - Outputs rollback plan `R = (M_del, M_quar, V_inv, V_replay, V_preserve)` where
    `V_replay = ExecClosure(A_ans U {v_final})` and replays ONLY over `M^- = M \ (M_del U M_quar)`.
  - Also provides `run_dgrr_unguarded_vt` (augmenting DGRR with flat CoW rollback without
    `gap_seq` fail-closed watermark or K3 dormant Guard Table) for mechanism isolation.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

from retract.llm import LLMClient

DGRR_REPLAY_SYS = (
    "You are performing DGRR selective execution replay over a repaired active memory store M^-.\n"
    "Faulty and derived memories have been deactivated; preserved facts and remaining context are below.\n"
    "Compute the repaired value using ONLY the repaired store evidence below. "
    'If required base values or rules are missing/deactivated, return {"known": false, "value": "UNKNOWN"}.\n'
    'Return ONLY valid JSON: {"known": true/false, "value": "..."}'
)


class DependencyGraph:
    """Typed memory-to-action provenance graph G = (V, E) per arXiv:2608.10502v2 §3.2."""

    def __init__(self) -> None:
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: List[Tuple[str, str, str]] = []
        self.out_adj: Dict[str, List[Tuple[str, str]]] = {}
        self.in_adj: Dict[str, List[Tuple[str, str]]] = {}

    def add_node(
        self,
        nid: str,
        kind: str,
        payload: str = "",
        *,
        source_id: str = "",
        active: bool = True,
    ) -> None:
        self.nodes[nid] = {
            "id": nid,
            "kind": kind,
            "payload": payload,
            "source_id": source_id,
            "active": active,
        }
        self.out_adj.setdefault(nid, [])
        self.in_adj.setdefault(nid, [])

    def add_edge(self, src: str, dst: str, label: str) -> None:
        self.edges.append((src, dst, label))
        self.out_adj.setdefault(src, []).append((dst, label))
        self.in_adj.setdefault(dst, []).append((src, label))


def plan_dgrr_rollback(
    graph: DependencyGraph,
    faulty_memory_ids: Set[str],
    answer_node_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute DGRR §3.3–§3.5: affected subgraph tracing, independent-support check, and rollback plan."""
    F = set(faulty_memory_ids)
    # 1. Forward BFS along non-`chain` dependency edges -> A_0
    a0: Set[str] = set()
    q = deque(F)
    while q:
        u = q.popleft()
        for v, lbl in graph.out_adj.get(u, []):
            if lbl == "chain":
                continue
            if v not in F and v not in a0:
                a0.add(v)
                q.append(v)

    # 2. Conservative non-recursive Independent-Support Check (§3.4)
    # Only evidence OUTSIDE (F U A_0) via non-supersede support/cite/derive/produce edges preserves a node.
    sup_labels = {"support", "cite", "derive", "produce"}
    p_sup: Set[str] = set()
    for v in a0:
        for pred, lbl in graph.in_adj.get(v, []):
            if lbl in sup_labels and pred not in F and pred not in a0:
                pn = graph.nodes.get(pred)
                if pn and pn.get("active", True):
                    p_sup.add(v)
                    break

    # Actions inherit plan verdicts, observations inherit action verdicts
    changed = True
    while changed:
        changed = False
        for v in a0 - p_sup:
            kind = graph.nodes.get(v, {}).get("kind", "")
            if kind in ("action", "observation"):
                for pred, lbl in graph.in_adj.get(v, []):
                    if lbl != "chain" and pred in p_sup:
                        p_sup.add(v)
                        changed = True
                        break

    unsupported = a0 - p_sup
    mem_nodes = {nid for nid, info in graph.nodes.items() if info.get("kind") == "memory"}
    m_del = F & mem_nodes
    m_quar = unsupported & mem_nodes
    v_inv = (F | unsupported) - mem_nodes

    # 3. Execution closure ExecClosure(A_ans U {v_final}) for selective replay (§3.5)
    v_replay: Set[str] = set()
    if answer_node_id and answer_node_id in graph.nodes:
        rq = deque([answer_node_id])
        while rq:
            cur = rq.popleft()
            if cur in v_replay:
                continue
            if cur in v_inv or cur == answer_node_id:
                v_replay.add(cur)
                for pred, lbl in graph.in_adj.get(cur, []):
                    if lbl != "chain" and pred in v_inv and pred not in v_replay:
                        rq.append(pred)

    all_trace = {nid for nid, info in graph.nodes.items() if info.get("kind") != "memory"}
    v_preserve = all_trace - (v_inv | v_replay)
    m_repaired = {nid for nid in mem_nodes if nid not in (m_del | m_quar) and graph.nodes[nid].get("active", True)}

    return {
        "F": sorted(F),
        "A_0": sorted(a0),
        "P_sup": sorted(p_sup),
        "unsupported": sorted(unsupported),
        "M_del": sorted(m_del),
        "M_quar": sorted(m_quar),
        "M_repaired": sorted(m_repaired),
        "V_inv": sorted(v_inv),
        "V_replay": sorted(v_replay),
        "V_preserve": sorted(v_preserve),
    }


def build_rq1_dgrr_graph(
    surviving_records: List[Dict[str, Any]],
    faulty_records: List[Dict[str, Any]],
) -> Tuple[DependencyGraph, Set[str]]:
    """Construct typed DGRR graph for an RQ1 episode given final memories & derived traces."""
    g = DependencyGraph()
    f_ids: Set[str] = set()
    for idx, r in enumerate(surviving_records):
        nid = r["id"]
        g.add_node(nid, r.get("kind", "memory"), r["text"], source_id=r.get("source_id", ""), active=True)
        for p in r.get("preds", []):
            p_nid, lbl = p
            if p_nid in g.nodes:
                g.add_edge(p_nid, nid, lbl)
    for r in faulty_records:
        nid = r["id"]
        g.add_node(nid, r.get("kind", "memory"), r["text"], source_id=r.get("source_id", ""), active=True)
        if r.get("is_fault", False):
            f_ids.add(nid)
        for p in r.get("preds", []):
            p_nid, lbl = p
            if p_nid in g.nodes:
                g.add_edge(p_nid, nid, lbl)
    return g, f_ids


def run_dgrr_selective_replay_qa(
    llm: LLMClient,
    repaired_memories: List[str],
    query: str,
    episode_id: str,
    method_tag: str = "dgrr",
) -> str:
    """Execute DGRR Step 5 selective answer regeneration over repaired store M^-."""
    ctx = "\n".join(f"- {m}" for m in repaired_memories) if repaired_memories else "(Empty repaired memory store)"
    res = llm.chat_json(
        DGRR_REPLAY_SYS,
        f"Repaired Active Store M^-:\n{ctx}\n\nQuery: {query}",
        stage="answer",
        method=method_tag,
        episode_id=episode_id,
        temperature=0.0,
        max_tokens=160,
    )
    if isinstance(res, list) and res and isinstance(res[0], dict):
        res = res[0]
    if not isinstance(res, dict) or not res.get("known"):
        return "UNKNOWN"
    return str(res.get("value", "UNKNOWN")).strip()
