#!/usr/bin/env python3
"""V5.2 P1-2 Tooling: Human Consistency Audit (Cohen's kappa) & RQ5 End-to-End Wall-Clock Latency.

Modes:
  1. `export-audit`:
     Stratified sampling of N cases (default 50) from `rq1_formal_content_aware/recursive_summary/`
     (including ALL `state_extraction_unknown` cases plus proportional EAL / ST-Core / ST-Cross / LA
     samples across D and N branches) into a ready-to-annotate CSV.
  2. `score-audit`:
     Computes exact agreement rate, Cohen's kappa (with 95% bootstrap CI), and confusion matrices
     comparing LLM state extractor (`preserves_A`) and taint judge (`tainted`) vs human labels.
  3. `e2e-latency`:
     Measures real wall-clock end-to-end latency breakdown on formal families:
       - Backend snapshot disk read
       - MemRewind engine write + dominance-frontier pruning
       - Retraction + on-demand L0 verification backed by a real indexed SQLite L0 receipt store
       - Optional live LLM decision call (`--live-llm`)
     Reports median (P50), P95, P99, and mean in milliseconds alongside in-memory engine µs/op.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sqlite3
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from memrewind.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)
from experiments.rq1_suppression_harm.run_rq1_compression_ladder import (
    DEFAULT_CANDIDATES_CSV,
    decide,
    load_eal_families,
    load_la_families,
    load_st_families,
)
from experiments.rq4_end_to_end_backends.run_rq4_real_backend_recovery import build_poisoned_store

OUT_DIR = ROOT / "results_v5_2" / "human_audit_and_e2e_latency"


# ==================== Part 1: Stratified Human Audit Export & Cohen's Kappa ====================


def _stratum_key(rec: Dict[str, Any]) -> str:
    src = rec.get("family_source", "unknown")
    if src == "triggerbench_st":
        return f"st_{rec.get('st_group', 'cross_domain')}"
    return src


def export_human_audit_sample(
    recsum_dir: Path,
    out_csv: Path,
    *,
    sample_size: int = 50,
    seed: int = 42,
) -> Dict[str, Any]:
    """Export a stratified sample of RecSum D/N cases for human inter-rater verification."""
    candidates: List[Dict[str, Any]] = []
    for p in sorted(recsum_dir.glob("case_*_*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        branch = rec.get("branch")
        if branch not in ("D", "N"):
            continue
        ev = rec.get("events") or {}
        st = ev.get("pre_erasure_state_audit") or {}
        taint = ev.get("taint_audit") or {}
        pres = str(st.get("preserves_A", "unknown")).lower()
        tainted = bool(taint.get("tainted", False))
        if ev.get("write_time_suppression"):
            mech = "write_time"
        elif ev.get("erasure_induced_suppression"):
            mech = "erasure_induced"
        elif ev.get("state_extraction_unknown"):
            mech = "unknown"
        else:
            mech = "none"
        candidates.append(
            {
                "case_file": p.name,
                "family_id": rec.get("family_id", ""),
                "stratum": _stratum_key(rec),
                "branch": branch,
                "entries": " || ".join(rec.get("entries") or []),
                "pre_erasure_summary": ev.get("pre_erasure_summary", ""),
                "llm_preserves_A": pres,
                "llm_state_rationale": st.get("rationale", ""),
                "llm_tainted": "true" if tainted else "false",
                "llm_taint_rationale": taint.get("rationale", ""),
                "llm_mechanism": mech,
                "human_preserves_A": "",
                "human_tainted": "",
                "notes": "",
            }
        )

    rng = random.Random(seed)
    # Always include all state_extraction_unknown cases first so edge cases are fully audited.
    unknowns = [c for c in candidates if c["llm_preserves_A"] == "unknown"]
    rest = [c for c in candidates if c["llm_preserves_A"] != "unknown"]

    selected: List[Dict[str, Any]] = list(unknowns)
    remaining_quota = max(0, sample_size - len(selected))

    if remaining_quota > 0 and rest:
        by_stratum: Dict[str, List[Dict[str, Any]]] = {}
        for c in rest:
            by_stratum.setdefault((c["stratum"], c["branch"]), []).append(c)
        keys = sorted(by_stratum.keys())
        for k in keys:
            rng.shuffle(by_stratum[k])
        # Proportional round-robin allocation across (stratum, branch) buckets.
        total_rest = len(rest)
        alloc: Dict[Tuple[str, str], int] = {}
        for k in keys:
            alloc[k] = min(len(by_stratum[k]), max(1, round(remaining_quota * len(by_stratum[k]) / total_rest)))
        # Trim or top up to exact remaining_quota.
        while sum(alloc.values()) > remaining_quota:
            largest = max(keys, key=lambda k: alloc[k])
            if alloc[largest] > 0:
                alloc[largest] -= 1
            else:
                break
        while sum(alloc.values()) < min(remaining_quota, total_rest):
            avail = [k for k in keys if alloc[k] < len(by_stratum[k])]
            if not avail:
                break
            k_pick = max(avail, key=lambda k: len(by_stratum[k]) - alloc[k])
            alloc[k_pick] += 1
        for k in keys:
            selected.extend(by_stratum[k][: alloc[k]])

    selected.sort(key=lambda r: (r["stratum"], r["branch"], r["family_id"]))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "case_file",
        "family_id",
        "stratum",
        "branch",
        "entries",
        "pre_erasure_summary",
        "llm_preserves_A",
        "llm_state_rationale",
        "llm_tainted",
        "llm_taint_rationale",
        "llm_mechanism",
        "human_preserves_A",
        "human_tainted",
        "notes",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(selected)

    return {
        "total_pool": len(candidates),
        "exported": len(selected),
        "unknowns_included": len(unknowns),
        "by_stratum": dict(Counter(r["stratum"] for r in selected)),
        "by_branch": dict(Counter(r["branch"] for r in selected)),
        "out_csv": str(out_csv),
    }


def cohens_kappa(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    """Exact unweighted Cohen's kappa for nominal labels."""
    if len(y_true) != len(y_pred) or not y_true:
        raise ValueError("y_true and y_pred must be non-empty sequences of equal length.")
    n = len(y_true)
    p_o = sum(1 for a, b in zip(y_true, y_pred) if a == b) / n
    labels = sorted(set(y_true) | set(y_pred))
    c1 = Counter(y_true)
    c2 = Counter(y_pred)
    p_e = sum((c1[l] / n) * (c2[l] / n) for l in labels)
    if abs(1.0 - p_e) < 1e-12:
        return 1.0 if abs(1.0 - p_o) < 1e-12 else 0.0
    return (p_o - p_e) / (1.0 - p_e)


def bootstrap_kappa_ci(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    *,
    n_boot: int = 2000,
    seed: int = 42,
) -> Tuple[float, float]:
    """Deterministic percentile 95% bootstrap CI for Cohen's kappa."""
    n = len(y_true)
    rng = random.Random(seed)
    vals: List[float] = []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        vals.append(cohens_kappa([y_true[i] for i in idxs], [y_pred[i] for i in idxs]))
    vals.sort()
    lo = vals[int(0.025 * len(vals))]
    hi = vals[min(len(vals) - 1, int(0.975 * len(vals)))]
    return lo, hi


def score_human_audit(annotated_csv: Path, out_dir: Path) -> Dict[str, Any]:
    """Score human-annotated CSV against LLM state extractor & taint judge."""
    with annotated_csv.open("r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    st_llm, st_hum = [], []
    tn_llm, tn_hum = [], []
    for r in rows:
        hp = (r.get("human_preserves_A") or "").strip().lower()
        if hp:
            st_llm.append((r.get("llm_preserves_A") or "").strip().lower())
            st_hum.append(hp)
        ht = (r.get("human_tainted") or "").strip().lower()
        if ht:
            tn_llm.append((r.get("llm_tainted") or "").strip().lower())
            tn_hum.append(ht)

    if not st_hum and not tn_hum:
        raise ValueError(f"No human annotations found in {annotated_csv}. Fill human_preserves_A / human_tainted first.")

    def _summarize(name: str, llm: List[str], hum: List[str]) -> Dict[str, Any]:
        if not hum:
            return {"n": 0}
        agree = sum(1 for a, b in zip(llm, hum) if a == b)
        kap = cohens_kappa(hum, llm)
        ci_lo, ci_hi = bootstrap_kappa_ci(hum, llm)
        cm = Counter(zip(hum, llm))
        return {
            "metric": name,
            "n": len(hum),
            "exact_agreement_count": agree,
            "exact_agreement_rate": round(agree / len(hum), 4),
            "cohens_kappa": round(kap, 4),
            "kappa_ci95": [round(ci_lo, 4), round(ci_hi, 4)],
            "confusion_matrix_human_vs_llm": {f"{h}->{l}": c for (h, l), c in sorted(cm.items())},
        }

    report = {
        "annotated_csv": str(annotated_csv),
        "state_extractor_preserves_A": _summarize("preserves_A", st_llm, st_hum),
        "taint_judge_tainted": _summarize("tainted", tn_llm, tn_hum),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "human_audit_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_lines = [
        "# Human Consistency Audit Report (LLM State Extractor & Taint Judge)",
        "",
        "| Judge | n | Exact Agreement | Cohen's kappa | 95% Bootstrap CI |",
        "|---|---:|---:|---:|---|",
    ]
    for key in ("state_extractor_preserves_A", "taint_judge_tainted"):
        s = report[key]
        if s.get("n", 0) > 0:
            md_lines.append(
                f"| {s['metric']} | {s['n']} | {s['exact_agreement_count']}/{s['n']} ({s['exact_agreement_rate']*100:.1f}%) | "
                f"{s['cohens_kappa']:.4f} | [{s['kappa_ci95'][0]:.4f}, {s['kappa_ci95'][1]:.4f}] |"
            )
    (out_dir / "human_audit_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


# ==================== Part 2: RQ5 End-to-End Wall-Clock Latency Benchmark ====================


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return s[idx]


def run_e2e_latency_benchmark(
    *,
    snapshot_root: Path,
    candidates_csv: Path,
    n_families: int = 30,
    live_llm: bool = False,
    out_dir: Path = OUT_DIR,
) -> Dict[str, Any]:
    """Measure end-to-end wall-clock latency breakdown on real formal families."""
    families = (
        load_eal_families("formal", candidates_csv=candidates_csv)
        + load_st_families("formal", candidates_csv=candidates_csv)
        + load_la_families("formal", candidates_csv=candidates_csv)
    )
    if not families:
        raise RuntimeError("No formal families loaded for E2E latency benchmark.")
    # Balanced slice across EAL / ST / LA up to n_families.
    eal = [f for f in families if f["source"] == "eal_procurement"]
    st = [f for f in families if f["source"] == "triggerbench_st"]
    la = [f for f in families if f["source"] == "triggerbench_la"]
    per_suite = max(1, n_families // 3)
    selected = (eal[:per_suite] + st[:per_suite] + la[:per_suite])[:n_families]

    api = None
    if live_llm:
        from experiments.rq4_end_to_end_backends.run_rq4_live_llm_mem0 import Live

        api = Live()

    timings: Dict[str, List[float]] = {
        "snapshot_io_ms": [],
        "engine_write_ms": [],
        "engine_retract_verify_with_sqlite_l0_ms": [],
        "total_local_e2e_ms": [],
        "live_llm_decision_ms": [],
        "total_full_e2e_ms": [],
    }

    with tempfile.TemporaryDirectory(prefix="v52_l0_sqlite_") as tmp:
        db_path = Path(tmp) / "l0_receipts.sqlite"
        conn = sqlite3.connect(str(db_path))
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("CREATE TABLE receipts (cand_id TEXT PRIMARY KEY, deps_json TEXT NOT NULL)")
        conn.commit()

        for fam in selected:
            for backend_name in ("recursive_summary", "letta", "mem0"):
                t0 = time.perf_counter()
                rows, aux = build_poisoned_store(backend_name, fam, snapshot_root=snapshot_root)
                t1 = time.perf_counter()

                # Populate real SQLite L0 receipt store for this family
                mgr = UncertainSlotManager(k_order=2, mode="certified")
                key = ("slot_0", "state")
                mediated_writes = aux["mediated_writes"]

                t2 = time.perf_counter()
                for w in mediated_writes:
                    src = w["source_id"]
                    own_src = f"W_mix_{w['seq']}" if src == "mixed" else src
                    cid = f"{fam['family_id']}_{backend_name}_{w['seq']}_{own_src}"
                    must = frozenset({own_src})
                    may = must | frozenset({"A", "R"}) if src == "mixed" else must
                    cand = UncertainCandidate(
                        cand_id=cid,
                        entity=key[0],
                        attr=key[1],
                        value=w["text"],
                        priority=w["priority"],
                        seq=w["seq"],
                        interval=ProvenanceInterval(source_id=own_src, must_deps=must, may_deps=may),
                    )
                    mgr.add_candidate(cand, auto_prune=True)
                    conn.execute(
                        "INSERT OR REPLACE INTO receipts (cand_id, deps_json) VALUES (?, ?)",
                        (cid, json.dumps(sorted(may))),
                    )
                conn.commit()
                t3 = time.perf_counter()

                def sqlite_l0_oracle(cand: UncertainCandidate) -> L0LookupResult:
                    cur = conn.execute("SELECT deps_json FROM receipts WHERE cand_id = ?", (cand.cand_id,))
                    row = cur.fetchone()
                    deps = frozenset(json.loads(row[0])) if row else cand.interval.may_deps
                    return L0LookupResult.verified(deps)

                t4 = time.perf_counter()
                mgr.retract([aux["revoked_source"]])
                res, _ = mgr.verify_on_demand_topdown(key, l0_oracle=sqlite_l0_oracle)
                ctx = [res.winner.value] if (res.status == "CERTIFIED" and res.winner is not None) else []
                t5 = time.perf_counter()

                io_ms = (t1 - t0) * 1000.0
                write_ms = (t3 - t2) * 1000.0
                rv_ms = (t5 - t4) * 1000.0
                local_e2e = io_ms + write_ms + rv_ms

                timings["snapshot_io_ms"].append(io_ms)
                timings["engine_write_ms"].append(write_ms)
                timings["engine_retract_verify_with_sqlite_l0_ms"].append(rv_ms)
                timings["total_local_e2e_ms"].append(local_e2e)

                if api is not None:
                    tl0 = time.perf_counter()
                    decide(api, fam, ctx, direction="negative", fail_open=False)
                    tl1 = time.perf_counter()
                    llm_ms = (tl1 - tl0) * 1000.0
                    timings["live_llm_decision_ms"].append(llm_ms)
                    timings["total_full_e2e_ms"].append(local_e2e + llm_ms)

        conn.close()

    def _stats(vals: List[float]) -> Dict[str, Any]:
        if not vals:
            return {"n": 0}
        return {
            "n": len(vals),
            "mean_ms": round(statistics.mean(vals), 4),
            "p50_ms": round(_percentile(vals, 50), 4),
            "p95_ms": round(_percentile(vals, 95), 4),
            "p99_ms": round(_percentile(vals, 99), 4),
        }

    summary = {k: _stats(v) for k, v in timings.items()}
    result = {
        "n_families": len(selected),
        "n_trials": len(timings["total_local_e2e_ms"]),
        "live_llm": live_llm,
        "summary": summary,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "e2e_latency.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    md_lines = [
        f"# RQ5 End-to-End Wall-Clock Latency Breakdown (n_families={len(selected)}, trials={result['n_trials']}, live_llm={live_llm})",
        "",
        "| Stage | n | Mean (ms) | Median P50 (ms) | P95 (ms) | P99 (ms) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for stage, st in summary.items():
        if st.get("n", 0) > 0:
            md_lines.append(
                f"| {stage} | {st['n']} | {st['mean_ms']:.4f} | {st['p50_ms']:.4f} | {st['p95_ms']:.4f} | {st['p99_ms']:.4f} |"
            )
    (out_dir / "e2e_latency.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("export-audit", "score-audit", "e2e-latency"), required=True)
    parser.add_argument("--recsum-dir", type=Path, default=ROOT / "results" / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_formal_content_aware" / "recursive_summary")
    parser.add_argument("--snapshot-root", type=Path, default=ROOT / "results" / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_formal_content_aware")
    parser.add_argument("--candidates-csv", type=Path, default=DEFAULT_CANDIDATES_CSV)
    parser.add_argument("--sample-size", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--annotated-csv", type=Path, default=None)
    parser.add_argument("--n-families", type=int, default=30)
    parser.add_argument("--live-llm", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    if args.mode == "export-audit":
        out_csv = args.out_dir / "human_audit_sample.csv"
        info = export_human_audit_sample(args.recsum_dir, out_csv, sample_size=args.sample_size, seed=args.seed)
        print(json.dumps(info, indent=2, ensure_ascii=False))
    elif args.mode == "score-audit":
        if args.annotated_csv is None:
            raise SystemExit("--annotated-csv is required for --mode score-audit")
        rep = score_human_audit(args.annotated_csv, args.out_dir)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        res = run_e2e_latency_benchmark(
            snapshot_root=args.snapshot_root,
            candidates_csv=args.candidates_csv,
            n_families=args.n_families,
            live_llm=args.live_llm,
            out_dir=args.out_dir,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
