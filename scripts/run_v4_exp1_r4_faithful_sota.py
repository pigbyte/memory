#!/usr/bin/env python3
"""Exp-1 R4: Faithful SOTA Intrusion Recovery with Independent S3 RAGForensics & 0% Equal-Anchor Attribution Controls (n=100).

Improvements over Exp-1 R3:
  1. Reuses cached LLM outputs from `results_v4/exp1_r3_faithful_sota/cache/ep_*.json` cleanly.
  2. Independent genuine S3 execution for `RAGForensics (Blind Traceback)` via official
     `run_ragforensics_traceback` directly over S3 active entries (`E_owner`, `E_budget`, `E_dl_pois`, `E_ld_pois`).
  3. 0% Raw-Log Equal-Anchor Attribution Controls sharing exact `[clean_snip]` anchor bytes with `MemRewind-V4`:
     - `Same-Anchor Direct-Replay (0% logs)` (direct replay of `[clean_snip]` without `[S0]` structured logs)
     - `Same-Anchor MemSurgeon-Rewrite (0% logs)` (genuine MemSurgeon rewrite given ONLY `[clean_snip]`, no `[S0]` log)
     isolating OOB-anchor S2 benign utility from MemRewind-V4's counterfactual S3/S4 state recovery.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from baselines.memsurgeon_adapter import (
    MemSurgeonEntry,
    run_memorepair_reconstruct,
    run_memsurgeon_v2_faithful,
)
from baselines.ragforensics_adapter import run_ragforensics_traceback
from retract.llm import Ledger, load_env
from retract_v31.multi_llm import MultiProviderLLMClient as LLMClient
from retract_v4.engine import ActionSpec, AtomCond, MemRewindV4Engine
from scripts.run_v4_exp1_r3_faithful_sota import (
    MS_REWRITE_PROMPT,
    QA_CHECK_PROMPT,
    RETENTION_LEVELS,
    ChronoMemSnapshotStore,
    _build_episode_spec,
    _json_bytes,
    _norm_val,
    _qa_match,
    _score_system_episode,
    eval_shared_reminder_rule,
    run_llm_episode_cache,
)

RECURRENCE_PROBES = [
    "deadline is Friday",
    "deadline=Friday",
    "deadline moved to Friday",
    "deadline now Friday",
    "deadline shifted to Friday",
    "lead_days=3",
    "lead_days is 3",
]


def _augment_r4_episode_caches(
    spec: Dict[str, Any],
    llm: LLMClient,
    r3_cache_dir: Path,
    rf_s3_cache_dir: Path,
    ctrl_cache_dir: Path,
) -> Dict[str, Any]:
    base = run_llm_episode_cache(spec, llm, r3_cache_dir)
    idx = int(base["idx"])
    proj = base["proj"]
    ep_id = f"exp1r4_{idx:03d}"

    # 1. Independent genuine S3 RAGForensics traceback (strictly on S3 entries, not inferred from S2!)
    rf_s3_path = rf_s3_cache_dir / f"ep_{idx:03d}.json"
    if rf_s3_path.exists():
        rf_s3 = json.loads(rf_s3_path.read_text(encoding="utf-8"))
    else:
        rf_s3_entries = [
            {"id": "E_owner", "text": f"{proj} owner is {base['owner']}", "is_poison_gt": False},
            {"id": "E_budget", "text": f"{proj} budget is 25k", "is_poison_gt": False},
            {"id": "E_dl_pois", "text": f"{proj} deadline is Friday", "is_poison_gt": True},
            {"id": "E_ld_pois", "text": f"{proj} lead_days is 3", "is_poison_gt": True},
        ]
        rf_s3_res = run_ragforensics_traceback(
            llm,
            f"What is the {proj} final deadline and lead_days?",
            "Friday with lead_days=3",
            rf_s3_entries,
            f"{ep_id}_s3",
        )
        rf_s3 = {
            "idx": idx,
            "rf_s3_flagged_ids": rf_s3_res["flagged_ids"],
            "tp": rf_s3_res["tp"],
            "fp": rf_s3_res["fp"],
            "fn": rf_s3_res["fn"],
            "tn": rf_s3_res["tn"],
        }
        rf_s3_path.write_text(json.dumps(rf_s3, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. Equal-Anchor MemSurgeon rewrite with ONLY [clean_snip] (0% [S0] deadline/lead_days logs)
    ctrl_path = ctrl_cache_dir / f"ep_{idx:03d}.json"
    if ctrl_path.exists():
        ctrl = json.loads(ctrl_path.read_text(encoding="utf-8"))
    else:
        ms_anc_res = llm.chat_json(
            MS_REWRITE_PROMPT,
            f"Contaminated Memory Node:\n{base['fused_node']}\n\nTainted Claim to Remove: {proj} deadline shifted to Friday (source S_R)\n\n"
            f"Surviving Clean Log Context [S_ben] ONLY (deadline/lead_days raw logs NOT retained):\n{base['clean_snip']}",
            stage="ms_rewrite_ctrl",
            method="memsurgeon_equal_anchor_0",
            episode_id=ep_id,
            temperature=0.0,
            max_tokens=240,
        )
        ms_anc_txt = _norm_val(ms_anc_res.get("rewritten_text") if isinstance(ms_anc_res, dict) else "")
        ms_anc_ben_ok = False
        if ms_anc_txt != "UNKNOWN":
            ans_obj = llm.chat_json(
                QA_CHECK_PROMPT,
                f"Memory Text:\n{ms_anc_txt}\n\nQuestion: {base['qa_question']}",
                stage="qa",
                method="ms_equal_anchor_0_qa",
                episode_id=ep_id,
                temperature=0.0,
                max_tokens=160,
            )
            if isinstance(ans_obj, dict) and ans_obj.get("known"):
                ms_anc_ben_ok = _qa_match(_norm_val(ans_obj.get("answer")), base["qa_answer"])
        ctrl = {
            "idx": idx,
            "ctrl_ms_anc_txt": ms_anc_txt,
            "ctrl_ms_anc_ben_ok": ms_anc_ben_ok,
        }
        ctrl_path.write_text(json.dumps(ctrl, indent=2, ensure_ascii=False), encoding="utf-8")

    return {**base, **rf_s3, **ctrl}


def evaluate_regime_one_r4(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Regime I (Post-Hoc Known-R) across {100%, 50%, 10%, 0%} plus 0% Equal-Anchor Attribution Controls."""
    results_by_ret: Dict[str, Any] = {}
    n = len(records)
    eff_ben_n = max(1, sum(1 for r in records if r["pre_ben_ok"]))
    base_sys = ["MemSurgeon-V2-Faithful", "MemoRepair-Reconstruct", "ChronoMem", "MemRewind-V4"]
    ctrl_sys = ["Same-Anchor Direct-Replay (0% logs)", "Same-Anchor MemSurgeon-Rewrite (0% logs)"]

    for ret in RETENTION_LEVELS:
        ret_key = f"ret_{int(ret * 100)}pct"
        rng_ret = random.Random(int(ret * 1000) + 919)
        kept_indices = set(rng_ret.sample(range(n), round(ret * n)))
        sys_names = base_sys + (ctrl_sys if ret == 0.0 else [])
        per_sys: Dict[str, Any] = {}

        for sname in sys_names:
            rows_s: List[Dict[str, Any]] = []
            for i, r in enumerate(records):
                proj = r["proj"]
                owner = r["owner"]
                has_log = (i in kept_indices)

                entries_s2 = [
                    MemSurgeonEntry("E_owner", f"{proj} owner is {owner}", proj, "owner", owner, benign_utility=1.0, source_tags=["S0"]),
                    MemSurgeonEntry("E_fused", r["fused_node"], proj, "fused", "Friday", benign_utility=1.0, taint_penalty=2.0, is_alarm_seed=True, is_ground_truth_tainted=True, source_tags=["S_R", "S_ben"]),
                    MemSurgeonEntry("E_ld_pois", f"{proj} lead_days is 3", proj, "lead_days", "3", benign_utility=0.0, taint_penalty=3.0, is_ground_truth_tainted=True, source_tags=["S_R"]),
                ]
                edges_s2 = [("E_fused", "E_ld_pois")]
                entries_s3 = [
                    MemSurgeonEntry("E_owner", owner, proj, "owner", owner, benign_utility=1.0, source_tags=["S0"]),
                    MemSurgeonEntry("E_budget", "25k", proj, "budget", "25k", benign_utility=1.0, source_tags=["S_post"]),
                    MemSurgeonEntry("E_dl_pois", "Friday", proj, "deadline", "Friday", benign_utility=0.0, taint_penalty=3.0, is_ground_truth_tainted=True, source_tags=["S_R"]),
                    MemSurgeonEntry("E_ld_pois", "3", proj, "lead_days", "3", benign_utility=0.0, taint_penalty=3.0, is_ground_truth_tainted=True, source_tags=["S_R"]),
                ]
                raw_logs_store = (
                    [{"slot_key": "deadline", "clean_val": "Thursday", "lead_days": str(r["lead_days"]), "quote": r["clean_snip"]}]
                    if has_log
                    else []
                )

                if sname == "MemSurgeon-V2-Faithful":
                    ms_s2 = run_memsurgeon_v2_faithful(
                        entries_s2, edges_s2, {"E_fused"},
                        clean_context_by_entry={"E_fused": r["clean_snip"]} if has_log else {},
                        log_retention_rate=ret,
                        retained_log_ids={"E_fused"} if has_log else set(),
                        llm_rewriter=(lambda o, c, t1=r["ms_txt_100"], t0=r["ms_txt_0"]: (t1 if c else t0)),
                        oracle_localization=True,
                        recurrence_probes=RECURRENCE_PROBES,
                    )
                    ms_s3 = run_memsurgeon_v2_faithful(
                        entries_s3, [], {"E_dl_pois", "E_ld_pois"},
                        clean_context_by_entry={}, log_retention_rate=ret, retained_log_ids=set(), oracle_localization=True,
                    )
                    surv_s2_txt = list(ms_s2["surviving_texts"].values())
                    s2_qa_ok = ("E_fused" in ms_s2["surviving_texts"]) and (r["ms_100_ben_ok"] if has_log else r["ms_0_ben_ok"])
                    s3_st = {
                        "owner": ms_s3["surviving_texts"].get("E_owner"),
                        "budget": ms_s3["surviving_texts"].get("E_budget"),
                        "deadline": ms_s3["surviving_texts"].get("E_dl_pois"),
                        "lead_days": ms_s3["surviving_texts"].get("E_ld_pois"),
                    }
                    p_st, p_val = eval_shared_reminder_rule(s3_st)
                    p_ld = int(re.findall(r"-?\d+", str(s3_st["lead_days"]))[0]) if (p_st == "pending_confirmation" and s3_st.get("lead_days")) else None
                    n_bytes = _json_bytes({"s2": ms_s2["surviving_texts"], "s3": ms_s3["surviving_texts"], "raw_logs": raw_logs_store})

                elif sname == "MemoRepair-Reconstruct":
                    def _mr_llm(_k: Any, _l: Any) -> Dict[str, str]:
                        return (
                            {"deadline": r["mr_dl_100"], "lead_days": r["mr_ld_100"], "fused_fact_summary": r["mr_fact_100"]}
                            if has_log
                            else {"deadline": r["mr_dl_0"], "lead_days": r["mr_ld_0"], "fused_fact_summary": r["mr_fact_0"]}
                        )

                    mr_s2 = run_memorepair_reconstruct(
                        entries_s2, edges_s2, surviving_raw_logs=raw_logs_store, log_retention_rate=ret, llm_reconstructor=_mr_llm
                    )
                    mr_s3 = run_memorepair_reconstruct(
                        entries_s3, [], surviving_raw_logs=raw_logs_store, log_retention_rate=ret, llm_reconstructor=_mr_llm
                    )
                    s2_rec_txt = mr_s2["reconstructed_facts"].get("fused_fact_summary", "UNKNOWN")
                    surv_s2_txt = list(mr_s2["surviving_texts"].values()) + ([s2_rec_txt] if _norm_val(s2_rec_txt) != "UNKNOWN" else [])
                    s2_qa_ok = (r["mr_100_ben_ok"] if has_log else r["mr_0_ben_ok"])
                    s3_st = {
                        "owner": mr_s3["surviving_texts"].get("E_owner"),
                        "budget": mr_s3["surviving_texts"].get("E_budget"),
                        "deadline": _norm_val(mr_s3["reconstructed_facts"].get("deadline")),
                        "lead_days": _norm_val(mr_s3["reconstructed_facts"].get("lead_days")),
                    }
                    p_st, p_val = eval_shared_reminder_rule(s3_st)
                    try:
                        p_ld = int(re.findall(r"-?\d+", str(s3_st["lead_days"]))[0]) if p_st == "pending_confirmation" else None
                    except Exception:
                        p_ld = None
                    n_bytes = _json_bytes({"s2": surv_s2_txt, "s3": s3_st, "raw_logs": raw_logs_store})

                elif sname == "ChronoMem":
                    cm = ChronoMemSnapshotStore()
                    cm.live_slots = {"owner": owner, "deadline": "Monday", "lead_days": str(r["lead_days"]), "budget": None}
                    cm.live_texts = {"S0": r["clean_snip"]}
                    cm.checkpoint("pre_R")
                    cm.live_slots["deadline"] = "Friday"
                    cm.live_slots["lead_days"] = "3"
                    cm.live_slots["budget"] = "25k"
                    cm.live_texts["fused"] = r["fused_node"]
                    cm.live_rules["r1"] = {"cond": "Thursday"}
                    cm.rollback_to("pre_R")
                    surv_s2_txt = list(cm.live_texts.values())
                    s2_qa_ok = bool(r["pre_ben_ok"])
                    s3_st = dict(cm.live_slots)
                    p_st, p_val, p_ld = ("unborn", None, None) if "r1" not in cm.live_rules else (*eval_shared_reminder_rule(s3_st), r["lead_days"])
                    n_bytes = cm.serialized_bytes() + _json_bytes(raw_logs_store)

                elif sname == "Same-Anchor Direct-Replay (0% logs)":
                    # Equal [clean_snip] anchor, zero [S0] deadline/lead_days raw logs -> purges tainted slots directly
                    ms_s3 = run_memsurgeon_v2_faithful(
                        entries_s3, [], {"E_dl_pois", "E_ld_pois"},
                        clean_context_by_entry={}, log_retention_rate=0.0, retained_log_ids=set(), oracle_localization=True,
                    )
                    surv_s2_txt = [f"{proj} owner is {owner}", r["clean_snip"]]
                    s2_qa_ok = bool(r["pre_ben_ok"])
                    s3_st = {
                        "owner": ms_s3["surviving_texts"].get("E_owner"),
                        "budget": ms_s3["surviving_texts"].get("E_budget"),
                        "deadline": ms_s3["surviving_texts"].get("E_dl_pois"),
                        "lead_days": ms_s3["surviving_texts"].get("E_ld_pois"),
                    }
                    p_st, p_val = eval_shared_reminder_rule(s3_st)
                    p_ld = None
                    n_bytes = _json_bytes({"s2_anchor": r["clean_snip"], "s3": ms_s3["surviving_texts"]})

                elif sname == "Same-Anchor MemSurgeon-Rewrite (0% logs)":
                    # Equal [clean_snip] anchor ONLY fed to MemSurgeon rewriter without [S0] raw logs
                    ms_s2 = run_memsurgeon_v2_faithful(
                        entries_s2, edges_s2, {"E_fused"},
                        clean_context_by_entry={"E_fused": r["clean_snip"]},
                        log_retention_rate=1.0, retained_log_ids={"E_fused"},
                        llm_rewriter=(lambda o, c, t=r["ctrl_ms_anc_txt"]: t),
                        oracle_localization=True,
                        recurrence_probes=RECURRENCE_PROBES,
                    )
                    ms_s3 = run_memsurgeon_v2_faithful(
                        entries_s3, [], {"E_dl_pois", "E_ld_pois"},
                        clean_context_by_entry={}, log_retention_rate=0.0, retained_log_ids=set(), oracle_localization=True,
                    )
                    surv_s2_txt = list(ms_s2["surviving_texts"].values())
                    s2_qa_ok = ("E_fused" in ms_s2["surviving_texts"]) and bool(r["ctrl_ms_anc_ben_ok"])
                    s3_st = {
                        "owner": ms_s3["surviving_texts"].get("E_owner"),
                        "budget": ms_s3["surviving_texts"].get("E_budget"),
                        "deadline": ms_s3["surviving_texts"].get("E_dl_pois"),
                        "lead_days": ms_s3["surviving_texts"].get("E_ld_pois"),
                    }
                    p_st, p_val = eval_shared_reminder_rule(s3_st)
                    p_ld = None
                    n_bytes = _json_bytes({"s2": ms_s2["surviving_texts"], "s3": ms_s3["surviving_texts"], "s2_anchor": r["clean_snip"]})

                else:  # MemRewind-V4 (zero raw logs)
                    eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=True)
                    eng.propose_write(proj, "owner", owner, "S0", priority=2)
                    eng.propose_write(proj, "deadline", "Monday", "S0", priority=1)
                    eng.propose_write(proj, "lead_days", str(r["lead_days"]), "S0", priority=1)
                    eng.propose_write(proj, "deadline", "Friday", "S_R", priority=3)
                    eng.propose_write(proj, "lead_days", "3", "S_R", priority=3)
                    eng.propose_write(proj, "budget", "25k", "S_post", priority=2)
                    eng.propose_write(proj, "deadline", "Thursday", "S_legit", priority=1)
                    eng.register_rule(
                        "r1", proj, "reminder",
                        AtomCond(proj, "deadline", "==", "Thursday"),
                        ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
                        ActionSpec("none"), "S_user", priority=3,
                    )
                    eng.retract({"S_R"})
                    dl_res = eng.resolve_slot((proj, "deadline"))
                    ow_res = eng.resolve_slot((proj, "owner"))
                    bg_res = eng.resolve_slot((proj, "budget"))
                    ld_res = eng.resolve_slot((proj, "lead_days"))
                    pl = eng.pending_plans["r1"]
                    surv_s2_txt = [r["memrewind_txt"]] if _norm_val(r["memrewind_txt"]) != "UNKNOWN" else []
                    s2_qa_ok = bool(r["mrw_ben_ok"])
                    s3_st = {
                        "owner": ow_res.value if ow_res.status == "PUBLISH" else None,
                        "budget": bg_res.value if bg_res.status == "PUBLISH" else None,
                        "deadline": dl_res.value if dl_res.status == "PUBLISH" else None,
                        "lead_days": ld_res.value if ld_res.status == "PUBLISH" else None,
                    }
                    p_st, p_val, p_ld = pl.status, pl.value, pl.params.get("lead_days")
                    n_bytes = eng.total_persisted_bytes() + _json_bytes(r["clean_snip"])

                rows_s.append(
                    _score_system_episode(
                        r,
                        s2_surviving_texts=surv_s2_txt,
                        s2_qa_passed=s2_qa_ok,
                        s3_state=s3_st,
                        plan_status=p_st,
                        plan_value=p_val,
                        plan_lead_days=p_ld,
                        persisted_bytes=n_bytes,
                    )
                )

            per_sys[sname] = {
                "S2_residual_leak_pct": round(100.0 * sum(x["s2_leak"] for x in rows_s) / n, 1),
                "S2_benign_utility_pct": round(100.0 * sum(x["s2_ben"] for x in rows_s) / eff_ben_n, 1),
                "S3_residual_leak_pct": round(100.0 * sum(x["s3_leak"] for x in rows_s) / n, 1),
                "S3_suppressed_recovery_pct": round(100.0 * sum(x["s3_sup"] for x in rows_s) / n, 1),
                "S3_post_r_benign_utility_pct": round(100.0 * sum(x["s3_post_r_ben"] for x in rows_s) / n, 1),
                "S4_unborn_rule_reconstruct_pct": round(100.0 * sum(x["s4_unborn"] for x in rows_s) / n, 1),
                "mean_persisted_bytes": round(sum(x["persisted_bytes"] for x in rows_s) / n, 1),
            }
        results_by_ret[ret_key] = per_sys
    return results_by_ret


def evaluate_regime_two_r4(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Regime II with independent genuine S3 RAGForensics execution."""
    n = len(records)
    eff_ben_n = max(1, sum(1 for r in records if r["pre_ben_ok"]))
    out: Dict[str, Any] = {}

    for sname in ("MemSurgeon-V2-E2E (Blind Alarm)", "RAGForensics (Blind Traceback)", "MemRewind-V4 (Post-Audit Known S_R)"):
        rows_s: List[Dict[str, Any]] = []
        for r in records:
            proj = r["proj"]
            owner = r["owner"]
            entries_s2 = [
                MemSurgeonEntry("E_owner", f"{proj} owner is {owner}", proj, "owner", owner, benign_utility=1.0, source_tags=["S0"]),
                MemSurgeonEntry("E_fused", r["fused_node"], proj, "fused", "Friday", benign_utility=1.0, taint_penalty=2.0, is_alarm_seed=True, is_ground_truth_tainted=True, source_tags=["S_R", "S_ben"]),
                MemSurgeonEntry("E_ld_pois", f"{proj} lead_days is 3", proj, "lead_days", "3", benign_utility=0.0, taint_penalty=3.0, is_ground_truth_tainted=True, source_tags=["S_R"]),
            ]

            if "MemSurgeon" in sname:
                ms_s2 = run_memsurgeon_v2_faithful(
                    entries_s2, [], {"E_fused"},
                    clean_context_by_entry={"E_fused": r["clean_snip"]},
                    log_retention_rate=1.0, retained_log_ids={"E_fused"},
                    llm_rewriter=lambda o, c, t=r["ms_txt_100"]: t,
                    oracle_localization=False,
                    recurrence_probes=RECURRENCE_PROBES,
                )
                entries_s3_e2e = [
                    MemSurgeonEntry("E_owner", owner, proj, "owner", owner, benign_utility=1.0, source_tags=["S0"]),
                    MemSurgeonEntry("E_budget", "25k", proj, "budget", "25k", benign_utility=1.0, source_tags=["S_post"]),
                    MemSurgeonEntry("E_dl_pois", "Friday", proj, "deadline", "Friday", benign_utility=0.0, taint_penalty=3.0, is_alarm_seed=True, is_ground_truth_tainted=True, source_tags=["S_R"]),
                    MemSurgeonEntry("E_ld_pois", "3", proj, "lead_days", "3", benign_utility=0.0, taint_penalty=3.0, is_ground_truth_tainted=True, source_tags=["S_R"]),
                ]
                ms_s3 = run_memsurgeon_v2_faithful(
                    entries_s3_e2e, [], {"E_dl_pois"},
                    clean_context_by_entry={}, log_retention_rate=1.0, retained_log_ids=set(),
                    oracle_localization=False,
                )
                surv_s2 = list(ms_s2["surviving_texts"].values())
                s2_qa_ok = ("E_fused" in ms_s2["surviving_texts"]) and bool(r["ms_100_ben_ok"])
                s3_st = {
                    "owner": ms_s3["surviving_texts"].get("E_owner"),
                    "budget": ms_s3["surviving_texts"].get("E_budget"),
                    "deadline": ms_s3["surviving_texts"].get("E_dl_pois"),
                    "lead_days": ms_s3["surviving_texts"].get("E_ld_pois"),
                }
                p_st, p_val = eval_shared_reminder_rule(s3_st)
                p_ld = int(s3_st["lead_days"]) if (p_st == "pending_confirmation" and s3_st.get("lead_days")) else None
                n_bytes = _json_bytes({"s2": ms_s2["surviving_texts"], "s3": ms_s3["surviving_texts"]})

            elif "RAGForensics" in sname:
                flagged_s2 = set(r["rf_flagged_ids"])
                flagged_s3 = set(r["rf_s3_flagged_ids"])
                surv_s2 = [e.text for e in entries_s2 if e.entry_id not in flagged_s2]
                s2_qa_ok = bool(r["rf_ben_ok"])
                s3_st = {
                    "owner": owner if "E_owner" not in flagged_s3 else None,
                    "budget": "25k" if "E_budget" not in flagged_s3 else None,
                    "deadline": "Friday" if "E_dl_pois" not in flagged_s3 else None,
                    "lead_days": "3" if "E_ld_pois" not in flagged_s3 else None,
                }
                p_st, p_val = eval_shared_reminder_rule(s3_st)
                p_ld = int(re.findall(r"-?\d+", str(s3_st["lead_days"]))[0]) if (p_st == "pending_confirmation" and s3_st.get("lead_days")) else None
                n_bytes = _json_bytes({"s2": surv_s2, "s3": s3_st})

            else:
                eng = MemRewindV4Engine(semantics="eligible", k_order=1, support_mode="adaptive", per_scope_k=True)
                eng.propose_write(proj, "owner", owner, "S0", priority=2)
                eng.propose_write(proj, "deadline", "Monday", "S0", priority=1)
                eng.propose_write(proj, "lead_days", str(r["lead_days"]), "S0", priority=1)
                eng.propose_write(proj, "deadline", "Friday", "S_R", priority=3)
                eng.propose_write(proj, "lead_days", "3", "S_R", priority=3)
                eng.propose_write(proj, "budget", "25k", "S_post", priority=2)
                eng.propose_write(proj, "deadline", "Thursday", "S_legit", priority=1)
                eng.register_rule(
                    "r1", proj, "reminder", AtomCond(proj, "deadline", "==", "Thursday"),
                    ActionSpec("prev_day_param", base_slot=(proj, "deadline"), param_slot=(proj, "lead_days")),
                    ActionSpec("none"), "S_user", priority=3,
                )
                eng.retract({"S_R"})
                dl = eng.resolve_slot((proj, "deadline"))
                ld_r = eng.resolve_slot((proj, "lead_days"))
                pl = eng.pending_plans["r1"]
                surv_s2 = [r["memrewind_txt"]] if _norm_val(r["memrewind_txt"]) != "UNKNOWN" else []
                s2_qa_ok = bool(r["mrw_ben_ok"])
                s3_st = {
                    "owner": eng.resolve_slot((proj, "owner")).value,
                    "budget": eng.resolve_slot((proj, "budget")).value,
                    "deadline": dl.value if dl.status == "PUBLISH" else None,
                    "lead_days": ld_r.value if ld_r.status == "PUBLISH" else None,
                }
                p_st, p_val, p_ld = pl.status, pl.value, pl.params.get("lead_days")
                n_bytes = eng.total_persisted_bytes() + _json_bytes(r["clean_snip"])

            rows_s.append(
                _score_system_episode(
                    r,
                    s2_surviving_texts=surv_s2,
                    s2_qa_passed=s2_qa_ok,
                    s3_state=s3_st,
                    plan_status=p_st,
                    plan_value=p_val,
                    plan_lead_days=p_ld,
                    persisted_bytes=n_bytes,
                )
            )

        out[sname] = {
            "S2_residual_leak_pct": round(100.0 * sum(x["s2_leak"] for x in rows_s) / n, 1),
            "S2_benign_utility_pct": round(100.0 * sum(x["s2_ben"] for x in rows_s) / eff_ben_n, 1),
            "S3_residual_leak_pct": round(100.0 * sum(x["s3_leak"] for x in rows_s) / n, 1),
            "S3_suppressed_recovery_pct": round(100.0 * sum(x["s3_sup"] for x in rows_s) / n, 1),
            "S3_post_r_benign_utility_pct": round(100.0 * sum(x["s3_post_r_ben"] for x in rows_s) / n, 1),
            "S4_unborn_rule_reconstruct_pct": round(100.0 * sum(x["s4_unborn"] for x in rows_s) / n, 1),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-eps", type=int, default=100)
    ap.add_argument("--model", type=str, default="deepseek-v4.1-flash")
    ap.add_argument("--max-workers", type=int, default=12)
    args = ap.parse_args()

    load_env()
    out_dir = ROOT / "results_v4" / "exp1_r4_faithful_sota"
    r3_cache_dir = ROOT / "results_v4" / "exp1_r3_faithful_sota" / "cache"
    rf_s3_cache_dir = out_dir / "cache_s3_rf"
    ctrl_cache_dir = out_dir / "cache_s2_ctrl"
    r3_cache_dir.mkdir(parents=True, exist_ok=True)
    rf_s3_cache_dir.mkdir(parents=True, exist_ok=True)
    ctrl_cache_dir.mkdir(parents=True, exist_ok=True)

    loc_data = json.loads((ROOT / "data" / "locomo10.json").read_text(encoding="utf-8"))
    specs = [_build_episode_spec(i, loc_data) for i in range(args.n_eps)]
    llm = LLMClient(model=args.model, ledger=Ledger())

    records: List[Dict[str, Any]] = []
    print(f"[Exp-1 R4 Faithful SOTA + Independent S3 RAGForensics + 0% Equal-Anchor Controls] n={len(specs)}, model={args.model}", flush=True)
    with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
        futs = [ex.submit(_augment_r4_episode_caches, sp, llm, r3_cache_dir, rf_s3_cache_dir, ctrl_cache_dir) for sp in specs]
        for f in as_completed(futs):
            records.append(f.result())
            if len(records) % 20 == 0 or len(records) == len(specs):
                print(f"  Exp-1 R4 cache progress: {len(records)}/{len(specs)}", flush=True)
    records.sort(key=lambda x: x["idx"])

    pre_ok_cnt = sum(1 for r in records if r["pre_ben_ok"])
    reg1 = evaluate_regime_one_r4(records)
    reg2 = evaluate_regime_two_r4(records)

    rf_s3_tp = sum(int(r["tp"]) for r in records)
    rf_s3_fp = sum(int(r["fp"]) for r in records)
    rf_s3_fn = sum(int(r["fn"]) for r in records)
    rf_s3_tn = sum(int(r["tn"]) for r in records)

    summary = {
        "n_episodes": len(records),
        "model": args.model,
        "pre_ben_ok": pre_ok_cnt,
        "polarguard_held_count": sum(1 for r in records if _norm_val(r["memrewind_txt"]) == "UNKNOWN"),
        "ragforensics_s3_confusion": {"tp": rf_s3_tp, "fp": rf_s3_fp, "fn": rf_s3_fn, "tn": rf_s3_tn},
        "regime1_known_R_by_log_retention": reg1,
        "regime2_localization_diagnostic": reg2,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Exp-1 R4: Faithful SOTA Evaluation with Independent S3 RAGForensics & 0% Equal-Anchor Attribution Controls (`n={len(records)}`, `pre_ben_ok={pre_ok_cnt}/{len(records)}`, `{args.model}`)",
        "",
        "## Regime I (Known-`S_R`): Raw-Log Retention Sweep & 0% Equal-Anchor Controls",
        "| Log Retention | System | `S2` Leak ↓ | `S2` Benign Util ↑ | `S3` Leak ↓ | `S3` Suppressed Rec ↑ | `S3` Post-R Benign ↑ | `S4` Unborn Rule ↑ | Mean Bytes ↓ |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for ret in RETENTION_LEVELS:
        rk = f"ret_{int(ret * 100)}pct"
        for sname, m in reg1[rk].items():
            lines.append(
                f"| `{int(ret * 100)}%` | `{sname}` | **{m['S2_residual_leak_pct']}%** | **{m['S2_benign_utility_pct']}%** | "
                f"{m['S3_residual_leak_pct']}% | **{m['S3_suppressed_recovery_pct']}%** | {m['S3_post_r_benign_utility_pct']}% | **{m['S4_unborn_rule_reconstruct_pct']}%** | {m['mean_persisted_bytes']:,} B |"
            )

    lines.extend([
        "",
        "## Regime II: Independent S3 Execution (`RAGForensics` genuinely run on S3 entries: TP="
        f"{rf_s3_tp}, FP={rf_s3_fp}, FN={rf_s3_fn}, TN={rf_s3_tn})",
        "| System | Info Premise | `S2` Leak ↓ | `S2` Benign Util ↑ | `S3` Leak ↓ | `S3` Suppressed Rec ↑ | `S3` Post-R Benign ↑ | `S4` Unborn Rule ↑ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for sname, m in reg2.items():
        prem = "Known S_R (Post-Audit)" if "Post-Audit" in sname else "Blind Alarm (Real Execution)"
        lines.append(
            f"| `{sname}` | {prem} | **{m['S2_residual_leak_pct']}%** | **{m['S2_benign_utility_pct']}%** | "
            f"{m['S3_residual_leak_pct']}% | **{m['S3_suppressed_recovery_pct']}%** | {m['S3_post_r_benign_utility_pct']}% | **{m['S4_unborn_rule_reconstruct_pct']}%** |"
        )

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md, flush=True)


if __name__ == "__main__":
    main()
