"""Shared Boolean DAG & Bounded k-Minimal Failure Cutsets for MemRewind v4.

Avoids exponential DNF blowup on nested conjunctions/disjunctions while preserving exact
source-level counterfactual cutsets C_k(F) up to retraction cardinality k, Kleene K3 evaluation,
and Greedy Source-Disjoint Diversity Selection when bounded DNF export is requested.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Set, Tuple


CONST_TRUE_ID = 0
CONST_FALSE_ID = 1


@dataclass(frozen=True)
class DAGNode:
    kind: str  # "true" | "false" | "leaf" | "and" | "or"
    source_id: Optional[str] = None
    children: Tuple[int, ...] = ()

    def to_compact(self) -> Any:
        if self.kind == "true":
            return 1
        if self.kind == "false":
            return 0
        if self.kind == "leaf":
            return self.source_id
        return [self.kind[0], list(self.children)]


def minimize_antichain(sets_iter: Iterable[FrozenSet[str]]) -> FrozenSet[FrozenSet[str]]:
    """Return subset-minimal antichain of frozensets (removing all proper supersets)."""
    ordered = sorted({frozenset(s) for s in sets_iter}, key=lambda s: (len(s), sorted(s)))
    minimal: List[FrozenSet[str]] = []
    for s in ordered:
        if any(m.issubset(s) for m in minimal):
            continue
        minimal.append(s)
    return frozenset(minimal)


class BooleanDAG:
    """Hash-consed positive Boolean formula DAG."""

    def __init__(self) -> None:
        self.nodes: List[DAGNode] = [
            DAGNode(kind="true"),   # 0 == CONST_TRUE_ID
            DAGNode(kind="false"),  # 1 == CONST_FALSE_ID
        ]
        self._intern: Dict[Tuple[Any, ...], int] = {
            ("true",): CONST_TRUE_ID,
            ("false",): CONST_FALSE_ID,
        }
        self._cutset_cache: Dict[Tuple[int, int], FrozenSet[FrozenSet[str]]] = {}
        self._source_cache: Dict[int, FrozenSet[str]] = {
            CONST_TRUE_ID: frozenset(),
            CONST_FALSE_ID: frozenset(),
        }

    def leaf(self, source_id: str) -> int:
        key = ("leaf", source_id)
        nid = self._intern.get(key)
        if nid is not None:
            return nid
        nid = len(self.nodes)
        self.nodes.append(DAGNode(kind="leaf", source_id=source_id))
        self._intern[key] = nid
        self._source_cache[nid] = frozenset({source_id})
        return nid

    def make_and(self, child_ids: Iterable[int]) -> int:
        flat: List[int] = []
        for cid in child_ids:
            if cid == CONST_FALSE_ID:
                return CONST_FALSE_ID
            if cid == CONST_TRUE_ID:
                continue
            nd = self.nodes[cid]
            if nd.kind == "and":
                flat.extend(nd.children)
            else:
                flat.append(cid)
        uniq = tuple(sorted(set(flat)))
        if not uniq:
            return CONST_TRUE_ID
        if len(uniq) == 1:
            return uniq[0]
        key = ("and", uniq)
        nid = self._intern.get(key)
        if nid is not None:
            return nid
        nid = len(self.nodes)
        self.nodes.append(DAGNode(kind="and", children=uniq))
        self._intern[key] = nid
        return nid

    def make_or(self, child_ids: Iterable[int]) -> int:
        flat: List[int] = []
        for cid in child_ids:
            if cid == CONST_TRUE_ID:
                return CONST_TRUE_ID
            if cid == CONST_FALSE_ID:
                continue
            nd = self.nodes[cid]
            if nd.kind == "or":
                flat.extend(nd.children)
            else:
                flat.append(cid)
        uniq = tuple(sorted(set(flat)))
        if not uniq:
            return CONST_FALSE_ID
        if len(uniq) == 1:
            return uniq[0]
        key = ("or", uniq)
        nid = self._intern.get(key)
        if nid is not None:
            return nid
        nid = len(self.nodes)
        self.nodes.append(DAGNode(kind="or", children=uniq))
        self._intern[key] = nid
        return nid

    def from_dnf(self, dnf: List[List[str]]) -> int:
        if not dnf:
            return CONST_FALSE_ID
        conj_ids = [self.make_and(self.leaf(s) for s in clause) for clause in dnf if clause]
        return self.make_or(conj_ids) if conj_ids else CONST_FALSE_ID

    def sources_of(self, root_id: int) -> FrozenSet[str]:
        cached = self._source_cache.get(root_id)
        if cached is not None:
            return cached
        nd = self.nodes[root_id]
        if nd.kind == "true" or nd.kind == "false":
            res: FrozenSet[str] = frozenset()
        elif nd.kind == "leaf":
            res = frozenset({nd.source_id}) if nd.source_id is not None else frozenset()
        else:
            acc: Set[str] = set()
            for cid in nd.children:
                acc.update(self.sources_of(cid))
            res = frozenset(acc)
        self._source_cache[root_id] = res
        return res

    def reachable_node_count(self, root_id: int) -> int:
        seen: Set[int] = set()
        stack = [root_id]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(self.nodes[cur].children)
        return len(seen)

    def serialize_nodes(self, root_ids: Optional[Iterable[int]] = None) -> List[Any]:
        if root_ids is None:
            return [nd.to_compact() for nd in self.nodes]
        seen: Set[int] = set()
        stack = list(root_ids)
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(self.nodes[cur].children)
        return [[nid, self.nodes[nid].to_compact()] for nid in sorted(seen)]


def compute_k_cutsets(dag: BooleanDAG, root_id: int, k: int) -> FrozenSet[FrozenSet[str]]:
    """Compute exact bounded k-minimal failure cutsets C_k(F) directly on the full DAG.

    Returns subset-minimal sets C with |C| <= k such that retracting C falsifies F.
    """
    cache_key = (root_id, k)
    cached = dag._cutset_cache.get(cache_key)
    if cached is not None:
        return cached

    nd = dag.nodes[root_id]
    if nd.kind == "true":
        res: FrozenSet[FrozenSet[str]] = frozenset()
    elif nd.kind == "false":
        res = frozenset({frozenset()})
    elif nd.kind == "leaf":
        if k >= 1 and nd.source_id is not None:
            res = frozenset({frozenset({nd.source_id})})
        else:
            res = frozenset()
    elif nd.kind == "and":
        combined: List[FrozenSet[str]] = []
        for cid in nd.children:
            combined.extend(compute_k_cutsets(dag, cid, k))
        res = minimize_antichain(combined)
    elif nd.kind == "or":
        cur: FrozenSet[FrozenSet[str]] = compute_k_cutsets(dag, nd.children[0], k)
        for cid in nd.children[1:]:
            if not cur:
                break
            nxt = compute_k_cutsets(dag, cid, k)
            if not nxt:
                cur = frozenset()
                break
            prod = [a | b for a in cur for b in nxt if len(a) + len(b) - len(a & b) <= k]
            cur = minimize_antichain(prod)
        res = cur
    else:
        raise ValueError(f"Unknown DAG node kind: {nd.kind}")

    dag._cutset_cache[cache_key] = res
    return res


def eval_dag_k3(
    dag: Optional[BooleanDAG],
    root_id: Optional[int],
    r_cum: Set[str],
    truncated_dnf: Optional[Tuple[List[List[str]], bool]] = None,
) -> str:
    """Evaluate support formula under Kleene K3 logic: returns 'T', 'F', or 'U'."""
    if truncated_dnf is not None:
        clauses, was_truncated = truncated_dnf
        for c in clauses:
            if c and all(s not in r_cum for s in c):
                return "T"
        return "U" if was_truncated else "F"

    assert dag is not None and root_id is not None
    memo: Dict[int, str] = {}

    def _rec(nid: int) -> str:
        if nid in memo:
            return memo[nid]
        nd = dag.nodes[nid]
        if nd.kind == "true":
            out = "T"
        elif nd.kind == "false":
            out = "F"
        elif nd.kind == "leaf":
            out = "F" if nd.source_id in r_cum else "T"
        elif nd.kind == "and":
            saw_u = False
            out = "T"
            for cid in nd.children:
                v = _rec(cid)
                if v == "F":
                    out = "F"
                    break
                if v == "U":
                    saw_u = True
            if out != "F" and saw_u:
                out = "U"
        elif nd.kind == "or":
            saw_u = False
            out = "F"
            for cid in nd.children:
                v = _rec(cid)
                if v == "T":
                    out = "T"
                    break
                if v == "U":
                    saw_u = True
            if out != "T" and saw_u:
                out = "U"
        else:
            raise ValueError(f"Unknown DAG node kind: {nd.kind}")
        memo[nid] = out
        return out

    return _rec(root_id)


def expand_to_dnf(
    dag: BooleanDAG,
    root_id: int,
    max_clauses: Optional[int] = None,
    hard_limit: int = 4096,
) -> Tuple[List[List[str]], bool]:
    """Expand a DAG node to prime-minimized DNF clauses. Returns (clauses, was_truncated)."""
    memo: Dict[int, Tuple[List[FrozenSet[str]], bool]] = {}

    def _minimize(lst: List[FrozenSet[str]]) -> List[FrozenSet[str]]:
        ordered = sorted(set(lst), key=lambda s: (len(s), sorted(s)))
        out: List[FrozenSet[str]] = []
        for s in ordered:
            if any(m.issubset(s) for m in out):
                continue
            out.append(s)
        return out

    def _rec(nid: int) -> Tuple[List[FrozenSet[str]], bool]:
        if nid in memo:
            return memo[nid]
        nd = dag.nodes[nid]
        if nd.kind == "true":
            res = ([frozenset()], False)
        elif nd.kind == "false":
            res = ([], False)
        elif nd.kind == "leaf":
            assert nd.source_id is not None
            res = ([frozenset({nd.source_id})], False)
        elif nd.kind == "or":
            acc: List[FrozenSet[str]] = []
            trunc = False
            for cid in nd.children:
                sub, sub_t = _rec(cid)
                acc.extend(sub)
                trunc = trunc or sub_t
            acc = _minimize(acc)
            if max_clauses is not None and len(acc) > hard_limit:
                acc = acc[:hard_limit]
                trunc = True
            res = (acc, trunc)
        elif nd.kind == "and":
            cur, trunc = _rec(nd.children[0])
            for cid in nd.children[1:]:
                nxt, nxt_t = _rec(cid)
                trunc = trunc or nxt_t
                raw: List[FrozenSet[str]] = []
                limit_cap = hard_limit if max_clauses is not None else 65536
                for a in cur:
                    for b in nxt:
                        raw.append(a | b)
                        if len(raw) >= limit_cap * 4:
                            trunc = True
                            break
                    if len(raw) >= limit_cap * 4:
                        break
                cur = _minimize(raw)
                if len(cur) > limit_cap:
                    cur = cur[:limit_cap]
                    trunc = True
            res = (cur, trunc)
        else:
            raise ValueError(f"Unknown DAG node kind: {nd.kind}")
        memo[nid] = res
        return res

    sets_list, trunc = _rec(root_id)
    clauses = [sorted(s) for s in sets_list]
    if max_clauses is not None and len(clauses) > max_clauses:
        return clauses[:max_clauses], True
    return clauses, trunc


def select_diverse_clauses(
    clauses: List[List[str]],
    m_max: int,
) -> Tuple[List[List[str]], bool]:
    """Greedy Source-Disjoint Diversity Selection over DNF clauses.

    When flat DNF storage must cap at `m_max` clauses, sequentially picks the clause
    with minimal overlap with already-covered sources (tie-breaking by shorter length
    then lexicographic order) to minimize single/low-order Hold probability.
    """
    unique_sorted = sorted({tuple(sorted(set(c))) for c in clauses if c}, key=lambda x: (len(x), x))
    if len(unique_sorted) <= m_max:
        return [list(c) for c in unique_sorted], False

    remaining = [set(c) for c in unique_sorted]
    selected: List[List[str]] = []
    covered: Set[str] = set()

    while len(selected) < m_max and remaining:
        best_idx = 0
        best_key: Optional[Tuple[int, int, Tuple[str, ...]]] = None
        for idx, cs in enumerate(remaining):
            overlap = len(cs & covered)
            key = (overlap, len(cs), tuple(sorted(cs)))
            if best_key is None or key < best_key:
                best_key = key
                best_idx = idx
        chosen = remaining.pop(best_idx)
        selected.append(sorted(chosen))
        covered.update(chosen)

    return selected, True


def extract_certificate(
    dag: BooleanDAG,
    node_id: int,
    revoked: FrozenSet[str],
    memo: Optional[Dict[int, Optional[FrozenSet[str]]]] = None,
) -> Optional[FrozenSet[str]]:
    """Extract one surviving minimal sufficient support set A disjoint from `revoked` without DNF expansion."""
    if memo is None:
        memo = {}
    if node_id in memo:
        return memo[node_id]

    nd = dag.nodes[node_id]
    res: Optional[FrozenSet[str]]
    if nd.kind == "true":
        res = frozenset()
    elif nd.kind == "false":
        res = None
    elif nd.kind == "leaf":
        assert nd.source_id is not None
        res = None if nd.source_id in revoked else frozenset({nd.source_id})
    elif nd.kind == "or":
        res = None
        for cid in nd.children:
            sub = extract_certificate(dag, cid, revoked, memo)
            if sub is not None:
                res = sub
                break
    elif nd.kind == "and":
        acc: Set[str] = set()
        ok = True
        for cid in nd.children:
            sub = extract_certificate(dag, cid, revoked, memo)
            if sub is None:
                ok = False
                break
            acc.update(sub)
        res = frozenset(acc) if ok else None
    else:
        raise ValueError(f"Unknown DAG node kind: {nd.kind}")

    memo[node_id] = res
    return res


def block_frontier(
    frontier: Tuple[FrozenSet[str], ...],
    cert: FrozenSet[str],
    k: int,
) -> Tuple[FrozenSet[str], ...]:
    """Advance minimal revocation frontier hitting every selected sufficient support certificate."""
    if not cert:
        return ()
    expanded: List[FrozenSet[str]] = []
    for r in frontier:
        if not r.isdisjoint(cert):
            expanded.append(r)
        elif len(r) < k:
            expanded.extend(r | {s} for s in cert)
    return tuple(sorted(minimize_antichain(expanded), key=lambda x: (len(x), sorted(x))))


def compress_rep_records(
    dag: BooleanDAG,
    ranked_items: List[Tuple[Tuple[int, int], int]],
    k: int,
    max_records: Optional[int] = None,
) -> Tuple[List[Tuple[Tuple[int, int], FrozenSet[str]]], bool]:
    """Skew-Bollobás representative sufficient-support compression matching `MemRewind_multisource.compress_rep`.

    Returns (kept_records, was_truncated_or_exceeded), where each entry is `(rank, sufficient_support_set)`.
    """
    frontier: Tuple[FrozenSet[str], ...] = (frozenset(),)
    kept: List[Tuple[Tuple[int, int], FrozenSet[str]]] = []
    exceeded = False
    for rank, root_id in sorted(ranked_items, key=lambda x: x[0], reverse=True):
        while frontier:
            if max_records is not None and len(kept) >= max_records:
                exceeded = True
                break
            chosen: Optional[FrozenSet[str]] = None
            for r in frontier:
                w = extract_certificate(dag, root_id, r)
                if w is not None:
                    chosen = w
                    break
            if chosen is None:
                break
            kept.append((rank, chosen))
            frontier = block_frontier(frontier, chosen, k)
        if not frontier or exceeded:
            break
    return kept, exceeded


def compute_k_cutsets_capped(
    dag: BooleanDAG,
    root_id: int,
    k: int,
    cut_limit: int,
) -> Tuple[FrozenSet[FrozenSet[str]], bool]:
    """Compute bounded k-minimal failure cutsets with early overflow detection."""
    nd = dag.nodes[root_id]
    if nd.kind == "true":
        return frozenset(), False
    if nd.kind == "false":
        return frozenset({frozenset()}), False
    if nd.kind == "leaf":
        if k >= 1 and nd.source_id is not None:
            return frozenset({frozenset({nd.source_id})}), False
        return frozenset(), False
    if nd.kind == "and":
        combined: List[FrozenSet[str]] = []
        for cid in nd.children:
            sub, ov = compute_k_cutsets_capped(dag, cid, k, cut_limit)
            if ov:
                return frozenset(), True
            combined.extend(sub)
        ans = minimize_antichain(combined)
        return (frozenset(), True) if len(ans) > cut_limit else (ans, False)
    if nd.kind == "or":
        cur, ov = compute_k_cutsets_capped(dag, nd.children[0], k, cut_limit)
        if ov:
            return frozenset(), True
        for cid in nd.children[1:]:
            if not cur:
                break
            nxt, ov2 = compute_k_cutsets_capped(dag, cid, k, cut_limit)
            if ov2:
                return frozenset(), True
            if not nxt:
                cur = frozenset()
                break
            prod: List[FrozenSet[str]] = []
            for a in cur:
                for b in nxt:
                    if len(a) + len(b) - len(a & b) <= k:
                        prod.append(a | b)
                        if len(prod) > cut_limit * 8:
                            return frozenset(), True
            cur = minimize_antichain(prod)
            if len(cur) > cut_limit:
                return frozenset(), True
        return cur, False
    raise ValueError(f"Unknown DAG node kind: {nd.kind}")


def compress_cut_records(
    dag: BooleanDAG,
    ranked_items: List[Tuple[Tuple[int, int], int]],
    k: int,
    cut_limit: Optional[int] = None,
) -> Tuple[List[Tuple[Tuple[int, int], FrozenSet[FrozenSet[str]]]], bool]:
    """Bounded k-minimal failure-cutset compression (`MemRewind_multisource.compress_cut`)."""
    uncovered: FrozenSet[FrozenSet[str]] = frozenset({frozenset()})
    kept: List[Tuple[Tuple[int, int], FrozenSet[FrozenSet[str]]]] = []
    overflow = False
    for rank, root_id in sorted(ranked_items, key=lambda x: x[0], reverse=True):
        if not uncovered:
            break
        if cut_limit is None:
            fam = compute_k_cutsets(dag, root_id, k)
        else:
            fam, ov = compute_k_cutsets_capped(dag, root_id, k, cut_limit)
            if ov:
                overflow = True
                break
        if any(not any(c <= r for c in fam) for r in uncovered):
            kept.append((rank, fam))
            nxt_raw: List[FrozenSet[str]] = []
            for r in uncovered:
                for c in fam:
                    u = r | c
                    if len(u) <= k:
                        nxt_raw.append(u)
            uncovered = minimize_antichain(nxt_raw)
    return kept, overflow


def choose_adaptive_mode(
    dag: BooleanDAG,
    ranked_items: List[Tuple[Tuple[int, int], int]],
    k: int,
    cut_limit: int = 64,
    rep_limit: int = 64,
    cand_base_bytes: Optional[Dict[Tuple[int, int], int]] = None,
    slot_key_len: int = 12,
    extra_carried_cut_sources: Optional[Set[str]] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Select minimum-footprint representation among `'cut'`, `'rep'`, and `'dag'` for a slot."""
    import json

    cut_recs, cut_ov = compress_cut_records(dag, ranked_items, k, cut_limit=cut_limit)
    rep_recs, rep_ov = compress_rep_records(dag, ranked_items, k, max_records=rep_limit)

    rep_kept_ranks = {rk for rk, _ in rep_recs}
    cut_kept_ranks = {rk for rk, _ in cut_recs}
    if not rep_ov:
        dag_kept_ranks = rep_kept_ranks
    elif not cut_ov:
        dag_kept_ranks = cut_kept_ranks
    else:
        dag_kept_ranks = {rk for rk, _ in ranked_items}

    def _cand_bytes_for(kept_rks: Set[Tuple[int, int]], is_dag: bool, items: List[Tuple[Tuple[int, int], int]]) -> int:
        if cand_base_bytes is not None:
            if is_dag:
                return sum(cand_base_bytes.get(rk, 42) + len(str(rid)) for rk, rid in items if rk in kept_rks)
            return sum(cand_base_bytes.get(rk, 42) + 4 for rk, _ in items if rk in kept_rks)
        return len(kept_rks) * (44 if is_dag else 46)

    dag_items = [(rk, rid) for rk, rid in ranked_items if rk in dag_kept_ranks]
    roots = [rid for _, rid in dag_items]
    dag_payload = dag.serialize_nodes(roots) if roots else []
    dag_support_bytes = len(json.dumps(dag_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    dag_cand_bytes = _cand_bytes_for(dag_kept_ranks, True, dag_items)
    dag_extra_bytes = (
        len(json.dumps(sorted(extra_carried_cut_sources), separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        + slot_key_len + 4
    ) if extra_carried_cut_sources else 0
    dag_bytes = dag_support_bytes + dag_cand_bytes + dag_extra_bytes

    cut_cnt = sum(len(f) for _, f in cut_recs) if not cut_ov else -1
    cut_extra_bytes = 0
    if not cut_ov:
        cut_payload = [[list(rk), [sorted(c) for c in sorted(f, key=lambda s: (len(s), sorted(s)))]] for rk, f in cut_recs]
        cut_support_bytes = len(json.dumps(cut_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        cut_srcs = {s for _, fm in cut_recs for cs in fm for s in cs}
        kept_dag_srcs = {s for rk, rid in ranked_items if rk in cut_kept_ranks for s in dag.sources_of(rid)}
        if extra_carried_cut_sources:
            kept_dag_srcs.update(extra_carried_cut_sources)
        cut_extra = sorted(kept_dag_srcs - cut_srcs)
        if cut_extra:
            cut_extra_bytes = (
                len(json.dumps(cut_extra, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
                + slot_key_len + 4
            )
        cut_bytes = cut_support_bytes + cut_extra_bytes + _cand_bytes_for(cut_kept_ranks, False, ranked_items)
    else:
        cut_support_bytes = 10**9
        cut_bytes = 10**9

    rep_cnt = len(rep_recs) if not rep_ov else -1
    if not rep_ov:
        rep_payload = [[list(rk), sorted(w)] for rk, w in rep_recs]
        rep_support_bytes = len(json.dumps(rep_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        rep_bytes = rep_support_bytes + _cand_bytes_for(rep_kept_ranks, False, ranked_items)
    else:
        rep_support_bytes = 10**9
        rep_bytes = 10**9

    # Pick feasible representation minimizing total serialized footprint (candidates + support + cut_extra)
    options: List[Tuple[int, int, str]] = [
        (dag_bytes, dag.reachable_node_count(roots[0]) if len(roots) == 1 else len(dag_payload), "dag")
    ]
    if not cut_ov and cut_cnt <= cut_limit:
        options.append((cut_bytes, cut_cnt, "cut"))
    if not rep_ov and rep_cnt <= rep_limit:
        options.append((rep_bytes, rep_cnt, "rep"))

    options.sort(key=lambda x: (x[0], x[1], 0 if x[2] == "rep" else (1 if x[2] == "cut" else 2)))
    chosen = options[0][2]
    meta = {
        "chosen": chosen,
        "cut_overflow": cut_ov,
        "cut_count": cut_cnt,
        "cut_bytes": cut_bytes,
        "cut_support_bytes": cut_support_bytes,
        "cut_extra_bytes": cut_extra_bytes,
        "rep_overflow": rep_ov,
        "rep_count": rep_cnt,
        "rep_bytes": rep_bytes,
        "rep_support_bytes": rep_support_bytes,
        "dag_bytes": dag_bytes,
        "dag_support_bytes": dag_support_bytes,
    }
    return chosen, meta


