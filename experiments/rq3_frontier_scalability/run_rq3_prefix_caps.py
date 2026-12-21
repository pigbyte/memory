"""Sensitivity to enforcing the storage limit at *every* write.

Use the same synthetic authorization traces as the checkpoint study.
The byte cap covers committed candidate JSON, excluding temporary staging,
metadata and the external receipt ledger. Reject once a safe frontier cannot
be committed. No discarded history can be reloaded. Every method shares the
same three queries, successful lookup oracle and per-trace verification cap.
"""
import copy
import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.rq3_frontier_scalability.run_rq3_budgeted_recovery import (
    _canonical_candidate_bytes as size, _generate_varlen_multisource_tasks,
    _eval_three_checkpoints, UncertainSlotManager, VerifierEvidence,
)


def run_one(t, method, budget, total):
    mgr = UncertainSlotManager(k_order=2)
    key = t["key"]
    attempts = 0
    peak = 0
    # Both proactive methods get at most two attempts for all writes combined.
    write_cap = 2 if total is None else min(total, 2)
    for cand in copy.deepcopy(t["cands"]):
        mgr.add_candidate(cand, auto_prune=method != "FIFO")
        pool = mgr.slots[key]
        if method == "FIFO":
            while pool and size(pool) > budget:
                pool.pop()  # seq and rank coincide on this generator
        elif size(pool) > budget and attempts < write_cap:
            if method == "Plan":
                info = mgr.proactive_reduce(key, lambda c: t["true_deps"][c.cand_id],
                                            max_attempts=write_cap-attempts)
                attempts += info["attempts"]
            elif method == "Priority":
                while size(mgr.slots[key]) > budget and attempts < write_cap:
                    c = next((x for x in mgr.slots[key] if not x.interval.is_exact), None)
                    if c is None:
                        break
                    attempts += 1
                    mgr.apply_evidence(key, VerifierEvidence(
                        c.cand_id, "L0_VERIFIED", t["true_deps"][c.cand_id]))
        used = size(mgr.slots[key])
        if used > budget:
            return "admission_failed", attempts, peak
        peak = max(peak, used)
    r = _eval_three_checkpoints(mgr.slots[key], key, t["true_deps"], t["r1"], t["r2"],
                                t["t_query"], t["gold_ids"], pre_used_calls=attempts,
                                max_total_calls=total)
    if r["false_pub"]:
        status = "wrong"
    elif r["all3_ok"]:
        status = "exact"
    elif r["hold"]:
        status = "hold"
    elif r["empty_miss"]:
        status = "empty"
    else:
        raise AssertionError(r)
    return status, r["calls"], peak


def evaluate(tasks, grid):
    for kib, total in grid:
        for method in ("FIFO", "Passive", "Priority", "Plan"):
            counts = Counter()
            for t in tasks:
                status, calls, peak = run_one(t, method, kib*1024, total)
                if peak > kib*1024 or (total is not None and calls > total):
                    raise AssertionError("cap violation")
                counts[status] += 1
                counts["attempts"] += calls
            yield dict(B_KiB=kib, V="unlimited" if total is None else total,
                       method=method, n=len(tasks), **{k: counts[k] for k in (
                           "exact", "wrong", "empty", "hold", "admission_failed", "attempts")})


if __name__ == "__main__":
    grid = [(kib, total) for kib in (2, 3, 4, 6, 8) for total in (2, None)]
    rows = list(evaluate(_generate_varlen_multisource_tasks(), grid))
    output = ROOT / "results/rq3_frontier_scalability/budgeted_recovery/prefix_caps.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
