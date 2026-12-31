#!/usr/bin/env python3
"""Reproduce the two paired comparisons for manuscript Table 4 at 3 KiB.

All 1,000 generated traces enter each contrast. Each row pairs methods
within a single trace. Only a three-checkpoint exact result is a success.
Run with --from-csv PATH to repeat just the statistical calculation.
"""
import argparse
import csv
import math
import sys
from collections import Counter
from pathlib import Path

SEED = 20270501
N = 1000
B = 3072
METHODS = ("FIFO", "Passive", "Priority", "Plan")
LEVELS = ("2", "unlimited")
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/rq3_frontier_scalability/budgeted_recovery"


def exact_mcnemar(b, c):
    n = b + c
    numerator = 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1))
    return min(1.0, numerator / (1 << n))


def save(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(path):
    with path.open(encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp))


def simulate():
    sys.path.insert(0, str(ROOT))
    from experiments.rq3_frontier_scalability.run_rq3_prefix_caps import (
        run_one, _generate_varlen_multisource_tasks)
    tasks = _generate_varlen_multisource_tasks(N, SEED)
    for level in LEVELS:
        cap = None if level == "unlimited" else int(level)
        for task in tasks:
            row = dict(seed=SEED, B_bytes=B, V=level, trace_id=task["tid"], length=task["L"])
            for m in METHODS:
                status, attempts, peak = run_one(task, m, B, cap)
                row[m] = status
                row[m + "_attempts"] = attempts
                row[m + "_peak_committed_bytes"] = peak
            yield row
        print("Completed V=" + level, flush=True)


def compute(rows):
    if len(rows) != N * len(LEVELS):
        raise ValueError("Expected two complete panels")
    totals, pairs = [], []
    for v in LEVELS:
        panel = [r for r in rows if r["V"] == v]
        ids = {r["trace_id"] for r in panel}
        if len(panel) != N or ids != {f"ms_{i:04d}" for i in range(N)}:
            raise ValueError("Missing or duplicate trace IDs")
        for r in panel:
            if int(r["B_bytes"]) != B or int(r["seed"]) != SEED:
                raise ValueError("Unexpected budget or seed")
            for m in METHODS:
                if r[m] not in ("exact", "wrong", "hold", "empty", "admission_failed"):
                    raise ValueError("Invalid status")
                attempts = int(r[m + "_attempts"])
                if attempts < 0 or (v != "unlimited" and attempts > int(v)):
                    raise ValueError("Verification budget exceeded")
                if not 0 <= int(r[m + "_peak_committed_bytes"]) <= B:
                    raise ValueError("Storage limit exceeded")
        for m in METHODS:
            counts = Counter(r[m] for r in panel)
            totals.append(dict(B_KiB=B//1024, V=v, method=m, n=len(panel),
                **{s: counts[s] for s in ("exact", "wrong", "empty", "hold", "admission_failed")},
                attempts=sum(int(r[m + "_attempts"]) for r in panel)))
        table = Counter((r["Plan"] == "exact", r["Priority"] == "exact") for r in panel)
        b, c = table[(True, False)], table[(False, True)]
        pairs.append(dict(B_KiB=B//1024, V=v, n=len(panel), both_exact=table[(True, True)],
            plan_only=b, priority_only=c, neither_exact=table[(False, False)],
            delta_pp=100*(b-c)/len(panel), p_exact_two_sided=exact_mcnemar(b, c)))
    # Holm adjustment within just these two comparisons.
    highest = 0.0
    for i, pair in enumerate(sorted(pairs, key=lambda r: r["p_exact_two_sided"])):
        highest = min(1.0, max(highest, (len(pairs)-i)*pair["p_exact_two_sided"]))
        pair["p_holm_two_tests"] = highest
    return totals, pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-csv", type=Path)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--check-grid", type=Path, help="Compare all eight rows against prefix_caps.csv")
    parser.add_argument("--ledger", action="store_true", help="Also measure the four Part E rows")
    a = parser.parse_args()
    rows = read(a.from_csv) if a.from_csv else list(simulate())
    totals, pairs = compute(rows)
    if a.check_grid:
        expected = [r for r in read(a.check_grid) if r["B_KiB"] == "3"]
        actual = [{k: str(v) for k, v in r.items()} for r in totals]
        order = lambda row: (row["V"], row["method"])
        if sorted(actual, key=order) != sorted(expected, key=order):
            raise ValueError("Aggregates disagree with reference CSV")
        print("All eight B=3 KiB rows match prefix_caps.csv.")
    if not a.from_csv:
        save(a.out_dir / "paired_3kib_traces.csv", rows)
    save(a.out_dir / "paired_3kib_summary.csv", totals)
    save(a.out_dir / "paired_3kib_mcnemar.csv", pairs)
    for pair in pairs:
        print(pair)
    if a.ledger:
        sys.path.insert(0, str(ROOT))
        from experiments.rq3_frontier_scalability import run_rq3_budgeted_recovery as br
        data = br.load_st40k(ROOT / "data/st_40k_pos.jsonl")
        result = br.run_part_e_appendix_e_cost_breakdown(
            br._generate_varlen_multisource_tasks(N, SEED), data)
        save(a.out_dir / "part_e_system_cost_breakdown.csv", result["system_cost_breakdown"])


if __name__ == "__main__":
    main()
