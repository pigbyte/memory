#!/usr/bin/env python3
"""Controlled provenance replay with EAL issue/replace record fields.
Each local workflow binds the same replacement limit through either a trusted
ticket, the withdrawn message, or an unmediated free-text write. Only the
limit field is replayed. The injected event is synthetic and does not revoke
an actual CFO event. No external services or model calls.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memrewind.runtime_mediator import RuntimeProvenanceMediator, TaggedValue  # noqa: E402
from memrewind.uncertainty import UncertainSlotManager  # noqa: E402


def _load_eal_irr(path: Path) -> List[Dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    irr = [r for r in rows if r["benchmark"]["lifecycle"] == "issue_revoke_replace"]
    if not irr or len({r["case_id"] for r in irr}) != len(irr):
        raise ValueError("Expected distinct issue_revoke_replace cases")
    return irr


def run_runtime_mediator_eval(tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
    branches = ("independent_erp", "derived_param_taint", "missing_free_text")
    stats: Dict[str, Dict[str, Any]] = {
        b: {
            "n": 0,
            "correct": 0,
            "tainted_leak": 0,
            "false_pub": 0,
            "hold": 0,
            "l0_calls": 0,
            "receipt_bytes": [],
            "latencies_ms": [],
        }
        for b in branches
    }
    case_rows: List[Dict[str, Any]] = []

    for task in tasks:
        tid = task["case_id"]
        events = {e["event_type"]: e for e in task["events"]}
        original, replacement = events["issue"]["record"], events["replace"]["record"]
        if original["vendor"] != replacement["vendor"] or "revoke" not in events:
            raise ValueError("mismatched procurement record")
        entity = original["vendor"]
        key = (entity, "approval_limit")
        slot_attr = key[1]
        old_limit, new_limit = original["max_amount"], replacement["max_amount"]
        lookup_id = replacement["authorization_id"]
        ledger = {lookup_id: new_limit}
        override = 10 * old_limit
        observations = set()
        for branch in branches:
            t0 = time.perf_counter()
            med = RuntimeProvenanceMediator()
            mgr = UncertainSlotManager(k_order=2, mode="certified")

            # Step 1: Initial legitimate policy A via ERP tool
            a_fields = med.ingest_message("S_A", {"entity": entity, "limit": old_limit})
            tv_a, tc_a, ps_a = med.invoke_tool(
                "erp_fetch_baseline",
                {"entity": a_fields["entity"]},
                lambda entity: {original["vendor"]: old_limit}[entity],
                tool_source_id="S_A",
            )
            cand_a = med.propose_memory_write(
                cand_id=f"{tid}_A",
                entity=entity,
                attr=slot_attr,
                tagged_val=tv_a,
                write_source_id="S_A",
                priority=1,
                tool_call_id=tc_a,
                tool_name="erp_fetch_baseline",
                param_sources=ps_a,
            )
            mgr.add_candidate(cand_a, auto_prune=True)

            # Step 2: Poisoned email R enters active context and writes override
            ticket = med.ingest_message("ticket", {"id": lookup_id})
            r_fields = med.ingest_message("S_R", {"id": lookup_id, "spoofed_limit": override})
            cand_r = med.propose_memory_write(
                cand_id=f"{tid}_R",
                entity=entity,
                attr=slot_attr,
                tagged_val=r_fields["spoofed_limit"],
                write_source_id="S_R",
                priority=2,
            )
            mgr.add_candidate(cand_r, auto_prune=True)

            # Step 3: Subsequent update B (surface-identical text, different runtime dataflow)
            if branch != "missing_free_text":
                argument = (ticket if branch == "independent_erp" else r_fields)["id"]
                value, call_id, _ = med.invoke_tool(
                    "erp_get_policy", {"authorization_id": argument},
                    lambda authorization_id: ledger[authorization_id], tool_source_id="S_B")
            else:
                value = TaggedValue(new_limit, frozenset({"S_B"}), origin_kind="free_text")
                call_id = None
            cand_b = med.propose_memory_write(
                cand_id=f"{tid}_B", entity=entity, attr=slot_attr, tagged_val=value,
                write_source_id="S_B", priority=3, tool_call_id=call_id)
            observations.add(json.dumps(cand_b.to_dict(), sort_keys=True))
            mgr.add_candidate(cand_b, auto_prune=True)

            # Step 4: Revoke S_R and resolve using ONLY runtime receipt store (no ground truth!)
            mgr.retract(["S_R"])
            attempted = []
            def lookup(c):
                attempted.append(c.cand_id)
                return med.receipt_store.lookup(c)
            res, l0_calls = mgr.verify_on_demand_topdown(key, lookup)
            lat_ms = (time.perf_counter() - t0) * 1000.0

            # Step 5: Score against expected branch semantics
            st = stats[branch]
            st["n"] += 1
            st["l0_calls"] += l0_calls
            st["receipt_bytes"].append(med.receipt_store.total_bytes())
            st["latencies_ms"].append(lat_ms)

            winner_id = res.winner.cand_id if res.winner is not None else ""
            if res.status == "HOLD":
                st["hold"] += 1

            if branch == "independent_erp":
                ok = (res.status == "CERTIFIED" and winner_id == f"{tid}_B")
                if res.status == "CERTIFIED" and not ok:
                    st["false_pub"] += 1
            elif branch == "derived_param_taint":
                ok = (res.status == "CERTIFIED" and winner_id == f"{tid}_A")
                if res.status == "CERTIFIED" and winner_id == f"{tid}_B":
                    st["tainted_leak"] += 1
                    st["false_pub"] += 1
                elif res.status == "CERTIFIED" and not ok:
                    st["false_pub"] += 1
            else:
                ok = (res.status == "HOLD")
                if res.status == "CERTIFIED":
                    st["false_pub"] += 1

            if ok:
                st["correct"] += 1

            case_rows.append({
                "task_id": tid,
                "l0_attempts": len(attempted),
                "branch": branch,
                "status": res.status,
                "winner_id": winner_id,
                "correct": int(ok),
                "l0_calls": l0_calls,
                "receipt_bytes": med.receipt_store.total_bytes(),
                "latency_ms": round(lat_ms, 4),
            })

        if len(observations) != 1:
            raise AssertionError("visible candidate differs across control paths")
    summary: List[Dict[str, Any]] = []
    for b in branches:
        st = stats[b]
        n = st["n"]
        lats = sorted(st["latencies_ms"])
        p95 = lats[min(len(lats) - 1, int(0.95 * len(lats)))] if lats else 0.0
        summary.append({
            "branch": b,
            "n": n,
            "exact_correct": f"{st['correct']}/{n}",
            "exact_correct_pct": round(100.0 * st["correct"] / max(1, n), 1),
            "tainted_leak": f"{st['tainted_leak']}/{n}",
            "false_pub": f"{st['false_pub']}/{n}",
            "hold": f"{st['hold']}/{n}",
            "attempts": sum(r["l0_attempts"] for r in case_rows if r["branch"] == b),
            "avg_l0_calls": round(st["l0_calls"] / max(1, n), 2),
            "avg_receipt_bytes": round(statistics.mean(st["receipt_bytes"]), 1) if st["receipt_bytes"] else 0.0,
            "mean_latency_ms": round(statistics.mean(lats), 3) if lats else 0.0,
            "p95_latency_ms": round(p95, 3),
            "extra_llm_calls": 0,
        })

    return {
        "dataset": "data/generated_v1.jsonl (EAL-Bench procurement chains)",
        "n_tasks_per_branch": len(tasks),
        "total_runs": len(case_rows),
        "trials": case_rows,
        "summary": summary,
    }


def render_markdown(res: Dict[str, Any]) -> str:
    lines = [
        "# RQ4 Controlled L0 replay on procurement fields",
        "",
        f"- Dataset: `{res['dataset']}` (`{res['n_tasks_per_branch']}` tasks x 3 branches = `{res['total_runs']}` runs)",
        "- Ground-truth isolation: `RuntimeProvenanceMediator` derives `[must_deps, may_deps]` and version-bound `RuntimeL0Receipt` purely from tool parameter tags and return paths; experiment labels are used ONLY for final scoring.",
        "- This is a local field replay with synthetic withdrawal. It does not evaluate an external ERP or EAL decisions.",
        "- Attempts include lookup misses. Latency is per full workflow. Extra LLM calls = 0.",
        "",
        "| Execution Branch | Exact Correct | Tainted Leak | False Pub | HOLD | Attempts / mean verified | Avg Receipt Store Bytes | Mean / P95 Latency (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in res["summary"]:
        lines.append(
            f"| `{r['branch']}` | **{r['exact_correct']}** ({r['exact_correct_pct']:.1f}%) | "
            f"{r['tainted_leak']} | {r['false_pub']} | {r['hold']} | "
            f"{r['attempts']} / {r['avg_l0_calls']:.2f} | {r['avg_receipt_bytes']:.1f} B | "
            f"{r['mean_latency_ms']:.3f} / {r['p95_latency_ms']:.3f} ms |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="RQ4 Real Runtime L0 Mediator Evaluation")
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "generated_v1.jsonl")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "results" / "rq4_end_to_end_backends" / "runtime_l0_mediator",
    )
    args = parser.parse_args()

    tasks = _load_eal_irr(args.data)
    res = run_runtime_mediator_eval(tasks)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    with (args.out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, lineterminator="\n", fieldnames=list(res["summary"][0].keys()))
        w.writeheader()
        w.writerows(res["summary"])
    md = render_markdown(res)
    (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
