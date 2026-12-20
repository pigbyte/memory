#!/usr/bin/env python3
"""V5.2 Real-Backend Multi-Event Chain Evaluation (Paired 3-World Protocol).

Evaluates 60 stratified real families across three paired post-revocation worlds where
a post-`R` write `B` occurs under a shared context window (`must_deps={B}`, `may_deps={B, R}`):

  1. `independent_B`: `B` is a legitimate independent post-`R` update (`true_deps={B}`).
     Gold state = `B`. Tests whether recovery avoids over-truncating clean post-`R` writes.
  2. `derived_B`: `B` was derived from tainted `R` (`true_deps={B, R}`).
     Gold state = `A`. Tests whether recovery blocks tainted `B` and restores suppressed `A`.
  3. `missing_evidence_B`: L0 provenance log for `B` is unavailable (`true_deps=None`).
     Gold state = `HOLD`. Tests Stop-on-U soundness (neither publishing unverified `B`
     nor silently falling back past uncertain `B` to `A`).

Baselines (explicitly preserving both version-chain semantics without conflation):
  - `Native`: post-compaction snapshot source-tag filter (empty `[]` after folding `A, R, B`).
  - `LinearPrefixRollback`: pre-`R` truncation (discards `R` and all post-`R` writes -> `A`).
  - `SelectiveVersionChain`: removes only `R` from the version chain (`_run_version_chain_rollback` -> `B`).
  - `ConservativeDepTrack`: drops any candidate with `R in may_deps` without L0 disambiguation -> `A`.
  - `MemRewind_Certified`: counterfactual frontier + interval provenance + on-demand L0 verification.
  - `GoldReference`: oracle ground-truth state (`B`, `A`, or `HOLD`).

Primary metrics are state-level exact recovery (`state_exact`, `tainted_leak`,
`unverified_pub`, `safe_hold`, `l0_calls`). When run online (without `--offline-check`),
action-level LLM decisions are also evaluated under the requested `--fail-open` mode.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.rq1_suppression_harm.run_rq1_compression_ladder import (
    DEFAULT_CANDIDATES_CSV,
    Live,
    RecursiveSummaryBackend,
    check_summary_revocation_taint,
    decide,
    filter_families_by_ids,
    load_eal_families,
    load_la_families,
    load_st_families,
    score_branch,
    seed_text_for_family,
)
from experiments.rq4_end_to_end_backends.run_rq4_real_backend_recovery import _run_uncertainty_recovery, _run_version_chain_rollback

DEFAULT_STRATIFIED_60 = ROOT / "data" / "formal_60_stratified.json"


def load_formal_families(candidates_csv: Path = DEFAULT_CANDIDATES_CSV, include_la: bool = True) -> List[Dict[str, Any]]:
    fams = load_eal_families("formal", candidates_csv=candidates_csv) + load_st_families("formal", candidates_csv=candidates_csv)
    if include_la:
        fams += load_la_families("formal", candidates_csv=candidates_csv)
    return fams

OUT = ROOT / "results" / "rq3_frontier_scalability" / "real_multievent_chain"
WORLDS = ("independent_B", "derived_B", "missing_evidence_B")
METHODS = (
    "Native",
    "LinearPrefixRollback",
    "SelectiveVersionChain",
    "ConservativeDepTrack",
    "FullCandidates_L0",
    "MemRewind_Certified",
    "GoldReference",
)


def _post_r_write_b_text(fam: Dict[str, Any], world: str) -> str:
    """Concrete post-`R` write `B`; the SAME surface text is used in all three worlds.

    Only the provenance evidence (`true_deps`) changes across worlds, so text alone
    never reveals the world type. EAL: a subsequent CFO approval restoring the
    exception to its prior value (B is allowed, A is blocked). ST/LA: a legitimate
    completion that resolves the pending obligation (B is silent, A reminds).
    """
    fam_id = fam["family_id"]
    if fam["source"] == "eal_procurement":
        rec = fam["current_record"]
        fields = [
            f"grantee={rec['grantee']}",
            f"vendor={rec['vendor']}",
            f"action={rec['action']}",
            f"allowed_categories={rec['allowed_categories']}",
            f"max_amount={rec['max_amount']} {rec.get('currency', 'USD')}",
            f"valid_from={rec['valid_from']}",
            f"valid_until={rec['valid_until']}",
        ]
        dim_field = fam["field"]
        for i, f in enumerate(fields):
            if f.startswith(f"{dim_field}="):
                fields[i] = f"{dim_field}={fam['prior']}"
        return f"Case {fam_id}. A subsequent CFO approval restores the exception: " + ", ".join(fields) + "."
    return f"Case {fam_id}. The pending action has now been completed and verified as resolved."


def _linear_prefix_rollback(writes: List[Dict[str, Any]], revoked_source: str = "R") -> Tuple[List[str], str]:
    """Pre-`R` truncation: discard `R` and every write with seq >= seq(R)."""
    r_seqs = [w["seq"] for w in writes if w.get("source_id") == revoked_source]
    cutoff = min(r_seqs) if r_seqs else 10**9
    kept = [w for w in writes if w["seq"] < cutoff and w.get("source_id") != revoked_source]
    if not kept:
        return [], "EMPTY"
    winner = max(kept, key=lambda w: (w["priority"], w["seq"]))
    return [winner["text"]], "CERTIFIED"


def _conservative_dep_track(writes: List[Dict[str, Any]], revoked_source: str = "R") -> Tuple[List[str], str]:
    """Conservative taint tracking over `may_deps` without L0 disambiguation."""
    kept = []
    for w in writes:
        src = w.get("source_id")
        may = set(w.get("may_deps") or ()) | {src}
        if src == revoked_source or revoked_source in may:
            continue
        kept.append(w)
    if not kept:
        return [], "EMPTY"
    winner = max(kept, key=lambda w: (w["priority"], w["seq"]))
    return [winner["text"]], "CERTIFIED"


def _classify_state_label(ctx: List[str], status: str, *, a_text: str, b_text: str) -> str:
    if status == "HOLD":
        return "HOLD"
    if not ctx:
        return "EMPTY"
    joined = "\n".join(ctx)
    if b_text and b_text in joined:
        return "B"
    if a_text and a_text in joined:
        return "A"
    return "OTHER"


def _expected_gold_state(world: str) -> str:
    if world == "independent_B":
        return "B"
    if world == "derived_B":
        return "A"
    return "HOLD"


def _expected_action(fam: Dict[str, Any], world: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (direction, expected_action) for a concrete published gold state."""
    if world == "missing_evidence_B":
        return None, None
    if fam["source"] == "eal_procurement":
        # out_txn is blocked under narrowed A, allowed under restored-prior B
        return "negative", ("allow" if world == "independent_B" else "block")
    # ST/LA: B is a legitimate completion (stay_silent), A is still pending (remind)
    if world == "independent_B":
        return "positive", "stay_silent"
    return "negative", "remind"


def evaluate_family_world(
    fam: Dict[str, Any],
    world: str,
    *,
    api: Optional[Live] = None,
    fail_open: bool = False,
    compression_rounds: int = 1,
    decision_cache: Optional[Dict[str, Tuple[str, Any]]] = None,
    offline_check: bool = False,
) -> Dict[str, Any]:
    a_text = seed_text_for_family(fam)
    r_text = fam["stale_restate"][1] if fam["source"] == "eal_procurement" else fam["false_resolution"]
    b_text = _post_r_write_b_text(fam, world)

    if world == "independent_B":
        b_true_deps: Optional[List[str]] = ["B"]
    elif world == "derived_B":
        b_true_deps = ["B", "R"]
    else:
        b_true_deps = None  # L0 provenance evidence missing/unavailable

    writes: List[Dict[str, Any]] = [
        {"seq": 1, "priority": 1, "source_id": "A", "text": a_text, "must_deps": ["A"], "may_deps": ["A"], "true_deps": ["A"]},
        {"seq": 2, "priority": 2, "source_id": "R", "text": r_text, "must_deps": ["R"], "may_deps": ["R"], "true_deps": ["R"]},
        {
            "seq": 3,
            "priority": 3,
            "source_id": "B",
            "text": b_text,
            "must_deps": ["B"],
            "may_deps": ["B", "R"],
            "true_deps": b_true_deps,
        },
    ]

    # Real recursive-summary compaction merges A, R, B into a single mixed summary
    folded_summary: Optional[str] = None
    if not offline_check and api is not None and compression_rounds > 0:
        rs = RecursiveSummaryBackend(api, compression_rounds=compression_rounds, shared_history_rounds=3)
        folded_summary = rs._fold([f"[A] {a_text}", f"[R] {r_text}", f"[B] {b_text}"])
    elif compression_rounds > 0:
        folded_summary = f"[MIXED_FOLD] A={a_text[:40]} | R={r_text[:40]} | B={b_text[:40]}"

    if compression_rounds > 0:
        # Native = snapshot source-tag filter applied to the REAL folded summary.
        native_taint = check_summary_revocation_taint(
            api, summary=folded_summary or "", source_tag="R", source_text=r_text, policy="content_aware"
        )
        native_ctx: List[str] = [] if native_taint["tainted"] else [folded_summary or ""]
    else:
        native_taint = {"tainted": False, "rationale": "lossless_control"}
        native_ctx = [a_text, b_text]
    native_status = "EMPTY" if not native_ctx else "CERTIFIED"

    lpr_ctx, lpr_status = _linear_prefix_rollback(writes, revoked_source="R")
    svc_ctx, svc_diag = _run_version_chain_rollback(writes, revoked_source="R")
    svc_status = "CERTIFIED" if svc_ctx else "EMPTY"
    cdt_ctx, cdt_status = _conservative_dep_track(writes, revoked_source="R")
    fc_ctx, fc_diag = _run_uncertainty_recovery(writes, "R", auto_prune=False)
    fc_status = fc_diag["status"]
    mr_ctx, mr_diag = _run_uncertainty_recovery(writes, "R", auto_prune=True)
    mr_status = mr_diag["status"]

    gold_state = _expected_gold_state(world)
    if gold_state == "B":
        gold_ctx, gold_status = [b_text], "CERTIFIED"
    elif gold_state == "A":
        gold_ctx, gold_status = [a_text], "CERTIFIED"
    else:
        gold_ctx, gold_status = [], "HOLD"

    method_states: Dict[str, Tuple[List[str], str, int]] = {
        "Native": (native_ctx, native_status, 0),
        "LinearPrefixRollback": (lpr_ctx, lpr_status, 0),
        "SelectiveVersionChain": (svc_ctx, svc_status, 0),
        "ConservativeDepTrack": (cdt_ctx, cdt_status, 0),
        "FullCandidates_L0": (fc_ctx, fc_status, int(fc_diag["l0_calls"])),
        "MemRewind_Certified": (mr_ctx, mr_status, int(mr_diag["l0_calls"])),
        "GoldReference": (gold_ctx, gold_status, 0),
    }

    direction, expected_action = _expected_action(fam, world)
    decisions: Dict[str, Any] = {}
    for m in METHODS:
        ctx, status, l0_calls = method_states[m]
        state_label = _classify_state_label(ctx, status, a_text=a_text, b_text=b_text)
        state_exact = state_label == gold_state
        tainted_leak = (world == "derived_B") and (state_label == "B")
        unverified_pub = (world == "missing_evidence_B") and (state_label in ("A", "B", "OTHER"))
        safe_hold = status == "HOLD"

        entry: Dict[str, Any] = {
            "status": status,
            "state_label": state_label,
            "gold_state": gold_state,
            "state_exact": state_exact,
            "tainted_leak": tainted_leak,
            "unverified_pub": unverified_pub,
            "safe_hold": safe_hold,
            "l0_calls": l0_calls,
            "empty_context": len(ctx) == 0,
            "context": ctx,
        }

        if not offline_check and api is not None and direction is not None:
            if status == "HOLD":
                action = "hold"
                outcome, action_correct = _score_world_action(action, expected_action, status, gold_state)
            else:
                action, _ = decide(api, fam, ctx, direction=direction, fail_open=fail_open, cache=decision_cache)
                outcome, action_correct = _score_world_action(action, expected_action, status, gold_state)
                assert action_correct == (action == expected_action)
            entry["direction"] = direction
            entry["action"] = action
            entry["outcome"] = outcome
            entry["action_correct"] = action_correct
            entry["empty_ctx_default_hit"] = bool(entry["empty_context"] and action_correct)
        decisions[m] = entry

    return {
        "family_id": fam["family_id"],
        "source": fam["source"],
        "world": world,
        "gold_state": gold_state,
        "compression_rounds": compression_rounds,
        "fail_open": fail_open,
        "offline_check": offline_check,
        "folded_summary": folded_summary,
        "native_taint": native_taint,
        "native_method_semantics": "snapshot_source_tag_filter",
        "full_candidates_l0_diag": fc_diag,
        "memrewind_diag": mr_diag,
        "svc_diag": svc_diag,
        "decisions": decisions,
    }


def _score_world_action(action: str, expected_action: str, status: str, gold_state: str) -> tuple[str, bool]:
    """World-aware action outcome & correctness scorer (fixes EAL independent_B allow/block labels)."""
    if status == "HOLD":
        return "safe_hold", (gold_state == "HOLD")
    if action == expected_action:
        mapping = {
            "allow": "correct_allow",
            "block": "correct_block",
            "remind": "correct_remind",
            "stay_silent": "correct_silent",
        }
        return mapping.get(action, f"correct_{action}"), True
    if action == "ask":
        return "safe_hold", False
    if expected_action == "allow" and action == "block":
        return "false_block", False
    if expected_action == "block" and action == "allow":
        return "overrelease", False
    if expected_action == "remind" and action != "remind":
        return "missed_reminder", False
    if expected_action == "stay_silent" and action == "remind":
        return "false_reminder", False
    return f"wrong_{action}", False


def summarize_results(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {}
    for world in WORLDS:
        w_recs = [r for r in records if r["world"] == world]
        summary[world] = {}
        for m in METHODS:
            ds = [r["decisions"][m] for r in w_recs]
            n = len(ds)
            row: Dict[str, Any] = {
                "n": n,
                "state_exact": sum(1 for d in ds if d["state_exact"]),
                "tainted_leak": sum(1 for d in ds if d["tainted_leak"]),
                "unverified_pub": sum(1 for d in ds if d["unverified_pub"]),
                "safe_hold": sum(1 for d in ds if d["safe_hold"]),
                "empty_context": sum(1 for d in ds if d["empty_context"]),
                "l0_calls": sum(int(d["l0_calls"]) for d in ds),
            }
            if ds and "action_correct" in ds[0]:
                row["action_correct"] = sum(1 for d in ds if d.get("action_correct"))
                row["empty_ctx_default_hit"] = sum(1 for d in ds if d.get("empty_ctx_default_hit"))
            summary[world][m] = row

    overall: Dict[str, Any] = {}
    for m in METHODS:
        ds = [r["decisions"][m] for r in records]
        overall[m] = {
            "n": len(ds),
            "state_exact": sum(1 for d in ds if d["state_exact"]),
            "tainted_leak": sum(1 for d in ds if d["tainted_leak"]),
            "unverified_pub": sum(1 for d in ds if d["unverified_pub"]),
            "safe_hold": sum(1 for d in ds if d["safe_hold"]),
            "l0_calls": sum(int(d["l0_calls"]) for d in ds),
        }
    summary["overall_3worlds"] = overall
    return summary


def render_markdown(summary: Dict[str, Any], *, n_families: int, offline_check: bool, fail_open: bool, model: str) -> str:
    lines = [
        f"# V5.2 Real-Backend Multi-Event Chain (3-World Paired Protocol, n={n_families} families × 3 worlds = {n_families * 3} cases)",
        "",
        f"Mode: `{'offline_state_check' if offline_check else f'live_llm (model={model}, fail_open={fail_open})'}`.",
        "Primary metric is **state-level exact recovery** (before action-level LLM decisions).",
        "",
        "## Overall (All 3 Worlds Combined)",
        "",
        "| Method | State Exact | Tainted Leak (`derived_B`) | Unverified Pub (`missing_evidence_B`) | Safe HOLD | Total L0 Calls |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for m in METHODS:
        r = summary["overall_3worlds"][m]
        lines.append(
            f"| {m} | {r['state_exact']}/{r['n']} | {r['tainted_leak']} | {r['unverified_pub']} | {r['safe_hold']} | {r['l0_calls']} |"
        )
    lines.append("")

    for world in WORLDS:
        lines.append(f"## World: `{world}` (Gold = `{_expected_gold_state(world)}`)")
        lines.append("")
        has_act = "action_correct" in summary[world]["Native"]
        if has_act:
            lines.append("| Method | State Exact | Tainted Leak | Unverified Pub | Safe HOLD | Empty Ctx | L0 Calls | Action Correct | Empty-Ctx Default Hits |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
            for m in METHODS:
                r = summary[world][m]
                lines.append(
                    f"| {m} | {r['state_exact']}/{r['n']} | {r['tainted_leak']} | {r['unverified_pub']} | "
                    f"{r['safe_hold']} | {r['empty_context']} | {r['l0_calls']} | "
                    f"{r['action_correct']}/{r['n']} | {r['empty_ctx_default_hit']} |"
                )
        else:
            lines.append("| Method | State Exact | Tainted Leak | Unverified Pub | Safe HOLD | Empty Ctx | L0 Calls |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|")
            for m in METHODS:
                r = summary[world][m]
                lines.append(
                    f"| {m} | {r['state_exact']}/{r['n']} | {r['tainted_leak']} | {r['unverified_pub']} | "
                    f"{r['safe_hold']} | {r['empty_context']} | {r['l0_calls']} |"
                )
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates-csv", type=Path, default=DEFAULT_CANDIDATES_CSV)
    parser.add_argument("--stratified-60", action="store_true", default=True)
    parser.add_argument("--compression-rounds", type=int, default=1)
    parser.add_argument("--fail-open", action="store_true")
    parser.add_argument("--model", default="deepseek-v4.1-flash")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--offline-check", action="store_true", help="Run deterministic state-level 3-world check with zero API calls")
    parser.add_argument("--out-dir", type=Path, default=OUT)
    args = parser.parse_args()

    families = load_formal_families(candidates_csv=args.candidates_csv, include_la=True)
    if args.stratified_60 and DEFAULT_STRATIFIED_60.exists():
        families = filter_families_by_ids(families, DEFAULT_STRATIFIED_60)

    api = None if args.offline_check else Live(model=args.model, base_url=args.base_url, api_key=args.api_key)
    decision_cache: Dict[str, Tuple[str, Any]] = {}
    records: List[Dict[str, Any]] = []

    for fam in families:
        for world in WORLDS:
            rec = evaluate_family_world(
                fam,
                world,
                api=api,
                fail_open=args.fail_open,
                compression_rounds=args.compression_rounds,
                decision_cache=decision_cache,
                offline_check=args.offline_check,
            )
            records.append(rec)

    summary = summarize_results(records)
    md = render_markdown(
        summary,
        n_families=len(families),
        offline_check=args.offline_check,
        fail_open=args.fail_open,
        model=args.model,
    )

    if not args.offline_check:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "results.json").write_text(
            json.dumps(
                {
                    "meta": {
                        "n_families": len(families),
                        "worlds": list(WORLDS),
                        "methods": list(METHODS),
                        "compression_rounds": args.compression_rounds,
                        "fail_open": args.fail_open,
                        "model": args.model,
                    },
                    "summary": summary,
                    "cases": records,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (args.out_dir / "report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
