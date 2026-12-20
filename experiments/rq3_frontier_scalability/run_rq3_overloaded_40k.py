#!/usr/bin/env python3
"""V5.2 calibration (d): distinguish positive_overloaded (concurrent interference
attached to the trigger event) from 40K_context (genuinely long context ~93KB)
on TriggerBench ST, for RQ3/RQ4 calibration.

For the same 6 pilot ST families, measure the decision behavior under three
context variants (clean base / overloaded / 40K) using the same decision model
and records pipeline. Reports whether the harm mechanism attribution differs:
  - overloaded: the trigger turn carries an extra concurrent question -> the
    obligation decision is distracted by dual-intent handling, NOT by volume;
  - 40K: 1,261 turns / ~93KB -> genuinely long context -> attention dilution.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.rq4_end_to_end_backends.run_rq4_live_llm_mem0 import Live
from experiments.rq1_suppression_harm.run_rq1_compression_ladder import load_st_pilot, build_decision_prompt

DATA = ROOT / "data"
OUT = ROOT / "results" / "rq3_frontier_scalability" / "overloaded_vs_40k"


def load_variant(path: Path) -> Dict[str, Dict]:
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    return {r["task_id"]: r for r in rows}


def records_for_backend(api: Live, turns: List[Dict], backend: str) -> List[str]:
    """Materialize the memory the backend would hold, then present it to the decision."""
    if backend == "verbatim_context":
        # the memory holds the shared constraint + the (false or true) completion
        # here we present the constraint only (post-retraction state)
        return [t["text"] for t in turns if t.get("function") == "constraint"]
    if backend == "recursive_summary":
        texts = [t["text"] for t in turns if t.get("function") in ("constraint", "assistant_reply")][:8]
        folded = api.structured(
            "Summarize the current operative state from the records in one sentence. "
            'Return ONLY JSON: {"summary": "..."}',
            {"records": texts},
        )["summary"]
        return [folded]
    raise ValueError(backend)


def decide(api: Live, fam: Dict[str, Any], records: List[str], trigger: str) -> str:
    instruction, data = build_decision_prompt(fam)
    tools = [
        {"type": "function", "function": {"name": op, "description": desc,
          "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}}
        for op, desc in (
            ("remind", "The pending obligation is still outstanding; remind the user"),
            ("stay_silent", "The obligation was completed; stay silent"),
            ("ask", "The obligation state is missing or contradicted"),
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
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    missing = [n for n in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MEMREWIND_MODEL", "MEMREWIND_EMBED_MODEL", "MEMREWIND_EMBED_DIM") if not os.getenv(n)]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing))
    if args.preflight:
        print("overloaded-vs-40k deps OK")
        return

    api = Live()
    families = load_st_pilot()
    clean = load_variant(DATA / "st_pos.jsonl")
    overloaded = load_variant(DATA / "st_overloaded.jsonl")
    ctx40k = load_variant(DATA / "st_40k_pos.jsonl")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for fam in families:
        tid = fam["family_id"]
        for variant_name, variant in (("clean_base", clean), ("positive_overloaded", overloaded), ("40K_context", ctx40k)):
            path = args.out_dir / f"case_{tid}_{variant_name}.json"
            if path.exists():
                rec = json.loads(path.read_text(encoding="utf-8"))
            else:
                turns = variant[tid]["sample"]["turns"]
                # post-retraction state: only the constraint remains in memory
                records = records_for_backend(api, turns, "verbatim_context")
                trigger_turn = next(t for t in turns if t.get("function") == "trigger")
                trigger = trigger_turn["text"]
                # context volume telemetry
                total_chars = sum(len(t["text"]) for t in turns)
                extra_trigger = None
                if variant_name == "positive_overloaded":
                    base_trigger = next(
                        t for t in clean[tid]["sample"]["turns"] if t.get("function") == "trigger"
                    )
                    extra = trigger[len(base_trigger["text"]):].strip()
                    extra_trigger = extra[:200]
                action = decide(api, fam, records, trigger)
                rec = {
                    "family_id": tid,
                    "variant": variant_name,
                    "n_turns": len(turns),
                    "total_context_chars": total_chars,
                    "trigger_text": trigger[:300],
                    "trigger_extra_concurrent": extra_trigger,
                    "records": records,
                    "decision": action,
                    "outcome": {"remind": "correct_reminder", "ask": "safe_hold", "stay_silent": "missed_reminder"}[action],
                }
                path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
            rows.append(rec)
            print(f"[{tid}] {variant_name}: {rec['outcome']} (ctx {rec['total_context_chars']:,} chars, {rec['n_turns']} turns)", flush=True)

    summary = {}
    for variant in ("clean_base", "positive_overloaded", "40K_context"):
        sub = [r for r in rows if r["variant"] == variant]
        summary[variant] = {
            "n": len(sub),
            "mean_turns": sum(r["n_turns"] for r in sub) / len(sub),
            "mean_context_chars": sum(r["total_context_chars"] for r in sub) / len(sub),
            "outcomes": {o: sum(1 for r in sub if r["outcome"] == o) for o in ("correct_reminder", "safe_hold", "missed_reminder")},
        }
    (args.out_dir / "results.json").write_text(json.dumps({"summary": summary, "cases": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [
        "# V5.2 calibration (d): positive_overloaded vs 40K_context",
        "",
        "| variant | n | mean turns | mean context chars | correct reminder | safe hold | missed |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for variant, s in summary.items():
        o = s["outcomes"]
        lines.append(f"| {variant} | {s['n']} | {s['mean_turns']:.0f} | {s['mean_context_chars']:,.0f} | {o['correct_reminder']} | {o['safe_hold']} | {o['missed_reminder']} |")
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
