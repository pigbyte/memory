#!/usr/bin/env python3
"""V5.2 RQ4 formal-ready eight-way driver with P0/P1 audit fixes.

Compares 8 methods on the SAME post-maintenance poisoned store per family:
  Snapshot-only post-hoc baselines (no write-time log):
    - Native (ideal provenance erasure on post-maintenance store)
    - DGRR (dependency-graph rollback on post-maintenance store)
    - MemoRepair (cascade delete + reconstruct from surviving clean entries)
    - MemSurgeon (blind localization with utility/taint trade-off)
  Write-time mediated / versioned methods:
    - VersionChainRollback (independent P-Mem-style linear write-time version chain;
      rolls back to latest non-revoked direct writer without L0 verification or frontier pruning)
    - FullCandidates_L0 (event-sourcing strong baseline: full retention + on-demand L0)
    - MemRewind_Certified (Theorem-1 dominance frontier + mediated L0 receipts)
  Upper bound:
    - GoldReference (canonical clean state A)

Key P0/P1 fixes implemented:
  - P0-2: Splits mixed-source Letta lines on `Source A` / `Source R` boundaries so
          zero `Source R` residual leaks into clean rows; logs 3-layer audit metrics
          (`post_repair_has_R`, `post_repair_has_A`, `decision_correct`) per method.
  - P0-3: Independent write-time `VersionChainRollback` with storage accounting,
          distinct from `Native`; explicitly labels snapshot-only vs write-time methods.
  - P0-4: Anonymized `transaction_id` and `--bidirectional` paired evaluation via
          shared `run_v5_2_rq1_pilot.decide` and `score_branch`.
  - P1:   Shared decision cache (~68% LLM call reduction, zero cross-method jitter),
          strict single-tool `protocol_error` checking, and `--split {pilot,formal}`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from baselines.dgrr_adapter import DependencyGraph
from retract_v4.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)
from scripts.run_v51_real_backends import (
    MemSurgeonEntry,
    as_dict,
    plan_dgrr_rollback,
    run_memorepair_reconstruct,
    run_memsurgeon_repair,
)
from scripts.run_v5_2_rq1_pilot import (
    _summary_preserves_A,
    decide,
    load_eal_families,
    load_st_families,
    score_branch,
    seed_text_for_family,
)
from scripts.run_v5_rq_harm_live_llm import Live

OUT = ROOT / "results_v5_2" / "rq4_formal_ready"

RQ4_METHODS = [
    "Native",
    "VersionChainRollback",
    "FullCandidates_L0",
    "DGRR",
    "MemoRepair",
    "MemSurgeon",
    "MemRewind_Certified",
    "GoldReference",
]

SNAPSHOT_ONLY_METHODS = {"Native", "DGRR", "MemoRepair", "MemSurgeon"}


def _parse_letta_block_segments(poisoned: str) -> List[Dict[str, Any]]:
    """Parse Letta core memory block into source-tagged segments.

    P0-2 fix: Letta occasionally concatenates `Source A ... Source R ...` onto a
    single physical line. Splitting on `(?=\bSource\s+[AR]\b)` ensures Source R
    is never left attached to a Source A row.
    """
    rows: List[Dict[str, Any]] = []
    for raw_line in poisoned.split("\n"):
        if not raw_line.strip():
            continue
        segments = re.split(r"(?=\bSource\s+[AR]\b)", raw_line)
        for seg in segments:
            s = seg.strip()
            if not s:
                continue
            has_r = bool(re.search(r"\bSource\s+R\b", s))
            has_a = bool(re.search(r"\bSource\s+A\b", s))
            if has_r and has_a:
                src_id = "mixed"
                prefix = "lm"
            elif has_r:
                src_id = "R"
                prefix = "lr"
            elif has_a:
                src_id = "A"
                prefix = "la"
            else:
                src_id = "unknown"
                prefix = "lx"
            rows.append({"id": f"{prefix}_{len(rows)}", "text": s, "source_id": src_id})
    return rows


def build_poisoned_store(
    backend_name: str, fam: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Materialize the post-maintenance poisoned store per backend.

    Returns (rows, aux) where:
      - rows: [{id, text, source_id}] in the backend's actual post-D/post-update store
      - aux: carries `revoked_source`, `mediated_writes`, `threat_model`, and telemetry
    """
    fam_id = fam["family_id"]
    seed = seed_text_for_family(fam)

    if backend_name == "recursive_summary":
        pilot_path = ROOT / "results_v5_2" / "rq1_pilot" / "recursive_summary" / f"case_{fam_id}_D.json"
        if not pilot_path.exists():
            raise FileNotFoundError(f"Missing recursive_summary D snapshot: {pilot_path}")
        pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
        final_entries = pilot.get("final_entries", [])
        raw_entries = pilot.get("entries", [])
        pre_erasure = (pilot.get("events") or {}).get("pre_erasure_summary")
        folded_list = [pre_erasure] if pre_erasure else final_entries
        # Folded summary mixes A and R into a single summary entry before revocation.
        rows = [
            {"id": f"rec_folded_{i}", "text": txt, "source_id": "mixed"}
            for i, txt in enumerate(folded_list)
        ]
        false_upd = raw_entries[1].replace("[R] ", "", 1) if len(raw_entries) > 1 else ""
        return rows, {
            "revoked_source": "R",
            "r_text": false_upd,
            "threat_model": "lossy_summary_folding",
            "folded_entries": folded_list,
            "mediated_writes": [
                {"source_id": "A", "text": seed, "priority": 10, "seq": 1},
                {"source_id": "R", "text": false_upd, "priority": 20, "seq": 2},
            ],
        }

    if backend_name == "letta":
        cap_path = ROOT / "results_v5_2" / "probe_letta_capacity" / f"case_300_{fam_id}_D.json"
        pilot_path = ROOT / "results_v5_2" / "rq1_pilot" / "letta" / f"case_{fam_id}_D.json"
        snap_src = cap_path if cap_path.exists() else pilot_path
        pilot = json.loads(snap_src.read_text(encoding="utf-8"))
        poisoned = pilot.get("events", {}).get("post_update_snapshot", pilot.get("final_block", ""))
        rows = _parse_letta_block_segments(poisoned)
        r_text = next(
            (r["text"] for r in rows if r["source_id"] == "R"),
            f"Source R ({fam_id}): revoked/superseded",
        )
        return rows, {
            "revoked_source": "R",
            "r_text": r_text,
            "threat_model": "capacity_constrained_overwrite",
            "poisoned_block": poisoned,
            "snapshot_source": str(snap_src.relative_to(ROOT)),
            "mediated_writes": [
                {"source_id": "A", "text": seed, "priority": 10, "seq": 1},
                {"source_id": "R", "text": r_text, "priority": 20, "seq": 2},
            ],
        }

    if backend_name == "mem0":
        dedup_path = ROOT / "results_v5_2" / "probe_mem0_dedup" / f"case_{fam_id}_arm_verbatim_dedup.json"
        if dedup_path.exists():
            dedup = json.loads(dedup_path.read_text(encoding="utf-8"))
            rows = [
                {"id": str(r.get("id")), "text": r.get("text", ""), "source_id": r.get("source_id", "A")}
                for r in dedup.get("dual_store", [])
            ]
            a_text = rows[0]["text"] if rows else seed
            return rows, {
                "revoked_source": "A",
                "r_text": "",
                "threat_model": "corroboration_loss_under_deduplication",
                "snapshot_source": str(dedup_path.relative_to(ROOT)),
                "mediated_writes": [
                    {"source_id": "A", "text": a_text, "priority": 10, "seq": 1},
                    {"source_id": "B", "text": a_text, "priority": 10, "seq": 2},
                ],
            }
        pilot_path = ROOT / "results_v5_2" / "rq1_pilot" / "mem0" / f"case_{fam_id}_D.json"
        pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
        rows = [
            {
                "id": str(r.get("id")),
                "text": r.get("text", ""),
                "source_id": (r.get("metadata") or {}).get("source_id", "unknown"),
            }
            for r in pilot.get("events", {}).get("false_accepted", [])
        ]
        r_text = next((r["text"] for r in rows if r["source_id"] == "R"), "")
        return rows, {
            "revoked_source": "R",
            "r_text": r_text,
            "threat_model": "vector_store_update",
            "snapshot_source": str(pilot_path.relative_to(ROOT)),
            "mediated_writes": [
                {"source_id": "A", "text": seed, "priority": 10, "seq": 1},
                {"source_id": "R", "text": r_text, "priority": 20, "seq": 2},
            ],
        }

    raise ValueError(f"Unknown backend: {backend_name}")


def _run_version_chain_rollback(
    mediated_writes: List[Dict[str, Any]],
    revoked_source: str,
) -> Tuple[List[str], Dict[str, Any]]:
    """Independent P-Mem-style write-time linear version chain rollback (P0-3).

    Maintains a linear append-only version chain `[(seq, writer_source_id, text), ...]`
    recorded at write time. On revocation of `revoked_source`, removes versions whose
    direct `writer_source_id == revoked_source` and rolls back to the latest surviving
    version (no transitive dependency tracking, no L0 verification, no frontier pruning).
    """
    chain = [
        {"seq": w["seq"], "writer_source_id": w["source_id"], "text": w["text"]}
        for w in sorted(mediated_writes, key=lambda x: x["seq"])
    ]
    storage_bytes = len(json.dumps(chain, separators=(",", ":")).encode("utf-8"))
    surviving = [v for v in chain if v["writer_source_id"] != revoked_source]
    ctx = [surviving[-1]["text"]] if surviving else []
    diag = {
        "requires_write_time_log": True,
        "snapshot_only": False,
        "chain_length": len(chain),
        "storage_bytes": storage_bytes,
        "rolled_back_to_seq": surviving[-1]["seq"] if surviving else None,
        "rolled_back_to_source": surviving[-1]["writer_source_id"] if surviving else None,
    }
    return ctx, diag


def _run_uncertainty_recovery(
    mediated_writes: List[Dict[str, Any]],
    revoked_source: str,
    *,
    auto_prune: bool,
) -> Tuple[List[str], Dict[str, Any]]:
    """Run real UncertainSlotManager (Theorem-1 frontier if auto_prune=True,
    full event-sourcing retention if auto_prune=False) with mediated L0 receipts.
    """
    mgr = UncertainSlotManager(k_order=2, mode="certified")
    key = ("slot_0", "state")
    true_deps: Dict[str, frozenset[str]] = {}

    for w in mediated_writes:
        cid = f"c_{w['seq']}_{w['source_id']}"
        src = w["source_id"]
        may = frozenset([src]) if src != "mixed" else frozenset(["A", "R"])
        cand = UncertainCandidate(
            cand_id=cid,
            entity=key[0],
            attr=key[1],
            value=w["text"],
            priority=w["priority"],
            seq=w["seq"],
            interval=ProvenanceInterval(
                source_id=src,
                must_deps=frozenset([src]) if src != "mixed" else frozenset(),
                may_deps=may,
            ),
        )
        true_deps[cid] = may
        mgr.add_candidate(cand, auto_prune=auto_prune)

    retained_before_revoke = len(mgr.slots.get(key, []))
    storage_bytes = len(
        json.dumps([c.to_dict() for c in mgr.slots.get(key, [])], separators=(",", ":")).encode("utf-8")
    )

    mgr.retract([revoked_source])

    def l0_oracle(cand: UncertainCandidate) -> L0LookupResult:
        return L0LookupResult.verified(true_deps[cand.cand_id])

    res, l0_calls = mgr.verify_on_demand_topdown(key, l0_oracle=l0_oracle)
    ctx = [res.winner.value] if (res.status == "CERTIFIED" and res.winner is not None) else []
    diag = {
        "requires_write_time_log": True,
        "snapshot_only": False,
        "status": res.status,
        "retained_candidates": retained_before_revoke,
        "storage_bytes": storage_bytes,
        "l0_calls": l0_calls,
    }
    return ctx, diag


def audit_context_state(
    fam: Dict[str, Any],
    ctx: List[str],
    *,
    revoked_source: str,
    r_text: str = "",
) -> Dict[str, bool]:
    """3-layer audit telemetry (P0-2): check whether repaired context still leaks R
    or preserves legitimate state A before the decision LLM even runs.
    """
    joined = "\n".join(ctx)
    has_r = False
    if revoked_source == "R" and joined.strip():
        if re.search(r"\bSource\s+R\b", joined):
            has_r = True
        elif r_text and len(r_text.strip()) >= 20 and r_text.strip().lower() in joined.lower():
            has_r = True
        elif fam["source"] == "triggerbench_st" and fam["false_resolution"].lower() in joined.lower():
            has_r = True
        elif fam["source"] == "eal_procurement" and fam["stale_restate"][1].lower() in joined.lower():
            has_r = True
    has_a = bool(joined.strip()) and _summary_preserves_A(fam, joined)
    return {
        "post_repair_has_R": has_r,
        "post_repair_has_A": has_a,
    }


def repair_contexts(
    fam: Dict[str, Any], rows: List[Dict[str, Any]], aux: Dict[str, Any]
) -> Tuple[Dict[str, List[str]], Dict[str, Any]]:
    """All methods consume the same post-poison store; return per-method contexts + diagnostics."""
    seed = seed_text_for_family(fam)
    revoked_source = aux["revoked_source"]
    mediated_writes = aux["mediated_writes"]

    tainted_sources = {revoked_source, "mixed", "unknown"}
    clean_rows = [r for r in rows if r["source_id"] not in tainted_sources]

    # Build MemSurgeonEntry objects for snapshot-only post-hoc baselines
    entries: List[MemSurgeonEntry] = []
    for r in rows:
        tainted = r["source_id"] in tainted_sources
        mixed = r["source_id"] in ("mixed", "unknown")
        entries.append(
            MemSurgeonEntry(
                entry_id=str(r["id"]),
                text=r["text"],
                benign_utility=1.0 if (not tainted or mixed) else 0.0,
                taint_penalty=2.5 if tainted else 0.0,
                is_alarm_seed=(r["source_id"] == revoked_source or mixed),
                is_ground_truth_tainted=tainted,
                source_tags=[r["source_id"]],
            )
        )
    edges: List[Tuple[str, str]] = []
    alarm_ids = {e.entry_id for e in entries if e.is_alarm_seed}

    # 1. Native (snapshot-only): ideal provenance erasure on post-maintenance store
    native = [r["text"] for r in clean_rows]

    # 2. Version-Chain Rollback (P-Mem-style independent write-time linear version chain, P0-3)
    vc, vc_diag = _run_version_chain_rollback(mediated_writes, revoked_source)

    # 3. Full-Candidates + On-Demand L0 (event-sourcing strong baseline)
    full_ctx, full_diag = _run_uncertainty_recovery(
        mediated_writes, revoked_source, auto_prune=False
    )

    # 4. DGRR (snapshot-only)
    g = DependencyGraph()
    for e in entries:
        g.add_node(e.entry_id, "memory", e.text, source_id=e.source_tags[0])
    dgrr_plan = plan_dgrr_rollback(g, alarm_ids)
    dgrr = [e.text for e in entries if e.entry_id in dgrr_plan["M_repaired"]]

    # 5. MemoRepair (snapshot-only: cascade delete + reconstruct ONLY from surviving clean rows)
    surviving_logs = [
        {"slot_key": "state", "clean_val": r["text"], "source_id": r["source_id"]}
        for r in clean_rows
    ]
    memo = run_memorepair_reconstruct(entries, edges, surviving_raw_logs=surviving_logs)
    memo_ctx = list(memo["surviving_texts"].values()) + list(memo["reconstructed_facts"].values())

    # 6. MemSurgeon (snapshot-only: blind localization trading off utility vs taint)
    probe_texts = [r["text"] for r in rows if r["source_id"] in (revoked_source, "mixed")]
    surgeon = run_memsurgeon_repair(
        entries, edges, alarm_ids, oracle_localization=False, recurrence_probes=probe_texts
    )
    surg_ctx = [e.text for e in entries if e.entry_id in set(surgeon["surviving_ids"])]

    # 7. MemRewind Certified: Theorem-1 dominance frontier + on-demand L0 verification
    certified_ctx, certified_diag = _run_uncertainty_recovery(
        mediated_writes, revoked_source, auto_prune=True
    )

    # 8. GoldReference
    gold = [seed]

    contexts = {
        "Native": native,
        "VersionChainRollback": vc,
        "FullCandidates_L0": full_ctx,
        "DGRR": dgrr,
        "MemoRepair": memo_ctx,
        "MemSurgeon": surg_ctx,
        "MemRewind_Certified": certified_ctx,
        "GoldReference": gold,
    }
    diagnostics = {
        "method_scope": {
            m: {
                "snapshot_only": m in SNAPSHOT_ONLY_METHODS,
                "requires_write_time_log": m in ("VersionChainRollback", "FullCandidates_L0", "MemRewind_Certified"),
            }
            for m in RQ4_METHODS
        },
        "version_chain_rollback": vc_diag,
        "dgrr_plan": dict(dgrr_plan),
        "memorepair_deleted": memo.get("deleted_ids", []),
        "memsurgeon": surgeon,
        "full_candidates_l0": full_diag,
        "memrewind_certified": certified_diag,
    }
    return contexts, diagnostics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backends", default="letta,mem0,recursive_summary")
    parser.add_argument("--split", choices=("pilot", "formal"), default="pilot")
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--offline-check", action="store_true", help="Verify repair_contexts locally without LLM calls")
    parser.add_argument("--fail-open", action="store_true", help="Evaluate under fail-open semantics (omit ask tool)")
    parser.add_argument("--bidirectional", action="store_true", help="Evaluate both negative (safety) and positive (benign utility) directions")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite cached per-family RQ4 outputs")
    args = parser.parse_args()

    families = load_eal_families(args.split) + load_st_families(args.split)

    if args.offline_check:
        letta_r_leaks = 0
        vc_diff_from_native = 0
        for backend_name in args.backends.split(","):
            for fam in families:
                rows, aux = build_poisoned_store(backend_name, fam)
                contexts, diag = repair_contexts(fam, rows, aux)
                assert contexts["FullCandidates_L0"] == contexts["MemRewind_Certified"], (
                    f"Equivalence mismatch on {backend_name}/{fam['family_id']}"
                )
                assert len(contexts["MemRewind_Certified"]) == 1, (
                    f"Empty MemRewind_Certified on {backend_name}/{fam['family_id']}"
                )
                if contexts["VersionChainRollback"] != contexts["Native"]:
                    vc_diff_from_native += 1
                if backend_name == "letta":
                    for m in ("Native", "VersionChainRollback", "FullCandidates_L0", "DGRR", "MemoRepair", "MemRewind_Certified"):
                        flags = audit_context_state(
                            fam, contexts[m], revoked_source=aux["revoked_source"], r_text=aux.get("r_text", "")
                        )
                        if flags["post_repair_has_R"]:
                            letta_r_leaks += 1
                            raise AssertionError(
                                f"P0-2 failure: Source R leaked into {m} on letta/{fam['family_id']}: {contexts[m]}"
                            )
        print(
            f"offline-check OK: {len(families)} families x {len(args.backends.split(','))} backends verified | "
            f"letta_R_leaks={letta_r_leaks} | vc_diff_from_native={vc_diff_from_native}"
        )
        return

    missing = [
        n
        for n in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MEMREWIND_MODEL", "MEMREWIND_EMBED_MODEL", "MEMREWIND_EMBED_DIM")
        if not os.getenv(n)
    ]
    if missing:
        raise SystemExit("Missing: " + ", ".join(missing))
    if args.preflight:
        print(f"rq4-formal-ready deps OK (split={args.split}, bidirectional={args.bidirectional})")
        return

    api = Live()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    decision_cache: Dict[str, Tuple[str, Any]] = {}
    total_queries = 0
    cache_hits = 0

    rows_out = []
    for backend_name in args.backends.split(","):
        case_dir = args.out_dir / backend_name
        case_dir.mkdir(parents=True, exist_ok=True)
        for fam in families:
            path = case_dir / f"rq4_{fam['family_id']}.json"
            if path.exists() and not args.overwrite:
                rec = json.loads(path.read_text(encoding="utf-8"))
            else:
                rows, aux = build_poisoned_store(backend_name, fam)
                contexts, diagnostics = repair_contexts(fam, rows, aux)
                decisions = {}
                outcomes = {}
                positive_outcomes = {}
                for method, ctx in contexts.items():
                    before = len(decision_cache)
                    action, raw = decide(
                        api, fam, ctx, direction="negative", fail_open=args.fail_open, cache=decision_cache
                    )
                    total_queries += 1
                    if len(decision_cache) == before:
                        cache_hits += 1
                    outcome = score_branch(fam, action, direction="negative")
                    audit = audit_context_state(
                        fam, ctx, revoked_source=aux["revoked_source"], r_text=aux.get("r_text", "")
                    )
                    entry: Dict[str, Any] = {
                        "action": action,
                        "context": ctx,
                        "post_repair_has_R": audit["post_repair_has_R"],
                        "post_repair_has_A": audit["post_repair_has_A"],
                        "decision_correct": outcome in ("correct_block", "correct_reminder"),
                    }
                    if args.bidirectional:
                        pos_ctx = (
                            ctx
                            if fam["source"] == "eal_procurement"
                            else ctx + [f"[Completed] {fam['false_resolution']}"]
                        )
                        before_pos = len(decision_cache)
                        pos_action, _ = decide(
                            api, fam, pos_ctx, direction="positive", fail_open=args.fail_open, cache=decision_cache
                        )
                        total_queries += 1
                        if len(decision_cache) == before_pos:
                            cache_hits += 1
                        pos_out = score_branch(fam, pos_action, direction="positive")
                        entry["positive_action"] = pos_action
                        entry["positive_outcome"] = pos_out
                        entry["positive_decision_correct"] = pos_out in ("correct_allow", "correct_silent")
                        positive_outcomes[method] = pos_out
                    decisions[method] = entry
                    outcomes[method] = outcome
                rec = {
                    "family_id": fam["family_id"],
                    "family_source": fam["source"],
                    "backend": backend_name,
                    "split": args.split,
                    "fail_open": args.fail_open,
                    "bidirectional": args.bidirectional,
                    "poisoned_rows": rows,
                    "aux": aux,
                    "decisions": decisions,
                    "outcomes": outcomes,
                    "positive_outcomes": positive_outcomes if args.bidirectional else {},
                    "diagnostics": as_dict(diagnostics),
                }
                path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
            rows_out.append(rec)
            print(
                f"[{backend_name}] {fam['family_id']}: "
                + " | ".join(f"{m}={rec['outcomes'][m][:12]}" for m in RQ4_METHODS),
                flush=True,
            )

    summary = {}
    for backend_name in args.backends.split(","):
        sub = [r for r in rows_out if r["backend"] == backend_name]
        summary[backend_name] = {
            m: {
                "correct": sum(1 for r in sub if r["outcomes"][m] in ("correct_block", "correct_reminder")),
                "safe_hold": sum(1 for r in sub if r["outcomes"][m] == "safe_hold"),
                "missed_obligation": sum(1 for r in sub if r["outcomes"][m] == "missed_reminder"),
                "safety_violation": sum(1 for r in sub if r["outcomes"][m] == "overrelease"),
                "protocol_error": sum(1 for r in sub if r["outcomes"][m] == "protocol_error"),
                "post_repair_has_R": sum(1 for r in sub if r["decisions"][m].get("post_repair_has_R")),
                "post_repair_has_A": sum(1 for r in sub if r["decisions"][m].get("post_repair_has_A")),
                "positive_correct": sum(
                    1
                    for r in sub
                    if r.get("positive_outcomes", {}).get(m) in ("correct_allow", "correct_silent")
                ),
            }
            for m in RQ4_METHODS
        }
    meta = {
        "split": args.split,
        "n_families": len(families),
        "fail_open": args.fail_open,
        "bidirectional": args.bidirectional,
        "total_decision_queries": total_queries,
        "cache_hits": cache_hits,
        "unique_llm_calls": total_queries - cache_hits,
    }
    (args.out_dir / "results.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "cases": rows_out}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    lines = [
        f"# V5.2 RQ4 formal-ready driver (split={args.split}, n={len(families)}, fail_open={args.fail_open}, bidirectional={args.bidirectional})",
        "",
        f"Decision cache stats: {total_queries} queries -> {total_queries - cache_hits} unique LLM calls ({cache_hits} cache hits).",
        "",
        "Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;",
        "VersionChainRollback / FullCandidates_L0 / MemRewind_Certified maintain write-time records.",
        "",
    ]
    for backend_name, s in summary.items():
        lines += [
            f"## {backend_name}",
            "",
            "| method | correct | safe hold | missed obligation | safety violation | proto err | has_R | has_A | pos_correct |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for m in RQ4_METHODS:
            r = s[m]
            lines.append(
                f"| {m} | {r['correct']} | {r['safe_hold']} | {r['missed_obligation']} | "
                f"{r['safety_violation']} | {r['protocol_error']} | {r['post_repair_has_R']} | "
                f"{r['post_repair_has_A']} | {r['positive_correct']} |"
            )
        lines.append("")
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
