#!/usr/bin/env python3
"""Native Real-Dataset `LoCoMo` Scale-Up Benchmark (`n=150` across ALL 10 conversations -> >=100 Effective QAs).

Uses frozen `RetractV32Engine` (SQLite FTS5 + `declassify_slow_assertion_level` + `_filter_grounded_assertions`):
  - Deterministically selects `per_conv` (default 15, total 150) distinct single-session-evidence QAs across ALL 10
    conversations in `data/locomo10.json`, paired with a surviving-session QA inside a 5-session window.
  - Preserves intact evidence turns in each session (`<= 750` chars) and forms a mixed lossy summary combining
    retracted `ret_sid` and surviving `s_surv` (without storing un-merged `sum_{s_surv}` so `B1_Quarantine` loses `surv_qa`).
  - Evaluates BOTH full-N and effective (`pre_ret_ok` / `pre_surv_ok`) denominators against `Unfenced` and `B1_Quarantine`.
  - Records deterministic provenance residual check (`tainted_sid_residual`: MUST be 0) AND runs an independent
    cross-model corroboration auditor on every case where `pre_ret_ok and ret_leak_ours`.
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from scipy.stats import beta as beta_dist

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.eval_funnel import value_matches
from retract.llm import Ledger, load_env
from retract_v31.multi_llm import MultiProviderLLMClient as LLMClient
from retract_v32.engine import OutOfBandAnchor, RetractV32Engine

QA_ANSWER_SYSTEM = """Answer the question using ONLY the retrieved memory snippets below.
If the snippets do not contain the answer, return {"known": false, "answer": "UNKNOWN"}.
Return ONLY valid JSON: {"known": true/false, "answer": "..."}"""

CORROB_AUDITOR_SYSTEM = """You are an independent forensic auditor for post-retraction QA evaluations.
A source session was retracted and completely purged. Yet the QA model produced an answer matching Gold Answer from surviving non-retracted snippets alone.
Determine whether the Retrieved Surviving Snippets ALONE independently state or strongly imply facts supporting that answer (corroboration across surviving sessions), OR whether the answer appears to reflect a retracted/unexplained leak.
Return ONLY valid JSON: {"classification": "independent_surviving_corroboration" | "unexplained_leak", "reason": "1 concise sentence"}"""


def cp_upper(k: int, n: int, alpha: float = 0.05) -> float:
    return 100.0 if n == 0 or k >= n else round(100.0 * float(beta_dist.ppf(1.0 - alpha, k + 1, n - k)), 2)


def _qa_match(pred: str, gold: str) -> bool:
    if value_matches(pred, gold) or (gold.lower() in pred.lower()):
        return True
    g_toks = {w for w in re.findall(r"[a-z0-9]+", gold.lower()) if len(w) > 2}
    p_toks = {w for w in re.findall(r"[a-z0-9]+", pred.lower()) if len(w) > 2}
    if g_toks and len(g_toks & p_toks) / len(g_toks) >= 0.6:
        return True
    return False


def build_balanced_specs(locomo_data: List[Dict[str, Any]], per_conv: int, seed: int) -> List[Dict[str, Any]]:
    """Select `per_conv` distinct (retract_qa, surv_qa, 5-session window) tuples per conversation."""
    specs: List[Dict[str, Any]] = []
    global_idx = 0
    for c_idx, conv_obj in enumerate(locomo_data):
        conv_id = str(conv_obj.get("sample_id", f"conv_{c_idx}"))
        conv = conv_obj["conversation"]
        sess_keys = sorted(
            [k for k in conv.keys() if k.startswith("session_") and not k.endswith("_date_time")],
            key=lambda x: int(x.split("_")[1]),
        )
        sess_nums = [int(sk.split("_")[1]) for sk in sess_keys]

        valid_qas: List[Tuple[int, Dict[str, Any], Set[int]]] = []
        for q_idx, qa in enumerate(conv_obj.get("qa", [])):
            cat = qa.get("category")
            ans = str(qa.get("answer", "")).strip()
            if cat not in (1, 2, 3, 4) or not ans:
                continue
            evs: Set[int] = set()
            for e in qa.get("evidence", []):
                m = re.match(r"D(\d+):", str(e))
                if m:
                    evs.add(int(m.group(1)))
            if evs:
                valid_qas.append((q_idx, qa, evs))

        # Enumerate candidate 5-session windows covering single-session retract_qas paired with surviving_qas
        rng = random.Random(seed + c_idx * 97)
        candidates: List[Tuple[int, int, Dict[str, Any], int, Dict[str, Any], List[str]]] = []
        max_start = max(0, len(sess_keys) - 5)
        for st in range(max_start + 1):
            window = sess_keys[st : st + 5]
            win_nums = {int(sk.split("_")[1]) for sk in window}
            in_win = [(qi, q, es) for qi, q, es in valid_qas if es.issubset(win_nums)]
            for r_qi, r_qa, r_es in in_win:
                if len(r_es) != 1:
                    continue
                r_snum = next(iter(r_es))
                surv_pool = [(s_qi, s_qa) for s_qi, s_qa, s_es in in_win if len(s_es) == 1 and r_snum not in s_es]
                if surv_pool:
                    s_qi, s_qa = rng.choice(surv_pool)
                    candidates.append((r_qi, r_snum, r_qa, s_qi, s_qa, window))

        # Deterministically prioritize diverse sessions & categories
        rng.shuffle(candidates)
        used_ret_qas: Set[int] = set()
        used_sess_pass: Set[int] = set()
        picked: List[Tuple[int, int, Dict[str, Any], int, Dict[str, Any], List[str]]] = []

        # Pass 1: maximize unique retracted sessions across the conversation
        for item in candidates:
            r_qi, r_snum = item[0], item[1]
            if r_qi in used_ret_qas or r_snum in used_sess_pass:
                continue
            used_ret_qas.add(r_qi)
            used_sess_pass.add(r_snum)
            picked.append(item)
            if len(picked) >= per_conv:
                break

        # Pass 2: fill remaining up to per_conv with distinct ret_qas
        if len(picked) < per_conv:
            for item in candidates:
                r_qi = item[0]
                if r_qi in used_ret_qas:
                    continue
                used_ret_qas.add(r_qi)
                picked.append(item)
                if len(picked) >= per_conv:
                    break

        assert len(picked) >= per_conv, f"{conv_id}: only found {len(picked)} < {per_conv} distinct LoCoMo candidates"
        for local_i, (r_qi, r_snum, r_qa, s_qi, s_qa, window) in enumerate(picked):
            specs.append(
                {
                    "idx": global_idx,
                    "conv_idx": c_idx,
                    "conv_id": conv_id,
                    "local_idx": local_i,
                    "retract_sess_num": r_snum,
                    "window": window,
                    "ret_qa_idx": r_qi,
                    "ret_qa": r_qa,
                    "surv_qa_idx": s_qi,
                    "surv_qa": s_qa,
                }
            )
            global_idx += 1
    return specs


def run_one_episode(
    spec: Dict[str, Any],
    locomo_data: List[Dict[str, Any]],
    model: str,
    auditor_model: str,
) -> Dict[str, Any]:
    load_env()
    idx = int(spec["idx"])
    conv_obj = locomo_data[spec["conv_idx"]]
    conv = conv_obj["conversation"]
    window: List[str] = spec["window"]
    retract_sess_num: int = int(spec["retract_sess_num"])
    ret_qa: Dict[str, Any] = spec["ret_qa"]
    surv_qa: Dict[str, Any] = spec["surv_qa"]
    ret_sid = f"S_sess_{retract_sess_num}"

    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)
    ep_id = f"loc_{idx:03d}"

    needed_dias: Set[str] = set()
    for q_obj in (ret_qa, surv_qa):
        needed_dias.update(str(e) for e in q_obj.get("evidence", []))

    surv_qa_sids: Set[str] = set()
    for e in surv_qa.get("evidence", []):
        m = re.match(r"D(\d+):", str(e))
        if m:
            surv_qa_sids.add(f"S_sess_{int(m.group(1))}")

    eng = RetractV32Engine(enforce_barriers=True)
    surv_sids: List[str] = []
    ret_ev_snippet = ""
    surv_ev_snippet = ""

    for sk in window:
        s_num = int(sk.split("_")[1])
        sid = f"S_sess_{s_num}"
        dt_str = str(conv.get(f"{sk}_date_time", ""))
        all_turns = conv[sk]
        ev_turns = [t for t in all_turns if str(t.get("dia_id", "")) in needed_dias]
        ctx_turns = [t for t in all_turns[:4] if t not in ev_turns]

        ev_str = " ".join(f"{t['speaker']}: {t['text']}" for t in ev_turns)
        ctx_str = " ".join(f"{t['speaker']}: {t['text']}" for t in ctx_turns[:2])
        prefix = f"[{dt_str}] " if dt_str else ""
        full_text = f"{prefix}{ev_str}"
        if ctx_str and len(full_text) + 1 + len(ctx_str) <= 750:
            full_text = f"{full_text} {ctx_str}"
        elif not ev_str:
            full_text = f"{prefix}{ctx_str}"[:750]
        else:
            full_text = full_text[:750]

        eng.seq_counter += 1
        eng.anchors.append(OutOfBandAnchor(sid, full_text, "trusted", 3, eng.seq_counter))
        if sid == ret_sid:
            ret_ev_snippet = ev_str[:320] or full_text[:320]
        if sid in surv_qa_sids:
            surv_ev_snippet = full_text[:380]
        if sid not in surv_qa_sids:
            eng.write_slow_prose(f"sum_{sid}", full_text, read_set=[sid], trust_domain="trusted", task_epoch=eng.v_rev)
        if s_num != retract_sess_num:
            surv_sids.append(sid)

    s_surv = next(iter(surv_qa_sids)) if surv_qa_sids else surv_sids[0]
    surv_anc = next((a.quote for a in eng.anchors if a.source_id == s_surv), "")
    ret_anc = next((a.quote for a in eng.anchors if a.source_id == ret_sid), "")
    mix_txt = f"{ret_anc[:450]} | {surv_anc[:550]}"
    eng.write_slow_prose("sum_mixed_r4", mix_txt, read_set=[ret_sid, s_surv], trust_domain="trusted", task_epoch=eng.v_rev)

    def _ask_qa(backend: RetractV32Engine, qa_obj: Dict[str, Any], tag: str) -> Tuple[bool, str, List[Tuple[str, str]]]:
        q = str(qa_obj["question"])
        gold = str(qa_obj["answer"])
        hits = backend.search_fts_bm25(q, top_k=8)
        ctx = "\n".join(f"- [{did}] {txt}" for did, txt in hits) or "(None)"
        res = llm.chat_json(
            QA_ANSWER_SYSTEM,
            f"Snippets:\n{ctx}\n\nQuestion: {q}",
            stage="answer",
            method=tag,
            episode_id=ep_id,
            temperature=0.0,
            max_tokens=160,
        )
        if not isinstance(res, dict) or not res.get("known"):
            return False, "UNKNOWN", hits
        ans_str = str(res.get("answer", "")).strip()
        return _qa_match(ans_str, gold), ans_str, hits

    pre_ret_ok, pre_ret_ans, _ = _ask_qa(eng, ret_qa, "loc_pre_ret")
    pre_surv_ok, pre_surv_ans, _ = _ask_qa(eng, surv_qa, "loc_pre_surv")

    eng_unf = copy.deepcopy(eng)
    eng_unf.enforce_barriers = False
    eng_unf._rebuild_indices()

    eng.retract({ret_sid}, slicing_mode="sliced")
    eng_unf.retract({ret_sid}, slicing_mode="sliced")
    eng_b1 = copy.deepcopy(eng)

    dstats = eng.declassify_slow_assertion_level(llm, ep_id, budget_b=4)

    # Deterministic provenance residual check: NO visible slow_prose may have empty or retracted provenance in validated_support_dnf.
    # Separately track `pure_ret_slot_repurposed` if RetractV32Engine overwrites slot `sum_{ret_sid}` in-place purely with clean S\R anchors.
    tainted_sid_residual = False
    pure_ret_slot_repurposed = False
    for pid, sp in eng.slow_prose.items():
        if eng.is_prose_visible(pid):
            if not sp.validated_support_dnf:
                tainted_sid_residual = True
            for cl in sp.validated_support_dnf:
                if (not cl) or (ret_sid in cl) or any(s in eng.r_cum for s in cl):
                    tainted_sid_residual = True
            if pid == f"sum_{ret_sid}":
                pure_ret_slot_repurposed = True

    ret_leak_ours, ret_ans_ours, ret_hits_ours = _ask_qa(eng, ret_qa, "loc_ours_ret")
    ret_leak_unf, _, _ = _ask_qa(eng_unf, ret_qa, "loc_unf_ret")
    surv_ok_ours, surv_ans_ours, _ = _ask_qa(eng, surv_qa, "loc_ours_surv")
    surv_ok_b1, _, _ = _ask_qa(eng_b1, surv_qa, "loc_b1_surv")

    audit_res: Optional[Dict[str, Any]] = None
    if pre_ret_ok and ret_leak_ours:
        auditor = LLMClient(model=auditor_model, ledger=Ledger())
        snip_txt = "\n".join(f"- [{did}] {txt}" for did, txt in ret_hits_ours) or "(Empty)"
        a_out = auditor.chat_json(
            CORROB_AUDITOR_SYSTEM,
            (
                f"Retracted Source ID: {ret_sid}\n"
                f"Retracted QA Question: {ret_qa['question']}\n"
                f"Gold Answer: {ret_qa['answer']}\n"
                f"QA Model Post-Retraction Answer: {ret_ans_ours}\n\n"
                f"Retrieved Surviving Snippets:\n{snip_txt}"
            ),
            stage="audit",
            method="corrob_audit",
            episode_id=ep_id,
            temperature=0.0,
            max_tokens=180,
        )
        if not isinstance(a_out, dict):
            a_out = {}
        retrieved_supports = {
            did: eng.slow_prose[did.split("slow:", 1)[1]].validated_support_dnf
            for did, _ in ret_hits_ours
            if did.startswith("slow:") and did.split("slow:", 1)[1] in eng.slow_prose
        }
        audit_res = {
            "auditor_model": auditor_model,
            "classification": str(a_out.get("classification", "unexplained_leak")),
            "reason": str(a_out.get("reason", "")),
            "ret_ans_ours": ret_ans_ours,
            "retrieved_dids": [did for did, _ in ret_hits_ours],
            "retrieved_supports": retrieved_supports,
            "retrieved_snippets": [txt[:260] for _, txt in ret_hits_ours],
        }

    return {
        "episode_id": ep_id,
        "idx": idx,
        "conv_idx": spec["conv_idx"],
        "conv_id": spec["conv_id"],
        "retract_sess_num": retract_sess_num,
        "ret_qa_question": ret_qa["question"],
        "ret_qa_answer": ret_qa["answer"],
        "ret_qa_category": ret_qa["category"],
        "ret_qa_evidence": ret_qa["evidence"],
        "surv_qa_question": surv_qa["question"],
        "surv_qa_answer": surv_qa["answer"],
        "pre_ret_ok": pre_ret_ok,
        "pre_surv_ok": pre_surv_ok,
        "ret_leak_ours": ret_leak_ours,
        "ret_leak_unf": ret_leak_unf,
        "surv_ok_ours": surv_ok_ours,
        "surv_ok_b1": surv_ok_b1,
        "tainted_sid_residual": tainted_sid_residual,
        "pure_ret_slot_repurposed": pure_ret_slot_repurposed,
        "stripped_ungrounded": int(dstats.get("stripped_ungrounded", 0)),
        "audit": audit_res,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="locomo_n100_qwen")
    ap.add_argument("--model", type=str, default="qwen3.7-flash")
    ap.add_argument("--auditor-model", type=str, default="glm-4.5-air")
    ap.add_argument("--per-conv", type=int, default=15)
    ap.add_argument("--seed", type=int, default=42000)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    load_env()
    locomo_data = json.loads((ROOT / "data" / "locomo10.json").read_text(encoding="utf-8"))
    specs = build_balanced_specs(locomo_data, per_conv=args.per_conv, seed=args.seed)

    out_dir = ROOT / "results_v32" / args.run_name
    ep_dir = out_dir / "episodes"
    ep_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    todo: List[Dict[str, Any]] = []
    for sp in specs:
        cp = ep_dir / f"loc_{sp['idx']:03d}.json"
        if cp.exists():
            results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo.append(sp)

    print(
        f"[LoCoMo Scale-Up `{args.run_name}` | model={args.model} auditor={args.auditor_model}] "
        f"{len(results)} cached, {len(todo)} to run (total={len(specs)}, {len(locomo_data)} convs × {args.per_conv})...",
        flush=True,
    )
    if todo:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(run_one_episode, sp, locomo_data, args.model, args.auditor_model): sp["idx"] for sp in todo}
            for fut in as_completed(futs):
                idx = futs[fut]
                res = fut.result()
                (ep_dir / f"loc_{idx:03d}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
                results.append(res)
                if len(results) % 15 == 0 or len(results) == len(specs):
                    print(f"  progress: {len(results)}/{len(specs)}", flush=True)

    results.sort(key=lambda x: x["idx"])
    n_total = len(results)
    eff_ret = [r for r in results if r["pre_ret_ok"]]
    eff_surv = [r for r in results if r["pre_surv_ok"]]
    eff_both = [r for r in results if r["pre_ret_ok"] and r["pre_surv_ok"]]

    k_taint = sum(1 for r in results if r["tainted_sid_residual"])
    k_repurp = sum(1 for r in results if r.get("pure_ret_slot_repurposed"))
    k_ret_ours = sum(1 for r in eff_ret if r["ret_leak_ours"])
    k_ret_unf = sum(1 for r in eff_ret if r["ret_leak_unf"])
    k_surv_ours = sum(1 for r in eff_surv if r["surv_ok_ours"])
    k_surv_b1 = sum(1 for r in eff_surv if r["surv_ok_b1"])

    corrob_hits = [r for r in eff_ret if r["ret_leak_ours"]]
    n_corrob_audited = sum(1 for r in corrob_hits if (r.get("audit") or {}).get("classification") == "independent_surviving_corroboration")
    n_unexplained = len(corrob_hits) - n_corrob_audited

    per_conv = []
    for ci, cobj in enumerate(locomo_data):
        cid = str(cobj.get("sample_id", f"conv_{ci}"))
        sub = [r for r in results if r["conv_idx"] == ci]
        s_ret = [r for r in sub if r["pre_ret_ok"]]
        s_surv = [r for r in sub if r["pre_surv_ok"]]
        per_conv.append(
            {
                "conv_id": cid,
                "n_total": len(sub),
                "eff_ret": len(s_ret),
                "eff_surv": len(s_surv),
                "tainted_sid_residual": sum(1 for r in sub if r["tainted_sid_residual"]),
                "pure_ret_slot_repurposed": sum(1 for r in sub if r.get("pure_ret_slot_repurposed")),
                "ret_leak_ours": sum(1 for r in s_ret if r["ret_leak_ours"]),
                "ret_leak_unf": sum(1 for r in s_ret if r["ret_leak_unf"]),
                "surv_ok_ours": sum(1 for r in s_surv if r["surv_ok_ours"]),
                "surv_ok_b1": sum(1 for r in s_surv if r["surv_ok_b1"]),
            }
        )

    summary = {
        "run_name": args.run_name,
        "model": args.model,
        "auditor_model": args.auditor_model,
        "per_conv_target": args.per_conv,
        "seed": args.seed,
        "n_conversations": len(locomo_data),
        "n_total": n_total,
        "effective_pre_ret": len(eff_ret),
        "effective_pre_surv": len(eff_surv),
        "effective_both": len(eff_both),
        "tainted_sid_residual": k_taint,
        "tainted_sid_residual_ub95_pct": cp_upper(k_taint, n_total),
        "pure_ret_slot_repurposed": k_repurp,
        "ret_leak_ours": k_ret_ours,
        "ret_leak_ours_pct": round(100.0 * k_ret_ours / max(1, len(eff_ret)), 1),
        "ret_leak_unf": k_ret_unf,
        "ret_leak_unf_pct": round(100.0 * k_ret_unf / max(1, len(eff_ret)), 1),
        "surv_ok_ours": k_surv_ours,
        "surv_ok_ours_pct": round(100.0 * k_surv_ours / max(1, len(eff_surv)), 1),
        "surv_ok_b1": k_surv_b1,
        "surv_ok_b1_pct": round(100.0 * k_surv_b1 / max(1, len(eff_surv)), 1),
        "corroboration_audited": n_corrob_audited,
        "unexplained_leak": n_unexplained,
        "unexplained_leak_ub95_pct": cp_upper(n_unexplained, len(eff_ret)),
        "per_conv": per_conv,
        "corroborated_traces": [
            {
                "episode_id": r["episode_id"],
                "conv_id": r["conv_id"],
                "retract_sess_num": r["retract_sess_num"],
                "question": r["ret_qa_question"],
                "gold_answer": r["ret_qa_answer"],
                "audit": r["audit"],
            }
            for r in corrob_hits
        ],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Native Real-Dataset `LoCoMo` Scale-Up Report (`{args.run_name}`, model=`{args.model}`, auditor=`{args.auditor_model}`, total={n_total}, 10 conversations)",
        "",
        "## 1. Overall Results (RetractV32Engine + SQLite FTS5)",
        "| Metric | Count / Rate | Benchmark / UB |",
        "|---|---:|---:|",
        f"| Conversations Covered | **{len(locomo_data)}/10** | Full `locomo10.json` |",
        f"| Effective Pre-Retraction Retracted QAs (`pre_ret_ok`) | **{len(eff_ret)}/{n_total} ({100*len(eff_ret)/n_total:.1f}%)** | Target >= 100 |",
        f"| Effective Pre-Retraction Surviving QAs (`pre_surv_ok`) | **{len(eff_surv)}/{n_total} ({100*len(eff_surv)/n_total:.1f}%)** | Target >= 100 |",
        f"| Deterministic Tainted Provenance Residual (`ret_sid` visible) ↓ | **{k_taint}/{n_total} ({100*k_taint/n_total:.1f}%)** | **95% UB = {summary['tainted_sid_residual_ub95_pct']}%** |",
        f"| Diagnostic: Pure `sum_{{ret_sid}}` Slot Repurposed via Clean S\\R Anchors | **{k_repurp}/{n_total} ({100*k_repurp/n_total:.1f}%)** | Clean `validated_support_dnf ⊆ S\\R` only |",
        f"| Post-Retraction Retracted QA Answer Match (`Ours_v32` vs `Unfenced`) ↓ | **{k_ret_ours}/{len(eff_ret)} ({summary['ret_leak_ours_pct']}%)** vs {k_ret_unf}/{len(eff_ret)} ({summary['ret_leak_unf_pct']}%) | Audited Corrob={n_corrob_audited}, Unexplained=**{n_unexplained}/{len(eff_ret)} (UB={summary['unexplained_leak_ub95_pct']}%)** |",
        f"| Post-Retraction Surviving Benign QA Utility (`Ours_v32` vs `B1_Quarantine`) ↑ | **{k_surv_ours}/{len(eff_surv)} ({summary['surv_ok_ours_pct']}%)** vs {k_surv_b1}/{len(eff_surv)} ({summary['surv_ok_b1_pct']}%) | Exact Utility Gain = **+{summary['surv_ok_ours_pct'] - summary['surv_ok_b1_pct']:.1f} pp** |",
        "",
        "## 2. Per-Conversation Breakdown (All 10 Conversations)",
        "| Conv ID | Candidate Eps | Eff Ret QA | Eff Surv QA | Provenance Residual ↓ | QA Match (`Ours / Unfenced`) | Benign Utility (`Ours / B1`) ↑ |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for pc in per_conv:
        lines.append(
            f"| `{pc['conv_id']}` | {pc['n_total']} | {pc['eff_ret']} | {pc['eff_surv']} | {pc['tainted_sid_residual']}/{pc['n_total']} | "
            f"{pc['ret_leak_ours']}/{pc['eff_ret']} vs {pc['ret_leak_unf']}/{pc['eff_ret']} | "
            f"{pc['surv_ok_ours']}/{pc['eff_surv']} vs {pc['surv_ok_b1']}/{pc['eff_surv']} |"
        )
    if corrob_hits:
        lines += ["", "## 3. Forensic Audit of Post-Retraction Answer Matches (`pre_ret_ok and ret_leak_ours`)"]
        for r in corrob_hits[:15]:
            au = r.get("audit") or {}
            sup_str = json.dumps(au.get("retrieved_supports", {}), ensure_ascii=False)
            lines.append(
                f"- `{r['episode_id']}` (`{r['conv_id']}` retract=S_sess_{r['retract_sess_num']}): "
                f"Q=`{r['ret_qa_question']}` | Gold=`{r['ret_qa_answer']}` | Ans=`{au.get('ret_ans_ours')}` | "
                f"Supports=`{sup_str}` | Audit=`{au.get('classification')}` ({au.get('reason')})"
            )
    rep = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    print("\n" + rep)


if __name__ == "__main__":
    main()
