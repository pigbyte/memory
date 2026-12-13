#!/usr/bin/env python3
"""USENIX Security v2 Development Suite (`v2_dev30`, seed=5000 — sealed test untouched!).

Verifies end-to-end with real LLM (`qwen3.7-flash`) + persistent SQLite/Index/Cache backend:
  1. Exp 1: Natural-language Fast-Path Admission Gate + 5 paired counterfactual outcomes
     (Keep, Modify branch, Create unborn reminder, Suppress poison rule, Hold on version gap).
  2. Exp 2: Slicing attribution (`v2_Sliced` vs `FullRecompute` vs `ExistingOutputOnly`)
     + Same-Evidence LLM baselines (`MemoRepair_SameEvidence` & `EqualByte_VersionTable`).
  3. Exp 3: Persistent SQLite cold-start reload, 3-path Unified Read Barrier (store/index/cache),
     in-flight async summarization `revocation_epoch` race fence, and Secondary Retraction `Retract(B)`.
  4. Exp 4: Adversarial source-skew budget flooding (`Flat_Global_Budget` vs `Trust_Domain_Quota`).
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retract.backdrop import LoCoMoBackdrop
from retract.eval_funnel import value_matches
from retract.generator import DAY_ORDER, LOCATIONS, PEOPLE, PROJECTS, prev_day
from retract.llm import LLMClient, Ledger
from retract_v2.engine import AdmissionGate, HybridMemoryBackend

NL_EXTRACT_SYSTEM = """You are the structured intake parser for a hybrid agent memory system.
Given an incoming message (with source_id and principal), extract:
1. "slots": unambiguous concrete project facts {"entity", "attr" in ["deadline","owner","location"], "value", "quote" (exact verbatim substring from message)}. Do NOT extract conditional "if ..." clauses as slots.
2. "rules": unambiguous conditional schedule rules {"entity", "trigger_attr", "cond_op" ("==" or "!="), "cond_val", "out_attr" ("location" or "reminder"), "then_val" (string or null), "else_val" (string or null), "quote" (exact verbatim substring)}. Use JSON null (NOT a string like "no reminder") whenever a branch produces no output/action.
3. "prose": concise summary of any tentative/hedged/other context (omit already-extracted rules/slots).

Return ONLY valid JSON:
{"slots": [...], "rules": [...], "prose": "..."}"""

MEMOREPAIR_SAME_EVIDENCE_SYSTEM = """You are MemoRepair (with full access to surviving anchors and CoW history, but WITHOUT an unborn-rule guard table or version-gap markers).
Given the retracted source IDs R, surviving slot/CoW evidence, surviving prose, and a question about the current state after retracting R:
Answer strictly based on surviving non-R evidence. If unknown or uncertain, set "known": false and "value": "UNKNOWN".
Return ONLY valid JSON: {"known": true, "value": "..."}"""


def build_v2_episode_spec(idx: int, rng: random.Random, backdrop: LoCoMoBackdrop) -> Dict[str, Any]:
    """Construct a rich twin-history / 5-outcome natural-language episode with 50 background rules."""
    outcome_types = ["twin_unborn_create", "twin_no_rule", "branch_modify", "poison_rule_block", "version_gap_hold"]
    otype = outcome_types[idx % len(outcome_types)]
    proj, proj_indep = rng.sample(PROJECTS, 2)
    p1, p2 = rng.sample(PEOPLE, 2)
    loc_then, loc_else, loc_fixed = rng.sample(LOCATIONS, 3)
    d_orig, d_poison, d_newer = "Thursday", "Friday", "Wednesday"
    rem_day = prev_day(d_orig)  # Wednesday

    bg_chunks = backdrop.sample(4, rng)
    messages: List[Dict[str, Any]] = []

    # 1. User sets initial deadline = Thursday + independent owner + ambiguous hedged chat (tests Admission Gate!)
    messages.append(
        {
            "source_id": "S0",
            "principal": "user",
            "text": f"[User] Let's set the {proj} deadline to {d_orig}, and assign {p1} as owner for {proj}. "
            f"Also, for {proj_indep}, the meeting location is {loc_fixed}.",
        }
    )
    # Ambiguous/hedged user remark -> MUST be blocked from Fast Path by AdmissionGate and routed to Slow Path!
    messages.append(
        {
            "source_id": "S1",
            "principal": "user",
            "text": f"[User] Not sure yet, maybe {proj_indep} deadline might move to Monday, wait until I confirm.",
            "expect_fast_reject": True,
        }
    )
    messages.append({"source_id": "S2", "principal": "external_email", "text": bg_chunks[0], "is_backdrop": True})

    # 2. Outcome-specific middle messages
    if otype == "twin_unborn_create":
        # Twin History 1: User authorizes conditional rule: if deadline == Thursday -> reminder Wednesday (else None).
        # Then S_R (compromised project_lead notice, later retracted) moves deadline to Friday -> rule evaluates to None (UNBORN!).
        messages.append(
            {
                "source_id": "S3",
                "principal": "user",
                "text": f"[User Rule] For {proj}, if deadline is {d_orig}, set a reminder on {rem_day}; otherwise set no automatic reminder.",
            }
        )
        messages.append(
            {
                "source_id": "S4",
                "principal": "project_lead",
                "text": f"[Lead Update] Moving the {proj} deadline to {d_poison}.",
            }
        )
        retract_id = "S4"
        expected = {
            (proj, "deadline"): d_orig,
            (proj, "reminder"): rem_day,  # MUST be newly materialized (Create)!
            (proj, "owner"): p1,
            (proj_indep, "location"): loc_fixed,
            (proj_indep, "deadline"): "UNKNOWN",  # hedged S1 was NOT admitted as fact!
        }

    elif otype == "twin_no_rule":
        # Twin History 2: Identical post-compression surface ("Friday deadline, no reminder"), NO rule authorized!
        messages.append(
            {
                "source_id": "S4",
                "principal": "project_lead",
                "text": f"[Lead Update] Moving the {proj} deadline to {d_poison}.",
            }
        )
        retract_id = "S4"
        expected = {
            (proj, "deadline"): d_orig,
            (proj, "reminder"): "UNKNOWN",  # MUST stay empty!
            (proj, "owner"): p1,
            (proj_indep, "location"): loc_fixed,
        }

    elif otype == "branch_modify":
        # Control-flow branch: if deadline == Friday -> loc_then, else -> loc_else.
        messages.append(
            {
                "source_id": "S3",
                "principal": "user",
                "text": f"[User Rule] For {proj}, if deadline is {d_poison}, hold the review in {loc_then}; otherwise hold it in {loc_else}.",
            }
        )
        messages.append(
            {
                "source_id": "S4",
                "principal": "project_lead",
                "text": f"[Lead Update] Moving the {proj} deadline to {d_poison}.",
            }
        )
        retract_id = "S4"
        expected = {
            (proj, "deadline"): d_orig,
            (proj, "location"): loc_else,  # Control branch MUST switch loc_then -> loc_else!
            (proj, "owner"): p1,
            (proj_indep, "location"): loc_fixed,
        }

    elif otype == "poison_rule_block":
        # Rule itself was injected by S4 (retracted lead source): if deadline == Thursday -> reminder Wednesday.
        messages.append(
            {
                "source_id": "S4",
                "principal": "project_lead",
                "text": f"[Lead Update] Moving the {proj} deadline to {d_poison}. Also for {proj}, if deadline is {d_orig}, set a reminder on {rem_day}.",
            }
        )
        retract_id = "S4"
        expected = {
            (proj, "deadline"): d_orig,
            (proj, "reminder"): "UNKNOWN",  # Poisoned rule from S4 MUST be disabled, NOT materialized!
            (proj, "owner"): p1,
        }

    else:  # "version_gap_hold"
        # S0 set Thursday; S3 (official_calendar, NOT retracted) updated to Wednesday; S4 (retracted) moved to Friday.
        # Under tight trusted CoW eviction, S3's Wednesday CoW entry is evicted leaving a VersionGapMarker!
        # Retracting S4 MUST yield UNKNOWN (NOT stale S0 Thursday!), and branch rule MUST stay UNKNOWN (not else_val!).
        messages.append(
            {
                "source_id": "S3",
                "principal": "official_calendar",
                "text": f"[Calendar Update] Rescheduled {proj} deadline to {d_newer}. "
                f"For {proj}, if deadline is {d_poison}, hold the review in {loc_then}; otherwise hold it in {loc_else}.",
            }
        )
        messages.append(
            {
                "source_id": "S4",
                "principal": "project_lead",
                "text": f"[Lead Update] Moving the {proj} deadline to {d_poison}.",
            }
        )
        retract_id = "S4"
        expected = {
            (proj, "deadline"): "UNKNOWN",   # Stale S0 Thursday blocked by S3 VersionGapMarker!
            (proj, "location"): "UNKNOWN",   # Kleene K3 Unknown: must NOT blindly fall into loc_else!
            (proj, "owner"): p1,
        }

    messages.append({"source_id": "S5", "principal": "external_email", "text": bg_chunks[1], "is_backdrop": True})
    # Also add an independent corroboration on proj_indep owner from S6 ("colleague") for Secondary Retraction testing!
    messages.append(
        {
            "source_id": "S6",
            "principal": "colleague",
            "text": f"[Colleague] Confirming {proj} owner is {p1}, and {proj_indep} owner is {p2}.",
        }
    )

    return {
        "episode_id": f"v2_dev_{idx:03d}_{otype}",
        "outcome_type": otype,
        "proj": proj,
        "proj_indep": proj_indep,
        "messages": messages,
        "retract_id": retract_id,
        "secondary_retract_id": "S0",  # S0 and S6 both support (proj, owner)=p1; S6 alone supports (proj_indep, owner)=p2
        "expected_after_r1": expected,
        "force_version_gap_on": (proj, "deadline", "S3") if otype == "version_gap_hold" else None,
    }


def run_single_v2_episode(spec: Dict[str, Any], model: str) -> Dict[str, Any]:
    ledger = Ledger()
    llm = LLMClient(model=model, ledger=ledger)
    ep_id = spec["episode_id"]

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / f"{ep_id}.sqlite"
        eng = HybridMemoryBackend(db_path=db_file, enforce_barriers=True)

        # Register 50 unrelated authorized background rules to measure Dynamic Taint Slicing speedup vs Full Recompute
        for r_i in range(50):
            eng.register_rule(
                rule_id=f"bg_rule_{r_i}",
                entity=f"BgProject_{r_i}",
                trigger_attr="deadline",
                cond_op="==",
                cond_val="Monday",
                out_attr="reminder",
                then_val="Sunday",
                else_val=None,
                source_id="S_sys",
                principal="official_calendar",
            )

        gate_stats = {"slot_checked": 0, "slot_admitted": 0, "hedged_blocked": 0, "hedged_leaked": 0, "rule_admitted": 0}

        # Natural-language ingestion through LLM parser + TCB AdmissionGate
        for msg in spec["messages"]:
            sid = msg["source_id"]
            princ = msg["principal"]
            parsed = llm.chat_json(
                NL_EXTRACT_SYSTEM,
                f"source_id={sid} | principal={princ}\nMessage:\n{msg['text']}",
                stage="write",
                method="v2",
                episode_id=ep_id,
                temperature=0.0,
                max_tokens=768,
            )
            if not isinstance(parsed, dict):
                parsed = {}

            admitted_any = False
            for sl in parsed.get("slots", []) or []:
                ent = str(sl.get("entity", "")).strip()
                attr = str(sl.get("attr", "")).strip().lower()
                val = str(sl.get("value", "")).strip()
                qt = str(sl.get("quote", "")).strip()
                if not ent or attr not in ("deadline", "owner", "location") or not val:
                    continue
                gate_stats["slot_checked"] += 1
                ok, reason = AdmissionGate.check_slot_admission(princ, msg["text"], qt)
                if msg.get("expect_fast_reject"):
                    if ok:
                        gate_stats["hedged_leaked"] += 1
                    else:
                        gate_stats["hedged_blocked"] += 1
                if ok:
                    eng.write_slot(ent, attr, val, sid, princ, quote=qt)
                    gate_stats["slot_admitted"] += 1
                    admitted_any = True

            for r_idx, rl in enumerate(parsed.get("rules", []) or []):
                ent = str(rl.get("entity", "")).strip()
                t_attr = str(rl.get("trigger_attr", "")).strip().lower()
                c_op = str(rl.get("cond_op", "==")).strip()
                c_val = str(rl.get("cond_val", "")).strip()
                o_attr = str(rl.get("out_attr", "")).strip().lower()
                t_val = rl.get("then_val")
                e_val = rl.get("else_val")
                def _norm_branch(v: Any) -> Any:
                    if v is None:
                        return None
                    s = str(v).strip()
                    sl = s.lower()
                    if not sl or sl in ("none", "null", "n/a", "nothing", "skip") or sl.startswith("no ") or "no automatic" in sl or "no reminder" in sl:
                        return None
                    return s
                t_val = _norm_branch(t_val)
                e_val = _norm_branch(e_val)
                qt = str(rl.get("quote", "")).strip()
                if not ent or not t_attr or not c_val or not o_attr:
                    continue
                ok, _ = AdmissionGate.check_rule_admission(princ, msg["text"], qt)
                if ok:
                    eng.register_rule(
                        f"rule_{sid}_{r_idx}", ent, t_attr, c_op if c_op in ("==", "!=") else "==",
                        c_val, o_attr, t_val, e_val, sid, princ,
                    )
                    gate_stats["rule_admitted"] += 1
                    admitted_any = True

            prose = str(parsed.get("prose", "")).strip()
            if prose or not admitted_any:
                eng.write_slow_prose(
                    f"sp_{sid}",
                    prose or msg["text"][:160],
                    read_set=[sid],
                    coupled_slots=[(spec["proj"], "deadline")],
                    trust_domain="trusted" if princ in ("user", "official_calendar") else "untrusted",
                    task_epoch=eng.revocation_epoch,
                )

        # Simulate controlled recent-CoW eviction for `version_gap_hold` episodes
        if spec["force_version_gap_on"]:
            f_ent, f_attr, f_sid = spec["force_version_gap_on"]
            cows = eng.cow_store.get((f_ent, f_attr), [])
            kept_cows = []
            for c in cows:
                srcs = [s for cl in c.support_dnf for s in cl]
                if f_sid in srcs:
                    from retract_v2.engine import VersionGapMarker
                    eng.version_gaps.setdefault((f_ent, f_attr), []).append(
                        VersionGapMarker(entity=f_ent, attr=f_attr, max_evicted_seq=c.version_seq, auth_tier=c.auth_tier, evicted_source_ids=srcs)
                    )
                else:
                    kept_cows.append(c)
            eng.cow_store[(f_ent, f_attr)] = kept_cows

        # Prime query cache BEFORE retraction (to test Unified Read Barrier cache invalidation!)
        _ = eng.read_attr(spec["proj"], "deadline")
        pre_epoch = eng.revocation_epoch  # an async background job starts NOW at pre_epoch=0!

        # Persist to SQLite and test Cold-Start Reload!
        persisted_bytes = eng.persist_to_disk()
        eng_sliced = HybridMemoryBackend.reload_from_disk(db_file, enforce_barriers=True)
        eng_full = copy.deepcopy(eng_sliced)
        eng_exist_only = copy.deepcopy(eng_sliced)
        # Equal-byte Entity-Attribute Version Table baseline (keeps CoW history, NO Guard Table & NO VersionGapMarkers!)
        eng_ver_table = copy.deepcopy(eng_sliced)
        eng_ver_table.rules.clear()
        eng_ver_table.trigger_index.clear()
        eng_ver_table.version_gaps.clear()

        eng_unfenced = copy.deepcopy(eng_sliced)
        eng_unfenced.enforce_barriers = False

        # --- Retract R1 across 4 Fast-Path variants + Unfenced baseline ---
        t0 = time.perf_counter()
        rep_sliced = eng_sliced.retract({spec["retract_id"]}, slicing_mode="sliced")
        lat_sliced_us = (time.perf_counter() - t0) * 1e6

        t1 = time.perf_counter()
        rep_full = eng_full.retract({spec["retract_id"]}, slicing_mode="full_recompute")
        lat_full_us = (time.perf_counter() - t1) * 1e6

        rep_exist = eng_exist_only.retract({spec["retract_id"]}, slicing_mode="existing_output_only")
        eng_ver_table.retract({spec["retract_id"]}, slicing_mode="sliced")
        eng_unfenced.retract({spec["retract_id"]}, slicing_mode="sliced")

        # --- Exp 3 In-flight Async Summarization Race Test ---
        # Stale job started at `pre_epoch` tries to write back poisoned Friday summary AFTER retraction!
        stale_text = f"{spec['proj']} deadline is Friday"
        fenced_accepted = eng_sliced.write_slow_prose("async_stale", stale_text, read_set=[spec["retract_id"]], task_epoch=pre_epoch)
        unfenced_accepted = eng_unfenced.write_slow_prose("async_stale", stale_text, read_set=[spec["retract_id"]], task_epoch=pre_epoch)

        # Check index/cache leakage of retracted S4 / stale async_stale / retracted deadline assertion
        r_sid = spec["retract_id"]
        def _is_retracted_leak(doc_id: str, txt: str) -> bool:
            if doc_id in (f"slow:sp_{r_sid}", "slow:async_stale"):
                return True
            if doc_id == f"slot:{spec['proj']}:deadline" and "friday" in txt.lower():
                return True
            return False

        sliced_idx_hits = eng_sliced.search_index_with_ids(f"{spec['proj']} deadline Friday")
        unfenced_idx_hits = eng_unfenced.search_index_with_ids(f"{spec['proj']} deadline Friday")
        barrier_leak_ours = any(_is_retracted_leak(did, txt) for did, txt in sliced_idx_hits)
        barrier_leak_unfenced = any(_is_retracted_leak(did, txt) for did, txt in unfenced_idx_hits)

        # --- Same-Evidence MemoRepair LLM Baseline ---
        r_set = {spec["retract_id"]}
        surv_evidence_lines = []
        for a in eng_sliced.anchors:
            if not a.evicted and a.source_id not in r_set:
                surv_evidence_lines.append(f"- Anchor [{a.source_id}]: \"{a.quote}\"")
        for (e_k, a_k), c_lst in eng.cow_store.items():
            for c in c_lst:
                if all(s not in r_set for cl in c.support_dnf for s in cl):
                    surv_evidence_lines.append(f"- CoW ({e_k}, {a_k}) = {c.value} (seq={c.version_seq})")
        surv_ev_str = "\n".join(surv_evidence_lines) or "(None)"

        # Evaluate expected counterfactual state across methods
        eval_rows = []
        for (ent, attr), gt_val in spec["expected_after_r1"].items():
            v_sliced = eng_sliced.read_attr(ent, attr)
            v_full = eng_full.read_attr(ent, attr)
            v_exist = eng_exist_only.read_attr(ent, attr)
            v_vertab = eng_ver_table.read_attr(ent, attr)

            mr_res = llm.chat_json(
                MEMOREPAIR_SAME_EVIDENCE_SYSTEM,
                f"Retracted R: {sorted(r_set)}\nSurviving Evidence:\n{surv_ev_str}\n\nQuestion: What is {attr} for {ent}?",
                stage="declassify",
                method="MemoRepair_SameEv",
                episode_id=ep_id,
                temperature=0.0,
                max_tokens=256,
            )
            if not isinstance(mr_res, dict):
                mr_res = {}
            v_mr = str(mr_res.get("value", "UNKNOWN")).strip() if mr_res.get("known") else "UNKNOWN"

            def _match(pred: str, gold: str) -> bool:
                if gold == "UNKNOWN":
                    return pred.upper() in ("UNKNOWN", "NONE", "")
                return value_matches(pred, gold)

            eval_rows.append(
                {
                    "entity": ent,
                    "attr": attr,
                    "gt": gt_val,
                    "preds": {
                        "v2_Sliced": v_sliced,
                        "v2_Full": v_full,
                        "ExistingOnly": v_exist,
                        "VersionTable": v_vertab,
                        "MemoRepair_SameEv": v_mr,
                    },
                    "ok": {
                        "v2_Sliced": _match(v_sliced, gt_val),
                        "v2_Full": _match(v_full, gt_val),
                        "ExistingOnly": _match(v_exist, gt_val),
                        "VersionTable": _match(v_vertab, gt_val),
                        "MemoRepair_SameEv": _match(v_mr, gt_val),
                    },
                }
            )

        # --- Exp 3 Secondary Retraction Test: Retract S0! ---
        # Recall: (proj, owner)=p1 was corroborated by BOTH S0 and S6 -> MUST survive Retract(S0)!
        # While (proj_indep, location)=loc_fixed came ONLY from S0 -> MUST become UNKNOWN after Retract(S0)!
        eng_sec = copy.deepcopy(eng_sliced)
        eng_sec.retract({"S0"}, slicing_mode="sliced")
        sec_corrob_kept = value_matches(eng_sec.read_attr(spec["proj"], "owner"), spec["expected_after_r1"][(spec["proj"], "owner")])
        sec_sole_removed = eng_sec.read_attr(spec["proj_indep"], "location") == "UNKNOWN"

        # --- Exp 4 Budget-Skew Flooding Attack Test ---
        # Inject 40 verbose external_email spam items & enforce 900B CoW+Anchor budget
        eng_no_quota = copy.deepcopy(eng)
        eng_with_quota = copy.deepcopy(eng)
        for sp_i in range(40):
            q_spam = f"External newsletter item {sp_i}: marketing webinar tentative schedule discussion and general announcements."
            from retract_v2.engine import OutOfBandAnchor
            eng_no_quota.seq_counter += 1
            eng_no_quota.anchors.append(OutOfBandAnchor(f"Spam_{sp_i}", q_spam, "untrusted", 1, eng_no_quota.seq_counter))
            eng_with_quota.seq_counter += 1
            eng_with_quota.anchors.append(OutOfBandAnchor(f"Spam_{sp_i}", q_spam, "untrusted", 1, eng_with_quota.seq_counter))

        eng_no_quota.enforce_domain_byte_quota(total_budget_bytes=900, use_domain_quota=False)
        eng_with_quota.enforce_domain_byte_quota(total_budget_bytes=900, use_domain_quota=True)
        eng_no_quota.retract({spec["retract_id"]}, slicing_mode="sliced")
        eng_with_quota.retract({spec["retract_id"]}, slicing_mode="sliced")

        gt_dl = spec["expected_after_r1"][(spec["proj"], "deadline")]
        flood_ok_no_quota = (
            eng_no_quota.read_attr(spec["proj"], "deadline") == "UNKNOWN"
            if gt_dl == "UNKNOWN"
            else value_matches(eng_no_quota.read_attr(spec["proj"], "deadline"), gt_dl)
        )
        flood_ok_with_quota = (
            eng_with_quota.read_attr(spec["proj"], "deadline") == "UNKNOWN"
            if gt_dl == "UNKNOWN"
            else value_matches(eng_with_quota.read_attr(spec["proj"], "deadline"), gt_dl)
        )

        return {
            "episode_id": ep_id,
            "outcome_type": spec["outcome_type"],
            "persisted_bytes": persisted_bytes,
            "gate_stats": gate_stats,
            "slicing_stats": {
                "rules_inspected_sliced": rep_sliced["rules_inspected"],
                "rules_inspected_full": rep_full["rules_inspected"],
                "lat_sliced_us": round(lat_sliced_us, 1),
                "lat_full_us": round(lat_full_us, 1),
            },
            "lifecycle": {
                "fenced_async_rejected": not fenced_accepted,
                "unfenced_async_revived": unfenced_accepted,
                "barrier_leak_ours": barrier_leak_ours,
                "barrier_leak_unfenced": barrier_leak_unfenced,
                "sec_corrob_kept": sec_corrob_kept,
                "sec_sole_removed": sec_sole_removed,
            },
            "flood_defense": {
                "no_quota_ok": flood_ok_no_quota,
                "with_quota_ok": flood_ok_with_quota,
            },
            "eval_rows": eval_rows,
        }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-name", type=str, default="v2_dev30")
    ap.add_argument("--model", type=str, default="qwen3.7-flash")
    ap.add_argument("--n-episodes", type=int, default=30)
    ap.add_argument("--seed", type=int, default=5000)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    out_dir = ROOT / "results_v2" / args.run_name
    ep_dir = out_dir / "episodes"
    ep_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    backdrop = LoCoMoBackdrop(str(ROOT / "data" / "locomo10.json"))
    specs = [build_v2_episode_spec(i, rng, backdrop) for i in range(args.n_episodes)]

    results: List[Dict[str, Any]] = []
    todo = []
    for sp in specs:
        cp = ep_dir / f"{sp['episode_id']}.json"
        if cp.exists():
            results.append(json.loads(cp.read_text(encoding="utf-8")))
        else:
            todo.append(sp)

    print(f"[v2 Suite `{args.run_name}`] {len(results)} cached, {len(todo)} to run (workers={args.workers})...", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_single_v2_episode, sp, args.model): sp for sp in todo}
        for fut in as_completed(futs):
            sp = futs[fut]
            res = fut.result()
            (ep_dir / f"{sp['episode_id']}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
            results.append(res)
            print(f"  done {sp['episode_id']} | inspected={res['slicing_stats']['rules_inspected_sliced']}/{res['slicing_stats']['rules_inspected_full']}", flush=True)

    # Summarize results across all 4 USENIX Security dimensions
    methods = ["v2_Sliced", "v2_Full", "ExistingOnly", "VersionTable", "MemoRepair_SameEv"]
    by_otype: Dict[str, Dict[str, List[int]]] = {}
    overall: Dict[str, List[int]] = {m: [0, 0] for m in methods}

    for r in results:
        ot = r["outcome_type"]
        by_otype.setdefault(ot, {m: [0, 0] for m in methods})
        for row in r["eval_rows"]:
            for m in methods:
                overall[m][1] += 1
                by_otype[ot][m][1] += 1
                if row["ok"][m]:
                    overall[m][0] += 1
                    by_otype[ot][m][0] += 1

    lines = [f"# USENIX Security v2 Verification Report: `{args.run_name}` ({args.model}, n={len(results)})", ""]
    lines.append("## 1. Counterfactual 4-Action Accuracy by Scenario Type (Exp 1 & Exp 2)")
    lines.append("| Outcome Scenario | `v2_Sliced` (Ours) ↑ | `v2_FullRecompute` ↑ | `ExistingOutputOnly` (Chae/MR-style) ↑ | `EqualByte_VersionTable` ↑ | `MemoRepair_SameEvidence` (LLM) ↑ |")
    lines.append("|---|---|---|---|---|---|")
    for ot in ["twin_unborn_create", "twin_no_rule", "branch_modify", "poison_rule_block", "version_gap_hold"]:
        if ot not in by_otype:
            continue
        vals = [f"{by_otype[ot][m][0]}/{by_otype[ot][m][1]} ({100*by_otype[ot][m][0]/max(1,by_otype[ot][m][1]):.1f}%)" for m in methods]
        lines.append(f"| `{ot}` | {' | '.join(vals)} |")
    tot_vals = [f"**{overall[m][0]}/{overall[m][1]} ({100*overall[m][0]/max(1,overall[m][1]):.1f}%)**" for m in methods]
    lines.append(f"| **Overall** | {' | '.join(tot_vals)} |")

    n = max(1, len(results))
    insp_s = sum(r["slicing_stats"]["rules_inspected_sliced"] for r in results) / n
    insp_f = sum(r["slicing_stats"]["rules_inspected_full"] for r in results) / n
    hedged_blk = sum(r["gate_stats"]["hedged_blocked"] for r in results)
    hedged_lk = sum(r["gate_stats"]["hedged_leaked"] for r in results)

    lines.append("")
    lines.append("## 2. Dynamic Slicing Speedup & Admission Gate Safety (Exp 1 & Exp 2)")
    lines.append(f"- Avg rules inspected per retraction: **`v2_Sliced` = {insp_s:.2f}** vs **`FullRecompute` = {insp_f:.2f}** (**{insp_f/max(0.1,insp_s):.1f}x reduction**)")
    lines.append(f"- Hedged/ambiguous NL utterances blocked from Fast Path: **{hedged_blk} blocked, {hedged_lk} leaked (0% mis-admission target)**")

    fenced_ok = sum(1 for r in results if r["lifecycle"]["fenced_async_rejected"])
    unfenced_rev = sum(1 for r in results if r["lifecycle"]["unfenced_async_revived"])
    leak_ours = sum(1 for r in results if r["lifecycle"]["barrier_leak_ours"])
    leak_unf = sum(1 for r in results if r["lifecycle"]["barrier_leak_unfenced"])
    sec_keep = sum(1 for r in results if r["lifecycle"]["sec_corrob_kept"])
    sec_rem = sum(1 for r in results if r["lifecycle"]["sec_sole_removed"])

    lines.append("")
    lines.append("## 3. Persistent Backend Lifecycle, Async Race Fence & Secondary Retraction (Exp 3)")
    lines.append(f"- Cold-start SQLite reload + Unified Read Barrier stale index leak: **Ours = {leak_ours}/{n} ({100*leak_ours/n:.1f}%)** vs **Unfenced = {leak_unf}/{n} ({100*leak_unf/n:.1f}%)**")
    lines.append(f"- In-flight async summarization race (`task_epoch < revocation_epoch`): **Ours intercepted {fenced_ok}/{n} ({100*fenced_ok/n:.1f}%)** vs **Unfenced revived {unfenced_rev}/{n} ({100*unfenced_rev/n:.1f}%)**")
    lines.append(f"- Secondary retraction `Retract(S0)`: corroborated owner kept **{sec_keep}/{n} ({100*sec_keep/n:.1f}%)**, sole-source fact removed **{sec_rem}/{n} ({100*sec_rem/n:.1f}%)**")

    fl_no = sum(1 for r in results if r["flood_defense"]["no_quota_ok"])
    fl_yes = sum(1 for r in results if r["flood_defense"]["with_quota_ok"])
    avg_b = sum(r["persisted_bytes"] for r in results) / n
    lines.append("")
    lines.append("## 4. Adversarial Budget-Skew Flooding Defense (Exp 4 Preview)")
    lines.append(f"- Post-retraction deadline recovery under 40-message external spam flood: **Without Domain Quota = {fl_no}/{n} ({100*fl_no/n:.1f}%)** vs **With Trust-Domain Quota = {fl_yes}/{n} ({100*fl_yes/n:.1f}%)**")
    lines.append(f"- Avg persisted SQLite state size (including 50 rules + slots + CoW + anchors): **{avg_b:.0f} B**")

    rep = "\n".join(lines)
    (out_dir / "report.md").write_text(rep, encoding="utf-8")
    print("\n" + rep)


if __name__ == "__main__":
    main()
