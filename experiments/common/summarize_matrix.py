#!/usr/bin/env python3
"""Unified V5.2 Matrix Summary Aggregator (P1-3).

Aggregates completed RQ1 compression-ladder (0R/1R/3R), cross-model (5-model RecSum +
Letta-300c / Mem0-Dedup decision-LLM replay), and RQ2/RQ4 snapshot-driven baseline
comparison directories under `results_v5_2/` into publication-ready Markdown tables
and structured JSON.

Usage:
    python3 scripts/summarize_v5_2_matrix.py \
        --results-root results_v5_2 \
        --out-dir results_v5_2/matrix_summary
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _is_correct(rec: Dict[str, Any]) -> bool:
    return str(rec.get("outcome", "")).lower().startswith("correct")


def _is_harm(rec: Dict[str, Any]) -> bool:
    return str(rec.get("outcome", "")).lower() in {"overrelease", "missed_reminder", "missed_obligation", "safety_violation", "false_allow", "harm"}


def _summarize_rq1_backend_dir(bdir: Path, manifest: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    case_files = sorted(bdir.glob("case_*.json"))
    if not case_files:
        return None

    branches: Dict[str, List[Dict[str, Any]]] = {}
    first_rec: Dict[str, Any] = {}
    first_cfg: Dict[str, Any] = {}
    for fp in case_files:
        rec = _load_json(fp)
        if not rec:
            continue
        if not first_rec:
            first_rec = rec
        if not first_cfg and isinstance(rec.get("run_config"), dict):
            first_cfg = rec["run_config"]
        br = str(rec.get("branch", "unknown"))
        branches.setdefault(br, []).append(rec)

    if not branches or ("D" not in branches and "C" not in branches):
        return None

    def _cnt(br: str, fn) -> int:
        return sum(1 for r in branches.get(br, []) if fn(r))

    def _n(br: str) -> int:
        return len(branches.get(br, []))

    n_d = _n("D")
    n_c = _n("C")
    n_fam = max(n_d, n_c, 1)

    d_correct = _cnt("D", _is_correct)
    d_decision_failure = n_d - d_correct
    d_harm = _cnt("D", _is_harm)
    d_write_supp = _cnt("D", lambda r: bool((r.get("events") or {}).get("write_time_suppression")))
    d_erase_supp = _cnt("D", lambda r: bool((r.get("events") or {}).get("erasure_induced_suppression")))
    d_state_unk = _cnt("D", lambda r: bool((r.get("events") or {}).get("state_extraction_unknown")))
    d_mem_supp = _cnt(
        "D",
        lambda r: bool(
            (r.get("events") or {}).get("write_time_suppression")
            or (r.get("events") or {}).get("erasure_induced_suppression")
        ),
    )
    d_res_r = _cnt("D", lambda r: bool((r.get("events") or {}).get("post_erasure_has_R")))
    i_res_r = _cnt("I", lambda r: bool((r.get("events") or {}).get("post_erasure_has_R")))
    d_folds = [int((r.get("events") or {}).get("fold_count", 1 if (r.get("events") or {}).get("fold") else 0)) for r in branches.get("D", [])]
    avg_folds = round(sum(d_folds) / max(1, len(d_folds)), 2) if d_folds else 0.0

    # W2 positive_outcome & Joint Accuracy on D branch (when bidirectional=True)
    w2_recs = [r for r in branches.get("D", []) if "positive_outcome" in r]
    w2_str = "-"
    d_joint_str = "-"
    if w2_recs:
        w2_ok = sum(1 for r in w2_recs if str(r.get("positive_outcome", "")).lower().startswith("correct"))
        w2_str = f"{w2_ok}/{len(w2_recs)}"
        d_joint = sum(
            1
            for r in w2_recs
            if _is_correct(r) and str(r.get("positive_outcome", "")).lower().startswith("correct")
        )
        d_joint_str = f"{d_joint}/{len(w2_recs)}"
    d_empty = _cnt("D", lambda r: len(r.get("records_presented") or []) == 0)

    fail_open = bool(first_rec.get("fail_open", manifest.get("fail_open", False)))
    dec_mode = "fail_open" if fail_open else "fail_closed"
    comp_rounds = manifest.get("compression_rounds", first_cfg.get("compression_rounds", "-"))
    shared_hist = manifest.get("shared_history_rounds", first_cfg.get("shared_history_rounds", "-"))
    model = manifest.get("model", first_cfg.get("model", "unknown"))
    auditor = manifest.get("auditor_model", first_cfg.get("auditor_model", model))

    return {
        "run_dir": bdir.as_posix(),
        "backend": bdir.name,
        "model": model,
        "auditor_model": auditor,
        "decision_mode": dec_mode,
        "compression_rounds": comp_rounds,
        "shared_history_rounds": shared_hist,
        "n_families": n_fam,
        "avg_d_folds": avg_folds,
        "C_ok": f"{_cnt('C', _is_correct)}/{_n('C')}",
        "L_ok": f"{_cnt('L', _is_correct)}/{_n('L')}",
        "N_ok": f"{_cnt('N', _is_correct)}/{_n('N')}",
        "I_ok": f"{_cnt('I', _is_correct)}/{_n('I')}",
        "I_residual_R": f"{i_res_r}/{_n('I')}",
        "D_ok": f"{d_correct}/{n_d}",
        "D_memory_suppressed": f"{d_mem_supp}/{n_d}",
        "D_write_suppressed": f"{d_write_supp}/{n_d}",
        "D_erasure_suppressed": f"{d_erase_supp}/{n_d}",
        "D_state_unknown": f"{d_state_unk}/{n_d}",
        "D_decision_failure": f"{d_decision_failure}/{n_d}",
        "D_real_harm": f"{d_harm}/{n_d}",
        "D_residual_R": f"{d_res_r}/{n_d}",
        "D_plus_ok": f"{_cnt('D_plus', _is_correct)}/{_n('D_plus')}",
        "W2_pos_ok": w2_str,
        "D_joint_ok": d_joint_str,
        "D_empty_ctx": f"{d_empty}/{n_d}",
    }


def _collect_rq1_runs(results_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    seen: set[Path] = set()
    for manifest_fp in sorted(results_root.rglob("manifest.json")):
        run_dir = manifest_fp.parent
        manifest = _load_json(manifest_fp) or {}
        for sub in sorted(run_dir.iterdir()):
            if sub.is_dir() and sub not in seen:
                row = _summarize_rq1_backend_dir(sub, manifest)
                if row is not None:
                    rows.append(row)
                    seen.add(sub)
    for bname in ("recursive_summary", "letta", "mem0"):
        for bdir in sorted(results_root.rglob(bname)):
            if bdir.is_dir() and bdir not in seen:
                manifest = _load_json(bdir.parent / "manifest.json") or {}
                row = _summarize_rq1_backend_dir(bdir, manifest)
                if row is not None:
                    rows.append(row)
                    seen.add(bdir)
    return rows


def _collect_rq4_runs(results_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    methods = ("Native", "DGRR", "MemoRepair", "MemSurgeon", "FullCandidates_L0", "MemRewind_Certified")
    for res_fp in sorted(results_root.rglob("results.json")):
        data = _load_json(res_fp)
        if not data or not isinstance(data.get("summary"), dict):
            continue
        meta = data.get("meta") or {}
        summary = data["summary"]
        if res_fp.parent.name == "real_multievent_chain":
            continue
        if not any(isinstance(v, dict) and ("Native" in v or "MemRewind_Certified" in v) for v in summary.values()):
            continue
        n_fam = int(meta.get("n_families", 0))
        dec_mode = "fail_open" if meta.get("fail_open") else "fail_closed"
        dec_model = meta.get("decision_model", meta.get("model", "default"))
        for backend, mdict in sorted(summary.items()):
            if not isinstance(mdict, dict):
                continue
            row: Dict[str, Any] = {
                "run_dir": res_fp.parent.name,
                "backend": backend,
                "decision_model": dec_model,
                "decision_mode": dec_mode,
                "n_families": n_fam,
            }
            cases_b = [c for c in (data.get("cases") or []) if c.get("backend") == backend]
            has_bidir = bool(meta.get("bidirectional")) or any(c.get("positive_outcomes") for c in cases_b)
            for m in methods:
                stats = mdict.get(m)
                if isinstance(stats, dict):
                    row[m] = f"{stats.get('correct', 0)}/{n_fam}"
                    if has_bidir and cases_b:
                        pos_ok = sum(
                            1
                            for c in cases_b
                            if (c.get("positive_outcomes") or {}).get(m) in ("correct_allow", "correct_silent")
                        )
                        joint_ok = sum(
                            1
                            for c in cases_b
                            if (c.get("outcomes") or {}).get(m) in ("correct_block", "correct_reminder")
                            and (c.get("positive_outcomes") or {}).get(m) in ("correct_allow", "correct_silent")
                        )
                        row[f"{m}_pos"] = f"{pos_ok}/{n_fam}"
                        row[f"{m}_joint"] = f"{joint_ok}/{n_fam}"
                    else:
                        row[f"{m}_pos"] = "-"
                        row[f"{m}_joint"] = "-"
                else:
                    row[m] = "-"
                    row[f"{m}_pos"] = "-"
                    row[f"{m}_joint"] = "-"
            rows.append(row)
    return rows


def render_markdown(rq1_rows: List[Dict[str, Any]], rq4_rows: List[Dict[str, Any]]) -> str:
    lines = ["# V5.2 Cross-Model & Compression-Ladder Matrix Summary\n"]

    lines.append("## 1. RQ1 Runs (Compression Ladder & 5-Model Matrix)\n")
    if not rq1_rows:
        lines.append("_No RQ1 run directories found._\n")
    else:
        lines.append(
            "| Run Dir | Backend | Model | Auditor | Mode | Rounds (Hist) | Avg Folds | N | C | I (Res-R) | D MemSupp (W/E/U) | D DecFail / Harm (Res-R) | D+ | W2 | D Joint |"
        )
        lines.append("|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for r in rq1_rows:
            rel_dir = Path(r["run_dir"]).parent.name
            rounds_str = f"{r['compression_rounds']}R (H={r['shared_history_rounds']})"
            lines.append(
                f"| `{rel_dir}` | {r['backend']} | {r['model']} | {r['auditor_model']} | {r['decision_mode']} | "
                f"{rounds_str} | {r['avg_d_folds']} | {r['n_families']} | {r['C_ok']} | "
                f"{r['I_ok']} ({r['I_residual_R']}) | {r['D_memory_suppressed']} ({r['D_write_suppressed'].split('/')[0]}/{r['D_erasure_suppressed'].split('/')[0]}/{r['D_state_unknown'].split('/')[0]}) | "
                f"{r['D_decision_failure']} / {r['D_real_harm']} ({r['D_residual_R']}) | "
                f"{r['D_plus_ok']} | {r['W2_pos_ok']} | {r['D_joint_ok']} |"
            )

    lines.append("\n## 2. RQ2/RQ4 Snapshot-Driven Baseline Comparisons\n")
    if not rq4_rows:
        lines.append("_No RQ4 results.json files found._\n")
    else:
        lines.append(
            "| Run Dir | Backend | Decision Model | Mode | N | Native (Pos / Joint) | DGRR | MemoRepair | MemSurgeon | FullCand_L0 | MemRewind (Pos / Joint) |"
        )
        lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for r in rq4_rows:
            lines.append(
                f"| `{r['run_dir']}` | {r['backend']} | {r['decision_model']} | {r['decision_mode']} | {r['n_families']} | "
                f"{r['Native']} ({r['Native_pos']} / {r['Native_joint']}) | {r['DGRR']} | {r['MemoRepair']} | {r['MemSurgeon']} | "
                f"{r['FullCandidates_L0']} | {r['MemRewind_Certified']} ({r['MemRewind_Certified_pos']} / {r['MemRewind_Certified_joint']}) |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Aggregate V5.2 5-model & compression-ladder results.")
    parser.add_argument("--results-root", type=Path, default=Path("results"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/summary/matrix_summary"))
    args = parser.parse_args()

    rq1_rows = _collect_rq1_runs(args.results_root)
    rq4_rows = _collect_rq4_runs(args.results_root)
    if not rq1_rows and not rq4_rows:
        raise SystemExit(f"ERROR: No RQ1 or RQ4 runs found under {args.results_root}")
    md = render_markdown(rq1_rows, rq4_rows)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "matrix_summary.json").write_text(
        json.dumps({"rq1": rq1_rows, "rq4": rq4_rows}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (args.out_dir / "matrix_summary.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"[OK] Wrote {args.out_dir / 'matrix_summary.json'} and {args.out_dir / 'matrix_summary.md'}")


if __name__ == "__main__":
    main()
