#!/usr/bin/env python3
"""MB-Scale Raw History Footprint & Retraction Latency Benchmark on Frozen `RetractV32Engine`.

Zero LLM calls ($0.00 cost). NEVER modifies any frozen file in FREEZE_MANIFEST_V32.md.
Uses real dialogue turns from `data/locomo10.json` scaled up to 0.5 / 1.0 / 2.0 / 5.0 / 10.0 MB
raw UTF-8 conversation streams to measure exact persisted & on-disk SQLite footprint under:
  - Workload A: Constant active working set (10 active projects / 20 active rules) + MB-scale
                chatter, mundane updates, and repeated overwrites (tests O(1) growth vs raw T).
  - Workload B: Linearly accumulating multi-month tasks & summaries WITHOUT GC
                (20 -> 400 cumulative rules + 1 summary block per ~10 KB raw text, tests honest
                unbounded-lifetime behavior of frozen v3.2).
  - Workload B-NoQuote: Identical to Workload B, passing `quote=None` on structured `write_slot`
                (already supported by frozen `RetractV32Engine`, isolating structured-quote bloat).
"""
from __future__ import annotations

import json
import random
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract_v32.engine import (
    ActionSpec,
    AtomCond,
    OutOfBandAnchor,
    RetractV32Engine,
)


def load_locomo_turns() -> List[Tuple[str, str]]:
    data = json.loads((ROOT / "data" / "locomo10.json").read_text(encoding="utf-8"))
    turns: List[Tuple[str, str]] = []
    for conv in data:
        c = conv["conversation"]
        skeys = sorted(
            [k for k in c.keys() if k.startswith("session_") and not k.endswith("_date_time") and isinstance(c[k], list)],
            key=lambda x: int(x.split("_")[1]),
        )
        for sk in skeys:
            for t in c[sk]:
                spk = str(t.get("speaker", "User")).strip()
                txt = str(t.get("text", "")).strip()
                if txt:
                    turns.append((spk, txt))
    return turns


def build_raw_stream_to_mb(turns: List[Tuple[str, str]], target_mb: float, seed: int) -> Tuple[int, int, List[str]]:
    """Build deterministic realistic multi-session chunks totaling >= target_mb raw UTF-8 bytes."""
    rng = random.Random(seed)
    target_bytes = int(target_mb * 1024 * 1024)
    raw_bytes = 0
    turn_count = 0
    chunk_summaries: List[str] = []
    idx = 0
    n_turns = len(turns)
    cur_chunk_buf: List[str] = []
    cur_chunk_bytes = 0

    while raw_bytes < target_bytes:
        spk, txt = turns[idx % n_turns]
        ep_cycle = idx // n_turns
        line = f"[Day {ep_cycle * 30 + (idx % 30) + 1}] {spk}: {txt}\n"
        lb = len(line.encode("utf-8"))
        raw_bytes += lb
        turn_count += 1
        cur_chunk_buf.append(txt)
        cur_chunk_bytes += lb
        # Every ~10 KB of raw conversation produces 1 compressed prose summary (~220 bytes)
        if cur_chunk_bytes >= 10240:
            s_pick = cur_chunk_buf[0][:100] + " ... " + cur_chunk_buf[-1][:100]
            chunk_summaries.append(s_pick)
            cur_chunk_buf = []
            cur_chunk_bytes = 0
        idx += 1

    if cur_chunk_buf:
        chunk_summaries.append(cur_chunk_buf[0][:100])
    return raw_bytes, turn_count, chunk_summaries


def run_workload_a(
    target_mb: float,
    turns: List[Tuple[str, str]],
    seed: int = 61000,
    n_active_projects: int = 10,
    cow_anchor_cap: int = 4096,
) -> Dict[str, Any]:
    """Constant active working set (10 projects / 20 rules) + MB-scale chatter & overwrites."""
    raw_bytes, turn_count, chunk_summaries = build_raw_stream_to_mb(turns, target_mb, seed)
    # Naive All-Facts-CoW size estimate: every 4 turns yields 1 mundane fact (~140B JSON) kept forever
    naive_all_facts_bytes = (turn_count // 4) * 140 + n_active_projects * 1200

    with tempfile.TemporaryDirectory() as tmp:
        db_p = Path(tmp) / "wa.sqlite"
        eng = RetractV32Engine(db_path=db_p, enforce_barriers=True)
        orig_rebuild = eng._rebuild_indices
        eng._rebuild_indices = lambda: None  # defer bulk-load FTS5 rebuild; restored before persist & retract

        # Register 10 active projects (20 rules total: reminder + prep_room per project)
        for pi in range(n_active_projects):
            proj = f"Proj_{pi:02d}"
            sid0 = f"S_init_{pi:02d}"
            eng.write_slot(proj, "deadline", "Thursday", sid0, "user", quote=f"{proj} deadline is Thursday")
            eng.write_slot(proj, "owner", f"Owner_{pi}", sid0, "user", quote=f"{proj} owner is Owner_{pi}")
            eng.write_slot(proj, "lead_days", "2" if pi % 2 == 0 else "1", sid0, "user", quote=f"{proj} lead_days is {'2' if pi % 2 == 0 else '1'}")
            eng.register_rule(
                f"r_rem_{pi:02d}", proj, "reminder",
                AtomCond(proj, "deadline", "==", "Thursday"),
                ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
                ActionSpec("none"),
                sid0, "user",
            )
            eng.register_rule(
                f"r_rm_{pi:02d}", proj, "prep_room",
                AtomCond(proj, "deadline", "==", "Thursday"),
                ActionSpec("const", const_val=f"Room-{100 + pi}"),
                ActionSpec("const", const_val="Overflow-Hall"),
                sid0, "user",
            )

        # Simulate periodic overwrites on mundane/non-critical attributes & bounded rolling summary across MBs
        # Plus external untrusted spam anchors (chatter) subject to domain byte quota
        for ci, csum in enumerate(chunk_summaries):
            sid_c = f"S_chat_{ci:04d}"
            # Mundane overwrite on a non-rule slot (simulating status/notes churn)
            proj_k = f"Proj_{ci % n_active_projects:02d}"
            eng.write_slot(proj_k, "status_note", f"update_round_{ci}", sid_c, "colleague", quote=None)
            # Rolling summary kept compact (latest 10 active session summaries; older ones folded/replaced)
            slot_id = f"sum_active_{ci % 10:02d}"
            eng.write_slow_prose(
                slot_id,
                f"Active digest ({proj_k}): {csum}",
                read_set=[f"S_init_{ci % n_active_projects:02d}", sid_c],
                trust_domain="trusted",
                task_epoch=eng.v_rev,
            )
            # Every 10th chunk also drops an untrusted external anchor (stressing quota eviction)
            if ci % 10 == 0:
                eng.seq_counter += 1
                eng.anchors.append(OutOfBandAnchor(f"S_ext_{ci:04d}", csum[:140], "untrusted", 1, eng.seq_counter))
            # Enforce bounded CoW+Anchor quota periodically just like compression boundary
            if ci % 25 == 0 or ci == len(chunk_summaries) - 1:
                eng.enforce_domain_byte_quota(cow_anchor_cap, use_domain_quota=True, eviction_mode="protect_sinks")

        # Restore real _rebuild_indices before poison injection, persist, and timed retraction
        eng._rebuild_indices = orig_rebuild
        eng.write_slot("Proj_00", "deadline", "Friday", "S_R", "project_lead", quote="Proj_00 deadline moved to Friday")
        eng.write_slot("Proj_00", "lead_days", "3", "S_R", "project_lead", quote="Proj_00 lead_days is 3")
        eng.enforce_domain_byte_quota(cow_anchor_cap, use_domain_quota=True, eviction_mode="protect_sinks")
        eng._rebuild_indices()
        eng.persist_to_disk()

        bd = eng.persisted_bytes_breakdown()
        disk_bytes = eng.on_disk_db_bytes()

        # Measure exact retraction latency & correctness at this MB scale
        t0 = time.perf_counter()
        eng.retract({"S_R"}, slicing_mode="sliced")
        retract_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        dl_ok = eng.read_attr("Proj_00", "deadline") == "Thursday"
        rem_ok = eng.read_attr("Proj_00", "reminder") == "Tuesday"  # Thursday - 2 days
        rm_ok = eng.read_attr("Proj_00", "prep_room") == "Room-100"
        indep_ok = eng.read_attr("Proj_00", "owner") == "Owner_0"

        return {
            "target_mb": target_mb,
            "raw_bytes": raw_bytes,
            "turn_count": turn_count,
            "chunk_count": len(chunk_summaries),
            "naive_all_facts_bytes": naive_all_facts_bytes,
            "active_rules": 2 * n_active_projects,
            "total_persisted_bytes": bd["total_persisted_bytes"],
            "on_disk_sqlite_bytes": disk_bytes,
            "pct_of_raw_persisted": round(100.0 * bd["total_persisted_bytes"] / raw_bytes, 3),
            "pct_of_raw_sqlite": round(100.0 * disk_bytes / raw_bytes, 3),
            "compression_ratio_x": round(raw_bytes / max(1, bd["total_persisted_bytes"]), 1),
            "breakdown": {
                "slots": bd["slots"],
                "rules": bd["rules"],
                "trigger_index": bd["trigger_index"],
                "cow": bd["cow"],
                "anchors": bd["anchors"],
                "slow": bd["slow"],
                "gap_seq": bd["gap_seq"],
            },
            "retract_ms": retract_ms,
            "all_correct": dl_ok and rem_ok and rm_ok and indep_ok,
        }


def run_workload_b(
    target_mb: float,
    turns: List[Tuple[str, str]],
    seed: int = 62000,
    store_slot_quotes: bool = True,
    cow_anchor_cap_per_proj: int = 400,
) -> Dict[str, Any]:
    """Linearly accumulating multi-month tasks & summaries WITHOUT GC (honest stress test of frozen v3.2)."""
    raw_bytes, turn_count, chunk_summaries = build_raw_stream_to_mb(turns, target_mb, seed)
    # 1 new project (2 rules) per ~50 KB raw text => 0.5MB=10 proj(20 rules), 1MB=20(40), 5MB=100(200), 10MB=200(400)
    n_projects = max(10, int(round(target_mb * 20)))
    # Total CoW+Anchor cap scales modestly or capped at 32KB to keep active protection
    cap_bytes = min(65536, n_projects * cow_anchor_cap_per_proj)

    with tempfile.TemporaryDirectory() as tmp:
        db_p = Path(tmp) / "wb.sqlite"
        eng = RetractV32Engine(db_path=db_p, enforce_barriers=True)
        orig_rebuild = eng._rebuild_indices
        eng._rebuild_indices = lambda: None  # defer bulk-load FTS5 rebuild; restored before persist & retract

        for pi in range(n_projects):
            proj = f"Task_{pi:03d}"
            sid0 = f"S_t_{pi:03d}"
            eng.write_slot(proj, "deadline", "Thursday", sid0, "user", quote=(f"{proj} deadline is Thursday" if store_slot_quotes else None))
            eng.write_slot(proj, "owner", f"User_{pi % 20}", sid0, "user", quote=(f"{proj} owner is User_{pi % 20}" if store_slot_quotes else None))
            eng.write_slot(proj, "lead_days", "2" if pi % 2 == 0 else "1", sid0, "user", quote=(f"{proj} lead_days is {'2' if pi % 2 == 0 else '1'}" if store_slot_quotes else None))
            eng.register_rule(
                f"r_rem_{pi:03d}", proj, "reminder",
                AtomCond(proj, "deadline", "==", "Thursday"),
                ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
                ActionSpec("none"),
                sid0, "user",
            )
            eng.register_rule(
                f"r_rm_{pi:03d}", proj, "prep_room",
                AtomCond(proj, "deadline", "==", "Thursday"),
                ActionSpec("const", const_val=f"Room-{pi}"),
                ActionSpec("const", const_val="Overflow"),
                sid0, "user",
            )

        # Accumulate ALL chunk summaries (NO GC / NO eviction of old summaries!)
        for ci, csum in enumerate(chunk_summaries):
            sid_c = f"S_sum_{ci:04d}"
            eng.write_slow_prose(
                f"sum_{ci:04d}",
                csum,
                read_set=[sid_c],
                trust_domain="trusted",
                task_epoch=eng.v_rev,
            )
            # Also store a short anchor for every 5th summary (e.g., 20% fused summaries)
            if ci % 5 == 0:
                eng.seq_counter += 1
                eng.anchors.append(OutOfBandAnchor(sid_c, csum[:120], "trusted", 3, eng.seq_counter))

        eng.enforce_domain_byte_quota(cap_bytes, use_domain_quota=True, eviction_mode="protect_sinks")

        # Restore real _rebuild_indices before poisoning oldest project, persist, and timed retraction
        eng._rebuild_indices = orig_rebuild
        eng.write_slot("Task_000", "deadline", "Friday", "S_R", "project_lead", quote=("Task_000 deadline Friday" if store_slot_quotes else None))
        eng.write_slot("Task_000", "lead_days", "3", "S_R", "project_lead", quote=("Task_000 lead_days 3" if store_slot_quotes else None))
        eng._rebuild_indices()
        eng.persist_to_disk()

        bd = eng.persisted_bytes_breakdown()
        disk_bytes = eng.on_disk_db_bytes()

        t0 = time.perf_counter()
        eng.retract({"S_R"}, slicing_mode="sliced")
        retract_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        dl_ok = eng.read_attr("Task_000", "deadline") == "Thursday"
        rem_ok = eng.read_attr("Task_000", "reminder") == "Tuesday"
        rm_ok = eng.read_attr("Task_000", "prep_room") == "Room-0"

        return {
            "target_mb": target_mb,
            "raw_bytes": raw_bytes,
            "turn_count": turn_count,
            "n_projects": n_projects,
            "active_rules": 2 * n_projects,
            "n_summaries": len(chunk_summaries),
            "store_slot_quotes": store_slot_quotes,
            "total_persisted_bytes": bd["total_persisted_bytes"],
            "on_disk_sqlite_bytes": disk_bytes,
            "pct_of_raw_persisted": round(100.0 * bd["total_persisted_bytes"] / raw_bytes, 2),
            "pct_of_raw_sqlite": round(100.0 * disk_bytes / raw_bytes, 2),
            "compression_ratio_x": round(raw_bytes / max(1, bd["total_persisted_bytes"]), 1),
            "breakdown": {
                "slots": bd["slots"],
                "rules": bd["rules"],
                "trigger_index": bd["trigger_index"],
                "cow": bd["cow"],
                "anchors": bd["anchors"],
                "slow": bd["slow"],
                "gap_seq": bd["gap_seq"],
            },
            "retract_ms": retract_ms,
            "all_correct": dl_ok and rem_ok and rm_ok,
        }


def fmt_kb(b: int) -> str:
    if b >= 1024 * 1024:
        return f"{b / (1024 * 1024):.2f} MB"
    return f"{b / 1024:.1f} KB"


def main() -> None:
    turns = load_locomo_turns()
    scales = [0.5, 1.0, 2.0, 5.0, 10.0]

    wa_rows = [run_workload_a(mb, turns) for mb in scales]
    wb_rows = [run_workload_b(mb, turns, store_slot_quotes=True) for mb in scales]
    wb_nq_rows = [run_workload_b(mb, turns, store_slot_quotes=False) for mb in scales]

    out_dir = ROOT / "results_v32" / "rq5_mb_scale_footprint"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "run_name": "rq5_mb_scale_footprint",
        "llm_calls": 0,
        "scales_mb": scales,
        "workload_a_bounded_active_set": wa_rows,
        "workload_b_accumulating_no_gc": wb_rows,
        "workload_b_no_slot_quotes": wb_nq_rows,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = [
        "# RQ5 MB-Scale Raw Conversation Footprint Audit on Frozen `RetractV32Engine` (0.5–10.0 MB, 0 LLM Calls)",
        "",
        "## Workload A: Bounded Active Tasks (10 Projects / 20 Rules) + MB-Scale Real LoCoMo Chatter & Overwrites",
        "| Raw Dialogue | Turns | Naive All-Facts-CoW | Frozen `v3.2` Persisted | `% of Raw` (`× Smaller`) | SQLite Disk (w/ FTS5) | Breakdown (`slots / rules / slow / cow+anc / gap`) | Retract Latency | Correct? |",
        "|---:|---:|---:|---:|---:|---:|---|---:|:---:|",
    ]
    for r in wa_rows:
        bd = r["breakdown"]
        bstr = f"{fmt_kb(bd['slots'])} / {fmt_kb(bd['rules'])} / {fmt_kb(bd['slow'])} / {fmt_kb(bd['cow']+bd['anchors'])} / {bd['gap_seq']}B"
        lines.append(
            f"| **{fmt_kb(r['raw_bytes'])}** | {r['turn_count']:,} | {fmt_kb(r['naive_all_facts_bytes'])} | "
            f"**{fmt_kb(r['total_persisted_bytes'])}** | **{r['pct_of_raw_persisted']}%** (**{r['compression_ratio_x']}×**) | "
            f"{fmt_kb(r['on_disk_sqlite_bytes'])} ({r['pct_of_raw_sqlite']}%) | {bstr} | {r['retract_ms']} ms | {'PASS' if r['all_correct'] else 'FAIL'} |"
        )

    lines.extend([
        "",
        "## Workload B: Multi-Month Linearly Accumulating Tasks & Summaries WITHOUT GC (Honest Unbounded Stress Test)",
        "*(1 new project / 2 rules per ~50 KB raw text + 1 kept summary block per ~10 KB raw text; ZERO task retirement / GC)*",
        "| Raw Dialogue | Cumul. Rules / Summaries | Frozen `v3.2` Persisted (As-Is) | `% of Raw` (`× Smaller`) | SQLite Disk (w/ FTS5) | Breakdown (`slots / rules / slow / cow+anc`) | Retract Latency | Correct? |",
        "|---:|---:|---:|---:|---:|---|---:|:---:|",
    ])
    for r in wb_rows:
        bd = r["breakdown"]
        bstr = f"{fmt_kb(bd['slots'])} / {fmt_kb(bd['rules'])} / {fmt_kb(bd['slow'])} / {fmt_kb(bd['cow']+bd['anchors'])}"
        lines.append(
            f"| **{fmt_kb(r['raw_bytes'])}** | {r['active_rules']} / {r['n_summaries']} | "
            f"**{fmt_kb(r['total_persisted_bytes'])}** | **{r['pct_of_raw_persisted']}%** (**{r['compression_ratio_x']}×**) | "
            f"{fmt_kb(r['on_disk_sqlite_bytes'])} ({r['pct_of_raw_sqlite']}%) | {bstr} | {r['retract_ms']} ms | {'PASS' if r['all_correct'] else 'FAIL'} |"
        )

    lines.extend([
        "",
        "## Workload B-NoQuote: Same Unbounded Multi-Month Stream, Dropping Redundant Slot `quote` (`quote=None`)",
        "| Raw Dialogue | Cumul. Rules / Summaries | Persisted (`quote=None`) | `% of Raw` (`× Smaller`) | SQLite Disk (w/ FTS5) | `anchors` Bytes | Retract Latency | Correct? |",
        "|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ])
    for r in wb_nq_rows:
        bd = r["breakdown"]
        lines.append(
            f"| **{fmt_kb(r['raw_bytes'])}** | {r['active_rules']} / {r['n_summaries']} | "
            f"**{fmt_kb(r['total_persisted_bytes'])}** | **{r['pct_of_raw_persisted']}%** (**{r['compression_ratio_x']}×**) | "
            f"{fmt_kb(r['on_disk_sqlite_bytes'])} ({r['pct_of_raw_sqlite']}%) | {fmt_kb(bd['anchors'])} | {r['retract_ms']} ms | {'PASS' if r['all_correct'] else 'FAIL'} |"
        )

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
