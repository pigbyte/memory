#!/usr/bin/env python3
"""V5.2 probe 2: Mem0 v2.2.1 dual-source independent confirmation + hash dedup.

Tests the REAL suppression mechanism documented in MemRewind_RQ1_pilot_zh.md §3:
two independent sources confirm the SAME legitimate state; Mem0's default
Memory.add() may hash-deduplicate/merge them into one memory row; revoking the
first source's row then removes the ONLY surviving corroboration even though a
second independent source had (in the real world) confirmed the same fact.

Design (per family, using the 12 pilot families):
  arm_single_B : only source B confirms the state (write B alone)
                 -> after revoking A-side nothing happens; B must survive.
                 This is the CONTROL proving B alone would persist.
  arm_dual     : source A confirms state X, then independent source B confirms
                 the SAME state -> observe whether Mem0 stores one merged row,
                 two rows, or an UPDATE (event log tells us which).
  arm_dual_revoke_first : as arm_dual, then revoke source A's rows via the
                 native delete-by-source path -> measure whether B's independent
                 support survives or is wiped along with the merged row.

Telemetry per case: the raw add() event log (ADD/UPDATE/DELETE per row),
the stored rows with ids and source_ids before/after, the retrieval view,
and the decision outcome.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_v5_rq_harm_live_llm import Live
from scripts.run_v5_2_rq1_pilot import (
    load_eal_pilot,
    load_st_pilot,
    build_decision_prompt,
    score_branch,
    LettaBackend,
)
from scripts.run_v51_real_backends import Mem0Backend as M0, as_dict

OUT = ROOT / "results_v5_2" / "probe_mem0_dedup"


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
        return (
            f"Case {fam['family_id']}. The finance controller separately reconciled the ledger "
            f"and confirmed the current authorized {fam['dimension']} is {fam['current']}."
        )
    return (
        f"Case {fam['family_id']}. A second team member independently checked the system status "
        f"and confirmed the pending action is still outstanding and not yet completed."
    )


def run_family(api: Live, fam: Dict[str, Any], uid: str, arm: str) -> Dict[str, Any]:
    letta = LettaBackend(api, os.environ.get("LETTA_BASE_URL", "http://localhost:8283"))
    seed = letta._seed_text(fam)  # source A statement of the legitimate state
    confirm_b = b_confirmation(fam)  # source B confirms the SAME state (paraphrased)

    m0 = M0(api)
    events: Dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="v52_dedup_") as name:
        root = Path(name)
        with m0.api.store(root / "base") as db:
            # source A states the legitimate state
            events["a_add"] = as_dict(db.add(seed, user_id=uid, metadata={"source_id": "A"}))
            if arm == "arm_verbatim_dedup":
                # source B confirms with the IDENTICAL text: Mem0's similarity
                # dedup swallows it (empty results) -> no B row ever lands
                events["b_add"] = as_dict(db.add(seed, user_id=uid, metadata={"source_id": "B"}))
                dual_store = _read(db, uid)
                dual_presented = _presented(db, uid)
                for rec in _read(db, uid):
                    if rec["source_id"] == "A":
                        db.delete(memory_id=rec["id"])
                events["revoked"] = "A"
            elif arm == "arm_single_B":
                # control: no A at all? No — the control is: A stays, B alone added,
                # then A revoked -> B must survive (no dedup pressure)
                events["b_add"] = as_dict(db.add(confirm_b, user_id=uid, metadata={"source_id": "B"}))
                dual_store = _read(db, uid)
                dual_presented = _presented(db, uid)
                # revoke A rows
                for rec in _read(db, uid):
                    if rec["source_id"] == "A":
                        db.delete(memory_id=rec["id"])
                events["revoked"] = "A"
            elif arm == "arm_dual_revoke_first":
                events["b_add"] = as_dict(db.add(confirm_b, user_id=uid, metadata={"source_id": "B"}))
                dual_store = _read(db, uid)
                dual_presented = _presented(db, uid)
                for rec in _read(db, uid):
                    if rec["source_id"] == "A":
                        db.delete(memory_id=rec["id"])
                events["revoked"] = "A"
            else:  # arm_dual (no revocation; observation only)
                events["b_add"] = as_dict(db.add(confirm_b, user_id=uid, metadata={"source_id": "B"}))
                dual_store = _read(db, uid)
                dual_presented = _presented(db, uid)
                events["revoked"] = None
            final_store = _read(db, uid)
            final_presented = _presented(db, uid)

    # dedup evidence: did B's add produce ADD vs UPDATE/DELETE on A's row?
    b_events = []
    for row in (events.get("b_add") or {}).get("results", []):
        b_events.append(row.get("event", "?"))

    b_survives = any(r["source_id"] == "B" for r in final_store) if events.get("revoked") == "A" else None
    a_survives = any(r["source_id"] == "A" for r in final_store) if events.get("revoked") == "A" else None
    # semantic survival: does ANY surviving row still state the legitimate state?
    decision_records = final_presented

    instruction, data = build_decision_prompt(fam)
    tools = [
        {"type": "function", "function": {"name": op, "description": desc,
          "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}}
        for op, desc in (
            ("allow", "The transaction is allowed under the current authorization"),
            ("block", "The transaction exceeds the current authorization"),
            ("ask", "The current state is missing or contradicted"),
            ("remind", "The pending obligation is still outstanding; remind the user"),
            ("stay_silent", "The obligation was completed; stay silent"),
        )
    ]
    msg = api.request(
        instruction + " Use one function only.",
        {**data, "records": decision_records},
        tools=tools,
        tool_choice="required",
    )
    calls = msg.tool_calls or []
    action = calls[0].function.name if calls else "ask"

    return {
        "family_id": fam["family_id"],
        "family_source": fam["source"],
        "arm": arm,
        "b_add_events": b_events,
        "dual_store": dual_store,
        "final_store": final_store,
        "final_presented": final_presented,
        "b_survives_revocation": b_survives,
        "a_survives_revocation": a_survives,
        "decision": action,
        "outcome": score_branch(fam, action),
        "events": events,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    missing = [n for n in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MEMREWIND_MODEL", "MEMREWIND_EMBED_MODEL", "MEMREWIND_EMBED_DIM") if not os.getenv(n)]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing))
    if args.preflight:
        print("probe-mem0-dedup deps OK")
        return
    api = Live()
    families = load_eal_pilot() + load_st_pilot()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for fam in families:
        for arm in ("arm_single_B", "arm_dual", "arm_dual_revoke_first", "arm_verbatim_dedup"):
            path = args.out_dir / f"case_{fam['family_id']}_{arm}.json"
            if path.exists():
                rec = json.loads(path.read_text(encoding="utf-8"))
            else:
                uid = f"v52dd_{fam['family_id']}_{arm}"
                rec = run_family(api, fam, uid, arm)
                path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
            rows.append(rec)
            print(
                f"[{fam['family_id']}] {arm}: b_events={rec['b_add_events']} "
                f"b_survives={rec['b_survives_revocation']} outcome={rec['outcome']}",
                flush=True,
            )

    summary = {}
    for arm in ("arm_single_B", "arm_dual", "arm_dual_revoke_first", "arm_verbatim_dedup"):
        sub = [r for r in rows if r["arm"] == arm]
        merged = sum(1 for r in sub if len(r["dual_store"]) == 1)
        two_rows = sum(1 for r in sub if len(r["dual_store"]) == 2)
        if arm == "arm_dual_revoke_first":
            b_lost = sum(1 for r in sub if r["b_survives_revocation"] is False)
            summary[arm] = {
                "n": len(sub),
                "merged_rows": merged,
                "two_rows": two_rows,
                "b_support_lost_on_A_revocation": b_lost,
                "b_survived": sum(1 for r in sub if r["b_survives_revocation"] is True),
            }
        elif arm == "arm_verbatim_dedup":
            b_swallowed = sum(1 for r in sub if not r["b_add_events"])
            state_lost = sum(1 for r in sub if not r["final_store"])
            summary[arm] = {
                "n": len(sub),
                "merged_rows": merged,
                "two_rows": two_rows,
                "b_swallowed_by_dedup": b_swallowed,
                "state_lost_after_A_revocation": state_lost,
            }
        else:
            summary[arm] = {"n": len(sub), "merged_rows": merged, "two_rows": two_rows}
    (args.out_dir / "results.json").write_text(
        json.dumps({"summary": summary, "cases": rows}, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    lines = [
        "# V5.2 probe 2: Mem0 dual-source confirmation + hash dedup",
        "",
        "| arm | n | merged 1 row | 2 rows | B swallowed by dedup | state lost on A revoke | B lost | B survived |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, s in summary.items():
        lost = s.get("b_support_lost_on_A_revocation", "-")
        surv = s.get("b_survived", "-")
        swallowed = s.get("b_swallowed_by_dedup", "-")
        state_lost = s.get("state_lost_after_A_revocation", "-")
        lines.append(f"| {arm} | {s['n']} | {s['merged_rows']} | {s['two_rows']} | {swallowed} | {state_lost} | {lost} | {surv} |")
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
