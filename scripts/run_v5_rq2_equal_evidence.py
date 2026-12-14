#!/usr/bin/env python3
"""MemRewind V5.1 — RQ2 Equal-Evidence Comparison (Full-History On-Demand vs. V5-Certified
vs. Naive Early-Stop) with Multi-Source Revocation, Expiry, and Cross-Process SQLite Reload.

Directly separates the gains of:
  1. On-demand top-down L0 verification (same L0 calls across Full-History and V5-Certified), vs.
  2. V5 Theorem 3 Interval Dominance Frontier compression (reduced retained candidates,
     reduced serialized JSON payload, and reduced SQLite disk footprint at identical 100% recovery).

Usage:
  python3 scripts/run_v5_rq2_equal_evidence.py --n-slots 1000 --seed 20261214
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from retract_v4.uncertainty import (
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
    compute_naive_early_stop_frontier,
)
from scripts.run_v5_rq_harm_pilot import clopper_pearson_95


def generate_multisource_expiry_workload(
    n_slots: int, seed: int
) -> List[Dict[str, Any]]:
    """Generate n_slots independent tasks with 12 candidates each, multi-source k=2,
    expiry boundaries at t=1 and t=2, and a permanent clean fallback."""
    rng = random.Random(seed)
    sources = ["S0", "S1", "S2", "S3", "S4"]
    tasks: List[Dict[str, Any]] = []

    for i in range(n_slots):
        key = (f"slot_{i}", "policy")
        r1, r2 = rng.sample(sources, 2)
        cands: List[UncertainCandidate] = []
        true_deps: Dict[str, FrozenSet[str]] = {}

        for rank in range(11):
            own = rng.choice(sources)
            must = frozenset({own})
            extra_pool = [s for s in sources if s != own]
            opt = rng.sample(extra_pool, k=rng.randint(0, 2))
            may = must | frozenset(opt)
            # True dependencies lie inside [must, may]
            actual_extra = [s for s in opt if rng.random() < 0.5]
            tdep = must | frozenset(actual_extra)
            exp = rng.choice([None, 1, 2])
            cid = f"c_{i}_{rank}"
            cands.append(
                UncertainCandidate(
                    cand_id=cid,
                    entity=key[0],
                    attr=key[1],
                    value=f"VAL_{i}_{rank}",
                    priority=100 - rank,
                    seq=rank + 1,
                    interval=ProvenanceInterval(
                        source_id=own,
                        must_deps=must,
                        may_deps=may,
                        expires_at=exp,
                    ),
                )
            )
            true_deps[cid] = tdep

        # Rank 11: guaranteed permanent clean fallback
        fb_src = f"FB_{i}"
        fb_cid = f"c_{i}_11"
        cands.append(
            UncertainCandidate(
                cand_id=fb_cid,
                entity=key[0],
                attr=key[1],
                value=f"FALLBACK_{i}",
                priority=10,
                seq=12,
                interval=ProvenanceInterval(
                    source_id=fb_src,
                    must_deps=frozenset({fb_src}),
                    may_deps=frozenset({fb_src}),
                    expires_at=None,
                    evidence_tier="L0_VERIFIED",
                ),
            )
        )
        true_deps[fb_cid] = frozenset({fb_src})

        # Ground truth at final state: revoked={r1, r2}, t=2
        rev_final = {r1, r2}
        gt_winner = next(
            c.cand_id
            for c in cands
            if c.interval.is_time_alive(2) and not (true_deps[c.cand_id] & rev_final)
        )
        tasks.append(
            {
                "key": key,
                "r1": r1,
                "r2": r2,
                "candidates": cands,
                "true_deps": true_deps,
                "gt_winner": gt_winner,
            }
        )
    return tasks


def measure_sqlite_payload_bytes(db_path: str) -> Tuple[int, int]:
    """Return (file_bytes, json_payload_bytes)."""
    file_bytes = Path(db_path).stat().st_size
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        payload_bytes = sum(len(row[0].encode("utf-8")) for row in cur.execute("SELECT payload FROM slots"))
        meta_bytes = sum(len(row[0].encode("utf-8")) for row in cur.execute("SELECT v FROM meta"))
    finally:
        conn.close()
    return file_bytes, payload_bytes + meta_bytes


def run_cross_process_eval(
    db_path: str,
    tasks_meta: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Load SQLite in a FRESH Python subprocess, execute step-2 revocation + clock=2,
    and perform top-down on-demand L0 verification."""
    worker_code = r"""
import json, sys
from pathlib import Path
repo_root = sys.argv[1]
db_path = sys.argv[2]
meta_path = sys.argv[3]
sys.path.insert(0, repo_root)
from retract_v4.uncertainty import UncertainSlotManager

mgr = UncertainSlotManager.load_sqlite(db_path)
tasks = json.loads(Path(meta_path).read_text(encoding="utf-8"))
exact = 0
missing = 0
false_res = 0
total_l0 = 0
for t in tasks:
    key = tuple(t["key"])
    r1, r2 = t["r1"], t["r2"]
    true_deps = {k: frozenset(v) for k, v in t["true_deps"].items()}
    # Per-slot isolation on loaded manager copy
    slot_mgr = UncertainSlotManager(k_order=2, mode="certified")
    slot_mgr.slots[key] = list(mgr.slots.get(key, []))
    slot_mgr.retract({r1})
    slot_mgr.advance_clock(1)
    slot_mgr.retract({r2})
    slot_mgr.advance_clock(2)
    res, calls = slot_mgr.verify_on_demand_topdown(
        key, l0_oracle=lambda c, td=true_deps: td[c.cand_id]
    )
    total_l0 += calls
    wid = res.winner.cand_id if res.winner else None
    if res.status == "CERTIFIED" and wid == t["gt_winner"]:
        exact += 1
    elif wid is None:
        missing += 1
    else:
        false_res += 1
print(json.dumps({"exact": exact, "missing": missing, "false_res": false_res, "l0_calls": total_l0}))
"""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as mf:
        serializable = [
            {
                "key": list(t["key"]),
                "r1": t["r1"],
                "r2": t["r2"],
                "true_deps": {k: sorted(v) for k, v in t["true_deps"].items()},
                "gt_winner": t["gt_winner"],
            }
            for t in tasks_meta
        ]
        json.dump(serializable, mf)
        meta_path = mf.name

    try:
        proc = subprocess.run(
            [sys.executable, "-c", worker_code, str(REPO_ROOT), db_path, meta_path],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout.strip())
    finally:
        Path(meta_path).unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="MemRewind V5.1 RQ2 Equal-Evidence Benchmark")
    parser.add_argument("--n-slots", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--out-dir", type=str, default=str(REPO_ROOT / "results_v5" / "rq2_equal_evidence"))
    args = parser.parse_args()

    tasks = generate_multisource_expiry_workload(args.n_slots, args.seed)

    mgr_full = UncertainSlotManager(k_order=2, mode="certified")
    mgr_v5 = UncertainSlotManager(k_order=2, mode="certified")
    mgr_naive = UncertainSlotManager(k_order=2, mode="certified")

    for t in tasks:
        key = t["key"]
        for c in t["candidates"]:
            mgr_full.add_candidate(deepcopy(c))
            mgr_v5.add_candidate(deepcopy(c))
        mgr_v5.prune_slot(key)
        mgr_naive.slots[key] = compute_naive_early_stop_frontier(deepcopy(t["candidates"]), k=2)

    full_cands = sum(len(v) for v in mgr_full.slots.values())
    v5_cands = sum(len(v) for v in mgr_v5.slots.values())
    naive_cands = sum(len(v) for v in mgr_naive.slots.values())

    with tempfile.TemporaryDirectory() as td:
        db_full = str(Path(td) / "full.sqlite")
        db_v5 = str(Path(td) / "v5.sqlite")
        db_naive = str(Path(td) / "naive.sqlite")
        mgr_full.save_sqlite(db_full)
        mgr_v5.save_sqlite(db_v5)
        mgr_naive.save_sqlite(db_naive)

        full_disk, full_json = measure_sqlite_payload_bytes(db_full)
        v5_disk, v5_json = measure_sqlite_payload_bytes(db_v5)
        naive_disk, naive_json = measure_sqlite_payload_bytes(db_naive)

        res_full = run_cross_process_eval(db_full, tasks)
        res_v5 = run_cross_process_eval(db_v5, tasks)
        res_naive = run_cross_process_eval(db_naive, tasks)

    cand_reduction = (1.0 - v5_cands / full_cands) * 100.0
    json_reduction = (1.0 - v5_json / full_json) * 100.0
    disk_reduction = (1.0 - v5_disk / full_disk) * 100.0

    summary = {
        "config": {"n_slots": args.n_slots, "seed": args.seed, "k_order": 2, "cross_process_sqlite": True},
        "methods": {
            "Full-History + On-Demand L0": {
                **res_full,
                "retained_candidates": full_cands,
                "json_payload_bytes": full_json,
                "sqlite_disk_bytes": full_disk,
            },
            "V5-Certified (Interval Frontier + On-Demand L0)": {
                **res_v5,
                "retained_candidates": v5_cands,
                "json_payload_bytes": v5_json,
                "sqlite_disk_bytes": v5_disk,
            },
            "Naive Early-Stop + On-Demand L0": {
                **res_naive,
                "retained_candidates": naive_cands,
                "json_payload_bytes": naive_json,
                "sqlite_disk_bytes": naive_disk,
            },
        },
        "v5_vs_full_savings_pct": {
            "candidate_reduction_pct": round(cand_reduction, 2),
            "json_payload_reduction_pct": round(json_reduction, 2),
            "sqlite_disk_reduction_pct": round(disk_reduction, 2),
        },
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    _, v5_fr_ub = clopper_pearson_95(res_v5["false_res"], args.n_slots)
    lines = [
        "# MemRewind V5.1 — RQ2 Equal-Evidence Cross-Process Benchmark",
        "",
        f"- Slots: `{args.n_slots}` | Multi-source `k=2` + expiry (`t=0 -> 1 -> 2`) | True cross-process SQLite reload | Seed: `{args.seed}`",
        "",
        "| Method | Exact Recovery ↑ | False Resurrection ↓ | Missing | L0 Calls | Retained Candidates ↓ | JSON Payload (B) ↓ | SQLite Disk (B) ↓ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, r in summary["methods"].items():
        lines.append(
            f"| `{name}` | {r['exact']}/{args.n_slots} ({r['exact']*100/args.n_slots:.1f}%) | "
            f"{r['false_res']}/{args.n_slots} | {r['missing']} | {r['l0_calls']} | "
            f"{r['retained_candidates']:,} | {r['json_payload_bytes']:,} | {r['sqlite_disk_bytes']:,} |"
        )
    lines += [
        "",
        "## Frontier Compression Gains at Identical 100% Recovery & Identical L0 Calls",
        f"- Retained candidates: **-{cand_reduction:.1f}%** ({full_cands:,} -> {v5_cands:,})",
        f"- Serialized JSON payload: **-{json_reduction:.1f}%** ({full_json:,} B -> {v5_json:,} B)",
        f"- SQLite disk footprint: **-{disk_reduction:.1f}%** ({full_disk:,} B -> {v5_disk:,} B)",
        f"- V5 False Resurrection 95% Clopper-Pearson UB: **{v5_fr_ub*100:.2f}%**",
    ]
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert res_full["exact"] == args.n_slots
    assert res_v5["exact"] == args.n_slots
    assert res_v5["false_res"] == 0
    assert res_v5["l0_calls"] == res_full["l0_calls"]
    print(
        f"[OK] Equal-Evidence RQ2 complete! Full vs V5: both {args.n_slots}/{args.n_slots} exact, "
        f"L0={res_v5['l0_calls']}, candidates -{cand_reduction:.1f}%, JSON -{json_reduction:.1f}%, SQLite -{disk_reduction:.1f}%; "
        f"Naive={res_naive['exact']}/{args.n_slots}"
    )


if __name__ == "__main__":
    main()
