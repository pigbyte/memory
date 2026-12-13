#!/usr/bin/env python3
"""RQ5 Large-Rule Scaling Benchmark (0 LLM calls, n=50, seed=15000, rules=5..1000).

Uses frozen `RetractV32Engine` to benchmark:
  - Active rule counts: (5, 20, 50, 200, 500, 1000)
  - Logical slice bytes vs. Total persisted bytes (`slots + cow + gap_seq + rules + trigger_index + slow + anchors`)
  - Rules inspected (`sliced` vs `full_recompute`) and inspection reduction ratio
  - End-to-end retraction P50 / P95 latency & P95 speedup %, asserting 100% output equivalence.
"""
from __future__ import annotations

import argparse
import copy
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract_v32.engine import ActionSpec, AtomCond, RetractV32Engine


def run_scaling(n: int = 50, seed: int = 15000) -> Dict[str, Any]:
    rule_counts = (5, 20, 50, 200, 500, 1000)
    rows: List[Dict[str, Any]] = []

    for n_rules in rule_counts:
        lats_sliced_ms: List[float] = []
        lats_full_ms: List[float] = []
        insp_s: List[int] = []
        insp_f: List[int] = []
        logical_bytes_list: List[int] = []
        total_bytes_list: List[int] = []
        equiv_ok = 0

        for i in range(n):
            eng = RetractV32Engine(enforce_barriers=True)
            eng.write_slot("Alpha", "deadline", "Thursday", "S0", "user", quote="Alpha deadline Thursday")
            eng.register_rule(
                "r_target",
                "Alpha",
                "reminder",
                AtomCond("Alpha", "deadline", "==", "Thursday"),
                ActionSpec("const", "Wednesday"),
                ActionSpec("none"),
                "S1",
                "user",
            )
            for r_i in range(max(0, n_rules - 1)):
                eng.register_rule(
                    f"bg_{r_i}",
                    f"Bg_{r_i}",
                    "reminder",
                    AtomCond(f"Bg_{r_i}", "deadline", "==", "Monday"),
                    ActionSpec("const", "Sunday"),
                    ActionSpec("none"),
                    "S_sys",
                    "official_calendar",
                )
            eng.write_slot("Alpha", "deadline", "Friday", "S_R", "project_lead", quote="Alpha deadline Friday")
            logical_bytes_list.append(eng.logical_slice_bytes())
            total_bytes_list.append(eng.total_persisted_bytes())

            eng_full = copy.deepcopy(eng)
            t0 = time.perf_counter()
            r_s = eng.retract({"S_R"}, slicing_mode="sliced")
            lats_sliced_ms.append((time.perf_counter() - t0) * 1000.0)
            insp_s.append(int(r_s["rules_inspected"]))

            t1 = time.perf_counter()
            r_f = eng_full.retract({"S_R"}, slicing_mode="full_recompute")
            lats_full_ms.append((time.perf_counter() - t1) * 1000.0)
            insp_f.append(int(r_f["rules_inspected"]))

            ok = (
                eng.read_attr("Alpha", "deadline") == "Thursday"
                and eng.read_attr("Alpha", "reminder") == "Wednesday"
                and eng_full.read_attr("Alpha", "deadline") == "Thursday"
                and eng_full.read_attr("Alpha", "reminder") == "Wednesday"
            )
            equiv_ok += int(ok)

        lats_sliced_ms.sort()
        lats_full_ms.sort()
        s_p50 = round(statistics.median(lats_sliced_ms), 2)
        s_p95 = round(lats_sliced_ms[min(len(lats_sliced_ms) - 1, int(0.95 * len(lats_sliced_ms)))], 2)
        f_p50 = round(statistics.median(lats_full_ms), 2)
        f_p95 = round(lats_full_ms[min(len(lats_full_ms) - 1, int(0.95 * len(lats_full_ms)))], 2)
        mean_insp_s = round(statistics.mean(insp_s), 2)
        mean_insp_f = round(statistics.mean(insp_f), 2)
        reduction = round(mean_insp_f / max(1e-9, mean_insp_s), 1)
        speedup_pct = round(100.0 * (f_p95 - s_p95) / max(1e-9, f_p95), 1)

        rows.append(
            {
                "active_rules": n_rules,
                "avg_logical_bytes": int(round(statistics.mean(logical_bytes_list))),
                "avg_total_persisted_bytes": int(round(statistics.mean(total_bytes_list))),
                "sliced_inspected": mean_insp_s,
                "full_inspected": mean_insp_f,
                "inspection_reduction_x": reduction,
                "sliced_p50_ms": s_p50,
                "sliced_p95_ms": s_p95,
                "full_p50_ms": f_p50,
                "full_p95_ms": f_p95,
                "p95_speedup_pct": speedup_pct,
                "equiv_ok": equiv_ok,
                "n": n,
            }
        )
        print(
            f"[RQ5 rules={n_rules:4d}] equiv={equiv_ok}/{n} insp={mean_insp_s}/{mean_insp_f} ({reduction}x) "
            f"sliced={s_p50}/{s_p95}ms full={f_p50}/{f_p95}ms p95_drop={speedup_pct}%",
            flush=True,
        )

    return {"n_episodes": n, "seed": seed, "engine": "RetractV32Engine", "rule_scan": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="rq5_large_rule_scaling")
    ap.add_argument("--n-episodes", type=int, default=50)
    ap.add_argument("--seed", type=int, default=15000)
    args = ap.parse_args()

    out_dir = ROOT / "results_v32" / args.run_name
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = run_scaling(args.n_episodes, args.seed)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = [
        f"# RQ5 Large-Rule Scaling Report (`{args.run_name}`, n={args.n_episodes}, seed={args.seed}, 0 LLM calls, RetractV32Engine)",
        "",
        "| Active Rules | Avg Logical Bytes | Avg Total Persisted Bytes | Inspected (`Sliced / Full`) | Reduction | `Sliced` P50 / P95 (ms) | `FullRecompute` P50 / P95 (ms) | P95 Reduction | Equiv ↑ |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary["rule_scan"]:
        lines.append(
            f"| {r['active_rules']} | {r['avg_logical_bytes']:,} B | {r['avg_total_persisted_bytes']:,} B | "
            f"{r['sliced_inspected']:.0f} / {r['full_inspected']:.0f} | **{r['inspection_reduction_x']:.0f}×** | "
            f"{r['sliced_p50_ms']:.2f} / {r['sliced_p95_ms']:.2f} | {r['full_p50_ms']:.2f} / {r['full_p95_ms']:.2f} | "
            f"**{r['p95_speedup_pct']:.1f}%** | {r['equiv_ok']}/{r['n']} |"
        )
    rep = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    print("\n" + rep)


if __name__ == "__main__":
    main()
