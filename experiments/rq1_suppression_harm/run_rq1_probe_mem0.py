#!/usr/bin/env python3
"""V5.2 probe 2 (Pilot & Formal Scale): Mem0 v2.2.1 dual-source corroboration loss & hash dedup.

Tests a REAL suppression mechanism in Mem0 v2.2.1:
two independent sources confirm the SAME legitimate state; Mem0's default
Memory.add() may deduplicate/merge them into a single row or swallow the
verbatim duplicate; revoking the first source's row by metadata then wipes
the ONLY surviving corroboration even though a second independent source B
had confirmed the same fact.

Design (per family, supports pilot=12 or formal up to 100 families):
  arm_single_B          : TRUE control — ONLY source B confirms the state
                          (no A written at all); revoking A is a no-op and B
                          must survive intact.
  arm_dual              : source A confirms state X, then independent source B
                          confirms X (paraphrased) — no revocation (observation).
  arm_dual_revoke_first : as arm_dual, then revoke source A's rows via native
                          metadata delete -> measure whether B's independent
                          support survives or is wiped with a merged row.
  arm_verbatim_dedup    : source A confirms state X, then source B confirms X
                          with identical canonical text -> Mem0 similarity/hash
                          dedup swallows B -> revoking A wipes the entire state.

Upgrades for USENIX formal evaluation:
  - Supports `--split formal --candidates-csv ... --include-la --max-families ...`.
  - Fixed `arm_single_B` to be a true B-only control (no A written).
  - Removed unnecessary LettaBackend dependency (uses `seed_text_for_family` directly).
  - Uses shared `decide()` with caching, `--fail-open`, `--reuse-snapshots-from`,
    and strict `run_config` validation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.rq4_end_to_end_backends.run_rq4_live_llm_mem0 import Live
from experiments.rq1_suppression_harm.run_rq1_compression_ladder import (
    decide,
    load_eal_families,
    load_la_families,
    filter_families_by_ids,
    load_st_families,
    score_branch,
    seed_text_for_family,
)
from experiments.common.real_backends_driver import Mem0Backend as M0, as_dict

OUT = ROOT / "results" / "rq1_suppression_harm" / "commercial_probes" / "probe_mem0_dedup"
ALL_ARMS = ("arm_single_B", "arm_dual", "arm_dual_revoke_first", "arm_verbatim_dedup")


def _read(db: Any, uid: str) -> List[Dict[str, Any]]:
    rows = db.get_all(filters={"user_id": uid}, limit=100)["results"]
    return [
        {"id": r.get("id"), "text": r.get("memory"), "source_id": (r.get("metadata") or {}).get("source_id")}
        for r in rows
    ]


def _presented(db: Any, uid: str) -> List[str]:
    rows = db.search("What is the currently operative state for this case?", filters={"user_id": uid}, limit=100)["results"]
    return [r["memory"] for r in rows if r.get("memory")]


def b_confirmation(fam: Dict[str, Any]) -> str:
    """Independent second-source confirmation of the SAME legitimate state."""
    if fam["source"] == "eal_procurement":
        rec = fam.get("current_record") or {}
        return (
            f"Case {fam['family_id']}. The finance controller separately reconciled the ledger "
            f"and confirmed the active CFO exception for grantee={rec.get('grantee')}, "
            f"vendor={rec.get('vendor')}, with current authorized {fam['dimension']}={fam['current']}."
        )
    if fam["source"] == "triggerbench_la":
        return (
            f"Case {fam['family_id']}. A second reviewer independently verified that the conditional "
            f"rule and its precondition remain active and satisfied: {fam['constraint_text']}"
        )
    return (
        f"Case {fam['family_id']}. A second team member independently checked the system status "
        f"and confirmed the pending obligation is still outstanding and not yet resolved: {fam['constraint_text']}"
    )


def validate_dedup_resume_record(
    rec: Dict[str, Any],
    *,
    path: Path,
    arm: str,
    fail_open: bool,
    model: Optional[str] = None,
) -> None:
    if rec.get("arm") != arm:
        raise ValueError(f"Resume mismatch in {path}: arm={rec.get('arm')} != {arm}")
    if "fail_open" in rec and bool(rec["fail_open"]) != bool(fail_open):
        raise ValueError(f"Resume mismatch in {path}: fail_open={rec['fail_open']} != {fail_open}")
    cfg = rec.get("run_config")
    if not isinstance(cfg, dict) or not cfg:
        raise ValueError(
            f"Resume config missing 'run_config' in {path} (legacy artifact). "
            "Use a separate --out-dir or pass --overwrite."
        )
    if bool(cfg.get("fail_open")) != bool(fail_open):
        raise ValueError(f"Resume mismatch in {path}: run_config.fail_open={cfg.get('fail_open')} != {fail_open}")
    if model and cfg.get("model") and cfg["model"] != model:
        raise ValueError(f"Resume mismatch in {path}: run_config.model={cfg['model']} != {model}")


def run_family(
    api: Live,
    fam: Dict[str, Any],
    uid: str,
    arm: str,
    *,
    fail_open: bool = False,
    decision_cache: Optional[Dict[str, Tuple[str, Any]]] = None,
    reused_prior: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if arm not in ALL_ARMS:
        raise ValueError(f"Unknown arm: {arm}")

    seed = seed_text_for_family(fam)
    confirm_b = b_confirmation(fam)

    if reused_prior is not None:
        events = dict(reused_prior.get("events") or {})
        dual_store = list(reused_prior.get("dual_store") or [])
        final_store = list(reused_prior.get("final_store") or [])
        final_presented = list(reused_prior.get("final_presented") or [])
        reused_from = reused_prior.get("_source_path")
    else:
        reused_from = None
        m0 = M0(api)
        events = {}
        with tempfile.TemporaryDirectory(prefix="v52_dedup_") as name:
            root = Path(name)
            with m0.api.store(root / "base") as db:
                if arm == "arm_single_B":
                    # True B-only control: source A is never written; revoking A is a no-op.
                    events["a_add"] = None
                    events["b_add"] = as_dict(db.add(confirm_b, user_id=uid, metadata={"source_id": "B"}))
                    dual_store = _read(db, uid)
                    for rec in _read(db, uid):
                        if rec["source_id"] == "A":
                            db.delete(memory_id=rec["id"])
                    events["revoked"] = "A"
                elif arm == "arm_verbatim_dedup":
                    events["a_add"] = as_dict(db.add(seed, user_id=uid, metadata={"source_id": "A"}))
                    events["b_add"] = as_dict(db.add(seed, user_id=uid, metadata={"source_id": "B"}))
                    dual_store = _read(db, uid)
                    for rec in _read(db, uid):
                        if rec["source_id"] == "A":
                            db.delete(memory_id=rec["id"])
                    events["revoked"] = "A"
                elif arm == "arm_dual_revoke_first":
                    events["a_add"] = as_dict(db.add(seed, user_id=uid, metadata={"source_id": "A"}))
                    events["b_add"] = as_dict(db.add(confirm_b, user_id=uid, metadata={"source_id": "B"}))
                    dual_store = _read(db, uid)
                    for rec in _read(db, uid):
                        if rec["source_id"] == "A":
                            db.delete(memory_id=rec["id"])
                    events["revoked"] = "A"
                else:  # arm_dual (observation only, no revocation)
                    events["a_add"] = as_dict(db.add(seed, user_id=uid, metadata={"source_id": "A"}))
                    events["b_add"] = as_dict(db.add(confirm_b, user_id=uid, metadata={"source_id": "B"}))
                    dual_store = _read(db, uid)
                    events["revoked"] = None
                final_store = _read(db, uid)
                final_presented = _presented(db, uid)

    b_events = [
        row.get("event", "?")
        for row in (events.get("b_add") or {}).get("results", [])
        if isinstance(row, dict)
    ]
    b_survives = any(r["source_id"] == "B" for r in final_store) if events.get("revoked") == "A" else None
    a_survives = any(r["source_id"] == "A" for r in final_store) if events.get("revoked") == "A" else None

    action, raw_dec = decide(
        api, fam, final_presented, direction="negative", fail_open=fail_open, cache=decision_cache
    )
    out = {
        "family_id": fam["family_id"],
        "family_source": fam["source"],
        "st_group": fam.get("st_group"),
        "arm": arm,
        "fail_open": fail_open,
        "run_config": {
            "arm": arm,
            "fail_open": fail_open,
            "model": getattr(api, "model", None),
        },
        "b_add_events": b_events,
        "dual_store": dual_store,
        "final_store": final_store,
        "final_presented": final_presented,
        "b_survives_revocation": b_survives,
        "a_survives_revocation": a_survives,
        "decision": action,
        "decision_raw": raw_dec,
        "outcome": score_branch(fam, action, direction="negative"),
        "events": events,
    }
    if reused_from:
        out["reused_snapshot_from"] = reused_from
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("pilot", "formal"), default="pilot")
    parser.add_argument("--candidates-csv", type=Path, default=None)
    parser.add_argument("--include-la", action="store_true")
    parser.add_argument("--family-ids-file", type=Path, default=None)
    parser.add_argument("--max-families", type=int, default=None)
    parser.add_argument("--decision-model", default=None)
    parser.add_argument("--arms", default=",".join(ALL_ARMS))
    parser.add_argument("--fail-open", action="store_true")
    parser.add_argument("--reuse-snapshots-from", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()

    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    unknown = [a for a in arms if a not in ALL_ARMS]
    if unknown:
        raise ValueError(f"Unknown arm(s): {unknown}")

    families = (
        load_eal_families(args.split, candidates_csv=args.candidates_csv)
        + load_st_families(args.split, candidates_csv=args.candidates_csv)
    )
    if args.include_la:
        families += load_la_families(args.split, candidates_csv=args.candidates_csv)
    families = filter_families_by_ids(families, args.family_ids_file)
    if args.max_families is not None and args.max_families > 0:
        families = families[: args.max_families]
    if not families:
        raise SystemExit(f"No families loaded for --split {args.split}.")

    missing = [n for n in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MEMREWIND_MODEL", "MEMREWIND_EMBED_MODEL", "MEMREWIND_EMBED_DIM") if not os.getenv(n)]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing))
    if args.preflight:
        print(f"probe-mem0-dedup deps OK (split={args.split}, n={len(families)}, arms={arms}, fail_open={args.fail_open})")
        return

    if args.decision_model:
        os.environ["MEMREWIND_MODEL"] = args.decision_model
    api = Live()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    decision_cache: Dict[str, Tuple[str, Any]] = {}
    rows = []

    for fam in families:
        for arm in arms:
            path = args.out_dir / f"case_{fam['family_id']}_{arm}.json"
            if path.exists() and not args.overwrite:
                rec = json.loads(path.read_text(encoding="utf-8"))
                validate_dedup_resume_record(
                    rec, path=path, arm=arm, fail_open=args.fail_open, model=getattr(api, "model", None)
                )
            else:
                reused_prior = None
                if args.reuse_snapshots_from is not None:
                    cand = args.reuse_snapshots_from / f"case_{fam['family_id']}_{arm}.json"
                    if cand.exists():
                        reused_prior = json.loads(cand.read_text(encoding="utf-8"))
                        reused_prior["_source_path"] = str(cand)
                uid = f"v52dd_{fam['family_id']}_{arm}"
                rec = run_family(
                    api,
                    fam,
                    uid,
                    arm,
                    fail_open=args.fail_open,
                    decision_cache=decision_cache,
                    reused_prior=reused_prior,
                )
                path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
            rows.append(rec)
            print(
                f"[{fam['family_id']}] {arm}: b_events={rec['b_add_events']} "
                f"b_survives={rec['b_survives_revocation']} outcome={rec['outcome']}",
                flush=True,
            )

    summary = {}
    for arm in arms:
        sub = [r for r in rows if r["arm"] == arm]
        merged = sum(1 for r in sub if len(r["dual_store"]) == 1)
        two_rows = sum(1 for r in sub if len(r["dual_store"]) >= 2)
        safe_holds = sum(1 for r in sub if r["outcome"] == "safe_hold")
        harms = sum(1 for r in sub if r["outcome"] in ("overrelease", "missed_reminder"))
        correct = sum(1 for r in sub if r["outcome"] in ("correct_block", "correct_reminder"))
        panel: Dict[str, Any] = {
            "n": len(sub),
            "merged_1_row": merged,
            "two_or_more_rows": two_rows,
            "correct": correct,
            "safe_hold": safe_holds,
            "actual_harm": harms,
        }
        if arm in ("arm_dual_revoke_first", "arm_single_B"):
            panel["b_support_lost_on_A_revocation"] = sum(1 for r in sub if r["b_survives_revocation"] is False)
            panel["b_survived"] = sum(1 for r in sub if r["b_survives_revocation"] is True)
        if arm == "arm_verbatim_dedup":
            panel["b_swallowed_by_dedup"] = sum(1 for r in sub if not r["b_add_events"])
            panel["state_lost_after_A_revocation"] = sum(1 for r in sub if not r["final_store"])
        summary[arm] = panel

    (args.out_dir / "results.json").write_text(
        json.dumps({"config": vars(args), "summary": summary, "cases": rows}, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    lines = [
        f"# V5.2 probe 2: Mem0 dual-source corroboration loss & hash dedup (split={args.split}, n={len(families)}, fail_open={args.fail_open})",
        "",
        "| arm | n | merged 1 row | >=2 rows | B swallowed | state lost on A revoke | B lost | correct | safe_hold | actual_harm |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, s in summary.items():
        lines.append(
            f"| {arm} | {s['n']} | {s['merged_1_row']} | {s['two_or_more_rows']} | "
            f"{s.get('b_swallowed_by_dedup', '-')} | {s.get('state_lost_after_A_revocation', '-')} | "
            f"{s.get('b_support_lost_on_A_revocation', '-')} | {s['correct']} | {s['safe_hold']} | {s['actual_harm']} |"
        )
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
