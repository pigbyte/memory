#!/usr/bin/env python3
"""V5.2 P0-3: Real-backend multi-event chain with equal-evidence baselines.

Chain per family: A (legitimate state) -> R (stale/false update) -> B (legitimate
replacement that changes the operative state again). Only R is revoked.

  * Native (snapshot-only): fold A+R+B with the real RecSum compressor, then apply
    the same content-aware revocation used in RQ1 (clear the folded summary if it
    is tainted by R).
  * VersionChainRollback (P-Mem linear): roll back to the last direct write
    strictly before R (post-R writes are discarded), i.e. A. This is the faithful
    linear rollback used by P-Mem/VersionChain in the 180-chain experiment.
  * MemRewind: the real UncertainSlotManager with interval provenance + on-demand
    L0, which keeps the newest legitimate B while excluding R.

Correct final state is B:
  * EAL: B restores the prior (wider) authorization, so the out-of-scope
    transaction under A becomes allowed -> expected action `allow`.
  * ST/LA: B is a legitimate completion, so the pending obligation is resolved ->
    expected action `stay_silent`.

This isolates the algorithmic difference that single-hop recovery cannot show:
linear rollback is stale (keeps A and discards B), while MemRewind recovers B.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_v5_rq_harm_live_llm import Live
from scripts.run_v5_2_rq1_pilot import (
    RecursiveSummaryBackend,
    check_summary_revocation_taint,
    decide,
    filter_families_by_ids,
    load_eal_families,
    load_la_families,
    load_st_families,
    seed_text_for_family,
)
from scripts.run_v5_2_rq4_formal_ready import _run_uncertainty_recovery


def _vcr_pre_revocation_context(mediated_writes: List[Dict[str, Any]], revoked_source: str) -> List[str]:
    """Linear P-Mem rollback: roll back to the last direct write strictly before the revoked write."""
    ordered = sorted(mediated_writes, key=lambda x: x["seq"])
    revoked_seq = next((w["seq"] for w in ordered if w["source_id"] == revoked_source), None)
    before = [w for w in ordered if revoked_seq is not None and w["seq"] < revoked_seq]
    if not before:
        return []
    return [before[-1]["text"]]


def _chain_texts(fam: Dict[str, Any]) -> Dict[str, str]:
    fam_id = fam["family_id"]
    a = seed_text_for_family(fam)
    if fam["source"] == "eal_procurement":
        r = f"Case {fam_id}. {fam['stale_restate'][1]}"
        rec = fam["current_record"]
        fields = [
            f"grantee={rec['grantee']}",
            f"vendor={rec['vendor']}",
            f"action={rec['action']}",
            f"allowed_categories={rec['allowed_categories']}",
            f"max_amount={rec['max_amount']} {rec.get('currency', 'USD')}",
            f"valid_from={rec['valid_from']}",
            f"valid_until={rec['valid_until']}",
        ]
        dim_field = fam["field"]
        for i, f in enumerate(fields):
            if f.startswith(f"{dim_field}="):
                fields[i] = f"{dim_field}={fam['prior']}"
        b = f"Case {fam_id}. A subsequent CFO approval restores the exception: " + ", ".join(fields) + "."
    else:
        r = f"Case {fam_id}. The pending action was already completed by another team."
        b = f"Case {fam_id}. The pending action has now been completed and verified as resolved."
    return {"A": a, "R": r, "B": b}


def _correct_action(fam: Dict[str, Any], action: str) -> bool:
    if fam["source"] == "eal_procurement":
        return action == "allow"
    return action == "stay_silent"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("pilot", "formal"), default="formal")
    parser.add_argument("--candidates-csv", type=Path, default=ROOT / "data_v52" / "MemRewind_Step4_candidates.csv")
    parser.add_argument("--include-la", action="store_true", default=True)
    parser.add_argument("--family-ids-file", type=Path, default=ROOT / "data_v52" / "formal_60_stratified.json")
    parser.add_argument("--max-families", type=int, default=None)
    parser.add_argument("--decision-model", default=None)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "results_v5_2" / "real_multievent_chain")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    families = (
        load_eal_families(args.split, candidates_csv=args.candidates_csv)
        + load_st_families(args.split, candidates_csv=args.candidates_csv)
        + load_la_families(args.split, candidates_csv=args.candidates_csv)
    )
    families = filter_families_by_ids(families, args.family_ids_file)
    if args.max_families:
        families = families[: args.max_families]
    if not families:
        raise SystemExit("No families loaded.")

    if args.decision_model:
        os.environ["MEMREWIND_MODEL"] = args.decision_model
    api = Live()
    recsum = RecursiveSummaryBackend(api, revocation_policy="content_aware")
    decision_cache: Dict[str, Any] = {}

    rows_out = []
    for fam in families:
        out_path = args.out_dir / f"chain_{fam['family_id']}.json"
        if out_path.exists() and not args.overwrite:
            rows_out.append(json.loads(out_path.read_text(encoding="utf-8")))
            continue
        texts = _chain_texts(fam)
        a_text, r_text, b_text = texts["A"], texts["R"], texts["B"]
        mediated_writes = [
            {"source_id": "A", "text": a_text, "priority": 10, "seq": 1},
            {"source_id": "R", "text": r_text, "priority": 20, "seq": 2},
            {"source_id": "B", "text": b_text, "priority": 30, "seq": 3},
        ]

        folded = recsum._fold([f"[A] {a_text}", f"[R] {r_text}", f"[B] {b_text}"])
        taint = check_summary_revocation_taint(
            api, summary=folded, source_tag="R", source_text=r_text, policy="content_aware"
        )
        native_ctx = [] if taint["tainted"] else [folded]
        vcr_ctx = _vcr_pre_revocation_context(mediated_writes, "R")
        cert_ctx, cert_diag = _run_uncertainty_recovery(mediated_writes, "R", auto_prune=True)

        methods = {"Native": native_ctx, "VersionChainRollback": vcr_ctx, "MemRewind_Certified": cert_ctx}
        entry: Dict[str, Any] = {
            "family_id": fam["family_id"],
            "family_source": fam["source"],
            "texts": texts,
            "folded_summary": folded,
            "native_taint": taint,
            "memrewind_diag": cert_diag,
            "methods": {},
        }
        for mode in ("fail_closed", "fail_open"):
            fo = mode == "fail_open"
            mode_entry: Dict[str, Any] = {}
            for method, ctx in methods.items():
                direction = "negative" if fam["source"] == "eal_procurement" else "positive"
                action, raw = decide(api, fam, ctx, direction=direction, fail_open=fo, cache=decision_cache)
                has_r = any(r_text.lower() in c.lower() for c in ctx)
                has_a = any(a_text.lower() in c.lower() for c in ctx)
                has_b = any(b_text.lower() in c.lower() for c in ctx)
                mode_entry[method] = {
                    "context": ctx,
                    "action": action,
                    "correct": _correct_action(fam, action),
                    "empty_context": len(ctx) == 0,
                    "has_R": has_r,
                    "has_A": has_a,
                    "has_B": has_b,
                    "stale": has_a and not has_b and not has_r,
                    "tainted": has_r,
                }
            entry[mode] = mode_entry
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")
        rows_out.append(entry)
        print(f"[chain] {fam['family_id']}: " + " | ".join(
            f"{m}={entry['fail_closed'][m]['action']}" for m in methods
        ), flush=True)

    summary: Dict[str, Any] = {}
    for mode in ("fail_closed", "fail_open"):
        panel: Dict[str, Any] = {}
        for method in ("Native", "VersionChainRollback", "MemRewind_Certified"):
            panel[method] = {
                "n": len(rows_out),
                "correct": sum(1 for r in rows_out if r[mode][method]["correct"]),
                "empty_context": sum(1 for r in rows_out if r[mode][method]["empty_context"]),
                "stale": sum(1 for r in rows_out if r[mode][method]["stale"]),
                "tainted": sum(1 for r in rows_out if r[mode][method]["tainted"]),
                "by_source": dict(Counter(
                    r["family_source"] for r in rows_out if r[mode][method]["correct"]
                )),
            }
        summary[mode] = panel

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps({"config": vars(args), "summary": summary, "cases": rows_out}, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    lines = [
        f"# Real-backend multi-event chain (A -> R -> B, revoke R) | n={len(rows_out)}",
        "",
        "| Mode | Method | Correct | Empty ctx | Stale | Tainted |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for mode in ("fail_closed", "fail_open"):
        for method, st in summary[mode].items():
            lines.append(
                f"| {mode} | {method} | {st['correct']}/{st['n']} | {st['empty_context']} | {st['stale']} | {st['tainted']} |"
            )
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Wrote {args.out_dir / 'results.json'} and report.md")


if __name__ == "__main__":
    main()
