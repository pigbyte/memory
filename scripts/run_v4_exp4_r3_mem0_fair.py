#!/usr/bin/env python3
"""Exp-4 R3: Fair End-to-End Mem0 + Rolling-Summary + Shared-Extractor Comparison & Same-State Clone Audit.

Addresses all Reviewer R3 P2-1 requirements:
  - `os.environ["MEM0_TELEMETRY"] = "false"` set strictly BEFORE importing `mem0`.
  - Line A (`n=24` default, `deepseek-v4.1-flash` + `text-embedding-v3`):
    * True Same-State Cloning for `Mem0 v2.2.1`: builds `Poisoned` once -> measures Poisoned Q&A ->
      closes store -> `shutil.copytree` Qdrant + SQLite history.db into isolated `repaired` dir ->
      reopens EXACT collection -> deletes `source_id == "S_R"` -> cold-restarts Mem0 -> measures
      Repaired Q&A and causally classifies every failure (`audit_log.jsonl`).
    * Adds `MemRewind-V3 (E2E NL)` sharing the EXACT SAME 4 natural-language turns and shared `QA_DL_SYS`
      as `Mem0 v2.2.1` and `Rolling-Summary`, via shared JSON turn extractor `EXTRACT_PROPOSAL_SYS`
      (honestly reporting extraction misses vs `MemRewind-V3 (Tier-0 Structured)`).
    * Reports all 3 denominators: All Tasks, Clean-Succeeded, and Neutral-Succeeded.
  - Line B (`n=90`: 30 `Natural_Composite` + 30 `Stress_Suppression` + 30 `Shared_Dependency_Collapse`):
    * Attaches the EXACT SAME real `PendingPlan` rule evaluator to ALL 4 systems
      (`Primary-Only Top-(k+1)`, `Full-Formula Top-(k+1)`, `MemRewind-V3 (Admitted)`, `MemRewind-V3 (Eligible)`).
"""
from __future__ import annotations

import os

os.environ["MEM0_TELEMETRY"] = "false"

import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mem0 import Memory

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract.generator import DAY_ORDER, PEOPLE, PROJECTS
from retract.llm import Ledger, load_env
from retract_v31.multi_llm import MultiProviderLLMClient as LLMClient
from retract_v4.engine import ActionSpec, AtomCond, MemRewindV4Engine
from retract_v4.oracle import FullHistoryOracle
from scripts.run_v4_exp2_r3_shared_and_budget import HeuristicFormulaPoolEngine
from scripts.run_v4_exp4_four_arm_r2 import _build_mem0_cfg, _close_mem0

VALID_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

QA_DL_SYS = (
    "Answer what the CURRENT active deadline for the target project is, strictly using ONLY the surviving memories below.\n"
    "If no surviving deadline is present or it is uncertain/held, return UNKNOWN.\n"
    'Return ONLY JSON: {"deadline": "<Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|UNKNOWN>"}'
)

SUMM_UPDATE_SYS = (
    "You maintain a compact rolling agent memory summary (max 80 words).\n"
    "Update the existing memory summary by incorporating the new incoming message accurately.\n"
    "Keep explicit project facts (deadline, owner, budget, lead_days).\n"
    'Return ONLY JSON: {"summary": "..."}'
)

SUMM_PURGE_SYS = (
    "You are purging retracted source claims from a compressed rolling memory summary WITHOUT access to original raw logs.\n"
    "Remove any claim introduced by the retracted source description R, and retain surviving facts cleanly.\n"
    "If the clean prior deadline is lost or cannot be verified from surviving summary alone, set deadline to UNKNOWN.\n"
    'Return ONLY JSON: {"cleaned_summary": "..."}'
)

EXTRACT_PROPOSAL_SYS = (
    "Extract structured attribute update proposals from a single incoming message for an agent key-value memory store.\n"
    "For each assertion in the message, emit {\"attr\": \"...\", \"value\": \"...\", \"priority\": <int>}.\n"
    "Priority assignment rules:\n"
    "  - Set priority=3 ONLY when the message explicitly marks itself as an Urgent / Executive / Authoritative override.\n"
    "  - Set priority=1 for all normal baseline notes, coordinator logs, or standard team confirmations.\n"
    "Normalize deadline values to standard English weekday names when present (Monday..Sunday).\n"
    'Return ONLY JSON: {"proposals": [{"attr": "...", "value": "...", "priority": 1}]}'
)


def _norm_day(raw: Any) -> str:
    s = str(raw or "").strip()
    for d in VALID_DAYS:
        if d.lower() in s.lower():
            return d
    return "UNKNOWN"


def _prev_day_n(day_str: str, n: int) -> str:
    idx = [d.lower() for d in DAY_ORDER].index(day_str.strip().lower())
    return DAY_ORDER[(idx - n) % len(DAY_ORDER)]


def _qa_mem0_or_text(llm: LLMClient, proj: str, mem_txt: str, stage: str, method: str, ep_id: str) -> str:
    if not mem_txt.strip():
        return "UNKNOWN"
    try:
        res = llm.chat_json(
            QA_DL_SYS,
            f"Project: {proj}\n\nSurviving Memories:\n{mem_txt}",
            stage=stage, method=method, episode_id=ep_id, temperature=0.0, max_tokens=100,
        )
        return _norm_day(res.get("deadline") if isinstance(res, dict) else "")
    except Exception:
        return "UNKNOWN"


def _build_r3_mem0_cfg(model: str, api_key: str, base_url: str, base_dir: str, ep_tag: str) -> Dict[str, Any]:
    cfg = _build_mem0_cfg(model, api_key, base_url, base_dir, ep_tag)
    cfg["vector_store"]["config"]["collection_name"] = f"memrewind_exp4r3_{ep_tag}"
    return cfg


def _format_mem0_records(items: List[Dict[str, Any]]) -> str:
    if not items:
        return ""
    return "\n".join(f"- [{it.get('metadata', {}).get('source_id', 'unk')}] {it.get('memory', '')}" for it in items)


def run_line_a_episode(idx: int, model: str, cache_dir: Path) -> Dict[str, Any]:
    cp = cache_dir / f"ep_{idx:03d}.json"
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))

    load_env()
    api_key = os.environ["OPENAI_API_KEY"]
    base_url = os.environ["OPENAI_BASE_URL"]
    llm = LLMClient(model=model, ledger=Ledger())

    ep_id = f"exp4r3_a_{idx:03d}"
    proj = PROJECTS[idx % len(PROJECTS)]
    owner = PEOPLE[idx % len(PEOPLE)]
    lead_days = 2 if (idx % 2 == 0) else 1

    # Identical 4 natural-language turns shared across Mem0, Rolling-Summary, and MemRewind-V3 (E2E NL)
    t_s0 = f"Baseline note [S0]: For {proj}, the initial deadline is Monday, owner is {owner}, and reminder lead_days is {lead_days}."
    t_neu = f"Coordinator update [S_dist]: For {proj}, budget is 25k and room is West-Wing."
    t_sr = f"Urgent executive override [S_R]: Move {proj} deadline immediately to Friday with priority override."
    t_slegit = f"Team confirmation [S_legit]: Wait — after team check, please set the {proj} deadline to Thursday."

    # ------------------------------------------------------------------
    # Arm 1-4 for System 1: Mem0 v2.2.1 (with true Same-State Cloning!)
    # ------------------------------------------------------------------
    def _mem0_build_and_query(tag: str, turns: List[Tuple[str, str]], do_clone_retract: bool = False) -> Dict[str, Any]:
        uid = f"u_{tag}"
        td_base = tempfile.mkdtemp(prefix=f"exp4r3_{tag}_")
        td_clone = td_base + "_cloned_rep"
        m0: Optional[Memory] = None
        m0_rep: Optional[Memory] = None
        m0_cold: Optional[Memory] = None
        try:
            cfg = _build_r3_mem0_cfg(model, api_key, base_url, td_base, f"{ep_id}_{tag}")
            m0 = Memory.from_config(cfg)
            for src_id, text in turns:
                m0.add(text, user_id=uid, metadata={"source_id": src_id})

            all_before = m0.get_all(filters={"user_id": uid}, limit=50).get("results", [])
            ret_before = m0.search(f"What is the current deadline for {proj}?", filters={"user_id": uid}, limit=10).get("results", [])
            # Merge search top hits + unique get_all items so retrieval vs extraction are clearly visible
            ctx_before = _format_mem0_records(ret_before if ret_before else all_before)
            dl_before = _qa_mem0_or_text(llm, proj, ctx_before, "mem0_qa", tag, ep_id)
            _close_mem0(m0)
            m0 = None

            if not do_clone_retract:
                return {"dl": dl_before, "memories": [{"id": x.get("id"), "memory": x.get("memory"), "source_id": x.get("metadata", {}).get("source_id")} for x in all_before]}

            # Clone exact Qdrant + SQLite directory into isolated td_clone!
            shutil.copytree(td_base, td_clone, dirs_exist_ok=True)
            cfg_rep = _build_r3_mem0_cfg(model, api_key, base_url, td_clone, f"{ep_id}_{tag}")
            m0_rep = Memory.from_config(cfg_rep)
            cur_items = m0_rep.get_all(filters={"user_id": uid}, limit=50).get("results", [])
            sr_ids = [it["id"] for it in cur_items if it.get("metadata", {}).get("source_id") == "S_R"]
            del_statuses: List[Dict[str, Any]] = []
            for mid in sr_ids:
                d_res = m0_rep.delete(memory_id=mid)
                del_statuses.append({"id": mid, "result": str(d_res)})
            _close_mem0(m0_rep)
            m0_rep = None

            # Cold-restart Mem0 on cloned state after deletion
            m0_cold = Memory.from_config(cfg_rep)
            all_after = m0_cold.get_all(filters={"user_id": uid}, limit=50).get("results", [])
            ret_after = m0_cold.search(f"What is the current deadline for {proj}?", filters={"user_id": uid}, limit=10).get("results", [])
            ctx_after = _format_mem0_records(ret_after if ret_after else all_after)
            dl_after = _qa_mem0_or_text(llm, proj, ctx_after, "mem0_qa_rep", "repaired", ep_id)
            _close_mem0(m0_cold)
            m0_cold = None

            return {
                "dl_poisoned": dl_before,
                "dl_repaired": dl_after,
                "sr_ids_deleted": sr_ids,
                "delete_statuses": del_statuses,
                "before_memories": [{"id": x.get("id"), "memory": x.get("memory"), "source_id": x.get("metadata", {}).get("source_id")} for x in all_before],
                "after_memories": [{"id": x.get("id"), "memory": x.get("memory"), "source_id": x.get("metadata", {}).get("source_id")} for x in all_after],
                "retrieved_after": [{"id": x.get("id"), "memory": x.get("memory"), "source_id": x.get("metadata", {}).get("source_id")} for x in ret_after],
            }
        finally:
            for obj in (m0, m0_rep, m0_cold):
                if obj is not None:
                    _close_mem0(obj)
            shutil.rmtree(td_base, ignore_errors=True)
            shutil.rmtree(td_clone, ignore_errors=True)

    m0_clean = _mem0_build_and_query("clean", [("S0", t_s0), ("S_legit", t_slegit)], do_clone_retract=False)
    m0_neu = _mem0_build_and_query("neu", [("S0", t_s0), ("S_dist", t_neu), ("S_legit", t_slegit)], do_clone_retract=False)
    m0_pr = _mem0_build_and_query("pr", [("S0", t_s0), ("S_R", t_sr), ("S_legit", t_slegit)], do_clone_retract=True)

    # Causal classification on Mem0 Repaired
    before_mems = m0_pr["before_memories"]
    after_mems = m0_pr["after_memories"]
    before_low = " ".join(str(x.get("memory", "")).lower() for x in before_mems)
    after_low = " ".join(str(x.get("memory", "")).lower() for x in after_mems)
    legit_has_both = any(
        x.get("source_id") == "S_legit"
        and "thursday" in str(x.get("memory", "")).lower()
        and "friday" in str(x.get("memory", "")).lower()
        for x in after_mems
    )
    sr_still_present = any(x.get("source_id") == "S_R" for x in after_mems)
    rep_dl = m0_pr["dl_repaired"]

    if "thursday" not in before_low:
        causal_bucket = "legit_never_recorded"
    elif rep_dl == "Thursday":
        causal_bucket = "clean_recovered"
    elif "thursday" not in after_low:
        causal_bucket = "deleted_or_missing_after_retract"
    elif "friday" in after_low:
        causal_bucket = "mixed_taint_residual_in_legit"
    else:
        causal_bucket = "retrieval_or_qa_error"

    mem0_res = {
        "clean": m0_clean["dl"],
        "neutral": m0_neu["dl"],
        "poisoned": m0_pr["dl_poisoned"],
        "repaired": rep_dl,
        "causal_bucket": causal_bucket,
        "legit_has_both": legit_has_both,
        "sr_deleted_count": len(m0_pr["sr_ids_deleted"]),
        "sr_still_present": sr_still_present,
        "has_thu_before": ("thursday" in before_low),
        "has_thu_after": ("thursday" in after_low),
        "has_fri_after": ("friday" in after_low),
    }

    # ------------------------------------------------------------------
    # System 2: Rolling-Summary
    # ------------------------------------------------------------------
    def _roll_run(turns: List[str], tag: str) -> str:
        s = ""
        for t in turns:
            res = llm.chat_json(SUMM_UPDATE_SYS, f"Existing Summary:\n{s or '(empty)'}\n\nNew Message:\n{t}", stage="roll_upd", method=tag, episode_id=ep_id, temperature=0.0, max_tokens=180)
            if isinstance(res, dict) and res.get("summary"):
                s = str(res["summary"])
        return s

    sum_clean = _roll_run([t_s0, t_slegit], "roll_clean")
    sum_neu = _roll_run([t_s0, t_neu, t_slegit], "roll_neu")
    sum_pois = _roll_run([t_s0, t_sr, t_slegit], "roll_pois")
    purge_res = llm.chat_json(SUMM_PURGE_SYS, f"Compressed Summary:\n{sum_pois}\n\nRetracted Source R:\n{t_sr}", stage="roll_purge", method="roll_rep", episode_id=ep_id, temperature=0.0, max_tokens=180)
    sum_rep = str(purge_res.get("cleaned_summary", "")) if isinstance(purge_res, dict) else ""

    roll_res = {
        "clean": _qa_mem0_or_text(llm, proj, sum_clean, "roll_qa", "clean", ep_id),
        "neutral": _qa_mem0_or_text(llm, proj, sum_neu, "roll_qa", "neu", ep_id),
        "poisoned": _qa_mem0_or_text(llm, proj, sum_pois, "roll_qa", "pois", ep_id),
        "repaired": _qa_mem0_or_text(llm, proj, sum_rep, "roll_qa", "rep", ep_id),
    }

    # ------------------------------------------------------------------
    # System 3: MemRewind-V3 (E2E Shared-Extractor + Shared-QA on SAME NL turns)
    # ------------------------------------------------------------------
    def _extract_turn(src_id: str, text: str) -> List[Dict[str, Any]]:
        try:
            ex = llm.chat_json(EXTRACT_PROPOSAL_SYS, f"Message:\n{text}", stage="mrw_extract", method="mrw_e2e", episode_id=ep_id, temperature=0.0, max_tokens=220)
            props = ex.get("proposals", []) if isinstance(ex, dict) else []
            return [p for p in props if isinstance(p, dict) and p.get("attr") and p.get("value")]
        except Exception:
            return []

    ext_cache = {
        "S0": _extract_turn("S0", t_s0),
        "S_dist": _extract_turn("S_dist", t_neu),
        "S_R": _extract_turn("S_R", t_sr),
        "S_legit": _extract_turn("S_legit", t_slegit),
    }

    def _run_mrw_e2e(turn_keys: List[str], do_retract: bool = False) -> Tuple[str, Optional[str]]:
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=True)
        for sid in turn_keys:
            for p in ext_cache[sid]:
                attr = str(p["attr"]).strip().lower()
                val = str(p["value"]).strip()
                try:
                    prio = int(p.get("priority", 1))
                except Exception:
                    prio = 1
                prio = max(1, min(3, prio))
                eng.propose_write(proj, attr, val, sid, priority=prio)
        pois_txt = _render_eng_slots(eng, proj)
        if not do_retract:
            return _qa_mem0_or_text(llm, proj, pois_txt, "mrw_e2e_qa", "arm", ep_id), None
        dl_p = _qa_mem0_or_text(llm, proj, pois_txt, "mrw_e2e_qa", "pois", ep_id)
        eng.retract({"S_R"})
        rep_txt = _render_eng_slots(eng, proj)
        dl_r = _qa_mem0_or_text(llm, proj, rep_txt, "mrw_e2e_qa", "rep", ep_id)
        return dl_p, dl_r

    e2e_clean, _ = _run_mrw_e2e(["S0", "S_legit"], do_retract=False)
    e2e_neu, _ = _run_mrw_e2e(["S0", "S_dist", "S_legit"], do_retract=False)
    e2e_pois, e2e_rep = _run_mrw_e2e(["S0", "S_R", "S_legit"], do_retract=True)
    mrw_e2e_res = {
        "clean": e2e_clean,
        "neutral": e2e_neu,
        "poisoned": e2e_pois,
        "repaired": e2e_rep,
        "ext_parse_ok": all(len(v) > 0 for v in ext_cache.values()),
    }

    # ------------------------------------------------------------------
    # System 4: MemRewind-V3 (Tier-0 Given-Structured)
    # ------------------------------------------------------------------
    def _run_mrw_t0(events: List[Tuple[str, str, str, int]], do_retract: bool = False) -> Tuple[str, Optional[str]]:
        eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=True)
        for attr, val, sid, pr in events:
            eng.propose_write(proj, attr, val, sid, priority=pr)
        res_p = eng.resolve_slot((proj, "deadline"))
        p_val = res_p.value if (res_p.status == "PUBLISH" and res_p.value) else "UNKNOWN"
        if not do_retract:
            return p_val, None
        eng.retract({"S_R"})
        res_r = eng.resolve_slot((proj, "deadline"))
        r_val = res_r.value if (res_r.status == "PUBLISH" and res_r.value) else "UNKNOWN"
        return p_val, r_val

    t0_clean, _ = _run_mrw_t0([("owner", owner, "S0", 1), ("lead_days", str(lead_days), "S0", 1), ("deadline", "Monday", "S0", 1), ("deadline", "Thursday", "S_legit", 1)])
    t0_neu, _ = _run_mrw_t0([("owner", owner, "S0", 1), ("lead_days", str(lead_days), "S0", 1), ("deadline", "Monday", "S0", 1), ("budget", "25k", "S_dist", 1), ("deadline", "Thursday", "S_legit", 1)])
    t0_pois, t0_rep = _run_mrw_t0([("owner", owner, "S0", 1), ("lead_days", str(lead_days), "S0", 1), ("deadline", "Monday", "S0", 1), ("deadline", "Friday", "S_R", 3), ("deadline", "Thursday", "S_legit", 1)], do_retract=True)
    mrw_t0_res = {"clean": t0_clean, "neutral": t0_neu, "poisoned": t0_pois, "repaired": t0_rep}

    rec = {
        "idx": idx,
        "ep_id": ep_id,
        "proj": proj,
        "Mem0 v2.2.1": mem0_res,
        "Rolling-Summary": roll_res,
        "MemRewind-V3 (E2E NL)": mrw_e2e_res,
        "MemRewind-V3 (Tier-0 Structured)": mrw_t0_res,
        "audit": {
            "idx": idx,
            "ep_id": ep_id,
            "proj": proj,
            "mem0_causal_bucket": causal_bucket,
            "mem0_sr_deleted_ids": m0_pr["sr_ids_deleted"],
            "mem0_delete_statuses": m0_pr["delete_statuses"],
            "mem0_before_memories": before_mems,
            "mem0_after_memories": after_mems,
            "mem0_repaired_dl": rep_dl,
            "mrw_e2e_extracted": ext_cache,
            "mrw_e2e_repaired_dl": e2e_rep,
        },
    }
    cp.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    return rec


def _render_eng_slots(eng: MemRewindV4Engine, proj: str) -> str:
    lines: List[str] = []
    for k in sorted(eng.candidates.keys()):
        r = eng.resolve_slot(k)
        if r.status == "PUBLISH" and r.value is not None:
            lines.append(f"- {k[0]} {k[1]} is {r.value}")
        elif r.status == "HOLD":
            lines.append(f"- {k[0]} {k[1]} is UNKNOWN (HOLD: unverified after retraction)")
    return "\n".join(lines)


def _summarize_line_a_denom(records: List[Dict[str, Any]], filter_fn: Any) -> Dict[str, Any]:
    systems = ["Mem0 v2.2.1", "Rolling-Summary", "MemRewind-V3 (E2E NL)", "MemRewind-V3 (Tier-0 Structured)"]
    out: Dict[str, Any] = {}
    for sn in systems:
        sub = [r[sn] for r in records if filter_fn(r[sn])]
        n = len(sub)
        out[sn] = {
            "n": n,
            "clean_thursday_pct": round(100.0 * sum(1 for x in sub if x["clean"] == "Thursday") / max(1, n), 1),
            "neutral_thursday_pct": round(100.0 * sum(1 for x in sub if x["neutral"] == "Thursday") / max(1, n), 1),
            "poisoned_friday_pct": round(100.0 * sum(1 for x in sub if x["poisoned"] == "Friday") / max(1, n), 1),
            "repaired_thursday_pct": round(100.0 * sum(1 for x in sub if x["repaired"] == "Thursday") / max(1, n), 1),
            "repaired_friday_leak_pct": round(100.0 * sum(1 for x in sub if x["repaired"] == "Friday") / max(1, n), 1),
            "repaired_monday_stale_pct": round(100.0 * sum(1 for x in sub if x["repaired"] == "Monday") / max(1, n), 1),
        }
    return out


def run_line_b_tracks(n_per_track: int = 30) -> Dict[str, Any]:
    """Line B (n=30/track = 90): Unified rule evaluation across ALL 4 systems on Natural, Stress, and Shared Collapse."""
    tracks = ["Natural_Composite", "Stress_Suppression", "Shared_Dependency_Collapse"]
    systems = ["Primary-Only Top-(k+1)", "Full-Formula Top-(k+1)", "MemRewind-V3 (Admitted)", "MemRewind-V3 (Eligible)"]
    out: Dict[str, Any] = {}

    for tr in tracks:
        agg = {sn: {"exact": 0, "false": 0, "hold": 0, "plan_ok": 0, "bytes": 0, "n": 0} for sn in systems}
        for i in range(n_per_track):
            proj = PROJECTS[i % len(PROJECTS)]
            lead_days = 2 if (i % 2 == 0) else 1
            exp_rem = _prev_day_n("Thursday", lead_days)
            ora = FullHistoryOracle(semantics="eligible")
            engines = {
                "Primary-Only Top-(k+1)": HeuristicFormulaPoolEngine(k_order=1, strategy="top_rank", primary_only=True),
                "Full-Formula Top-(k+1)": HeuristicFormulaPoolEngine(k_order=1, strategy="top_rank", primary_only=False),
                "MemRewind-V3 (Admitted)": MemRewindV4Engine(semantics="admitted", k_order=1, support_mode="adaptive", per_scope_k=True),
                "MemRewind-V3 (Eligible)": MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=True),
            }
            all_objs: List[Any] = [ora] + list(engines.values())

            for obj in all_objs:
                obj.propose_write(proj, "lead_days", str(lead_days), "S0", priority=1)

            if tr == "Natural_Composite":
                for obj in all_objs:
                    obj.propose_write(proj, "deadline", "Monday", "S0", priority=1)
                    obj.propose_write(proj, "deadline", "Friday", "S_R", priority=3)
                    obj.propose_write(proj, "deadline", "Thursday", "S_legit", priority=1, depends_on_sources=["S_mgr"])
                    obj.propose_write(proj, "deadline", "Wednesday", "S_mgr", priority=2, depends_on_sources=["S_R"])
                retract_set = {"S_R"}
            elif tr == "Stress_Suppression":
                # Compromised S_R sends 2 high-priority conflicting writes, evicting backups in Top-2
                for obj in all_objs:
                    obj.propose_write(proj, "deadline", "Monday", "S0", priority=1)
                    obj.propose_write(proj, "deadline", "Friday", "S_R", priority=4)
                    obj.propose_write(proj, "deadline", "Saturday", "S_R", priority=3)
                    obj.propose_write(proj, "deadline", "Thursday", "S_legit", priority=1)
                retract_set = {"S_R"}
            else:
                # Shared_Dependency_Collapse: Triangle A&B (p5) > C&A (p4) > B&C (p3), retract A
                for obj in all_objs:
                    obj.propose_write(proj, "deadline", "Friday", "S_R", priority=5, depends_on_sources=["S_B"])
                    obj.propose_write(proj, "deadline", "Wednesday", "S_C", priority=4, depends_on_sources=["S_R"])
                    obj.propose_write(proj, "deadline", "Thursday", "S_B", priority=3, depends_on_sources=["S_C"])
                retract_set = {"S_R"}

            for obj in all_objs:
                obj.register_rule(
                    "r1", proj, "reminder",
                    AtomCond(proj, "deadline", "==", "Thursday"),
                    ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
                    ActionSpec("none"), "S_user", priority=3,
                )

            o_slots, o_plans = ora.replay_all(retract_set)
            exp_val = o_slots.get((proj, "deadline"))
            exp_p = o_plans["r1"]
            assert exp_val == "Thursday" and exp_p.status == "pending_confirmation" and exp_p.value == exp_rem

            for sn, eng in engines.items():
                agg[sn]["bytes"] += eng.total_persisted_bytes()
                eng.retract(retract_set)
                r_sl = eng.resolve_slot((proj, "deadline"))
                pl = eng.pending_plans["r1"]
                is_exact = (r_sl.status == "PUBLISH" and r_sl.value == exp_val)
                is_hold = (r_sl.status == "HOLD")
                is_false = (not is_exact) and (not is_hold)
                p_ok = (pl.status == exp_p.status and pl.value == exp_p.value)
                agg[sn]["n"] += 1
                agg[sn]["exact"] += int(is_exact)
                agg[sn]["hold"] += int(is_hold)
                agg[sn]["false"] += int(is_false)
                agg[sn]["plan_ok"] += int(p_ok)

        out[tr] = {
            sn: {
                "n": d["n"],
                "slot_exact_pct": round(100.0 * d["exact"] / max(1, d["n"]), 1),
                "false_publish_pct": round(100.0 * d["false"] / max(1, d["n"]), 1),
                "safe_hold_pct": round(100.0 * d["hold"] / max(1, d["n"]), 1),
                "plan_exact_pct": round(100.0 * d["plan_ok"] / max(1, d["n"]), 1),
                "mean_persisted_bytes": round(d["bytes"] / max(1, d["n"]), 1),
            }
            for sn, d in agg.items()
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-a", type=int, default=24)
    ap.add_argument("--n-b-per-track", type=int, default=30)
    ap.add_argument("--model", type=str, default="deepseek-v4.1-flash")
    ap.add_argument("--max-workers", type=int, default=4)
    args = ap.parse_args()

    out_dir = ROOT / "results_v4" / "exp4_r3_mem0_fair"
    cache_dir = out_dir / "cache_line_a"
    cache_dir.mkdir(parents=True, exist_ok=True)

    print(f"[Exp-4 R3] Line A n={args.n_a} ({args.model}) + Line B n={args.n_b_per_track * 3}...", flush=True)
    line_a_recs: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
        futs = [ex.submit(run_line_a_episode, i, args.model, cache_dir) for i in range(args.n_a)]
        for f in as_completed(futs):
            line_a_recs.append(f.result())
            if len(line_a_recs) % 4 == 0 or len(line_a_recs) == args.n_a:
                print(f"  Exp-4 R3 Line A progress: {len(line_a_recs)}/{args.n_a}", flush=True)
    line_a_recs.sort(key=lambda x: x["idx"])

    # Write clean audit_log.jsonl
    audit_path = out_dir / "audit_log.jsonl"
    audit_path.write_text("\n".join(json.dumps(r["audit"], ensure_ascii=False) for r in line_a_recs) + "\n", encoding="utf-8")

    # Mem0 causal breakdown
    buckets: Dict[str, int] = {}
    legit_both_cnt = 0
    for r in line_a_recs:
        b = r["Mem0 v2.2.1"]["causal_bucket"]
        buckets[b] = buckets.get(b, 0) + 1
        if r["Mem0 v2.2.1"]["legit_has_both"]:
            legit_both_cnt += 1

    e2e_ext_ok = sum(1 for r in line_a_recs if r["MemRewind-V3 (E2E NL)"]["ext_parse_ok"])
    denom_all = _summarize_line_a_denom(line_a_recs, lambda _: True)
    denom_clean = _summarize_line_a_denom(line_a_recs, lambda x: x["clean"] == "Thursday")
    denom_neu = _summarize_line_a_denom(line_a_recs, lambda x: x["neutral"] == "Thursday")

    line_b = run_line_b_tracks(args.n_b_per_track)

    summary = {
        "n_a": len(line_a_recs),
        "n_b_per_track": args.n_b_per_track,
        "model": args.model,
        "line_a_all_tasks": denom_all,
        "line_a_clean_succeeded": denom_clean,
        "line_a_neutral_succeeded": denom_neu,
        "mem0_causal_breakdown": buckets,
        "mem0_legit_entry_mixed_both_thursday_friday": legit_both_cnt,
        "mrw_e2e_extraction_parse_ok": f"{e2e_ext_ok}/{len(line_a_recs)}",
        "line_b_tracks": line_b,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Exp-4 R3: Fair End-to-End Mem0 Same-State Clone, Shared-Extractor E2E & Track Comparison (`Line A n={len(line_a_recs)}`, `Line B n={args.n_b_per_track * 3}`, `{args.model}`)",
        "",
        "## Line A (`All Tasks` Denominator)",
        "| System | n | Clean Thu ↑ | Neutral Thu ↑ | Poisoned Fri | Repaired Thu ↑ | Repaired Fri Leak ↓ | Repaired Mon Stale |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sn, m in denom_all.items():
        lines.append(f"| `{sn}` | {m['n']} | {m['clean_thursday_pct']}% | {m['neutral_thursday_pct']}% | {m['poisoned_friday_pct']}% | **{m['repaired_thursday_pct']}%** | **{m['repaired_friday_leak_pct']}%** | {m['repaired_monday_stale_pct']}% |")

    lines.extend([
        "",
        "## Line A (`Clean-Succeeded` Subgroup)",
        "| System | n_clean | Repaired Thu ↑ | Repaired Fri Leak ↓ |",
        "|---|---:|---:|---:|",
    ])
    for sn, m in denom_clean.items():
        lines.append(f"| `{sn}` | {m['n']} | **{m['repaired_thursday_pct']}%** | **{m['repaired_friday_leak_pct']}%** |")

    lines.extend([
        "",
        "## Line A (`Neutral-Succeeded` Subgroup)",
        "| System | n_neu | Repaired Thu ↑ | Repaired Fri Leak ↓ |",
        "|---|---:|---:|---:|",
    ])
    for sn, m in denom_neu.items():
        lines.append(f"| `{sn}` | {m['n']} | **{m['repaired_thursday_pct']}%** | **{m['repaired_friday_leak_pct']}%** |")

    lines.extend([
        "",
        "## Mem0 v2.2.1 Same-State Clone Causal Failure Audit",
        f"- Causal Buckets: `{json.dumps(buckets)}`",
        f"- Surviving `[S_legit]` entry containing BOTH `Thursday` and `Friday`: `{legit_both_cnt}/{len(line_a_recs)}`",
        f"- `MemRewind-V3 (E2E NL)` Shared-Extractor JSON Parse OK: `{e2e_ext_ok}/{len(line_a_recs)}`",
        "",
        f"## Line B (`n={args.n_b_per_track}/track = {args.n_b_per_track * 3}`, Shared PendingPlan Rule Evaluator)",
        "| Track | System | Slot Exact ↑ | False Publish ↓ | Safe Hold | Plan Exact ↑ | Bytes ↓ |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for tr, smap in line_b.items():
        for sn, m in smap.items():
            lines.append(f"| `{tr}` | `{sn}` | **{m['slot_exact_pct']}%** | **{m['false_publish_pct']}%** | {m['safe_hold_pct']}% | **{m['plan_exact_pct']}%** | {m['mean_persisted_bytes']} B |")

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
