#!/usr/bin/env python3
"""
Generate USENIX-Security publication-ready Figure 2 (Dual-Panel RQ3 Resource Efficiency):
  - Left Panel (a): Storage Budget B (KiB) vs. 3-Checkpoint Exact Recovery Rate (%)
    on 1,000 holdout variable-length multi-source expiry tasks.
  - Right Panel (b): Conversation Length T (turns) vs. Witness Recovery Rate (%)
    under fixed session cap B = 32 KiB on 108 real TriggerBench 40K dialogues.
"""
from __future__ import annotations

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "results" / "rq3_frontier_scalability" / "budgeted_recovery"


def main() -> None:
    budgets, mr_np, mr_pro, fh_fifo, fh_strict, exp_strat, first_rec = [], [], [], [], [], [], []
    with (DATA_DIR / "part_a_budget_curve.csv").open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not row["budget_bytes"]:
                continue
            b_kib = float(row["budget_bytes"]) / 1024.0
            if b_kib > 12.0:
                continue
            budgets.append(b_kib)
            mr_np.append(float(row["MemRewind_NoProactive_all3_pct"]))
            mr_pro.append(float(row["MemRewind_Proactive_all3_pct"]))
            fh_fifo.append(float(row["FullHistory_FIFO_OnDemand_all3_pct"]))
            fh_strict.append(float(row["FullHistory_Strict_OnDemand_all3_pct"]))
            exp_strat.append(float(row["ExpiryStratified_OnDemand_all3_pct"]))
            first_rec.append(float(row["FirstPlusRecent_OnDemand_all3_pct"]))

    turns, fh_32, mr_32, fh_64, mr_64 = [], [], [], [], []
    with (DATA_DIR / "part_c_long_horizon_budget.csv").open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            turns.append(int(row["T"]))
            fh_32.append(float(row["FH_32KiB_pct"]))
            mr_32.append(float(row["MR_32KiB_pct"]))
            fh_64.append(float(row["FH_64KiB_pct"]))
            mr_64.append(float(row["MR_64KiB_pct"]))

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9.5,
        "axes.labelsize": 10,
        "axes.titlesize": 10.5,
        "legend.fontsize": 8.0,
        "xtick.labelsize": 8.8,
        "ytick.labelsize": 8.8,
    })

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 3.8), dpi=300)

    ax1.plot(budgets, mr_pro, marker="o", linewidth=2.3, color="#1b5e20", label="MemRewind (+ Proactive, 0% FP)")
    ax1.plot(budgets, mr_np, marker="s", linewidth=1.8, linestyle="--", color="#2e7d32", label="MemRewind (Exact Frontier, 0% FP)")
    ax1.plot(budgets, fh_fifo, marker="^", linewidth=1.8, color="#1565c0", label="Full History (FIFO Eviction)")
    ax1.plot(budgets, fh_strict, marker="v", linewidth=1.4, linestyle=":", color="#0d47a1", label="Full History (Strict No-Evict)")
    ax1.plot(budgets, exp_strat, marker="D", linewidth=1.5, linestyle="-.", color="#e65100", label="Expiry-Stratified (up to 83.7% FP)")
    ax1.plot(budgets, first_rec, marker="x", linewidth=1.4, linestyle=":", color="#8e24aa", label="First + Recent (up to 94.0% FP)")
    ax1.axvspan(1.0, 2.2, color="#eceff1", alpha=0.65, label="Capacity-Starved Zone")
    ax1.set_title("(a) Storage Budget vs. 3-Checkpoint Recovery (n=1,000)")
    ax1.set_xlabel("Per-Slot Persistence Budget B (KiB)")
    ax1.set_ylabel("3-Checkpoint Exact Recovery (%)")
    ax1.set_xticks(budgets)
    ax1.set_ylim(-3, 105)
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(loc="lower right", frameon=True, framealpha=0.92)

    ax2.plot(turns, mr_32, marker="o", linewidth=2.3, color="#1b5e20", label="MemRewind (B = 32 KiB)")
    ax2.plot(turns, mr_64, marker="s", linewidth=1.6, linestyle="--", color="#43a047", label="MemRewind (B = 64 KiB)")
    ax2.plot(turns, fh_32, marker="^", linewidth=1.9, color="#1565c0", label="Full History FIFO (B = 32 KiB)")
    ax2.plot(turns, fh_64, marker="v", linewidth=1.6, linestyle="-.", color="#42a5f5", label="Full History FIFO (B = 64 KiB)")
    ax2.set_xscale("log")
    ax2.set_xticks(turns)
    ax2.set_xticklabels([str(t) for t in turns])
    ax2.set_title("(b) Long-Horizon Recovery under Fixed Session Budget (n=108)")
    ax2.set_xlabel("Conversation Length T (Turns, log scale)")
    ax2.set_ylabel("Earliest Clean Witness Recovery (%)")
    ax2.set_ylim(-3, 105)
    ax2.grid(True, linestyle="--", alpha=0.35)
    ax2.legend(loc="lower left", frameon=True, framealpha=0.92)

    fig.tight_layout()
    fig.savefig(DATA_DIR / "fig2_rq3_budget_and_length.pdf", bbox_inches="tight")
    fig.savefig(DATA_DIR / "fig2_rq3_budget_and_length.png", bbox_inches="tight", dpi=300)
    print(f"Saved Figure 2 to {DATA_DIR / 'fig2_rq3_budget_and_length.pdf'} and .png")


if __name__ == "__main__":
    main()
