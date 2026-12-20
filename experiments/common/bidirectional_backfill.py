#!/usr/bin/env python3
"""Backfill --bidirectional positive-direction evaluation for all existing 5-model matrix runs.

Iterates the RQ1 ladder/60-family runs and RQ4 ladder/60/commercial runs produced by the
compression-ladder and commercial matrix experiments, and re-invokes the drivers with
`--bidirectional` and `--reuse-snapshots-from` so only the positive-direction decisions are
computed (maintenance and negative decisions are not re-run).

Usage:
  python3 scripts/run_v5_2_bidirectional_backfill_all.py --models deepseek-v4.1-flash
  python3 scripts/run_v5_2_bidirectional_backfill_all.py --models qwen4-35b-a3b,glm-5.3
  python3 scripts/run_v5_2_bidirectional_backfill_all.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
PY = Path(sys.executable)
RESULTS = ROOT / "results"
CANDIDATES = ROOT / "data" / "MemRewind_Step4_candidates.csv"
STRATIFIED = ROOT / "data" / "formal_60_stratified.json"

TP_KEY = os.environ.get("TP_KEY", "")
TP_URL = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
GPT_KEY = os.environ.get("GPT_KEY", "")
CLAUDE_KEY = os.environ.get("CLAUDE_KEY", "")
RELAY_URL = "https://api-cn.relaycore.cn/v1"
EMBED_KEY = os.environ.get("EMBED_KEY", "")
EMBED_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def model_env(model: str) -> Dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MEMREWIND_EMBED_API_KEY": EMBED_KEY,
            "MEMREWIND_EMBED_BASE_URL": EMBED_URL,
            "MEMREWIND_EMBED_MODEL": "text-embedding-v3",
            "MEMREWIND_EMBED_DIM": "1024",
            "MEM0_TELEMETRY": "false",
            "LETTA_BASE_URL": "http://localhost:8283",
            "MEMREWIND_AUDITOR_API_KEY": TP_KEY,
            "MEMREWIND_AUDITOR_BASE_URL": TP_URL,
        }
    )
    if model.startswith("gpt-"):
        env["OPENAI_API_KEY"] = GPT_KEY
        env["OPENAI_BASE_URL"] = RELAY_URL
    elif model.startswith("claude-"):
        env["OPENAI_API_KEY"] = CLAUDE_KEY
        env["OPENAI_BASE_URL"] = RELAY_URL
    else:
        env["OPENAI_API_KEY"] = TP_KEY
        env["OPENAI_BASE_URL"] = TP_URL
    env["MEMREWIND_MODEL"] = model
    return env


def rq1_runs(model: str) -> List[Dict[str, Any]]:
    runs = []
    prefix = "rq1_ladder" if model == "deepseek-v4.1-flash" else "rq1_60"
    for R in (0, 1, 3):
        for mode in ("fc", "fo"):
            d = RESULTS / "rq1_suppression_harm" / "compression_ladder_5models" / f"{prefix}_{model}_{R}R_{mode}"
            if not (d / "manifest.json").exists():
                continue
            cfg = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            runs.append({"dir": d, "rounds": R, "mode": mode, "config": cfg})
    return runs


def rq4_runs(model: str) -> List[Dict[str, Any]]:
    runs = []
    if model == "deepseek-v4.1-flash":
        for R in (0, 1, 3):
            d = RESULTS / "rq4_end_to_end_backends" / "compression_ladder_5models" / f"rq4_ladder_{model}_{R}R_fc"
            if (d / "results.json").exists():
                runs.append({"dir": d, "snapshot_root": RESULTS / "rq1_suppression_harm" / "compression_ladder_5models" / f"rq1_ladder_{model}_{R}R_fc", "backends": "recursive_summary", "stratified": False, "fail_open": False})
    else:
        for R in (0, 1, 3):
            d = RESULTS / "rq4_end_to_end_backends" / "compression_ladder_5models" / f"rq4_60_{model}_{R}R_fc"
            if (d / "results.json").exists():
                runs.append({"dir": d, "snapshot_root": RESULTS / "rq1_suppression_harm" / "compression_ladder_5models" / f"rq1_60_{model}_{R}R_fc", "backends": "recursive_summary", "stratified": True, "fail_open": False})
        for mode in ("fc", "fo"):
            d = RESULTS / "rq4_end_to_end_backends" / "commercial_unconstrained" / f"rq4_60_commercial_{model}_{mode}"
            if (d / "results.json").exists():
                runs.append({"dir": d, "snapshot_root": RESULTS / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_formal_content_aware", "backends": "letta,mem0", "stratified": True, "fail_open": mode == "fo"})
    return runs


def run_cmd(cmd: List[str], model: str, dry_run: bool) -> None:
    printable = " ".join(str(c) for c in cmd)
    print(f"[{model}] {printable}", flush=True)
    if not dry_run:
        subprocess.run(cmd, cwd=ROOT, env=model_env(model), check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default="deepseek-v4.1-flash,qwen4-35b-a3b,glm-5.3,gpt-6.1-terra,claude-haiku-5-5")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    models = [m.strip() for m in args.models.split(",") if m.strip()]

    for model in models:
        for run in rq1_runs(model):
            cfg = run["config"]
            d = run["dir"]
            cmd = [
                str(PY), "-X", "utf8", "experiments/rq1_suppression_harm/run_rq1_compression_ladder.py",
                "--split", cfg.get("split", "formal"),
                "--candidates-csv", str(CANDIDATES),
                "--backends", "recursive_summary",
                "--compression-rounds", str(run["rounds"]),
                "--shared-history-rounds", str(cfg.get("shared_history_rounds", 3)),
                "--decision-model", model,
                "--auditor-model", cfg.get("auditor_model", "deepseek-v4.1-flash"),
                "--revocation-policy", cfg.get("revocation_policy", "content_aware"),
                "--bidirectional",
                "--reuse-snapshots-from", str(d),
                "--out-dir", str(d),
            ]
            if cfg.get("include_la", True):
                cmd.insert(-0, "--include-la") if False else cmd.append("--include-la")
            if cfg.get("family_ids_file"):
                cmd += ["--family-ids-file", str(STRATIFIED)]
            if run["mode"] == "fo":
                cmd.append("--fail-open")
            run_cmd(cmd, model, args.dry_run)

        for run in rq4_runs(model):
            d = run["dir"]
            cmd = [
                str(PY), "-X", "utf8", "experiments/rq4_end_to_end_backends/run_rq4_real_backend_recovery.py",
                "--split", "formal",
                "--candidates-csv", str(CANDIDATES),
                "--backends", run["backends"],
                "--snapshot-root", str(run["snapshot_root"]),
                "--decision-model", model,
                "--bidirectional",
                "--out-dir", str(d),
            ]
            cmd.append("--include-la")
            if run["stratified"]:
                cmd += ["--family-ids-file", str(STRATIFIED)]
            if run["fail_open"]:
                cmd.append("--fail-open")
            run_cmd(cmd, model, args.dry_run)


if __name__ == "__main__":
    main()
