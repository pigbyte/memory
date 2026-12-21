"""Figure 2. Full checkpoint-budget grid and actual long-horizon withdrawal."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DATA = Path(__file__).resolve().parents[2] / "results/rq3_frontier_scalability/budgeted_recovery"


def read(name):
    with (DATA/name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    grid = [r for r in read("part_a_budget_curve.csv") if r["budget_bytes"]]
    long = read("part_c_long_horizon_budget.csv")
    budgets = [int(r["budget_bytes"])//1024 for r in grid]
    turns = [int(r["T"]) for r in long]
    fig, (a, b) = plt.subplots(1, 2, figsize=(10.6, 3.95))
    fig.subplots_adjust(left=.07, right=.98, bottom=.29, top=.84, wspace=.29)
    colors = ["#162e54", "#008473", "#bb501c", "#66558d"]
    styles = ["o-", "s--", "^--", "D:"]
    for i, (key, label) in enumerate([
        ("MemRewind_Proactive", "MemRewind + proactive"),
        ("MemRewind_NoProactive", "MemRewind"),
        ("FullHistory_FIFO_OnDemand", "FIFO + on-demand"),
        ("FullHistory_Strict_OnDemand", "Full history, no eviction"),
    ]):
        a.plot(budgets, [float(r[key+"_all3_pct"]) for r in grid], styles[i],
               label=label, color=colors[i], linewidth=2, markersize=5, mfc="white")
    for i, (key, label) in enumerate([
        ("MR_32KiB", "MemRewind, 32 KiB"),
        ("FH_32KiB", "FIFO, 32 KiB"),
        ("FH_64KiB", "FIFO, 64 KiB"),
        ("FH_128KiB", "FIFO, 128 KiB"),
    ]):
        b.plot(turns, [float(r[key+"_pct"]) for r in long], styles[i], label=label,
               color=colors[[0,2,1,3][i]], linewidth=2, markersize=5, mfc="white")
    for ax, points, title, xlabel, ylabel in [
        (a, budgets, "(a) Mixed expiry and two revocations", "Candidate budget at handoff (KiB)",
         "All three states correct (%)"),
        (b, turns, "(b) Recovery of an early constraint", "Prefix length (messages)",
         "Correct after revocation (%)"),
    ]:
        ax.set_xscale("log")
        ax.minorticks_off()
        ax.set_xticks(points, [str(x) for x in points])
        ax.set_ylim(-4, 105)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=9)
        ax.grid(axis="y", linewidth=.65, alpha=.35)
        ax.set_title(title, fontsize=11, loc="left", pad=14, weight="bold")
        ax.set_xlabel(xlabel, fontsize=10)
        ax.set_ylabel(ylabel, fontsize=10)
        ax.legend(loc="upper center", ncol=2, fontsize=8.7, frameon=False,
                  columnspacing=1, bbox_to_anchor=(.5, -.21))
    a.annotate("79.8%", (3, 79.8), xytext=(-21, 13), textcoords="offset points",
               ha="center", fontsize=9, color=colors[0], weight="bold")
    b.text(1020, 87, "108 / 108", ha="right", color=colors[0], fontsize=9)
    for suffix in ("pdf", "png"):
        fig.savefig(DATA / ("fig2_rq3_budget_and_length."+suffix), dpi=240, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
