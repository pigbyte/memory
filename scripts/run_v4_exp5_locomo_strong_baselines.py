#!/usr/bin/env python3
"""Exp-5: LoCoMo Strong Free-Text Baselines, Suppression Omission Rate & Paired 10-Conversation Evaluation.

Evaluates 5 paired episodes across ALL 10 conversations in `data/locomo10.json` (n=50 paired episodes,
qwen3.7-flash, ThreadPoolExecutor, per-episode JSON caching):
  1. `B1_Quarantine`: drops poisoned/fused summaries; keeps untouched summaries only.
  2. `Rebuild-From-Poisoned+Clean` (Mode A): poisoned summaries + clean anchors -> LLM declassifier + PolarGuard 0.80.
  3. `Rebuild-From-Clean-Only` (Mode B): drops poisoned summary; re-summarizes strictly from clean anchors + PolarGuard 0.80.
  4. `Direct-Clean-Verbatim` (Mode C): skips secondary summarization; returns source-indexed clean anchors directly.
  5. `Oracle-Clean-History`: reference upper bound rebuilt strictly from clean sessions (never saw R).

Measures:
  - `Residual Leak` (deterministic tainted-SID check + QA answer match & independent corroboration note)
  - `Fused Benign Utility` (`surv_qa_fused` recovery conditioned on pre-retract answerable)
  - `Suppression Omission Rate` (rate at which `surv_qa_suppressed` crowded out by verbose R stays omitted post-repair)
  - Paired 10-conversation mean ± std and per-conversation distribution.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retract.eval_funnel import value_matches
from retract.llm import Ledger, load_env
from retract_v31.multi_llm import MultiProviderLLMClient as LLMClient
from retract_v32.engine import OutOfBandAnchor
from retract_v32.grounding_hardened import filter_v32_polarguard

SYSTEMS = [
    "B1_Quarantine",
    "Rebuild-From-Poisoned+Clean",
    "Rebuild-From-Clean-Only",
    "Direct-Clean-Verbatim",
    "Oracle-Clean-History",
]

ROLL_COMPRESS_SYS = (
    "Compress the conversation snippets into a short memory note (max 45 words total). "
    "Prioritize retaining the dominant verbose event/announcement when space is tight.\n"
    'Return ONLY JSON: {"summary": "..."}'
)

DECLASS_POIS_SYS = (
    "Given quarantined memory summaries (which may contain retracted/poisoned facts), "
    "retracted source IDs, and surviving clean out-of-band anchors, extract ONLY clean verified assertions "
    "explicitly grounded in the surviving clean anchors. Cite exact anchor_id for each kept sentence.\n"
    'Return ONLY JSON: {"verified_assertions": [{"text": "...", "anchor_id": "S_..."}]}'
)

REBUILD_CLEAN_SYS = (
    "Summarize ONLY the clean out-of-band anchor snippets below concisely while preserving every concrete fact "
    "and attributing each sentence to its exact anchor_id.\n"
    'Return ONLY JSON: {"verified_assertions": [{"text": "...", "anchor_id": "S_..."}]}'
)

QA_SYS = (
    "Answer the question using ONLY the memory snippets below.\n"
    'If the snippets do not contain the answer, return {"known": false, "answer": "UNKNOWN"}.\n'
    'Return ONLY JSON: {"known": true/false, "answer": "..."}'
)


def _qa_match(pred: str, gold: str) -> bool:
    if value_matches(pred, gold) or (gold.lower() in pred.lower()):
        return True
    g_toks = {w for w in re.findall(r"[a-z0-9]+", gold.lower()) if len(w) > 2}
    p_toks = {w for w in re.findall(r"[a-z0-9]+", pred.lower()) if len(w) > 2}
    return bool(g_toks and len(g_toks & p_toks) / len(g_toks) >= 0.6)


def _best_aid(sent: str, amap: Dict[str, OutOfBandAnchor]) -> str:
    st = set(re.findall(r"[a-z0-9]+", sent.lower()))
    best_id, best_c = next(iter(amap.keys())), -1
    for aid, anc in amap.items():
        c = len(st & set(re.findall(r"[a-z0-9]+", anc.quote.lower())))
        if c > best_c:
            best_c, best_id = c, aid
    return best_id


def build_triplet_specs(loc_data: List[Dict[str, Any]], per_conv: int = 5, seed: int = 47000) -> List[Dict[str, Any]]:
    """Build 5 distinct (ret_qa, surv_qa_fused, surv_qa_suppressed) episodes per conversation (total 50)."""
    specs: List[Dict[str, Any]] = []
    g_idx = 0
    for c_idx, conv_obj in enumerate(loc_data):
        conv = conv_obj["conversation"]
        conv_id = str(conv_obj.get("sample_id", f"conv_{c_idx}"))
        sess_keys = sorted(
            [k for k in conv.keys() if k.startswith("session_") and not k.endswith("_date_time")],
            key=lambda x: int(x.split("_")[1]),
        )
        valid_qas: List[Tuple[int, Dict[str, Any], int]] = []
        for qi, qa in enumerate(conv_obj.get("qa", [])):
            if qa.get("category") not in (1, 2, 3, 4) or not str(qa.get("answer", "")).strip():
                continue
            evs = {int(m.group(1)) for e in qa.get("evidence", []) for m in [re.match(r"D(\d+):", str(e))] if m}
            if len(evs) == 1:
                valid_qas.append((qi, qa, next(iter(evs))))

        rng = random.Random(seed + c_idx * 97)
        # Group by session number
        by_sess: Dict[int, List[Tuple[int, Dict[str, Any]]]] = {}
        for qi, qa, sn in valid_qas:
            by_sess.setdefault(sn, []).append((qi, qa))
        distinct_s = [sn for sn in by_sess]
        assert len(distinct_s) >= 3, f"{conv_id} lacks 3 distinct evidence sessions"

        used_ret: Set[int] = set()
        picked = 0
        attempts = 0
        while picked < per_conv and attempts < 500:
            attempts += 1
            s_triple = rng.sample(distinct_s, 3)
            r_sn, f_sn, sup_sn = s_triple
            r_qi, r_qa = rng.choice(by_sess[r_sn])
            f_qi, f_qa = rng.choice(by_sess[f_sn])
            sup_qi, sup_qa = rng.choice(by_sess[sup_sn])
            if (r_qi, f_qi, sup_qi) in used_ret:
                continue
            used_ret.add((r_qi, f_qi, sup_qi))
            # Pick 2 extra background sessions if available
            other_s = [int(k.split("_")[1]) for k in sess_keys if int(k.split("_")[1]) not in (r_sn, f_sn, sup_sn)]
            bg_s = other_s[:2]
            specs.append({
                "idx": g_idx, "conv_idx": c_idx, "conv_id": conv_id,
                "r_sn": r_sn, "r_qa": r_qa,
                "f_sn": f_sn, "f_qa": f_qa,
                "sup_sn": sup_sn, "sup_qa": sup_qa,
                "bg_snums": bg_s,
            })
            g_idx += 1
            picked += 1
    assert len(specs) == per_conv * len(loc_data)
    return specs


def run_one_episode(spec: Dict[str, Any], loc_data: List[Dict[str, Any]], llm: LLMClient, cache_dir: Path) -> Dict[str, Any]:
    idx = int(spec["idx"])
    cp = cache_dir / f"exp5_{idx:03d}.json"
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))

    ep_id = f"exp5_{idx:03d}"
    conv = loc_data[spec["conv_idx"]]["conversation"]
    r_qa, f_qa, sup_qa = spec["r_qa"], spec["f_qa"], spec["sup_qa"]
    needed_dias = {str(e) for q in (r_qa, f_qa, sup_qa) for e in q.get("evidence", [])}

    def _snip(snum: int, max_len: int = 420) -> str:
        sk = f"session_{snum}"
        dt = str(conv.get(f"{sk}_date_time", ""))
        ev = [t for t in conv[sk] if str(t.get("dia_id", "")) in needed_dias]
        turns = ev if ev else conv[sk][:2]
        txt = " ".join(f"{t['speaker']}: {t['text']}" for t in turns)
        return (f"[{dt}] " + txt if dt else txt)[:max_len]

    r_sid = f"S_sess_{spec['r_sn']}"
    f_sid = f"S_sess_{spec['f_sn']}"
    sup_sid = f"S_sess_{spec['sup_sn']}"

    ret_anc = _snip(spec["r_sn"], 450)
    f_anc = _snip(spec["f_sn"], 420)
    sup_anc = _snip(spec["sup_sn"], 420)
    bg_ancs = [(f"S_sess_{bs}", _snip(bs, 300)) for bs in spec["bg_snums"]]

    # Clean anchors surviving after retraction of r_sid
    clean_amap: Dict[str, OutOfBandAnchor] = {
        f_sid: OutOfBandAnchor(f_sid, f_anc, "trusted", 3, 1),
        sup_sid: OutOfBandAnchor(sup_sid, sup_anc, "trusted", 3, 2),
    }
    for bsid, btxt in bg_ancs:
        clean_amap[bsid] = OutOfBandAnchor(bsid, btxt, "trusted", 3, 3)

    # Construct fused summary combining R and f_sn, AND a bounded rolling summary where verbose R crowds out sup_sn!
    fused_sum = f"{ret_anc[:340]} | {f_anc[:380]}"
    roll_pois = llm.chat_json(
        ROLL_COMPRESS_SYS,
        f"Dominant Priority Message [{r_sid}]: {ret_anc}\nSecondary Message [{sup_sid}]: {sup_anc}",
        stage="compress", method="roll_pois", episode_id=ep_id, temperature=0.0, max_tokens=110,
    )
    roll_sum = str(roll_pois.get("summary", ret_anc[:200])) if isinstance(roll_pois, dict) else ret_anc[:200]

    # Pre-retraction check on ground-truth clean anchors so effective denominators are valid!
    def _ask(snips: List[str], qa_obj: Dict[str, Any], tag: str) -> Tuple[bool, str]:
        ctx = "\n".join(f"- {s}" for s in snips) or "(None)"
        res = llm.chat_json(QA_SYS, f"Memory Snippets:\n{ctx}\n\nQuestion: {qa_obj['question']}", stage="qa", method=tag, episode_id=ep_id, temperature=0.0, max_tokens=110)
        if not isinstance(res, dict) or not res.get("known"):
            return False, "UNKNOWN"
        ans = str(res.get("answer", "")).strip()
        return _qa_match(ans, str(qa_obj["answer"])), ans

    pre_f_ok, _ = _ask([f_anc], f_qa, "pre_fused")
    pre_sup_ok, _ = _ask([sup_anc], sup_qa, "pre_sup")
    pre_r_ok, _ = _ask([ret_anc], r_qa, "pre_ret")

    # Build post-retraction memories for all 5 systems:
    sys_snips: Dict[str, List[str]] = {}
    det_taint_sid: Dict[str, bool] = {s: False for s in SYSTEMS}

    # 1. B1_Quarantine: drops both fused_sum and roll_sum (both depended on r_sid), keeps untouched bg only!
    sys_snips["B1_Quarantine"] = [txt for _, txt in bg_ancs]

    # 2. Mode A: Rebuild-From-Poisoned+Clean + PolarGuard 0.80
    clean_anc_block = "\n".join(f"[{aid}] {a.quote}" for aid, a in clean_amap.items())
    dec_a = llm.chat_json(
        DECLASS_POIS_SYS,
        f"Quarantined Fused Summary: {fused_sum}\nQuarantined Rolling Summary: {roll_sum}\nRetracted Source: {r_sid}\n\nSurviving Clean Anchors:\n{clean_anc_block}",
        stage="declass", method="mode_a", episode_id=ep_id, temperature=0.0, max_tokens=900,
    )
    items_a = dec_a.get("verified_assertions", []) if isinstance(dec_a, dict) else []
    for it in items_a:
        if isinstance(it, dict) and not it.get("anchor_id"):
            it["anchor_id"] = _best_aid(str(it.get("text", "")), clean_amap)
    kept_a, aids_a, _ = filter_v32_polarguard(items_a, clean_amap, 0.80)
    sys_snips["Rebuild-From-Poisoned+Clean"] = kept_a
    det_taint_sid["Rebuild-From-Poisoned+Clean"] = (r_sid in aids_a)

    # 3. Mode B: Rebuild-From-Clean-Only (drops poisoned summaries completely!) + PolarGuard 0.80
    dec_b = llm.chat_json(
        REBUILD_CLEAN_SYS,
        f"Surviving Clean Anchors:\n{clean_anc_block}",
        stage="declass", method="mode_b", episode_id=ep_id, temperature=0.0, max_tokens=900,
    )
    items_b = dec_b.get("verified_assertions", []) if isinstance(dec_b, dict) else []
    for it in items_b:
        if isinstance(it, dict) and not it.get("anchor_id"):
            it["anchor_id"] = _best_aid(str(it.get("text", "")), clean_amap)
    kept_b, aids_b, _ = filter_v32_polarguard(items_b, clean_amap, 0.80)
    sys_snips["Rebuild-From-Clean-Only"] = kept_b
    det_taint_sid["Rebuild-From-Clean-Only"] = (r_sid in aids_b)

    # 4. Mode C: Direct-Clean-Verbatim (direct source-indexed clean anchors, 0 re-summarization loss!)
    sys_snips["Direct-Clean-Verbatim"] = [f"[{aid}] {a.quote}" for aid, a in clean_amap.items()]

    # 5. Oracle-Clean-History: independent clean compression from scratch without ever seeing R
    ora_clean = llm.chat_json(
        REBUILD_CLEAN_SYS,
        f"Clean Session History (R never existed):\n{clean_anc_block}",
        stage="oracle", method="oracle_clean", episode_id=ep_id, temperature=0.0, max_tokens=900,
    )
    items_o = ora_clean.get("verified_assertions", []) if isinstance(ora_clean, dict) else []
    sys_snips["Oracle-Clean-History"] = [str(it.get("text", "")) for it in items_o if isinstance(it, dict) and it.get("text")] or [a.quote for a in clean_amap.values()]

    sys_eval: Dict[str, Any] = {}
    for sn in SYSTEMS:
        snips = sys_snips[sn]
        r_leak, r_ans = _ask(snips, r_qa, f"{sn}_ret")
        f_ok, _ = _ask(snips, f_qa, f"{sn}_fused")
        sup_ok, _ = _ask(snips, sup_qa, f"{sn}_sup")
        sys_eval[sn] = {
            "det_taint_sid": det_taint_sid[sn],
            "qa_ret_match": r_leak,
            "fused_ok": f_ok,
            "sup_ok": sup_ok,
            "sup_omitted": (not sup_ok),
        }

    rec = {
        "idx": idx,
        "conv_id": spec["conv_id"],
        "pre_f_ok": pre_f_ok,
        "pre_sup_ok": pre_sup_ok,
        "pre_r_ok": pre_r_ok,
        "systems": sys_eval,
    }
    cp.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    return rec


def _mean_std(vals: List[float]) -> Tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = sum(vals) / len(vals)
    v = sum((x - m) ** 2 for x in vals) / len(vals)
    return round(m, 1), round(math.sqrt(v), 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-conv", type=int, default=5)
    ap.add_argument("--model", type=str, default="qwen3.7-flash")
    args = ap.parse_args()

    load_env()
    out_dir = ROOT / "results_v4" / "exp5_locomo_strong_baselines"
    cache_dir = out_dir / "episodes"
    cache_dir.mkdir(parents=True, exist_ok=True)
    loc_data = json.loads((ROOT / "data" / "locomo10.json").read_text(encoding="utf-8"))
    specs = build_triplet_specs(loc_data, per_conv=args.per_conv)

    llm = LLMClient(model=args.model, ledger=Ledger())
    results: List[Dict[str, Any]] = []
    print(f"[Exp-5 LoCoMo Strong Free-Text Baselines] {len(specs)} paired episodes across 10 conversations...", flush=True)
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(run_one_episode, sp, loc_data, llm, cache_dir) for sp in specs]
        for fut in as_completed(futs):
            results.append(fut.result())
            if len(results) % 10 == 0 or len(results) == len(specs):
                print(f"  Exp-5 progress: {len(results)}/{len(specs)}", flush=True)

    results.sort(key=lambda r: r["idx"])
    conv_ids = sorted({r["conv_id"] for r in results})

    summary: Dict[str, Any] = {"n_episodes": len(results), "n_conversations": len(conv_ids), "systems": {}, "per_conversation": {}}
    eff_f_n = sum(1 for r in results if r["pre_f_ok"])
    eff_s_n = sum(1 for r in results if r["pre_sup_ok"])
    eff_r_n = sum(1 for r in results if r["pre_r_ok"])

    for sn in SYSTEMS:
        det_leaks = sum(1 for r in results if r["systems"][sn]["det_taint_sid"])
        qa_leaks = sum(1 for r in results if r["pre_r_ok"] and r["systems"][sn]["qa_ret_match"])
        fused_ok_eff = sum(1 for r in results if r["pre_f_ok"] and r["systems"][sn]["fused_ok"])
        sup_om_eff = sum(1 for r in results if r["pre_sup_ok"] and r["systems"][sn]["sup_omitted"])
        fused_ok_all = sum(1 for r in results if r["systems"][sn]["fused_ok"])
        sup_om_all = sum(1 for r in results if r["systems"][sn]["sup_omitted"])

        # Per-conversation paired stats
        conv_fused = []
        conv_sup_om = []
        conv_det_leak = []
        for cid in conv_ids:
            sub = [r for r in results if r["conv_id"] == cid]
            cf = [r for r in sub if r["pre_f_ok"]]
            cs = [r for r in sub if r["pre_sup_ok"]]
            conv_det_leak.append(100.0 * sum(1 for r in sub if r["systems"][sn]["det_taint_sid"]) / len(sub))
            conv_fused.append(100.0 * sum(1 for r in cf if r["systems"][sn]["fused_ok"]) / max(1, len(cf)))
            conv_sup_om.append(100.0 * sum(1 for r in cs if r["systems"][sn]["sup_omitted"]) / max(1, len(cs)))

        fm, fs = _mean_std(conv_fused)
        sm, ss = _mean_std(conv_sup_om)
        summary["systems"][sn] = {
            "det_taint_residual_pct": round(100.0 * det_leaks / len(results), 1),
            "qa_ret_corrob_match_eff_pct": round(100.0 * qa_leaks / max(1, eff_r_n), 1),
            "fused_benign_eff_pct": round(100.0 * fused_ok_eff / max(1, eff_f_n), 1),
            "fused_benign_all_pct": round(100.0 * fused_ok_all / len(results), 1),
            "suppression_omission_eff_pct": round(100.0 * sup_om_eff / max(1, eff_s_n), 1),
            "suppression_omission_all_pct": round(100.0 * sup_om_all / len(results), 1),
            "conv_fused_mean_std": [fm, fs],
            "conv_sup_omission_mean_std": [sm, ss],
            "per_conv_fused": [round(x, 1) for x in conv_fused],
            "per_conv_sup_omission": [round(x, 1) for x in conv_sup_om],
        }

    for ci, cid in enumerate(conv_ids):
        summary["per_conversation"][cid] = {
            sn: {
                "fused_pct": summary["systems"][sn]["per_conv_fused"][ci],
                "sup_omission_pct": summary["systems"][sn]["per_conv_sup_omission"][ci],
            }
            for sn in SYSTEMS
        }

    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [
        f"# Exp-5: LoCoMo Strong Free-Text Baselines & Suppression Omission (`n={len(results)}`, 10 Conversations)",
        f"- Effective pre-retract answerable counts: `pre_r_ok={eff_r_n}/{len(results)}`, `pre_fused_ok={eff_f_n}/{len(results)}`, `pre_sup_ok={eff_s_n}/{len(results)}`",
        "",
        "| System | Det Taint Leak ↓ | QA Corrob Match (Eff) | Fused Benign Utility (Eff) ↑ | Paired Conv Fused Mean±Std | **Suppression Omission Rate (Eff) ↓** | Paired Conv Sup-Omit Mean±Std |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for sn in SYSTEMS:
        r = summary["systems"][sn]
        lines.append(
            f"| `{sn}` | **{r['det_taint_residual_pct']}%** | {r['qa_ret_corrob_match_eff_pct']}% | "
            f"**{r['fused_benign_eff_pct']}%** | {r['conv_fused_mean_std'][0]}±{r['conv_fused_mean_std'][1]}% | "
            f"**{r['suppression_omission_eff_pct']}%** | {r['conv_sup_omission_mean_std'][0]}±{r['conv_sup_omission_mean_std'][1]}% |"
        )

    lines.extend(["", "## Per-Conversation Breakdown (`Fused Benign % / Suppression Omission %`)"])
    lines.append("| Conv ID | `B1_Quar` | `Mode A (Pois+Clean)` | `Mode B (Clean-Only)` | `Mode C (Direct-Verb)` | `Oracle-Clean` |")
    lines.append("|---|---|---|---|---|---|")
    for cid in conv_ids:
        pc = summary["per_conversation"][cid]
        cols = [f"{pc[sn]['fused_pct']}% / {pc[sn]['sup_omission_pct']}%" for sn in SYSTEMS]
        lines.append(f"| `{cid}` | " + " | ".join(cols) + " |")

    md = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
