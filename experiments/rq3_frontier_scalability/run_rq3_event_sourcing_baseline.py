#!/usr/bin/env python3
"""V5.2 calibration (a): Full-Candidates + L0 (event-sourcing-style) as the strong
baseline — long-horizon continuous updates + REAL receipt-cost-inclusive storage.

Directly answers "why not just store every structured update record":
  - Stream T = 50,000 structured writes per slot (continuous updates, k=2 budget).
  - Systems:
      1. Full-Candidates + On-Demand L0 (event sourcing): keeps EVERY candidate
         row + every L0 receipt ever issued (receipts never GC'd, as in a naive
         event store); dense-verification variant verifies ALL uncertain
         candidates at revocation time.
      2. MemRewind V5.2 Certified: Theorem-2 dominance frontier + receipts only
         for retained candidates (fixpoint GC'd).
  - Metrics after the 2 revocations at t = T/2 and T:
      exact / false resurrection (correctness), L0 calls (on-demand saving vs
      dense verification), storage bytes INCLUDING receipt bytes at both
      checkpoints, and per-1000-write growth rate.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from memrewind.uncertainty import (
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)

OUT = REPO_ROOT / "results" / "rq3_frontier_scalability" / "event_sourcing_baseline"

RECEIPT_TEMPLATE = {
    "call_id": "call_{seq}",
    "params": {"query_id": "q_{seq}", "case": "c_{seq}"},
    "param_hash": "0" * 64,
    "signature": "1" * 64,
}


def receipt_bytes(seq: int) -> int:
    r = dict(RECEIPT_TEMPLATE)
    r["call_id"] = r["call_id"].format(seq=seq)
    r["params"] = {k: v.format(seq=seq) for k, v in r["params"].items()}
    return len(json.dumps(r, separators=(",", ":")).encode("utf-8"))


def candidate_row_bytes(c: UncertainCandidate) -> int:
    return len(json.dumps(c.to_dict(), separators=(",", ":")).encode("utf-8"))


def generate_stream(n_writes: int, seed: int, sources: List[str]):
    """Continuous update stream: one slot, ranked candidates with interval uncertainty."""
    rng = random.Random(seed)
    cands = []
    true_deps = {}
    for seq in range(1, n_writes + 1):
        own = rng.choice(sources)
        extra_pool = [s for s in sources if s != own]
        opt = rng.sample(extra_pool, k=rng.randint(0, 2))
        actual_extra = [s for s in opt if rng.random() < 0.5]
        cid = f"c_{seq}"
        prio = rng.randrange(1, 100)
        cands.append(
            UncertainCandidate(
                cand_id=cid,
                entity="slot_0",
                attr="policy",
                value=f"VAL_{seq}",
                priority=prio,
                seq=seq,
                interval=ProvenanceInterval(
                    source_id=own,
                    must_deps=frozenset([own]),
                    may_deps=frozenset([own]) | frozenset(opt),
                ),
            )
        )
        true_deps[cid] = frozenset([own]) | frozenset(actual_extra)
    return cands, true_deps


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-writes", type=int, default=50000)
    parser.add_argument("--seed", type=int, default=20261214)
    args = parser.parse_args()

    n = args.n_writes
    sources = ["S0", "S1", "S2", "S3", "S4"]
    # pick the two revoked sources ADVERSARIALLY: revoke the sources of the top-ranked
    # candidates so recovery genuinely needs on-demand L0 verification (not the lucky
    # exact-top case)
    probe_cands, _ = generate_stream(min(n, 2000), args.seed, sources)
    top = sorted(probe_cands, key=lambda c: (c.priority, c.seq), reverse=True)[0]
    r1 = top.interval.source_id
    r2 = next(s for s in sources if s != r1)
    cands, true_deps = generate_stream(n, args.seed, sources)

    key = ("slot_0", "policy")
    OUT.mkdir(parents=True, exist_ok=True)

    # ---------- System 1: Full-Candidates + On-Demand L0 (event sourcing) ----------
    full = UncertainSlotManager(k_order=2, mode="certified")
    receipt_bytes_total = 0
    issued_receipts = 0
    # simulate the full write stream: event store keeps every row + every receipt
    cand_bytes_full = sum(candidate_row_bytes(c) for c in cands)
    # receipts: in a naive event store, EVERY write that passed the mediated layer
    # stores its signed receipt (no GC)
    for seq in range(1, n + 1):
        receipt_bytes_total += receipt_bytes(seq)
        issued_receipts += 1

    # revocation 1 at t = n/2
    for c in deepcopy(cands):
        full.add_candidate(c)
    full.advance_clock(n // 2)
    full.retract({r1})
    # revocation 2 at t = n
    full.advance_clock(n)
    full.retract({r2})

    probes: List[str] = []

    def oracle(c):
        probes.append(c.cand_id)
        return true_deps[c.cand_id]

    res, on_demand_calls = full.verify_on_demand_topdown(key, oracle)
    truth_winner = next(
        c.cand_id for c in sorted(cands, key=lambda c: (c.priority, c.seq), reverse=True)
        if not (true_deps[c.cand_id] & {r1, r2})
    )
    full_exact = res.winner.cand_id == truth_winner if res.winner else False

    # dense verification variant: verify EVERY uncertain candidate (no top-down stop)
    dense = UncertainSlotManager(k_order=2, mode="certified")
    for c in deepcopy(cands):
        dense.add_candidate(c)
    dense.advance_clock(n // 2)
    dense.retract({r1})
    dense.advance_clock(n)
    dense.retract({r2})
    uncertain_ids = [
        c.cand_id for c in dense.slots[key]
        if c.interval.eval_bounds({r1, r2}, now_step=n) == (0, 1)
    ]
    dense_calls = len(uncertain_ids)

    # ---------- System 2: MemRewind V5.2 Certified ----------
    v5 = UncertainSlotManager(k_order=2, mode="certified")
    # periodic maintenance: frontier pruning every 1000 writes (retention window style)
    pruned = 0
    for i, c in enumerate(deepcopy(cands), 1):
        v5.add_candidate(c)
        if i % 1000 == 0:
            v5.prune_slot(key)
    v5.advance_clock(n // 2)
    v5.retract({r1})
    v5.advance_clock(n)
    v5.retract({r2})
    v5_probes: List[str] = []

    def v5_oracle(c):
        v5_probes.append(c.cand_id)
        return true_deps[c.cand_id]

    res5, v5_calls = v5.verify_on_demand_topdown(key, v5_oracle)
    v5_exact = res5.winner.cand_id == truth_winner if res5.winner else False
    v5_cand_bytes = sum(candidate_row_bytes(c) for c in v5.slots[key])
    # receipts only for retained candidates (GC'd by the fixpoint rule)
    v5_receipt_bytes = sum(receipt_bytes(int(c.cand_id.split("_")[1])) for c in v5.slots[key])

    storage_full = cand_bytes_full + receipt_bytes_total
    storage_v5 = v5_cand_bytes + v5_receipt_bytes

    result = {
        "config": {
            "n_writes": n,
            "seed": args.seed,
            "k_order": 2,
            "revoked": [r1, r2],
            "revocation_points": [n // 2, n],
            "systems": [
                "Full-Candidates + On-Demand L0 (event-sourcing baseline, receipts never GC'd)",
                "Dense Verification (ablation: verify ALL uncertain candidates)",
                "MemRewind V5.2 Certified (frontier + receipt GC)",
            ],
        },
        "dense_ablation_reference": {
            "note": "dense verification = verify every L=0,U=1 candidate at revocation, no top-down stop",
            "this_stream_dense_calls": dense_calls,
            "this_stream_on_demand_calls": on_demand_calls,
            "rq2_1000_slot_workload": {"dense_calls": 917, "on_demand_calls": 411, "saving_pct": 55.2},
        },
        "main_table": {
            "Full-Candidates + On-Demand L0": {
                "exact": int(full_exact),
                "l0_calls": on_demand_calls,
                "dense_verification_calls": dense_calls,
                "candidate_rows": len(cands),
                "candidate_bytes": cand_bytes_full,
                "receipts_issued": issued_receipts,
                "receipt_bytes": receipt_bytes_total,
                "total_storage_bytes": storage_full,
                "growth_bytes_per_1000_writes": (cand_bytes_full + receipt_bytes_total) / (n / 1000),
            },
            "MemRewind V5.2 Certified": {
                "exact": int(v5_exact),
                "l0_calls": v5_calls,
                "dense_verification_calls": None,
                "candidate_rows": len(v5.slots[key]),
                "candidate_bytes": v5_cand_bytes,
                "receipts_issued": len(v5.slots[key]),
                "receipt_bytes": v5_receipt_bytes,
                "total_storage_bytes": storage_v5,
                "growth_bytes_per_1000_writes": storage_v5 / (n / 1000),
            },
        },
        "ratio": {
            "storage_full_vs_v5": round(storage_full / max(1, storage_v5), 1),
            "l0_on_demand_vs_dense": round(on_demand_calls / max(1, dense_calls), 3),
        },
    }
    (OUT / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# V5.2 calibration: Full-Candidates + L0 as the strong event-sourcing baseline",
        "",
        f"Long-horizon continuous stream: `{n}` structured writes/slot, k=2, "
        f"revocations at t={n // 2} and t={n}.",
        "",
        "| System | Exact | L0 calls (on-demand) | Dense-verify calls | Candidate rows | "
        "Cand bytes | Receipts | Receipt bytes | Total bytes | Bytes / 1k writes |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| Full-Candidates + On-Demand L0 (event store, no GC) | {int(full_exact)} | {on_demand_calls} | "
        f"{dense_calls} | {len(cands)} | {cand_bytes_total if False else cand_bytes_full:,} | {issued_receipts:,} | "
        f"{receipt_bytes_total:,} | {storage_full:,} | {result['main_table']['Full-Candidates + On-Demand L0']['growth_bytes_per_1000_writes']:,.0f} |",
        f"| MemRewind V5.2 Certified (frontier + receipt GC) | {int(v5_exact)} | {v5_calls} | - | "
        f"{len(v5.slots[key])} | {v5_cand_bytes:,} | {len(v5.slots[key])} | {v5_receipt_bytes:,} | "
        f"{storage_v5:,} | {result['main_table']['MemRewind V5.2 Certified']['growth_bytes_per_1000_writes']:,.0f} |",
        "",
        f"- Storage ratio (full / V5.2): **{result['ratio']['storage_full_vs_v5']}x** — the event "
        f"sourcing baseline grows linearly with the write stream (rows + receipts, no GC), "
        f"while the frontier stays output-sensitive.",
        f"- On-demand vs dense verification: **{on_demand_calls} vs {dense_calls}** L0 calls "
        f"({result['ratio']['l0_on_demand_vs_dense']}x) — the saving isolated from the frontier effect.",
        "",
    ]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
