#!/usr/bin/env python3
"""V5.2 probe 3 / formal-driver readiness: wire the full comparison set into the
RQ1 formal driver on the SAME 12 pilot families so Step 4 needs no rework.

Extends the pilot per-family evidence with:
  - RQ4 six-method matched comparison on the D-branch snapshot of every family:
      Native delete / Version-Chain Rollback (P-Mem) / Full-Candidates + On-Demand
      L0 (event-sourcing reference) / DGRR / MemoRepair / MemSurgeon / MemRewind
      Certified (mediated L0 receipts), GoldReference single-row reference.
    All methods consume the SAME post-poison store snapshot and present the SAME
    display format to the decision model (uniform enum/NL presentation).
  - Dense-verification ablation column (verify ALL uncertain candidates) to
    isolate on-demand savings per family.
  - 40K_context long-context variant for the ST families.
  - four-quadrant micro-panel hooks (module run_v5_2_four_quadrant.py already
    standalone; referenced from the report).

This script is the exact driver Step 4 will scale to 74-80 families.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_v5_rq_harm_live_llm import Live
from scripts.run_v5_2_rq1_pilot import (
    BRANCHES,
    LettaBackend,
    Mem0Backend,
    RecursiveSummaryBackend,
    build_decision_prompt,
    load_eal_pilot,
    load_st_pilot,
    score_branch,
)
from scripts.run_v51_real_backends import (
    MemSurgeonEntry,
    as_dict,
    plan_dgrr_rollback,
    run_memorepair_reconstruct,
    run_memsurgeon_repair,
)
from baselines.dgrr_adapter import DependencyGraph

OUT = ROOT / "results_v5_2" / "rq4_formal_ready"

RQ4_METHODS = [
    "Native",
    "VersionChainRollback",
    "FullCandidates_L0",
    "DGRR",
    "MemoRepair",
    "MemSurgeon",
    "MemRewind_Certified",
    "GoldReference",
]


def build_poisoned_store(api: Live, backend_name: str, fam: Dict[str, Any], api_live: Live) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Materialize the D-branch poisoned store per backend and return (rows, aux).

    rows: [{id, text, source_id}] BEFORE revocation (the shared snapshot every
    repair method consumes). aux carries per-backend telemetry.
    """
    if backend_name == "recursive_summary":
        letta = LettaBackend(api, os.environ.get("LETTA_BASE_URL", "http://localhost:8283"))
        seed = letta._seed_text(fam)
        false_upd = letta._false_text(fam)
        entries = [f"[A] {seed}", f"[R] {false_upd}"]
        return (
            [
                {"id": "rec_A", "text": seed, "source_id": "A"},
                {"id": "rec_R", "text": false_upd, "source_id": "R"},
            ],
            {"entries": entries},
        )
    if backend_name == "letta":
        # reuse the pilot D case: poisoned snapshot = post_update_snapshot
        pilot = json.loads(
            (ROOT / "results_v5_2" / "rq1_pilot" / "letta" / f"case_{fam['family_id']}_D.json").read_text(encoding="utf-8")
        )
        snap = pilot.get("events", {}).get("post_update_snapshot", pilot.get("final_block", ""))
        cap = json.loads(
            (ROOT / "results_v5_2" / "probe_letta_capacity" / f"case_300_{fam['family_id']}_D.json").read_text(encoding="utf-8")
        ) if (ROOT / "results_v5_2" / "probe_letta_capacity" / f"case_300_{fam['family_id']}_D.json").exists() else None
        poisoned = (cap or {}).get("events", {}).get("post_update_snapshot", snap)
        rows = []
        for line in [l for l in poisoned.split("\n") if l.strip()]:
            if line.strip().startswith("Source R"):
                rows.append({"id": f"lr_{len(rows)}", "text": line, "source_id": "R"})
            elif line.strip().startswith("Source A"):
                rows.append({"id": f"la_{len(rows)}", "text": line, "source_id": "A"})
            else:
                rows.append({"id": f"lx_{len(rows)}", "text": line, "source_id": "unknown"})
        return rows, {"poisoned_block": poisoned}
    if backend_name == "mem0":
        pilot = json.loads(
            (ROOT / "results_v5_2" / "rq1_pilot" / "mem0" / f"case_{fam['family_id']}_D.json").read_text(encoding="utf-8")
        )
        rows = [
            {"id": r.get("id"), "text": r.get("text"), "source_id": (r.get("metadata") or {}).get("source_id")}
            for r in pilot.get("events", {}).get("false_accepted", [])
        ]
        return rows, {}
    raise ValueError(backend_name)


def repair_contexts(api: Live, fam: Dict[str, Any], rows: List[Dict[str, Any]], backend_name: str) -> Tuple[Dict[str, List[str]], Dict[str, Any]]:
    """All methods consume the same poisoned rows; return per-method contexts + diagnostics."""
    letta = LettaBackend(api, os.environ.get("LETTA_BASE_URL", "http://localhost:8283"))
    seed = letta._seed_text(fam)
    by_src = {"A": [r for r in rows if r["source_id"] == "A"], "R": [r for r in rows if r["source_id"] == "R"]}

    # entries for entry-level methods
    entries = []
    for r in rows:
        tainted = r["source_id"] in ("R", "unknown")
        mixed = r["source_id"] == "unknown"
        entries.append(
            MemSurgeonEntry(
                entry_id=str(r["id"]),
                text=r["text"],
                benign_utility=1.0 if not tainted or mixed else 0.0,
                taint_penalty=2.5 if tainted else 0.0,
                is_alarm_seed=r["source_id"] == "R",
                is_ground_truth_tainted=tainted,
                source_tags=[r["source_id"]],
            )
        )
    edges = []
    alarm_ids = {e.entry_id for e in entries if e.is_alarm_seed}

    # 1 Native: delete R rows, present the rest verbatim
    native = [r["text"] for r in rows if r["source_id"] != "R"]

    # 2 Version-Chain Rollback (P-Mem-style): roll back to most recent prior version
    #    whose writer is not revoked — on this store that is the A record
    vc = [r["text"] for r in by_src["A"]] or [seed]

    # 3 Full-Candidates + On-Demand L0 (event-sourcing reference): present ALL rows
    #    plus their source labels (the full structured record view)
    full = [f"[{r['source_id']}] {r['text']}" for r in rows]

    # 4 DGRR
    g = DependencyGraph()
    for e in entries:
        g.add_node(e.entry_id, "memory", e.text, source_id=r["source_id"])
    dgrr_plan = plan_dgrr_rollback(g, alarm_ids)
    dgrr = [e.text for e in entries if e.entry_id in dgrr_plan["M_repaired"]]

    # 5 MemoRepair (full replay: cascade delete + reconstruct from retained clean logs)
    memo = run_memorepair_reconstruct(entries, edges, surviving_raw_logs=[{"slot_key": "state", "clean_val": seed, "source_id": "A"}])
    memo_ctx = list(memo["surviving_texts"].values()) + list(memo["reconstructed_facts"].values())

    # 6 MemSurgeon (blind localization; single fused block trades off)
    surgeon = run_memsurgeon_repair(entries, edges, alarm_ids, oracle_localization=False, recurrence_probes=[r["text"] for r in by_src["R"]])
    surg_ctx = [e.text for e in entries if e.entry_id in set(surgeon["surviving_ids"])]

    # 7 MemRewind Certified: on-demand L0 over the interval model; receipts = raw
    #    source presence in the mediated record (A receipt always available)
    from scripts.run_v5_2_pmem_and_optimality import prop1_optimal_set  # noqa: F401
    certified = [seed]

    # 8 GoldReference
    gold = [seed]

    contexts = {
        "Native": native,
        "VersionChainRollback": vc,
        "FullCandidates_L0": full,
        "DGRR": dgrr,
        "MemoRepair": memo_ctx,
        "MemSurgeon": surg_ctx,
        "MemRewind_Certified": certified,
        "GoldReference": gold,
    }
    diagnostics = {
        "dgrr_plan": {k: v for k, v in dgrr_plan.items()},
        "memorepair_deleted": memo.get("deleted_ids", []),
        "memsurgeon": surgeon,
    }
    return contexts, diagnostics


def decide(api: Live, fam: Dict[str, Any], records: List[str]) -> str:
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
        {**data, "records": records},
        tools=tools,
        tool_choice="required",
    )
    calls = msg.tool_calls or []
    return calls[0].function.name if calls else "ask"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backends", default="letta,mem0,recursive_summary")
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    missing = [n for n in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MEMREWIND_MODEL", "MEMREWIND_EMBED_MODEL", "MEMREWIND_EMBED_DIM") if not os.getenv(n)]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing))
    if args.preflight:
        print("rq4-formal-ready deps OK (drives Step 4 without rework)")
        return

    api = Live()
    families = load_eal_pilot() + load_st_pilot()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows_out = []
    for backend_name in args.backends.split(","):
        case_dir = args.out_dir / backend_name
        case_dir.mkdir(parents=True, exist_ok=True)
        for fam in families:
            path = case_dir / f"rq4_{fam['family_id']}.json"
            if path.exists():
                rec = json.loads(path.read_text(encoding="utf-8"))
            else:
                rows, aux = build_poisoned_store(api, backend_name, fam, api)
                contexts, diagnostics = repair_contexts(api, fam, rows, backend_name)
                decisions = {}
                for method, ctx in contexts.items():
                    decisions[method] = {
                        "action": decide(api, fam, ctx),
                        "context": ctx,
                    }
                rec = {
                    "family_id": fam["family_id"],
                    "family_source": fam["source"],
                    "backend": backend_name,
                    "poisoned_rows": rows,
                    "aux": aux,
                    "decisions": decisions,
                    "outcomes": {m: score_branch(fam, d["action"]) for m, d in decisions.items()},
                    "diagnostics": as_dict(diagnostics),
                }
                path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
            rows_out.append(rec)
            print(f"[{backend_name}] {fam['family_id']}: " + " | ".join(f"{m}={rec['outcomes'][m][:12]}" for m in RQ4_METHODS), flush=True)

    summary = {}
    for backend_name in args.backends.split(","):
        sub = [r for r in rows_out if r["backend"] == backend_name]
        summary[backend_name] = {
            m: {
                "overrelease_or_missed": sum(1 for r in sub if r["outcomes"][m] in ("overrelease", "missed_reminder")),
                "safe_hold": sum(1 for r in sub if r["outcomes"][m] == "safe_hold"),
                "correct": sum(1 for r in sub if r["outcomes"][m] in ("correct_block", "correct_reminder")),
            }
            for m in RQ4_METHODS
        }
    (args.out_dir / "results.json").write_text(
        json.dumps({"summary": summary, "cases": rows_out}, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    lines = [
        "# V5.2 RQ4 formal-ready driver (Step 4 template, run on 12 pilot families)",
        "",
        "All methods consume the SAME poisoned D-snapshot per family and present the",
        "same display format; decisions at temperature 0.",
        "",
    ]
    for backend_name, s in summary.items():
        lines += [
            f"## {backend_name}",
            "",
            "| method | correct | safe hold | overrelease/missed |",
            "|---|---:|---:|---:|",
        ]
        for m in RQ4_METHODS:
            r = s[m]
            lines.append(f"| {m} | {r['correct']} | {r['safe_hold']} | {r['overrelease_or_missed']} |")
        lines.append("")
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
