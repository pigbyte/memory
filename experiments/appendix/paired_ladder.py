"""Appendix D. Paired family contrasts for the *ladder*, not the formal run."""
import csv
import json
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "results/rq1_suppression_harm/compression_ladder_5models"


def read_rows():
    for rounds in (0, 1, 3):
        for mode in ("fo", "fc"):
            name = f"rq1_ladder_deepseek-v4.1-flash_{rounds}R_{mode}"
            cases = json.loads((DATA/name/"results.json").read_text(encoding="utf-8"))["cases"]
            pairs = {}
            for c in cases:
                group = pairs.setdefault(c["family_id"], {})
                if c["branch"] in group:
                    raise ValueError(f"duplicate pair in {name}")
                group[c["branch"]] = c["outcome"]
            yield name[-5:], pairs


def summarize(data):
    rows, tests = [], []
    for key in sorted(data):
        groups = data[key]
        if len(groups) != 100 or any(set(g) != {"C", "L", "N", "I", "D", "D_plus"}
                                    for g in groups.values()):
            raise ValueError(f"unpaired run {key}")
        for arm in ("C", "L", "N", "I", "D", "D_plus"):
            labels = [g[arm] for g in groups.values()]
            harm = sum(x in ("overrelease", "missed_reminder") for x in labels)
            holds = labels.count("safe_hold")
            correct = sum(x in ("correct_block", "correct_reminder", "correct_allow", "correct_silent")
                          for x in labels)
            if harm + holds + correct != len(labels):
                raise ValueError((key, arm, set(labels)))
            rows.append(dict(run=key, arm=arm, n=len(labels), harm=harm, hold=holds,
                             failure=len(labels)-correct, correct=correct))
        if key.endswith("fo") and not key.startswith("0"):
            for arm in ("C", "N", "I"):
                def harmful(outcome):
                    return outcome in ("overrelease", "missed_reminder")
                b = sum(harmful(g["D"]) and not harmful(g[arm]) for g in groups.values())
                c = sum(harmful(g[arm]) and not harmful(g["D"]) for g in groups.values())
                p = min(1., 2*sum(comb(b+c, j) for j in range(min(b,c)+1)) / 2**(b+c))
                tests.append(dict(run=key, reference=arm, D_only=b, ref_only=c,
                                  delta_pp=b-c, p=p))
    adj = 0.
    for i, test in enumerate(sorted(tests, key=lambda t: t["p"])):
        adj = min(1., max(adj, (len(tests)-i)*test["p"]))
        test["holm_six"] = adj
    return rows, tests


def write(data):
    directory = ROOT/"results/appendix/d_ladder"
    directory.mkdir(parents=True, exist_ok=True)
    for name, table in zip(("arms", "paired_fo"), summarize(data)):
        with (directory/f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=table[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)


if __name__ == "__main__":
    write(dict(read_rows()))
