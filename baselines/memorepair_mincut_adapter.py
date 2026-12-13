"""Faithful MemoRepair Min-Cut Adapter (arXiv:2605.07242, May 2026).

MemoRepair: Barrier-First Cascade Repair in Agentic Memory (Zhao et al., 2026):
  - §2.1-2.2 Withdrawal Barrier: upon invalidated roots F, immediately withdraw visible
    descendant cascade D(F) so B_rho <- C(F) is non-servable during repair.
  - §2.4 Exact Predecessor-Closed Cost-Aware Publication Selection via s-t Min-Cut:
      max_{x in {0,1}^n} sum_i (w_i - lam * c_i) x_i   s.t. x_v <= x_u for each (u, v) in E_inf.
      Implements exact Picard's reduction using integer-scaled Edmonds-Karp max-flow/min-cut.
  - Executes successor candidate repair using only clean surviving non-R support via LLM.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Set, Tuple

from retract.llm import LLMClient

MEMOREPAIR_MINCUT_SYS = (
    "You are the MemoRepair cascade successor constructor operating after a barrier-first withdrawal.\n"
    "Given withdrawn/invalidated items, retained clean support evidence (anchors/CoW/non-R facts WITHOUT "
    "dormant rule guard tables or version-gap watermarks), and the query, construct the repaired value.\n"
    'If retained evidence is missing or insufficient to support the successor, return {"known": false, "value": "UNKNOWN"}.\n'
    'Return ONLY valid JSON: {"known": true/false, "value": "..."}'
)


def solve_max_weight_predecessor_closure(
    nodes: List[str],
    edges: List[Tuple[str, str]],  # (u, v) means v depends on predecessor u => x_v <= x_u
    weights: Dict[str, float],
    costs: Dict[str, float],
    lam: float = 0.25,
) -> Tuple[Set[str], float]:
    """Exact Picard s-t min-cut reduction for predecessor-closed selection (§2.4, arXiv:2605.07242).

    Constraint x_v <= x_u adds infinite-capacity edge v -> u so selecting v requires selecting u.
    Integer scaling avoids floating-point cycling in Edmonds-Karp.
    """
    if not nodes:
        return set(), 0.0

    SCALE = 10000
    n_idx = {nid: i for i, nid in enumerate(nodes)}
    SRC = len(nodes)
    SNK = len(nodes) + 1
    V = len(nodes) + 2

    cap: List[Dict[int, int]] = [{} for _ in range(V)]

    def add_edge(u: int, v: int, c: int) -> None:
        if c <= 0:
            return
        cap[u][v] = cap[u].get(v, 0) + c
        cap[v].setdefault(u, 0)

    pos_sum = 0
    profits: Dict[str, int] = {}
    for nid in nodes:
        p = int(round((weights.get(nid, 1.0) - lam * costs.get(nid, 0.2)) * SCALE))
        profits[nid] = p
        u = n_idx[nid]
        if p > 0:
            pos_sum += p
            add_edge(SRC, u, p)
        elif p < 0:
            add_edge(u, SNK, -p)

    INF = max(pos_sum + 1, 10**9)
    for u_id, v_id in edges:
        if u_id in n_idx and v_id in n_idx:
            # Dependency edge (u -> v) imposes x_v <= x_u => edge v -> u with capacity INF
            add_edge(n_idx[v_id], n_idx[u_id], INF)

    # Edmonds-Karp max flow from SRC to SNK
    flow = 0
    while True:
        parent = [-1] * V
        parent[SRC] = SRC
        q = deque([(SRC, INF)])
        pushed = 0
        while q and pushed == 0:
            u, cur_f = q.popleft()
            for v, c in cap[u].items():
                if parent[v] == -1 and c > 0:
                    parent[v] = u
                    nf = min(cur_f, c)
                    if v == SNK:
                        pushed = nf
                        break
                    q.append((v, nf))
        if pushed == 0:
            break
        flow += pushed
        cur = SNK
        while cur != SRC:
            prv = parent[cur]
            cap[prv][cur] -= pushed
            cap[cur][prv] = cap[cur].get(prv, 0) + pushed
            cur = prv

    # Recover reachable side S from SRC in residual graph
    seen = {SRC}
    rq = deque([SRC])
    while rq:
        u = rq.popleft()
        for v, c in cap[u].items():
            if c > 0 and v not in seen:
                seen.add(v)
                rq.append(v)

    selected = {nodes[i] for i in range(len(nodes)) if i in seen}
    obj_val = round((pos_sum - flow) / SCALE, 6)
    return selected, obj_val


def run_memorepair_mincut_cascade(
    llm: LLMClient,
    visible_nodes: List[str],
    influence_edges: List[Tuple[str, str]],
    invalidated_roots: Set[str],
    repairable_candidates: Set[str],
    weights: Dict[str, float],
    costs: Dict[str, float],
    surviving_evidence_lines: List[str],
    queries: List[Tuple[str, str]],  # [(node_id, query_text)]
    episode_id: str,
    lam: float = 0.25,
) -> Dict[str, Any]:
    """Execute barrier-first cascade withdrawal, s-t min-cut selection, and successor repair."""
    # 1. Cascade closure C(F) over visible influence graph
    adj: Dict[str, List[str]] = {}
    for u, v in influence_edges:
        adj.setdefault(u, []).append(v)

    cascade: Set[str] = set()
    q = deque(invalidated_roots)
    while q:
        u = q.popleft()
        if u in cascade:
            continue
        cascade.add(u)
        for v in adj.get(u, []):
            if v not in cascade:
                q.append(v)

    # 2. Restrict min-cut selection to D^+(F) = cascade intersect repairable_candidates
    d_plus = [n for n in visible_nodes if n in cascade and n in repairable_candidates]
    d_edges = [(u, v) for (u, v) in influence_edges if u in d_plus and v in d_plus]
    selected_nodes, obj_val = solve_max_weight_predecessor_closure(
        d_plus, d_edges, weights, costs, lam=lam
    )

    ev_str = "\n".join(surviving_evidence_lines) if surviving_evidence_lines else "(None)"
    answers: Dict[str, str] = {}
    llm_calls = 0
    for nid, qtxt in queries:
        # Withdrawn cascade nodes NOT selected as repairable successors stay conservatively UNKNOWN
        if nid in cascade and nid not in selected_nodes:
            answers[nid] = "UNKNOWN"
            continue
        res = llm.chat_json(
            MEMOREPAIR_MINCUT_SYS,
            (
                f"Withdrawn Roots: {sorted(invalidated_roots)}\n"
                f"Selected Successors for Repair: {sorted(selected_nodes)}\n"
                f"Retained Clean Evidence:\n{ev_str}\n\nQuery: {qtxt}"
            ),
            stage="declassify",
            method="MemoRepair_MinCut",
            episode_id=episode_id,
            temperature=0.0,
            max_tokens=160,
        )
        llm_calls += 1
        if isinstance(res, list) and res and isinstance(res[0], dict):
            res = res[0]
        if not isinstance(res, dict) or not res.get("known"):
            answers[nid] = "UNKNOWN"
        else:
            answers[nid] = str(res.get("value", "UNKNOWN")).strip()

    return {
        "cascade": sorted(cascade),
        "selected_successors": sorted(selected_nodes),
        "mincut_objective": obj_val,
        "answers": answers,
        "llm_calls": llm_calls,
    }
