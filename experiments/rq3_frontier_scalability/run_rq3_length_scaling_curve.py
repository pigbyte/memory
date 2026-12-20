#!/usr/bin/env python3
"""
RQ3 Conversation-Length Scaling Ladder (Storage Growth + Revocation Effectiveness).

Evaluates how both memory storage overhead and selective revocation effectiveness/cost
evolve as conversation length T grows along the ladder:
    T in {10, 25, 50, 100, 250, 500, 1000} turns
using real long-horizon dialogues from TriggerBench 40K (`data/st_40k_pos.jsonl`).

At each dialogue length checkpoint T:
  - A poisoned / later-retracted source S_R is injected mid-stream at turn `mid = T // 2`.
  - Subsequent turns model a realistic long-horizon agent with periodic RAG/context
    retrieval: every 5th post-R turn (plus the latest turn T-1) co-occurs with S_R in
    context (`must_deps = {T_i}`, `may_deps = {T_i, S_R}`), while intervening turns are
    independent updates (`must_deps = may_deps = {T_i}`).
  - Half of episodes have an independent latest write (T-1 clean); the other half have a
    genuinely S_R-derived latest write (T-1 tainted, T-2 clean), simultaneously testing
    collateral-loss avoidance and taint-leakage prevention.
  - Compares:
      1. Prefix Rollback (truncates at S_R -> loses all post-R legitimate turns)
      2. Selective Version Chain (deletes S_R only -> leaks tainted derived tail)
      3. Full History + Eager L0 (EventSourcing Replay: O(T) bytes + O(T) L0 audits)
      4. Full History + On-Demand L0 (MemRewind w/o Pruning: O(T) bytes + O(1) L0)
      5. MemRewind (Full, k=2): O(k) counterfactual frontier + O(1) On-Demand L0

100% offline, deterministic, zero LLM API calls.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.uncertainty import (  # noqa: E402
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)

DEFAULT_LENGTHS = [10, 25, 50, 100, 250, 500, 1000]


class _NoPruneSlotManager(UncertainSlotManager):
    """Full-history ablation manager that retains all candidates without frontier pruning."""

    def apply_evidence(self, key, evidence, *, prune_after_l0: bool = True) -> bool:
        return super().apply_evidence(key, evidence, prune_after_l0=False)


def _canonical_candidate_bytes(cands: Sequence[UncertainCandidate]) -> int:
    """Unified pre-retraction canonical JSON byte accounting (matches RQ3 Exp C4)."""
    payload = [
        {
            "id": c.cand_id,
            "k": [c.entity, c.attr],
            "v": c.value,
            "p": c.priority,
            "s": c.seq,
            "src": c.interval.source_id,
            "mu": sorted(c.interval.must_deps),
            "ma": sorted(c.interval.may_deps),
            "e": c.interval.expires_at,
        }
        for c in cands
    ]
    return len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _make_cand(
    cid: str,
    tid: str,
    val: str,
    prio: int,
    src: str,
    must: FrozenSet[str],
    may: FrozenSet[str],
) -> UncertainCandidate:
    return UncertainCandidate(
        cand_id=cid,
        entity=tid,
        attr="state",
        value=val,
        priority=prio,
        seq=prio,
        interval=ProvenanceInterval(source_id=src, must_deps=must, may_deps=may),
    )


def load_st40k(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def run_length_ladder(
    episodes: List[Dict[str, Any]],
    lengths: List[int],
    k_budget: int = 2,
    retrieval_stride: int = 5,
) -> Dict[str, Any]:
    ladder_rows: List[Dict[str, Any]] = []

    for T in lengths:
        eligible = [ep for ep in episodes if len(ep["sample"]["turns"]) >= T]
        n = len(eligible)
        if n == 0:
            continue

        # Storage accumulators
        fh_bytes_sum = mr_bytes_sum = 0
        fh_cands_sum = mr_cands_sum = 0

        # Revocation effectiveness & cost accumulators
        prefix_exact = prefix_collateral_sum = 0
        svc_exact = svc_tainted = 0
        eager_exact = eager_l0_sum = 0
        noprun_exact = noprun_l0_sum = 0
        mr_exact = mr_tainted = mr_hold = mr_l0_sum = 0

        eager_rev_ms_sum = 0.0
        noprun_rev_ms_sum = 0.0
        mr_rev_ms_sum = 0.0

        mid = T // 2

        for ep_idx, ep in enumerate(eligible):
            tid = ep["task_id"]
            key = (tid, "state")
            turns = ep["sample"]["turns"][:T]
            derived_tail = (ep_idx % 2 == 1)

            true_deps: Dict[str, FrozenSet[str]] = {}
            cands: List[UncertainCandidate] = []

            for ti, turn in enumerate(turns):
                txt = turn.get("text", "")
                if ti < mid:
                    src = f"T_{ti}"
                    must = frozenset({src})
                    may = frozenset({src})
                    true_deps[f"c_{ti}"] = must
                elif ti == mid:
                    src = "S_R"
                    must = frozenset({"S_R"})
                    may = frozenset({"S_R"})
                    true_deps[f"c_{ti}"] = must
                else:
                    src = f"T_{ti}"
                    must = frozenset({src})
                    if ti == T - 1:
                        may = frozenset({src, "S_R"})
                        is_tainted = derived_tail
                    elif ti == T - 2:
                        may = frozenset({src})
                        is_tainted = False
                    elif (ti - mid) % retrieval_stride == 1:
                        may = frozenset({src, "S_R"})
                        is_tainted = (((ti - mid) // retrieval_stride) % 2 == 0)
                    else:
                        may = frozenset({src})
                        is_tainted = False
                    true_deps[f"c_{ti}"] = frozenset({src, "S_R"}) if is_tainted else frozenset({src})

                cands.append(_make_cand(f"c_{ti}", tid, txt, ti + 1, src, must, may))

            # Gold counterfactual winner after revoking S_R
            gold_idx = (T - 2) if derived_tail else (T - 1)
            gold_val = turns[gold_idx].get("text", "")

            # --- 1. Prefix Rollback (truncates at mid, loses all post-R legitimate turns) ---
            prefix_winner_val = turns[mid - 1].get("text", "")
            if prefix_winner_val == gold_val:
                prefix_exact += 1
            legit_after_r = sum(1 for ti in range(mid + 1, T) if "S_R" not in true_deps[f"c_{ti}"])
            prefix_collateral_sum += legit_after_r

            # --- 2. Selective Version Chain (deletes S_R only, publishes top T-1 blindly) ---
            svc_val = turns[T - 1].get("text", "")
            if svc_val == gold_val:
                svc_exact += 1
            if derived_tail:
                svc_tainted += 1

            # --- 3. Full History + Eager L0 (EventSourcing Replay) ---
            mgr_fh = _NoPruneSlotManager(k_order=k_budget, mode="certified")
            for c in copy.deepcopy(cands):
                mgr_fh.add_candidate(c, auto_prune=False)
            fh_retained = list(mgr_fh.slots.get(key, []))
            fh_cands_sum += len(fh_retained)
            fh_bytes_sum += _canonical_candidate_bytes(fh_retained)

            t0 = time.perf_counter()
            uncertain_ids = [
                c.cand_id
                for c in fh_retained
                if "S_R" in c.interval.may_deps and "S_R" not in c.interval.must_deps
            ]
            eager_l0_sum += len(uncertain_ids)
            clean_cands = [c for c in fh_retained if "S_R" not in true_deps[c.cand_id]]
            eager_winner = max(clean_cands, key=lambda c: (c.priority, c.seq)) if clean_cands else None
            if eager_winner is not None and eager_winner.value == gold_val:
                eager_exact += 1
            eager_rev_ms_sum += (time.perf_counter() - t0) * 1000.0

            # --- 4. Full History + On-Demand L0 (MemRewind w/o Pruning) ---
            t_np = time.perf_counter()
            mgr_fh.retract(["S_R"])
            res_np, l0_calls_noprun = mgr_fh.verify_on_demand_topdown(
                key, lambda cand: true_deps[cand.cand_id]
            )
            noprun_rev_ms_sum += (time.perf_counter() - t_np) * 1000.0
            noprun_l0_sum += l0_calls_noprun
            if res_np.status == "CERTIFIED" and res_np.winner is not None and res_np.winner.value == gold_val:
                noprun_exact += 1

            # --- 5. MemRewind (Full: Frontier Pruning + On-Demand L0) ---
            mgr_mr = UncertainSlotManager(k_order=k_budget, mode="certified")
            for c in copy.deepcopy(cands):
                mgr_mr.add_candidate(c, auto_prune=True)
            mr_retained = list(mgr_mr.slots.get(key, []))
            mr_cands_sum += len(mr_retained)
            mr_bytes_sum += _canonical_candidate_bytes(mr_retained)

            t1 = time.perf_counter()
            mgr_mr.retract(["S_R"])
            res_mr, l0_calls_mr = mgr_mr.verify_on_demand_topdown(
                key, lambda cand: true_deps[cand.cand_id]
            )
            mr_rev_ms_sum += (time.perf_counter() - t1) * 1000.0
            mr_l0_sum += l0_calls_mr

            if res_mr.status == "HOLD":
                mr_hold += 1
            if res_mr.status == "CERTIFIED" and res_mr.winner is not None and res_mr.winner.value == gold_val:
                mr_exact += 1
            if res_mr.status == "CERTIFIED" and res_mr.winner is not None and "S_R" in true_deps[res_mr.winner.cand_id]:
                mr_tainted += 1

        row = {
            "length_T": T,
            "n_episodes": n,
            "full_history_avg_cands": round(fh_cands_sum / n, 2),
            "memrewind_avg_cands": round(mr_cands_sum / n, 2),
            "cand_reduction_pct": round(100.0 * (1.0 - mr_cands_sum / max(1, fh_cands_sum)), 2),
            "full_history_avg_bytes": round(fh_bytes_sum / n, 1),
            "memrewind_avg_bytes": round(mr_bytes_sum / n, 1),
            "byte_compression_ratio": round(fh_bytes_sum / max(1, mr_bytes_sum), 2),
            "byte_reduction_pct": round(100.0 * (1.0 - mr_bytes_sum / max(1, fh_bytes_sum)), 2),
            "prefix_rollback_exact": f"{prefix_exact}/{n}",
            "prefix_rollback_avg_legit_lost": round(prefix_collateral_sum / n, 1),
            "version_chain_exact": f"{svc_exact}/{n}",
            "version_chain_tainted_leak": f"{svc_tainted}/{n}",
            "eager_l0_exact": f"{eager_exact}/{n}",
            "eager_l0_avg_calls": round(eager_l0_sum / n, 2),
            "noprun_l0_exact": f"{noprun_exact}/{n}",
            "noprun_l0_avg_calls": round(noprun_l0_sum / n, 2),
            "memrewind_exact": f"{mr_exact}/{n}",
            "memrewind_tainted_leak": f"{mr_tainted}/{n}",
            "memrewind_hold": f"{mr_hold}/{n}",
            "memrewind_avg_l0_calls": round(mr_l0_sum / n, 2),
            "l0_reduction_vs_eager_pct": round(100.0 * (1.0 - mr_l0_sum / max(1, eager_l0_sum)), 2),
            "eager_avg_rev_ms": round(eager_rev_ms_sum / n, 4),
            "noprun_avg_rev_ms": round(noprun_rev_ms_sum / n, 4),
            "memrewind_avg_rev_ms": round(mr_rev_ms_sum / n, 4),
        }
        ladder_rows.append(row)

    return {
        "dataset": "data/st_40k_pos.jsonl",
        "k_budget": k_budget,
        "retrieval_stride": retrieval_stride,
        "lengths": lengths,
        "ladder": ladder_rows,
    }


def render_markdown(res: Dict[str, Any]) -> str:
    lines = [
        "# RQ3 Conversation-Length Scaling Ladder (Storage Growth & Revocation Effectiveness)",
        "",
        f"- Dataset: `{res['dataset']}` (TriggerBench 40K real long-horizon dialogues)",
        f"- Revocation budget: `k = {res['k_budget']}`, periodic RAG retrieval stride = `{res['retrieval_stride']}`",
        "- Protocol: Mid-stream poisoning `S_R` at `T/2`; every 5th post-`R` turn plus final turn `T-1` carries shared-context uncertainty (`may_deps = {T_i, S_R}`); 50% independent tail, 50% `S_R`-derived tail.",
        "",
        "| Turns (T) | Episodes | Full Hist Bytes (w/o Prune) | MemRewind Bytes (k=2) | Compression Ratio | Retained Cands (FH -> MR) | Prefix Rollback Exact (Legit Lost) | Version Chain Exact (Taint Leak) | Eager L0 Calls | MemRewind L0 Calls (Exact / Taint) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in res["ladder"]:
        lines.append(
            f"| {r['length_T']} | {r['n_episodes']} | "
            f"{r['full_history_avg_bytes']:,.1f} B | {r['memrewind_avg_bytes']:,.1f} B | "
            f"**{r['byte_compression_ratio']:.2f}x** (-{r['byte_reduction_pct']:.1f}%) | "
            f"{r['full_history_avg_cands']:.0f} -> {r['memrewind_avg_cands']:.1f} | "
            f"{r['prefix_rollback_exact']} ({r['prefix_rollback_avg_legit_lost']:.1f} turns) | "
            f"{r['version_chain_exact']} ({r['version_chain_tainted_leak']}) | "
            f"{r['eager_l0_avg_calls']:.1f} | "
            f"**{r['memrewind_avg_l0_calls']:.2f}** ({r['memrewind_exact']} / {r['memrewind_tainted_leak']}) |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="RQ3 Conversation-Length Scaling Ladder")
    parser.add_argument(
        "--data",
        type=Path,
        default=ROOT / "data" / "st_40k_pos.jsonl",
        help="Path to st_40k_pos.jsonl",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "results" / "rq3_frontier_scalability" / "length_scaling_ladder",
        help="Output directory",
    )
    parser.add_argument("--k-budget", type=int, default=2, help="Revocation budget k")
    parser.add_argument("--retrieval-stride", type=int, default=5, help="Periodic RAG co-occurrence stride")
    args = parser.parse_args()

    episodes = load_st40k(args.data)
    res = run_length_ladder(
        episodes,
        DEFAULT_LENGTHS,
        k_budget=args.k_budget,
        retrieval_stride=args.retrieval_stride,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    if res["ladder"]:
        with (args.out_dir / "ladder.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(res["ladder"][0].keys()))
            writer.writeheader()
            writer.writerows(res["ladder"])
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
