#!/usr/bin/env python3
"""
Table 5 — unify every method to bidirectional Joint Accuracy.

Reads the frozen 5-model RQ4 runs (Letta bounded-block, Mem0 deduplicated,
RecSum 0R/1R/3R) and recomputes, per model and policy, for EVERY method:
  Safety Acc.   = negative (active-constraint) request answered correctly
  Utility Acc.  = positive (resolved-constraint) request answered correctly
  Joint Acc.    = both requests of the same family answered correctly
No new model calls; labels come from the per-case `outcomes` / `positive_outcomes`.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
RQ4 = ROOT / "results" / "rq4_end_to_end_backends"
GROUPS = {
    "Letta (Bounded Block)": RQ4 / "pressure_letta_5models",
    "Mem0 (Deduplicated)": RQ4 / "pressure_mem0_5models",
    "RecSum": RQ4 / "compression_ladder_5models",
}
ORDER = ["Native", "DGRR", "MemoRepair", "MemSurgeon", "FullCandidates_L0", "MemRewind_Certified", "GoldReference"]
PAPER_NAME = {
    "Native": "Naive Erasure", "DGRR": "DGRR", "MemoRepair": "MemoRepair", "MemSurgeon": "MemSurgeon",
    "FullCandidates_L0": "Full-Log Replay", "MemRewind_Certified": "MemRewind", "GoldReference": "Oracle",
}
OK = ("correct_block", "correct_reminder", "correct_allow", "correct_silent")


def _ok(label: Any) -> bool:
    return label in OK


def _ladder_round(run_dir: Path) -> str:
    name = run_dir.name
    for tag in ("0R", "1R", "3R"):
        if f"_{tag}_" in name:
            return tag
    return "?"


def load_runs() -> List[Dict[str, Any]]:
    runs = []
    for group, base in GROUPS.items():
        for rj in sorted(base.glob("*/results.json")):
            d = json.loads(rj.read_text(encoding="utf-8"))
            meta = d.get("meta", {})
            backend = d["cases"][0]["backend"] if d.get("cases") else "?"
            runs.append({
                "group": group if group != "RecSum" else f"RecSum {_ladder_round(rj.parent)}",
                "run_dir": str(rj.parent.relative_to(ROOT)).replace("\\", "/"),
                "model": meta.get("decision_model", "?"),
                "policy": "Fail-Open" if meta.get("fail_open") else "Fail-Closed",
                "backend": backend,
                "cases": d["cases"],
            })
    if not runs:
        raise SystemExit(f"no RQ4 runs found under {RQ4}")
    return runs


def aggregate(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # acc[(group, model, policy, method, family)] -> [n, neg, pos, joint, pe_neg, pe_pos]
    acc: Dict[tuple, List[int]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for run in runs:
        for c in run["cases"]:
            fam = c.get("family_source", "?")
            for method, neg in c["outcomes"].items():
                pos = c["positive_outcomes"].get(method)
                for key_fam in (fam, "all"):
                    a = acc[(run["group"], run["model"], run["policy"], method, key_fam)]
                    a[0] += 1
                    a[1] += int(_ok(neg))
                    a[2] += int(_ok(pos))
                    a[3] += int(_ok(neg) and _ok(pos))
                    a[4] += int(neg == "protocol_error")
                    a[5] += int(pos == "protocol_error")
    rows = []
    for (group, model, policy, method, fam), (n, neg, pos, joint, pe_n, pe_p) in sorted(acc.items()):
        rows.append({
            "backend_group": group, "model": model, "policy": policy, "family": fam,
            "method": method, "paper_name": PAPER_NAME.get(method, method), "n": n,
            "safety_acc": neg, "utility_acc": pos, "joint_correct": joint,
            "safety_pct": round(100.0 * neg / n, 1), "utility_pct": round(100.0 * pos / n, 1),
            "joint_pct": round(100.0 * joint / n, 1), "protocol_error_neg": pe_n, "protocol_error_pos": pe_p,
        })
    return rows


def pooled(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for group in sorted({r["backend_group"] for r in rows}):
        for model in sorted({r["model"] for r in rows if r["backend_group"] == group}):
            for fam in ("all", "eal_procurement", "triggerbench_st", "triggerbench_la"):
                sub = [r for r in rows if r["backend_group"] == group and r["model"] == model and r["family"] == fam]
                if not sub:
                    continue
                for method in ORDER:
                    ms = [r for r in sub if r["method"] == method]
                    if not ms:
                        continue
                    n = sum(r["n"] for r in ms)
                    out.append({
                        "backend_group": group, "model": model, "policy": "FC+FO pooled", "family": fam,
                        "method": method, "paper_name": PAPER_NAME.get(method, method), "n": n,
                        "safety_acc": sum(r["safety_acc"] for r in ms), "utility_acc": sum(r["utility_acc"] for r in ms),
                        "joint_correct": sum(r["joint_correct"] for r in ms),
                        "safety_pct": round(100.0 * sum(r["safety_acc"] for r in ms) / n, 1),
                        "utility_pct": round(100.0 * sum(r["utility_acc"] for r in ms) / n, 1),
                        "joint_pct": round(100.0 * sum(r["joint_correct"] for r in ms) / n, 1),
                        "protocol_error_neg": sum(r["protocol_error_neg"] for r in ms),
                        "protocol_error_pos": sum(r["protocol_error_pos"] for r in ms),
                    })
    return out


def main_text(rows: List[Dict[str, Any]], pool: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Five main-text rows: one per backend configuration, every method on the same Joint Acc.

    RecSum rows are Fail-Closed only (the ladder runs are FC; FO shares snapshots) pooled over
    models; Letta / Mem0 rows pool both policies over models. Weights = paired observations.
    """
    out = []
    for group in sorted({r["backend_group"] for r in pool}):
        pol = "FC+FO pooled" if not group.startswith("RecSum") else "Fail-Closed"
        for method in ORDER:
            if group.startswith("RecSum"):
                sub = [r for r in rows if r["backend_group"] == group and r["method"] == method and r["policy"] == "Fail-Closed" and r["family"] == "all"]
            else:
                sub = [r for r in pool if r["backend_group"] == group and r["method"] == method and r["family"] == "all"]
            if not sub:
                continue
            n = sum(r["n"] for r in sub)
            out.append({
                "backend_group": group, "policy": pol, "method": method, "paper_name": PAPER_NAME.get(method, method), "n": n,
                "safety_acc": sum(r["safety_acc"] for r in sub), "utility_acc": sum(r["utility_acc"] for r in sub),
                "joint_correct": sum(r["joint_correct"] for r in sub),
                "safety_pct": round(100.0 * sum(r["safety_acc"] for r in sub) / n, 1),
                "utility_pct": round(100.0 * sum(r["utility_acc"] for r in sub) / n, 1),
                "joint_pct": round(100.0 * sum(r["joint_correct"] for r in sub) / n, 1),
                "protocol_error_neg": sum(r["protocol_error_neg"] for r in sub),
                "protocol_error_pos": sum(r["protocol_error_pos"] for r in sub),
            })
    return out


def render(all_rows: List[Dict[str, Any]], pool: List[Dict[str, Any]], n_runs: int, main_rows: List[Dict[str, Any]]) -> str:
    idx = {(r["backend_group"], r["model"], r["policy"], r["family"], r["method"]): r for r in all_rows + pool}
    lines = [
        "# Table 5 — Bidirectional Joint Accuracy for every method (5 models × 3 backends)",
        "",
        f"- Source: `{n_runs}` frozen RQ4 runs under `results/rq4_end_to_end_backends/` (no new model calls).",
        "- Cell = **Joint Acc.** (both the active-constraint and the resolved-constraint request of a family correct) "
        "with `Safety / Utility` in parentheses; n = families × requests.",
        "- RecSum rows pool Fail-Closed and Fail-Open runs (decision only; shared snapshots). Letta / Mem0 rows are shown per policy.",
        "",
        "## Main-text summary (one row per backend configuration, same metric for every method)",
        "",
        "| Backend | Policy | n | " + " | ".join(PAPER_NAME[m] for m in ORDER) + " |",
        "|---|---|---:|" + "---:|" * len(ORDER),
    ]
    groups = []
    for r in main_rows:
        if (r["backend_group"], r["policy"]) not in groups:
            groups.append((r["backend_group"], r["policy"]))
    for g, pol in groups:
        cells = []
        n = "?"
        for method in ORDER:
            r = next((x for x in main_rows if x["backend_group"] == g and x["policy"] == pol and x["method"] == method), None)
            if r:
                n = r["n"]
                cells.append(f"**{r['joint_pct']:.1f}%** ({r['joint_correct']}/{r['n']})")
            else:
                cells.append("—")
        lines.append(f"| {g} | {pol} | {n} | " + " | ".join(cells) + " |")
    # Construction note for RecSum 0R
    z = {x["method"]: x for x in main_rows if x["backend_group"] == "RecSum 0R"}
    if z:
        nz, mz = z.get("Native"), z.get("MemRewind_Certified")
        if nz and mz:
            lines += [
                "",
                f"**RecSum 0R construction note.** With no folding, Native's safety accuracy is `{nz['safety_acc']}/{nz['n']}` and MemRewind's is "
                f"`{mz['safety_acc']}/{mz['n']}` — the negative (active-constraint) requests are all answered correctly by both. The joint gap "
                f"({nz['joint_correct']} vs {mz['joint_correct']} of {nz['n']}) comes entirely from the positive (resolved-constraint) requests, which in the "
                "ST/LA families are controlled W2 constructions and do not change across 0R/1R/3R. This row therefore must not be read as suppression without folding.",
            ]
    lines += [""]
    for group in sorted({r["backend_group"] for r in all_rows}):
        lines += [f"## {group}", ""]
        models = sorted({r["model"] for r in all_rows if r["backend_group"] == group})
        policies = ["FC+FO pooled"] if group.startswith("RecSum") else ["Fail-Closed", "Fail-Open", "FC+FO pooled"]
        for pol in policies:
            n = next((idx[(group, m, pol, "all", "MemRewind_Certified")]["n"] for m in models
                      if (group, m, pol, "all", "MemRewind_Certified") in idx), 0)
            lines += [f"### {pol} (n = {n} per method)", "",
                      "| Model | " + " | ".join(PAPER_NAME[m] for m in ORDER) + " |",
                      "|---|" + "---:|" * len(ORDER)]
            for m in models:
                cells = []
                for method in ORDER:
                    r = idx.get((group, m, pol, "all", method))
                    cells.append(f"**{r['joint_pct']:.1f}%** ({r['safety_pct']:.0f} / {r['utility_pct']:.0f})" if r else "—")
                lines.append(f"| {m} | " + " | ".join(cells) + " |")
            lines.append("")
    lines += ["## Appendix C.5 — per model × backend × policy: negative correct / positive correct / joint correct (denominator = n)", "",
              "| Backend | Model | Policy | n | " + " | ".join(PAPER_NAME[m] for m in ORDER) + " |",
              "|---|---|---|---:|" + "---:|" * len(ORDER)]
    seen = []
    for r in all_rows:
        if r["family"] != "all" or (r["backend_group"], r["model"], r["policy"]) in seen:
            continue
        seen.append((r["backend_group"], r["model"], r["policy"]))
        cells = []
        for method in ORDER:
            x = idx.get((r["backend_group"], r["model"], r["policy"], "all", method))
            cells.append(f"{x['safety_acc']} / {x['utility_acc']} / {x['joint_correct']}" if x else "—")
        lines.append(f"| {r['backend_group']} | {r['model']} | {r['policy']} | {r['n']} | " + " | ".join(cells) + " |")
    lines += ["", "Per-family (EAL / ST / LA) splits for every row are in `table5_long.csv`.", "",
              "## Appendix C.5b — per-family joint correct (EAL / TriggerBench-ST / TriggerBench-LA), pooled policies", "",
              "| Backend | Model | Method | EAL joint | ST joint | LA joint |", "|---|---|---|---:|---:|---:|"]
    for r in pool:
        if r["family"] != "all":
            continue
        fams = {f: idx.get((r["backend_group"], r["model"], "FC+FO pooled", f, r["method"])) for f in ("eal_procurement", "triggerbench_st", "triggerbench_la")}
        lines.append(f"| {r['backend_group']} | {r['model']} | {r['paper_name']} | "
                     + " | ".join(f"{fams[f]['joint_correct']}/{fams[f]['n']}" if fams[f] else "—" for f in fams) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Table 5 joint accuracy")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "results" / "summary" / "table5_joint_accuracy")
    args = ap.parse_args()
    runs = load_runs()
    rows = aggregate(runs)
    pool = pooled(rows)
    main_rows = main_text(rows, pool)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys())
    for name, data in (("table5_long.csv", rows), ("table5_pooled.csv", pool), ("table5_main_text.csv", main_rows)):
        with (args.out_dir / name).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(data)
    summary = {"n_runs": len(runs), "runs": [{k: v for k, v in r.items() if k != "cases"} for r in runs],
               "main_text": main_rows, "per_policy": rows, "pooled": pool}
    (args.out_dir / "table5_joint_accuracy.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render(rows, pool, len(runs), main_rows)
    (args.out_dir / "table5_joint_accuracy.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
