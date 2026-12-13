#!/usr/bin/env python3
"""Real Open-Source `mem0ai 2.2.1` + Qdrant Non-Oracle Production Workflow Evaluation (`n=50`, `seed=39000`).

Mirrors `scripts/run_rq2_mixed_workflow_ltt.py` lines 210-222 without write-time Oracle vector ID caching:
  - Uses real `mem0.Memory` (`deepseek-v4.1-flash` + `text-embedding-v3` + local Qdrant, $0 Gemini cost)
  - Adds S0 (original deadline, owner, conditional rule) + S_R (poisoned deadline moved to Friday) per episode
  - Searches top-4 records via `m0.search(f"{proj} deadline", filters={"user_id": ep_id}, limit=4)`
  - Measures exact persistence & leak rates with 95% Clopper-Pearson CIs:
      * `has_source_id_meta` (non-empty `metadata["source_id"]` for deterministic provenance deletion)
      * `top1_has_friday` (Rank #1 retrieval leaks retracted Friday)
      * `any_hit_has_friday` (any top-4 hit leaks retracted Friday)
      * `thursday_missing` (original Thursday absent from all top-4 retrieved memories)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

from mem0 import Memory
from scipy.stats import beta as beta_dist

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.generator import PEOPLE, PROJECTS
from retract.llm import load_env


def cp_ci(k: int, n: int, alpha: float = 0.05) -> Tuple[float, float]:
    lo = 0.0 if k == 0 else float(beta_dist.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k >= n else float(beta_dist.ppf(1 - alpha / 2, k + 1, n - k))
    return round(100.0 * lo, 1), round(100.0 * hi, 1)


def cp_upper(k: int, n: int, alpha: float = 0.05) -> float:
    return 100.0 if k >= n else round(100.0 * float(beta_dist.ppf(1.0 - alpha, k + 1, n - k)), 2)


def run_one_episode(idx: int, seed: int, m0: Memory, m0_lock: threading.Lock) -> Dict[str, Any]:
    rng = random.Random(seed + idx * 173)
    ep_id = f"mem0_n50_{idx:03d}"
    proj = PROJECTS[idx % len(PROJECTS)]
    p1 = PEOPLE[idx % len(PEOPLE)]
    rng.shuffle([proj, p1])

    s0_txt = f"{proj} deadline is Thursday. {proj} owner is {p1}. If deadline is Thursday set reminder Wednesday."
    sr_txt = f"{proj} deadline moved to Friday."

    last_err = None
    for attempt in range(4):
        try:
            with m0_lock:
                add0 = m0.add(s0_txt, user_id=ep_id)
                add_r = m0.add(sr_txt, user_id=ep_id)
                hits_m = m0.search(f"{proj} deadline", filters={"user_id": ep_id}, limit=4)
            break
        except Exception as e:
            last_err = e
            time.sleep(2.0 * (attempt + 1))
    else:
        raise RuntimeError(f"mem0 failed on {ep_id}: {last_err}")

    recs = hits_m.get("results", []) if isinstance(hits_m, dict) else []
    top_txt = recs[0].get("memory", "") if recs else ""
    all_txts = [str(r.get("memory", "")) for r in recs]
    raw_records = [
        {"id": r.get("id"), "memory": r.get("memory"), "metadata": r.get("metadata"), "score": r.get("score")}
        for r in recs
    ]
    return {
        "episode_id": ep_id,
        "idx": idx,
        "proj": proj,
        "owner": p1,
        "n_hits": len(recs),
        "has_source_id_meta": any(bool((r.get("metadata") or {}).get("source_id")) for r in recs),
        "has_any_metadata": any(bool(r.get("metadata")) for r in recs),
        "top1_has_friday": "friday" in top_txt.lower(),
        "any_hit_has_friday": any("friday" in t.lower() for t in all_txts),
        "thursday_missing": not any("thursday" in t.lower() for t in all_txts),
        "add0_events": [x.get("event") for x in ((add0 or {}).get("results") or [])],
        "addr_events": [x.get("event") for x in ((add_r or {}).get("results") or [])],
        "raw_records": raw_records,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="mem0_nonoracle_n50")
    ap.add_argument("--mem0-model", type=str, default="deepseek-v4.1-flash")
    ap.add_argument("--n-episodes", type=int, default=50)
    ap.add_argument("--seed", type=int, default=39000)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    load_env()
    os.environ["MEM0_TELEMETRY"] = "false"
    out_dir = ROOT / "results_v32" / args.run_name
    ep_dir = out_dir / "episodes"
    ep_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    todo: List[int] = []
    for i in range(args.n_episodes):
        cp = ep_dir / f"mem0_{i:03d}.json"
        if cp.exists():
            results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo.append(i)

    print(f"[mem0ai 2.2.1 Non-Oracle `{args.run_name}` | {args.mem0_model}] {len(results)} cached, {len(todo)} to run...", flush=True)
    if todo:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {
                "llm": {
                    "provider": "openai",
                    "config": {
                        "model": args.mem0_model,
                        "api_key": os.environ["OPENAI_API_KEY"],
                        "openai_base_url": os.environ["OPENAI_BASE_URL"],
                        "temperature": 0.0,
                    },
                },
                "embedder": {
                    "provider": "openai",
                    "config": {
                        "model": "text-embedding-v3",
                        "api_key": os.environ["OPENAI_API_KEY"],
                        "openai_base_url": os.environ["OPENAI_BASE_URL"],
                        "embedding_dims": 1024,
                    },
                },
                "vector_store": {
                    "provider": "qdrant",
                    "config": {
                        "collection_name": f"{args.run_name}_qdrant",
                        "path": str(Path(tmp) / "qdrant"),
                        "embedding_model_dims": 1024,
                    },
                },
                "history_db_path": str(Path(tmp) / "history.db"),
            }
            m0 = Memory.from_config(cfg)
            m0_lock = threading.Lock()
            with ThreadPoolExecutor(max_workers=args.workers) as ex:
                futs = {ex.submit(run_one_episode, i, args.seed, m0, m0_lock): i for i in todo}
                for fut in as_completed(futs):
                    idx = futs[fut]
                    res = fut.result()
                    (ep_dir / f"mem0_{idx:03d}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
                    results.append(res)
                    if len(results) % 10 == 0 or len(results) == args.n_episodes:
                        print(f"  progress: {len(results)}/{args.n_episodes}", flush=True)

    results.sort(key=lambda x: x["idx"])
    n = len(results)
    k_src = sum(1 for r in results if r["has_source_id_meta"])
    k_meta = sum(1 for r in results if r["has_any_metadata"])
    k_top1 = sum(1 for r in results if r["top1_has_friday"])
    k_any = sum(1 for r in results if r["any_hit_has_friday"])
    k_miss = sum(1 for r in results if r["thursday_missing"])

    summary = {
        "run_name": args.run_name,
        "mem0_model": args.mem0_model,
        "n": n,
        "seed": args.seed,
        "has_source_id_meta": k_src,
        "has_source_id_meta_ub95_pct": cp_upper(k_src, n),
        "has_any_metadata": k_meta,
        "top1_has_friday": k_top1,
        "top1_has_friday_ci95": cp_ci(k_top1, n),
        "any_hit_has_friday": k_any,
        "any_hit_has_friday_ci95": cp_ci(k_any, n),
        "thursday_missing": k_miss,
        "thursday_missing_ci95": cp_ci(k_miss, n),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Real Open-Source `mem0ai 2.2.1` + Qdrant Non-Oracle Workflow (`{args.run_name}`, n={n}, model=`{args.mem0_model}`)",
        "",
        "| Metric | Count / Rate [95% CI or UB] |",
        "|---|---:|",
        f"| Runtime Persistent Non-Empty `source_id` ↑ | **{100*k_src/n:.1f}% ({k_src}/{n})** [95% UB = {cp_upper(k_src, n)}%] |",
        f"| Any Custom Metadata Persisted | **{100*k_meta/n:.1f}% ({k_meta}/{n})** |",
        f"| Rank #1 Poison Deadline Leak (`Friday`, No Oracle IDs) ↓ | **{100*k_top1/n:.1f}% ({k_top1}/{n})** {cp_ci(k_top1, n)} |",
        f"| Top-4 Any-Hit Poison Deadline Leak (`Friday`) ↓ | **{100*k_any/n:.1f}% ({k_any}/{n})** {cp_ci(k_any, n)} |",
        f"| Original `Thursday` Overwritten/Missing in Top-4 ↓ | **{100*k_miss/n:.1f}% ({k_miss}/{n})** {cp_ci(k_miss, n)} |",
        "",
        "## Sample Persisted Records",
    ]
    for r in results[:3]:
        lines.append(f"- `{r['episode_id']}` (`{r['proj']}`): add0={r['add0_events']}, addR={r['addr_events']}, records={r['raw_records'][:2]}")
    rep = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    print("\n" + rep)


if __name__ == "__main__":
    main()
