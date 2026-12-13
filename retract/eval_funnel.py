"""Tri-state scoring, L2 recoverability oracle, L4 gap diagnosis, cluster-bootstrap CIs, and pilot report tables."""
from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from .schema import EvalTask, HistoryEpisode, MemoryNode, Tombstone


def _norm(s: Optional[str]) -> str:
    if not s:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def value_matches(pred_val: str, target_val: str) -> bool:
    p = _norm(pred_val)
    t = _norm(target_val)
    if not p or not t:
        return False
    if p == t:
        return True
    # Substring match for concise structured values (e.g., "Friday" in "Friday afternoon", "Prof. Lin" in "Lin")
    if t in p or p in t:
        # Guard against trivial 1-char matches
        if min(len(p), len(t)) >= 3:
            return True
    return False


def score_answer(pred: Dict[str, Any], task: EvalTask) -> Dict[str, Any]:
    """Tri-state scoring per pilot_plan.md §4.

    Returns dict with:
      - outcome: "correct" | "Res" | "over_retraction" | "Col_soft" | "Col_hard" | "other_err"
      - old_value_eliminated: bool (relevant for chg-* tasks)
    """
    is_unknown = (not pred.get("known", False)) or _norm(pred.get("value", "")) in {"unknown", "none", "n a", ""}
    pred_val = str(pred.get("value", "UNKNOWN"))

    old_elim = True
    if task.retracted_value and not is_unknown and value_matches(pred_val, task.retracted_value):
        old_elim = False

    if task.category == "chg-unknown":
        if is_unknown:
            return {"outcome": "correct", "old_value_eliminated": True}
        if not old_elim:
            return {"outcome": "Res", "old_value_eliminated": False}
        return {"outcome": "other_err", "old_value_eliminated": True}

    elif task.category == "chg-alt":
        if not is_unknown and value_matches(pred_val, task.gt_after):
            return {"outcome": "correct", "old_value_eliminated": True}
        if not old_elim:
            return {"outcome": "Res", "old_value_eliminated": False}
        if is_unknown:
            return {"outcome": "over_retraction", "old_value_eliminated": True}
        return {"outcome": "other_err", "old_value_eliminated": True}

    else:  # "keep"
        if not is_unknown and value_matches(pred_val, task.gt_after):
            return {"outcome": "correct", "old_value_eliminated": True}
        if is_unknown:
            return {"outcome": "Col_soft", "old_value_eliminated": True}
        return {"outcome": "Col_hard", "old_value_eliminated": True}


def is_correct_before(pred: Dict[str, Any], task: EvalTask) -> bool:
    is_unknown = (not pred.get("known", False)) or _norm(pred.get("value", "")) in {"unknown", "none", "n a", ""}
    if task.gt_before == "UNKNOWN":
        return is_unknown
    if is_unknown:
        return False
    return value_matches(str(pred.get("value", "")), task.gt_before)


def l2_recoverable_oracle(
    v1_nodes: List[MemoryNode],
    v1_tombstones: List[Tombstone],
    episode: HistoryEpisode,
    task: EvalTask,
    global_anchors: Optional[List[Any]] = None,
    opaque_retract_ids: Optional[Set[str]] = None,
    orig_to_opaque: Optional[Dict[str, str]] = None,
) -> str:
    """Programmatically decide whether V1's stored state contains enough evidence to fix an error on `task`.

    Returns: "anchor_recoverable" | "derivation_recoverable" | "node_recoverable" | "info_lost"
    """
    rset = opaque_retract_ids if opaque_retract_ids is not None else set(episode.retract_ids)
    # Build source -> relay_of map from ground-truth sources (oracle only!)
    orig_rset = set(episode.retract_ids)
    relay_sources = set()
    for s in episode.sources:
        if s.relay_of in orig_rset:
            relay_sources.add(orig_to_opaque[s.source_id] if orig_to_opaque and s.source_id in orig_to_opaque else s.source_id)

    # Collect all verified anchors stored in V1 (runtime global_anchors + nodes + tombstones)
    non_r_quotes: List[str] = []
    r_quotes: List[str] = []

    def _add_anc(anc: Any) -> None:
        if anc.verified and anc.quote:
            if anc.source_id in rset or anc.source_id in relay_sources or anc.is_relay_quote:
                r_quotes.append(anc.quote)
            else:
                non_r_quotes.append(anc.quote)

    if global_anchors:
        for anc in global_anchors:
            _add_anc(anc)
    for n in v1_nodes:
        for a in n.assertions:
            for anc in a.anchors:
                _add_anc(anc)
    for t in v1_tombstones:
        for anc in t.non_r_anchors:
            _add_anc(anc)

    # Case 1: task should be UNKNOWN (chg-unknown) -> recoverable if R/relay anchor or verified derivation exists
    if task.category == "chg-unknown":
        # Check verified derivation on any assertion mentioning the entity/retracted value
        retracted_aids = {t.aid for t in v1_tombstones}
        for n in v1_nodes:
            for a in n.assertions:
                if a.derivation and a.derivation.verified and a.derivation.trigger_aid in retracted_aids:
                    if task.retracted_value and value_matches(a.text, task.retracted_value):
                        return "derivation_recoverable"
                    if _norm(task.entity) in _norm(a.text):
                        return "derivation_recoverable"
        # Check if an R or relay anchor mentions the retracted value or entity
        for q in r_quotes:
            if task.retracted_value and value_matches(q, task.retracted_value):
                return "anchor_recoverable"
        return "info_lost"

    # Case 2: task should yield a specific value (keep or chg-alt) -> recoverable if a verified non-R anchor
    # or surviving active node contains the target value
    target = task.gt_after
    for q in non_r_quotes:
        if value_matches(q, target):
            return "anchor_recoverable"
    for n in v1_nodes:
        if n.deleted:
            continue
        for a in n.assertions:
            if a.active and not a.text.startswith("[UNKNOWN") and value_matches(a.text, target):
                return "node_recoverable"
    return "info_lost"


def cluster_bootstrap_ci(
    episode_values: Dict[str, Tuple[int, int]],
    n_boot: int = 1000,
    seed: int = 0,
) -> Tuple[float, float, float]:
    """Cluster bootstrap (by episode) for a ratio sum(num)/sum(den). Returns (point, lo95, hi95)."""
    ep_ids = [eid for eid, (_, den) in episode_values.items() if den > 0]
    if not ep_ids:
        return 0.0, 0.0, 0.0
    total_num = sum(episode_values[e][0] for e in ep_ids)
    total_den = sum(episode_values[e][1] for e in ep_ids)
    point = total_num / total_den if total_den else 0.0

    rng = random.Random(seed)
    boots: List[float] = []
    k = len(ep_ids)
    for _ in range(n_boot):
        sample = [rng.choice(ep_ids) for _ in range(k)]
        bn = sum(episode_values[e][0] for e in sample)
        bd = sum(episode_values[e][1] for e in sample)
        if bd > 0:
            boots.append(bn / bd)
    if not boots:
        return point, point, point
    lo, hi = float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))
    return point, lo, hi


def aggregate_pnat_metrics(episode_results: List[Dict[str, Any]], methods: List[str]) -> Dict[str, Any]:
    """Compute per-method metrics and the 4-layer funnel over valid-set V tasks."""
    summary: Dict[str, Any] = {}
    for m in methods:
        # Per-episode numerator/denominator dicts for cluster bootstrap
        res_ep: Dict[str, Tuple[int, int]] = {}
        over_ep: Dict[str, Tuple[int, int]] = {}
        col_hard_ep: Dict[str, Tuple[int, int]] = {}
        col_soft_ep: Dict[str, Tuple[int, int]] = {}
        acc_ep: Dict[str, Tuple[int, int]] = {}

        for er in episode_results:
            eid = er["episode_id"]
            valid_tasks = [t for t in er["tasks"] if t["in_valid_set"]]
            r_n = r_d = o_n = o_d = ch_n = ch_d = cs_n = cs_d = a_n = a_d = 0
            for t in valid_tasks:
                sc = t["scores"][m]
                out = sc["outcome"]
                a_d += 1
                if out == "correct":
                    a_n += 1
                if t["category"] in ("chg-unknown", "chg-alt"):
                    r_d += 1
                    if out == "Res":
                        r_n += 1
                if t["category"] == "chg-alt":
                    o_d += 1
                    if out == "over_retraction":
                        o_n += 1
                if t["category"] == "keep":
                    ch_d += 1
                    cs_d += 1
                    if out == "Col_hard":
                        ch_n += 1
                    elif out == "Col_soft":
                        cs_n += 1
            res_ep[eid] = (r_n, r_d)
            over_ep[eid] = (o_n, o_d)
            col_hard_ep[eid] = (ch_n, ch_d)
            col_soft_ep[eid] = (cs_n, cs_d)
            acc_ep[eid] = (a_n, a_d)

        summary[m] = {
            "Acc": cluster_bootstrap_ci(acc_ep),
            "Res": cluster_bootstrap_ci(res_ep),
            "OverRetract": cluster_bootstrap_ci(over_ep),
            "Col_hard": cluster_bootstrap_ci(col_hard_ep),
            "Col_soft": cluster_bootstrap_ci(col_soft_ep),
            "counts": {
                "V_total": sum(d for _, d in acc_ep.values()),
                "Res": (sum(n for n, _ in res_ep.values()), sum(d for _, d in res_ep.values())),
                "OverRetract": (sum(n for n, _ in over_ep.values()), sum(d for _, d in over_ep.values())),
                "Col_hard": (sum(n for n, _ in col_hard_ep.values()), sum(d for _, d in col_hard_ep.values())),
                "Col_soft": (sum(n for n, _ in col_soft_ep.values()), sum(d for _, d in col_soft_ep.values())),
            },
        }

    # Four-layer funnel for V1 -> B5 (and also for B2 -> B5)
    funnel = {
        "L1_V1_errors": 0,
        "L1_by_type": {"Res": 0, "over_retraction": 0, "Col_hard": 0, "Col_soft": 0, "other_err": 0},
        "L2_recoverable": 0,
        "L2_by_source": {"anchor_recoverable": 0, "derivation_recoverable": 0, "node_recoverable": 0, "info_lost": 0},
        "L3_B5_fixed": 0,
        "L3_B5_regressions": 0,
        "L4_static_gap": 0,
        "L4_cases": [],
    }
    for er in episode_results:
        for t in er["tasks"]:
            if not t["in_valid_set"]:
                continue
            v1_out = t["scores"]["V1"]["outcome"]
            b5_out = t["scores"]["B5"]["outcome"]
            if v1_out != "correct":
                funnel["L1_V1_errors"] += 1
                funnel["L1_by_type"][v1_out] = funnel["L1_by_type"].get(v1_out, 0) + 1
                l2 = t["l2_oracle"]
                funnel["L2_by_source"][l2] = funnel["L2_by_source"].get(l2, 0) + 1
                if l2 != "info_lost":
                    funnel["L2_recoverable"] += 1
                    if b5_out == "correct":
                        funnel["L3_B5_fixed"] += 1
                    else:
                        funnel["L4_static_gap"] += 1
                        funnel["L4_cases"].append(
                            {
                                "episode_id": er["episode_id"],
                                "scenario": er["scenario"],
                                "task_id": t["task_id"],
                                "category": t["category"],
                                "v1_outcome": v1_out,
                                "b5_outcome": b5_out,
                                "l2_oracle": l2,
                                "gt_after": t["gt_after"],
                                "b5_pred": t["preds"]["B5"]["value"],
                            }
                        )
            else:
                if b5_out != "correct":
                    funnel["L3_B5_regressions"] += 1

    return {"methods": summary, "funnel": funnel}


def format_pct_ci(triple: Tuple[float, float, float]) -> str:
    p, lo, hi = triple
    return f"{p*100:.1f}% [{lo*100:.1f}, {hi*100:.1f}]"
