#!/usr/bin/env python3
"""
RQ3 Long-Horizon Historical Witness Recovery Stress Test (Fixed-Prefix Multi-Slot Protocol).

Tests whether MemRewind's counterfactual dominance frontier retains a very old,
currently dominated legitimate witness A (turn 0) across long horizons (T up to 1,000)
when a poisoned source R (turn 5) is followed by repeated uncertain updates B (every 50
turns from turn 8 onward) interleaved with 7 background slots.

At each checkpoint T in {10, 25, 50, 100, 250, 500, 1000} along a SINGLE continuous
history, the state is forked into three paired worlds (same visible state, varying only
the external L0 oracle):
  1. `independent`: all uncertain updates B are clean -> must certify latest B (1 L0 call).
  2. `derived`: all uncertain updates B derive from R -> must recover earliest witness A
     (requires verifying all uncertain B candidates).
  3. `no_receipt`: L0 receipts unavailable -> must fail-closed to HOLD.

Compares MemRewind against two recency baselines with identical L0 verification:
  - Fixed Top-3 Recency (latest 3 target writes)
  - Budget-Matched Recency Suffix (maximum suffix of target writes fitting within
    MemRewind's exact target-slot C4 canonical byte budget at that checkpoint).

Uses real dialogue text from `data/st_40k_pos.jsonl` (108 episodes) with controlled
dependency structure. 100% offline, deterministic, zero LLM API calls.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.uncertainty import (  # noqa: E402
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)
from experiments.rq3_frontier_scalability.run_rq3_length_scaling_curve import (  # noqa: E402
    _NoPruneSlotManager,
    _canonical_candidate_bytes,
    load_st40k,
)

DEFAULT_LENGTHS = [10, 25, 50, 100, 250, 500, 1000]


def _make_slot_cand(
    cand_id: str,
    entity: str,
    attr: str,
    value: str,
    seq: int,
    source_id: str,
    must_deps,
    may_deps,
    priority: int,
) -> UncertainCandidate:
    return UncertainCandidate(
        cand_id=cand_id,
        entity=entity,
        attr=attr,
        value=value,
        priority=priority,
        seq=seq,
        interval=ProvenanceInterval(
            source_id=source_id,
            must_deps=frozenset(must_deps),
            may_deps=frozenset(may_deps),
        ),
    )


def _query_world(
    mgr: UncertainSlotManager,
    key: Tuple[str, str],
    world: str,
) -> Tuple[str, str, int, int]:
    """Fork manager state and evaluate one world without persisting oracle answers across worlds."""
    branch = copy.deepcopy(mgr)
    branch.retract(["S_R"])
    attempted: List[str] = []

    def oracle(c: UncertainCandidate):
        attempted.append(c.cand_id)
        if world == "no_receipt":
            return None
        return c.interval.may_deps if world == "derived" else c.interval.must_deps

    res, verified = branch.verify_on_demand_topdown(key, oracle)
    return res.status, (res.winner.cand_id if res.winner else ""), len(attempted), verified


def run_long_horizon_recovery(
    episodes: List[Dict[str, Any]],
    lengths: Sequence[int],
    k_budget: int = 2,
    uncertain_stride: int = 50,
    n_bg_slots: int = 7,
) -> Dict[str, Any]:
    max_len = max(lengths)
    eligible = [ep for ep in episodes if len(ep["sample"]["turns"]) >= max_len]
    rows: List[Dict[str, Any]] = []

    for ep in eligible:
        tid = ep["task_id"]
        key = (tid, "target")
        history: List[UncertainCandidate] = []
        mgr = UncertainSlotManager(k_order=k_budget, mode="certified")
        b_ids: List[str] = []
        bg_latest: Dict[Tuple[str, str], str] = {}
        bg = 0

        for i, turn in enumerate(ep["sample"]["turns"][:max_len]):
            is_b = (i >= 8 and (i - 8) % uncertain_stride == 0)
            if i in (0, 5) or is_b:
                slot = "target"
                if is_b:
                    b_ids.append(f"c_{i}")
            else:
                slot = f"bg_{bg % n_bg_slots}"
                bg += 1
                bg_latest[(tid, slot)] = f"c_{i}"

            src = "S_R" if i == 5 else f"T_{i}"
            must = frozenset([src])
            may = (must | {"S_R"}) if is_b else must
            cand = _make_slot_cand(
                f"c_{i}", tid, slot, turn.get("text", ""), i + 1, src, must, may, priority=i + 1
            )
            history.append(cand)
            mgr.add_candidate(copy.deepcopy(cand), auto_prune=True)

            T = i + 1
            if T not in lengths:
                continue

            retained_all = [c for cs in mgr.slots.values() for c in cs]
            target_history = [c for c in history if c.attr == "target"]
            obs: Dict[str, Any] = {
                "task_id": tid,
                "T": T,
                "age_A": T - 1,
                "lag_R": T - 6,
                "uncertain_target": len(b_ids),
                "retained_target": len(mgr.slots[key]),
                "retained_all": len(retained_all),
                "full_c4_B": _canonical_candidate_bytes(history),
                "mr_c4_B": _canonical_candidate_bytes(retained_all),
            }

            # Baseline 1: Fixed Top-3 recency (latest 3 target writes + identical L0)
            recent = _NoPruneSlotManager(k_order=k_budget, mode="certified")
            for c in target_history[-3:]:
                recent.add_candidate(copy.deepcopy(c), auto_prune=False)

            # Baseline 2: Budget-matched recency suffix (same target-slot C4 byte cap as MemRewind)
            budget = _canonical_candidate_bytes(mgr.slots[key])
            matched = _NoPruneSlotManager(k_order=k_budget, mode="certified")
            suffix: List[UncertainCandidate] = []
            for cand_h in reversed(target_history):
                if _canonical_candidate_bytes(suffix + [cand_h]) > budget:
                    break
                suffix.append(cand_h)
                matched.add_candidate(copy.deepcopy(cand_h), auto_prune=False)

            obs.update(
                target_budget_B=budget,
                matched_suffix_B=_canonical_candidate_bytes(suffix),
                matched_count=len(suffix),
            )

            for world in ("independent", "derived", "no_receipt"):
                status, actual, attempts, verified = _query_world(mgr, key, world)
                if world == "no_receipt":
                    expected = ""
                    assert status == "HOLD" and not actual and attempts == 1 and verified == 0
                else:
                    gold = max(
                        (
                            c
                            for c in target_history
                            if "S_R" not in (c.interval.may_deps if world == "derived" else c.interval.must_deps)
                        ),
                        key=lambda c: c.rank_key,
                    )
                    expected = gold.cand_id
                    assert expected == ("c_0" if world == "derived" else b_ids[-1])
                    assert status == "CERTIFIED" and actual == expected
                    assert attempts == verified == (len(b_ids) if world == "derived" else 1)

                m_res = _query_world(matched, key, world)
                t3_res = _query_world(recent, key, world)
                obs[f"{world}_matched_ok"] = int((m_res[0], m_res[1]) == (status, expected))
                obs[f"{world}_top3_ok"] = int((t3_res[0], t3_res[1]) == (status, expected))
                obs[f"{world}_status"] = status
                obs[f"{world}_winner"] = actual
                obs[f"{world}_verified"] = verified

            # Verify zero collateral damage to unrelated background slots
            bg_check = copy.deepcopy(mgr)
            bg_check.retract(["S_R"])
            assert all(bg_check.resolve(k).winner.cand_id == cid for k, cid in bg_latest.items())
            rows.append(obs)

    summary: List[Dict[str, Any]] = []
    for T in lengths:
        sub = [r for r in rows if r["T"] == T]
        n = len(sub)
        if n == 0:
            continue

        def _mean(col: str) -> float:
            return round(statistics.mean(r[col] for r in sub), 2)

        summary.append(
            {
                "T": T,
                "n": n,
                "uncertain": _mean("uncertain_target"),
                "retained_target": _mean("retained_target"),
                "retained_all": _mean("retained_all"),
                "full_c4_B": _mean("full_c4_B"),
                "mr_c4_B": _mean("mr_c4_B"),
                "recovered_A": sum(r["derived_winner"] == "c_0" for r in sub),
                "verified_to_A": _mean("derived_verified"),
                "recovered_B": sum(r["independent_status"] == "CERTIFIED" for r in sub),
                "verified_to_B": _mean("independent_verified"),
                "target_budget_B": _mean("target_budget_B"),
                "matched_suffix_B": _mean("matched_suffix_B"),
                "matched_recovers_A": sum(r["derived_matched_ok"] for r in sub),
                "matched_recovers_B": sum(r["independent_matched_ok"] for r in sub),
                "top3_recovers_A": sum(r["derived_top3_ok"] for r in sub),
                "top3_recovers_B": sum(r["independent_top3_ok"] for r in sub),
                "no_receipt_hold": sum(r["no_receipt_status"] == "HOLD" for r in sub),
            }
        )

    return {
        "dataset": "data/st_40k_pos.jsonl",
        "byte_accounting": "unified_c4_to_dict_sorted_json_excluding_external_l0_store",
        "k_budget": k_budget,
        "uncertain_stride": uncertain_stride,
        "n_bg_slots": n_bg_slots,
        "lengths": list(lengths),
        "summary": summary,
    }


def render_markdown(res: Dict[str, Any]) -> str:
    lines = [
        "# RQ3 Long-Horizon Historical Witness Recovery (Fixed-Prefix Multi-Slot Stress Test)",
        "",
        f"- Dataset: `{res['dataset']}` (108 real dialogues supplying turn text; controlled dependency structure)",
        f"- Setup: Witness `A` at turn 0, retracted poison `S_R` at turn 5, uncertain updates `B` every {res['uncertain_stride']} turns from turn 8 onward, interleaved with {res['n_bg_slots']} unrelated background slots; single continuous history forked at each checkpoint `T`.",
        "- Byte accounting: unified C4 canonical `candidate.to_dict()` JSON (excludes external L0 receipt DB).",
        "",
        "| Turns (T) | Uncertain Updates | Target Retained | All-Slot Retained | Full History (C4) | MemRewind All-Slot (C4) | Top-3 Recovers A | Budget-Matched Recency Recovers A | MemRewind Recovers A (L0 Calls) | MemRewind Indep B (L0) | Missing Receipt HOLD |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in res["summary"]:
        n = r["n"]
        lines.append(
            f"| {r['T']} | {r['uncertain']:.0f} | {r['retained_target']:.0f} | {r['retained_all']:.0f} | "
            f"{r['full_c4_B']:,.1f} B | {r['mr_c4_B']:,.1f} B | "
            f"{r['top3_recovers_A']}/{n} | {r['matched_recovers_A']}/{n} | "
            f"**{r['recovered_A']}/{n}** ({r['verified_to_A']:.0f}) | "
            f"**{r['recovered_B']}/{n}** ({r['verified_to_B']:.0f}) | "
            f"**{r['no_receipt_hold']}/{n}** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="RQ3 Long-Horizon Witness Recovery Stress Test")
    parser.add_argument(
        "--data",
        type=Path,
        default=ROOT / "data" / "st_40k_pos.jsonl",
        help="Path to st_40k_pos.jsonl",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "results" / "rq3_frontier_scalability" / "long_horizon_recovery",
        help="Output directory",
    )
    parser.add_argument("--k-budget", type=int, default=2, help="Revocation budget k")
    args = parser.parse_args()

    episodes = load_st40k(args.data)
    res = run_long_horizon_recovery(episodes, DEFAULT_LENGTHS, k_budget=args.k_budget)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    if res["summary"]:
        with (args.out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(res["summary"][0].keys()))
            writer.writeheader()
            writer.writerows(res["summary"])
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
