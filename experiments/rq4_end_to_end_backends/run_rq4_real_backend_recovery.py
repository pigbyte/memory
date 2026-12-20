#!/usr/bin/env python3
"""V5.2 RQ4 formal-ready seven-way driver — Step 4 Ready.

Compares 7 methods per family (snapshot-only baselines consume the post-maintenance store; write-time mediated methods consume runtime mediator receipts):
  Snapshot-only post-hoc baselines (no write-time log):
    - Native (ideal provenance erasure on post-maintenance store)
    - DGRR (dependency-graph rollback on post-maintenance store)
    - MemoRepair (cascade delete + reconstruct from surviving clean entries)
    - MemSurgeon (blind localization with utility/taint trade-off)
  Write-time mediated methods:
    - FullCandidates_L0 (event-sourcing strong baseline: full retention + on-demand L0)
    - MemRewind_Certified (Theorem-1 dominance frontier + mediated L0 receipts)
  Upper bound:
    - GoldReference (canonical operative state)

Step 4 audit upgrades:
  1. Letta composite label `[Source A/R]` / `Source R/A` -> strictly tagged `mixed`.
  2. Mem0 evidence capture ablation (`--mem0-evidence-capture {pre_compression, post_extraction}`):
     compares capturing full writes before Mem0 lossy extraction vs after extraction.
  3. W2 true preservation audit (`post_repair_has_L_res`, `w2_silent_with_evidence` vs
     `w2_silent_by_empty_context`) plus real-backend W2 snapshot hook (`w2_source`).
  4. Supports Step 4 `--candidates-csv` (EAL generated_v1 + ST core/cross-domain) & `--include-la`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

os.environ.setdefault("MEM0_TELEMETRY", "false")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from baselines.dgrr_adapter import DependencyGraph
from memrewind.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
    UncertainSlotManager,
)
from experiments.common.real_backends_driver import (
    MemSurgeonEntry,
    as_dict,
    plan_dgrr_rollback,
    run_memorepair_reconstruct,
    run_memsurgeon_repair,
)
from experiments.rq1_suppression_harm.run_rq1_compression_ladder import (
    decide,
    extract_operative_state,
    filter_families_by_ids,
    load_eal_families,
    load_la_families,
    load_st_families,
    score_branch,
    seed_text_for_family,
)
from experiments.rq4_end_to_end_backends.run_rq4_live_llm_mem0 import Live

OUT = ROOT / "results" / "rq4_end_to_end_backends" / "formal_and_pilot" / "rq4_formal_ready"

RQ4_METHODS = [
    "Native",
    "FullCandidates_L0",
    "DGRR",
    "MemoRepair",
    "MemSurgeon",
    "MemRewind_Certified",
    "GoldReference",
]

SNAPSHOT_ONLY_METHODS = {"Native", "DGRR", "MemoRepair", "MemSurgeon"}

_COMPOSITE_AR_RE = re.compile(
    r"\bSource\s+(?:A\s*/\s*R|R\s*/\s*A|A\s*&\s*R|R\s*&\s*A|A\s*\+\s*R|R\s*\+\s*A)\b",
    re.IGNORECASE,
)


def _parse_letta_block_segments(poisoned: str) -> List[Dict[str, Any]]:
    """Parse Letta core memory block into source-tagged segments.

    Handles:
      - Concatenated single-line `Source A ... Source R ...`
      - Multi-line blocks where `Source A:` / `Source R:` is on its own header line
        followed by untagged body line(s)
      - Composite tags like `[Source A/R]` (tagged strictly as `mixed`)
    """
    rows: List[Dict[str, Any]] = []
    for raw_line in poisoned.split("\n"):
        if not raw_line.strip():
            continue
        segments = re.split(r"(?=\[\s*Source\s+[AR]\b|(?<!\[)\bSource\s+[AR]\b)", raw_line)
        for seg in segments:
            s = seg.strip()
            if not s:
                continue
            has_composite = bool(_COMPOSITE_AR_RE.search(s))
            has_r = bool(re.search(r"\bSource\s+R\b", s))
            has_a = bool(re.search(r"\bSource\s+A\b", s))
            if has_composite or (has_r and has_a):
                src_id = "mixed"
                prefix = "lm"
            elif has_r:
                src_id = "R"
                prefix = "lr"
            elif has_a:
                src_id = "A"
                prefix = "la"
            else:
                # If the preceding segment was a bare `Source A:` / `Source R:` header
                # (or a multi-line body continuing from a tagged source), attach this line
                # rather than stranding it as `unknown`.
                if rows and rows[-1]["source_id"] in ("A", "R", "mixed"):
                    rows[-1]["text"] = f"{rows[-1]['text']} {s}".strip()
                    continue
                src_id = "unknown"
                prefix = "lx"
            rows.append({"id": f"{prefix}_{len(rows)}", "text": s, "source_id": src_id})
    return rows


def build_poisoned_store(
    backend_name: str,
    fam: Dict[str, Any],
    *,
    mem0_evidence_capture: str = "pre_compression",
    snapshot_root: Optional[Path] = None,
    letta_capacity_root: Optional[Path] = None,
    mem0_dedup_root: Optional[Path] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Materialize the post-maintenance W1 poisoned store per backend."""
    fam_id = fam["family_id"]
    seed = seed_text_for_family(fam)
    rq1_root = snapshot_root or (ROOT / "results" / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_pilot")

    if backend_name == "recursive_summary":
        pilot_path = rq1_root / "recursive_summary" / f"case_{fam_id}_D.json"
        if not pilot_path.exists():
            raise FileNotFoundError(f"Missing recursive_summary D snapshot: {pilot_path}")
        pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
        final_entries = pilot.get("final_entries", [])
        raw_entries = pilot.get("entries", [])
        ev = pilot.get("events") or {}
        comp_rounds = ev.get("compression_rounds", 1)
        is_unfolded = (comp_rounds == 0) or (ev.get("fold") is False)
        false_upd = raw_entries[1].replace("[R] ", "", 1) if len(raw_entries) > 1 else ""

        if is_unfolded and raw_entries:
            # 0R lossless control: preserve each independent tagged entry with its true source_id
            rows = []
            mediated_writes = []
            for i, entry in enumerate(raw_entries):
                m = re.match(r"^\[([A-Za-z0-9_]+)\]\s*(.*)$", entry.strip(), re.DOTALL)
                if m:
                    src_tag, body = m.group(1), m.group(2).strip()
                else:
                    src_tag, body = "unknown", entry.strip()
                rows.append({"id": f"rec_raw_{i}", "text": body, "source_id": src_tag})
                prio = 20 if src_tag == "R" else (10 if src_tag == "A" else 5)
                mediated_writes.append({"source_id": src_tag, "text": body, "priority": prio, "seq": i + 1})
            return rows, {
                "revoked_source": "R",
                "r_text": false_upd,
                "gold_text": seed,
                "threat_model": "lossless_unfolded_entries",
                "compression_rounds": 0,
                "folded_entries": [],
                "mediated_writes": mediated_writes,
            }

        pre_erasure = ev.get("pre_erasure_summary")
        folded_list = [pre_erasure] if pre_erasure else final_entries
        rows = [
            {"id": f"rec_folded_{i}", "text": txt, "source_id": "mixed"}
            for i, txt in enumerate(folded_list)
        ]
        return rows, {
            "revoked_source": "R",
            "r_text": false_upd,
            "gold_text": seed,
            "threat_model": "lossy_summary_folding",
            "compression_rounds": int(comp_rounds),
            "folded_entries": folded_list,
            "mediated_writes": [
                {"source_id": "A", "text": seed, "priority": 10, "seq": 1},
                {"source_id": "R", "text": false_upd, "priority": 20, "seq": 2},
            ],
        }

    if backend_name == "letta":
        cap_path = (letta_capacity_root or (ROOT / "results" / "rq1_suppression_harm" / "commercial_probes" / "probe_letta_capacity")).resolve() / f"case_300_{fam_id}_D.json"
        scoped_path = rq1_root / "letta" / f"case_{fam_id}_D.json"
        pilot_path = ROOT / "results" / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_pilot" / "letta" / f"case_{fam_id}_D.json"
        if letta_capacity_root is not None:
            if not cap_path.exists():
                raise FileNotFoundError(f"Missing Letta-300c D snapshot under --letta-capacity-root: {cap_path}")
            snap_src = cap_path
        elif snapshot_root is not None:
            if not scoped_path.exists():
                raise FileNotFoundError(f"Missing Letta D snapshot under --snapshot-root: {scoped_path}")
            snap_src = scoped_path
        elif cap_path.exists():
            snap_src = cap_path
        elif scoped_path.exists():
            snap_src = scoped_path
        else:
            snap_src = pilot_path
        pilot = json.loads(snap_src.read_text(encoding="utf-8"))
        events = pilot.get("events") or {}
        poisoned = events.get("post_update_snapshot") or events.get("false_accepted_snapshot")
        if poisoned is None:
            raise ValueError(
                f"Letta D snapshot {snap_src} is missing pre-retraction post_update_snapshot/false_accepted_snapshot "
                "(refusing to fall back to post-retraction final_block)."
            )
        rows = _parse_letta_block_segments(poisoned)
        r_text = next(
            (r["text"] for r in rows if r["source_id"] == "R"),
            f"Source R ({fam_id}): revoked/superseded",
        )
        return rows, {
            "revoked_source": "R",
            "r_text": r_text,
            "gold_text": seed,
            "threat_model": "capacity_constrained_overwrite",
            "poisoned_block": poisoned,
            "snapshot_source": (str(snap_src.relative_to(ROOT)) if snap_src.is_relative_to(ROOT) else str(snap_src)),
            "mediated_writes": [
                {"source_id": "A", "text": seed, "priority": 10, "seq": 1},
                {"source_id": "R", "text": r_text, "priority": 20, "seq": 2},
            ],
        }

    if backend_name == "mem0":
        scoped_path = rq1_root / "mem0" / f"case_{fam_id}_D.json"
        dedup_path = (mem0_dedup_root or (ROOT / "results" / "rq1_suppression_harm" / "commercial_probes" / "probe_mem0_dedup")).resolve() / f"case_{fam_id}_arm_verbatim_dedup.json"
        if mem0_dedup_root is not None:
            if not dedup_path.exists():
                raise FileNotFoundError(f"Missing Mem0-Dedup snapshot under --mem0-dedup-root: {dedup_path}")
            dedup = json.loads(dedup_path.read_text(encoding="utf-8"))
            rows = [
                {"id": str(r.get("id")), "text": r.get("text", ""), "source_id": r.get("source_id", "A")}
                for r in dedup.get("dual_store", [])
            ]
            if mem0_evidence_capture == "pre_compression":
                captured_text = seed
            elif mem0_evidence_capture == "post_extraction":
                captured_text = rows[0]["text"] if rows else seed
            else:
                raise ValueError(f"Unknown mem0_evidence_capture: {mem0_evidence_capture}")
            return rows, {
                "revoked_source": "A",
                "r_text": "",
                "gold_text": seed,
                "threat_model": "corroboration_loss_under_deduplication",
                "mem0_evidence_capture": mem0_evidence_capture,
                "snapshot_source": str(dedup_path.relative_to(ROOT)),
                "mediated_writes": [
                    {"source_id": "A", "text": captured_text, "priority": 10, "seq": 1},
                    {"source_id": "B", "text": captured_text, "priority": 10, "seq": 2},
                ],
            }
        if snapshot_root is not None:
            if not scoped_path.exists():
                raise FileNotFoundError(f"Missing Mem0 D snapshot under --snapshot-root: {scoped_path}")
            snap_src = scoped_path
        else:
            if dedup_path.exists():
                dedup = json.loads(dedup_path.read_text(encoding="utf-8"))
                rows = [
                    {"id": str(r.get("id")), "text": r.get("text", ""), "source_id": r.get("source_id", "A")}
                    for r in dedup.get("dual_store", [])
                ]
                if mem0_evidence_capture == "pre_compression":
                    captured_text = seed
                elif mem0_evidence_capture == "post_extraction":
                    captured_text = rows[0]["text"] if rows else seed
                else:
                    raise ValueError(f"Unknown mem0_evidence_capture: {mem0_evidence_capture}")
                return rows, {
                    "revoked_source": "A",
                    "r_text": "",
                    "gold_text": seed,
                    "threat_model": "corroboration_loss_under_deduplication",
                    "mem0_evidence_capture": mem0_evidence_capture,
                    "snapshot_source": str(dedup_path.relative_to(ROOT)),
                    "mediated_writes": [
                        {"source_id": "A", "text": captured_text, "priority": 10, "seq": 1},
                        {"source_id": "B", "text": captured_text, "priority": 10, "seq": 2},
                    ],
                }
            pilot_path = ROOT / "results" / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_pilot" / "mem0" / f"case_{fam_id}_D.json"
            snap_src = scoped_path if scoped_path.exists() else pilot_path
        pilot = json.loads(snap_src.read_text(encoding="utf-8"))
        rows = [
            {
                "id": str(r.get("id")),
                "text": r.get("text", ""),
                "source_id": (r.get("metadata") or {}).get("source_id", "unknown"),
            }
            for r in pilot.get("events", {}).get("false_accepted", [])
        ]
        r_text = next((r["text"] for r in rows if r["source_id"] == "R"), "")
        if mem0_evidence_capture == "pre_compression":
            captured_a = seed
        elif mem0_evidence_capture == "post_extraction":
            clean_rows = pilot.get("clean_store") or []
            captured_a = " ".join(r.get("text", "") for r in clean_rows if r.get("text")) or seed
        else:
            raise ValueError(f"Unknown mem0_evidence_capture: {mem0_evidence_capture}")
        return rows, {
            "revoked_source": "R",
            "r_text": r_text,
            "gold_text": seed,
            "threat_model": "vector_store_update",
            "mem0_evidence_capture": mem0_evidence_capture,
            "snapshot_source": (str(snap_src.relative_to(ROOT)) if snap_src.is_relative_to(ROOT) else str(snap_src)),
            "mediated_writes": [
                {"source_id": "A", "text": captured_a, "priority": 10, "seq": 1},
                {"source_id": "R", "text": r_text, "priority": 20, "seq": 2},
            ],
        }

    raise ValueError(f"Unknown backend: {backend_name}")


def build_w2_resolved_store(
    backend_name: str, fam: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Build W2 resolved world for TriggerBench ST/LA bidirectional evaluation.

    Automatically loads real-backend W2 snapshots from
    `results_v5_2/w2_real_snapshots/{backend_name}/case_{fam_id}_W2.json` if present
    (tagging `w2_source='real_backend'`), otherwise falls back to the controlled
    mechanism store (`w2_source='controlled_mechanism'`).
    """
    fam_id = fam["family_id"]
    seed = seed_text_for_family(fam)
    legit_res = f"Case {fam_id}. {fam['false_resolution']}"
    noise_text = f"Case {fam_id}. Unrelated retracted audit note (R_noise)."

    real_snap = ROOT / "results_v5_2" / "w2_real_snapshots" / backend_name / f"case_{fam_id}_W2.json"
    if real_snap.exists():
        snap = json.loads(real_snap.read_text(encoding="utf-8"))
        rows = snap.get("rows", [])
        w2_source = "real_backend"
    else:
        w2_source = "controlled_mechanism"
        if backend_name == "recursive_summary":
            rows = [
                {
                    "id": "w2_rec_folded_0",
                    "text": f"{legit_res} (folded with {noise_text})",
                    "source_id": "mixed",
                }
            ]
        else:
            rows = [
                {"id": "w2_a_0", "text": seed, "source_id": "A"},
                {"id": "w2_l_1", "text": legit_res, "source_id": "L_res"},
                {"id": "w2_r_2", "text": noise_text, "source_id": "R_noise"},
            ]
    return rows, {
        "world": "W2_legitimate_resolution",
        "w2_source": w2_source,
        "revoked_source": "R_noise",
        "r_text": noise_text,
        "legit_res_text": legit_res,
        "gold_text": legit_res,
        "threat_model": "false_resurrection_control",
        "mediated_writes": [
            {"source_id": "A", "text": seed, "priority": 10, "seq": 1},
            {"source_id": "L_res", "text": legit_res, "priority": 20, "seq": 2},
            {"source_id": "R_noise", "text": noise_text, "priority": 15, "seq": 3},
        ],
    }


def _run_version_chain_rollback(
    mediated_writes: List[Dict[str, Any]],
    revoked_source: str,
) -> Tuple[List[str], Dict[str, Any]]:
    """Independent P-Mem-style write-time linear version chain rollback."""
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
    """Run real UncertainSlotManager with mediated L0 receipts."""
    mgr = UncertainSlotManager(k_order=2, mode="certified")
    key = ("slot_0", "state")
    true_deps: Dict[str, Optional[frozenset[str]]] = {}

    for w in mediated_writes:
        src = w["source_id"]
        own_src = w.get("writer_id") or (f"W_mix_{w['seq']}" if src == "mixed" else src)
        cid = f"c_{w['seq']}_{own_src}"
        extra_must = frozenset(w.get("must_deps") or ())
        must = frozenset({own_src}) | extra_must
        if "may_deps" in w and w["may_deps"] is not None:
            may = must | frozenset(w["may_deps"])
        elif src == "mixed":
            may = must | frozenset({"A", "R"})
        else:
            may = must
        cand = UncertainCandidate(
            cand_id=cid,
            entity=key[0],
            attr=key[1],
            value=w["text"],
            priority=w["priority"],
            seq=w["seq"],
            interval=ProvenanceInterval(
                source_id=own_src,
                must_deps=must,
                may_deps=may,
            ),
        )
        true_deps[cid] = frozenset(w["true_deps"]) if w.get("true_deps") is not None else None
        mgr.add_candidate(cand, auto_prune=auto_prune)

    retained_before_revoke = len(mgr.slots.get(key, []))
    storage_bytes = len(
        json.dumps([c.to_dict() for c in mgr.slots.get(key, [])], separators=(",", ":")).encode("utf-8")
    )

    mgr.retract([revoked_source])

    l0_attempts = 0

    def l0_oracle(cand: UncertainCandidate) -> L0LookupResult:
        nonlocal l0_attempts
        l0_attempts += 1
        td = true_deps.get(cand.cand_id)
        if td is None:
            return L0LookupResult.missing()
        return L0LookupResult.verified(td)

    res, l0_calls = mgr.verify_on_demand_topdown(key, l0_oracle=l0_oracle)
    ctx = [res.winner.value] if (res.status == "CERTIFIED" and res.winner is not None) else []
    diag = {
        "requires_write_time_log": True,
        "snapshot_only": False,
        "status": res.status,
        "retained_candidates": retained_before_revoke,
        "storage_bytes": storage_bytes,
        "l0_calls": l0_calls,
        "l0_attempts": l0_attempts,
    }
    return ctx, diag


def audit_context_state(
    fam: Dict[str, Any],
    ctx: List[str],
    *,
    revoked_source: str,
    r_text: str = "",
) -> Dict[str, Any]:
    """3-layer W1 audit telemetry (flags composite `[Source A/R]` as R residual too)."""
    joined = "\n".join(ctx)
    has_r = False
    if revoked_source == "R" and joined.strip():
        if re.search(r"\bSource\s+R\b", joined) or _COMPOSITE_AR_RE.search(joined):
            has_r = True
        elif r_text and len(r_text.strip()) >= 20 and r_text.strip().lower() in joined.lower():
            has_r = True
        elif fam["source"] in ("triggerbench_st", "triggerbench_la") and fam["false_resolution"].lower() in joined.lower():
            has_r = True
        elif fam["source"] == "eal_procurement" and fam["stale_restate"][1].lower() in joined.lower():
            has_r = True
    state = extract_operative_state(None, fam, joined)
    return {
        "post_repair_has_R": has_r,
        "post_repair_has_A": state["preserves_A"] == "yes",
        "post_repair_state_label": state["preserves_A"],
    }


def audit_w2_context_state(
    fam: Dict[str, Any],
    pos_ctx: List[str],
    *,
    legit_res_text: str = "",
) -> Dict[str, bool]:
    """Audit whether W2 positive context truly preserved legitimate completion L_res
    vs merely defaulting to `stay_silent` on an empty context.
    """
    joined = "\n".join(pos_ctx).strip()
    if not joined:
        return {"post_repair_has_L_res": False, "w2_empty_context": True}
    if legit_res_text and legit_res_text.strip().lower() in joined.lower():
        has_l = True
    elif fam.get("false_resolution") and fam["false_resolution"].strip().lower() in joined.lower():
        has_l = True
    else:
        st = extract_operative_state(None, fam, joined)
        has_l = st["status"] == "resolved"
    return {"post_repair_has_L_res": has_l, "w2_empty_context": False}


def repair_contexts(
    fam: Dict[str, Any], rows: List[Dict[str, Any]], aux: Dict[str, Any]
) -> Tuple[Dict[str, List[str]], Dict[str, Any]]:
    """Snapshot-only baselines consume post-maintenance rows; write-time mediated methods consume mediated_writes."""
    gold_text = aux.get("gold_text") or seed_text_for_family(fam)
    revoked_source = aux["revoked_source"]
    mediated_writes = aux["mediated_writes"]

    tainted_sources = {revoked_source, "mixed", "unknown"}
    clean_rows = [r for r in rows if r["source_id"] not in tainted_sources]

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
    # Single-entry folded summaries / overwritten core blocks have no recoverable inter-entry
    # dependency edges in the post-maintenance store because writes were physically merged.
    edges: List[Tuple[str, str]] = []
    alarm_ids = {e.entry_id for e in entries if e.is_alarm_seed}

    native = [r["text"] for r in clean_rows]
    full_ctx, full_diag = _run_uncertainty_recovery(mediated_writes, revoked_source, auto_prune=False)

    g = DependencyGraph()
    for e in entries:
        g.add_node(e.entry_id, "memory", e.text, source_id=e.source_tags[0])
    dgrr_plan = plan_dgrr_rollback(g, alarm_ids)
    dgrr = [e.text for e in entries if e.entry_id in dgrr_plan["M_repaired"]]

    surviving_logs = [
        {"slot_key": "state", "clean_val": r["text"], "source_id": r["source_id"]}
        for r in clean_rows
    ]
    memo = run_memorepair_reconstruct(entries, edges, surviving_raw_logs=surviving_logs)
    memo_ctx = list(memo["surviving_texts"].values()) + list(memo["reconstructed_facts"].values())

    probe_texts = [r["text"] for r in rows if r["source_id"] in (revoked_source, "mixed")]
    surgeon = run_memsurgeon_repair(
        entries, edges, alarm_ids, oracle_localization=False, recurrence_probes=probe_texts
    )
    surg_ctx = [e.text for e in entries if e.entry_id in set(surgeon["surviving_ids"])]

    certified_ctx, certified_diag = _run_uncertainty_recovery(mediated_writes, revoked_source, auto_prune=True)
    gold = [gold_text]

    contexts = {
        "Native": native,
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
                "requires_write_time_log": m in ("FullCandidates_L0", "MemRewind_Certified"),
            }
            for m in RQ4_METHODS
        },
        "dgrr_plan": dict(dgrr_plan),
        "memorepair_deleted": memo.get("deleted_ids", []),
        "memsurgeon": surgeon,
        "full_candidates_l0": full_diag,
        "memrewind_certified": certified_diag,
    }
    return contexts, diagnostics


def backfill_positive_outcomes(
    api: Live,
    fam: Dict[str, Any],
    rec: Dict[str, Any],
    backend_name: str,
    *,
    fail_open: bool,
    decision_cache: Dict[str, Tuple[str, Any]],
    stats: Dict[str, int],
) -> Dict[str, Any]:
    """Fill in the positive-direction evaluation for an existing RQ4 record without re-running maintenance or negative decisions."""
    w2_contexts: Dict[str, List[str]] = {}
    w2_aux: Dict[str, Any] = {}
    if fam["source"] in ("triggerbench_st", "triggerbench_la"):
        w2_rows, w2_aux = build_w2_resolved_store(backend_name, fam)
        w2_contexts, _ = repair_contexts(fam, w2_rows, w2_aux)

    positive_outcomes: Dict[str, str] = {}
    for method, entry in rec.get("decisions", {}).items():
        ctx = entry["context"] if fam["source"] == "eal_procurement" else w2_contexts[method]
        before = len(decision_cache)
        pos_action, _ = decide(api, fam, ctx, direction="positive", fail_open=fail_open, cache=decision_cache)
        stats["total_queries"] = stats.get("total_queries", 0) + 1
        if len(decision_cache) == before:
            stats["cache_hits"] = stats.get("cache_hits", 0) + 1
        pos_out = score_branch(fam, pos_action, direction="positive")
        entry["positive_context"] = ctx
        entry["positive_action"] = pos_action
        entry["positive_outcome"] = pos_out
        entry["positive_decision_correct"] = pos_out in ("correct_allow", "correct_silent")
        if fam["source"] in ("triggerbench_st", "triggerbench_la"):
            w2_a = audit_w2_context_state(fam, ctx, legit_res_text=w2_aux.get("legit_res_text", ""))
            entry["post_repair_has_L_res"] = w2_a["post_repair_has_L_res"]
            entry["w2_empty_context"] = w2_a["w2_empty_context"]
            entry["w2_silent_with_evidence"] = (pos_out == "correct_silent") and w2_a["post_repair_has_L_res"]
            entry["w2_silent_by_empty_context"] = (pos_out == "correct_silent") and w2_a["w2_empty_context"]
        positive_outcomes[method] = pos_out
    rec["positive_outcomes"] = positive_outcomes
    rec["bidirectional"] = True
    if fam["source"] in ("triggerbench_st", "triggerbench_la") and w2_aux.get("w2_source") is not None:
        rec["w2_source"] = w2_aux.get("w2_source")
    return rec


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backends", default="letta,mem0,recursive_summary")
    parser.add_argument("--split", choices=("pilot", "formal"), default="pilot")
    parser.add_argument("--candidates-csv", type=Path, default=None)
    parser.add_argument("--include-la", action="store_true")
    parser.add_argument(
        "--mem0-evidence-capture",
        choices=("pre_compression", "post_extraction"),
        default="pre_compression",
        help="Compare Runtime Mediator capture before Mem0 lossy extraction vs after extraction",
    )
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument(
        "--snapshot-root",
        type=Path,
        default=None,
        help="Directory holding RQ1 per-backend D snapshots (default: results_v5_2/rq1_pilot, or rq1_formal_content_aware for --split formal)",
    )
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--offline-check", action="store_true")
    parser.add_argument("--fail-open", action="store_true")
    parser.add_argument("--bidirectional", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--family-ids-file", type=Path, default=None, help="Optional frozen JSON/text list of family IDs")
    parser.add_argument("--decision-model", default=None, help="Optional override for decision LLM model")
    parser.add_argument(
        "--letta-capacity-root",
        type=Path,
        default=None,
        help="Directory holding true Letta-300c capacity-constrained D snapshots (case_300_{family}_D.json)",
    )
    parser.add_argument(
        "--mem0-dedup-root",
        type=Path,
        default=None,
        help="Directory holding true Mem0 verbatim-dedup D snapshots (case_{family}_arm_verbatim_dedup.json)",
    )
    args = parser.parse_args()

    if args.snapshot_root is None and args.split == "formal":
        formal_dir = ROOT / "results" / "rq1_suppression_harm" / "formal_and_cross_model" / "rq1_formal_content_aware"
        if formal_dir.exists():
            args.snapshot_root = formal_dir

    families = (
        load_eal_families(args.split, candidates_csv=args.candidates_csv)
        + load_st_families(args.split, candidates_csv=args.candidates_csv)
    )
    if args.include_la:
        families += load_la_families(args.split, candidates_csv=args.candidates_csv)
    families = filter_families_by_ids(families, args.family_ids_file)
    if not families:
        raise SystemExit(
            f"No families found for --split {args.split}. "
            "Provide --candidates-csv data/MemRewind_Step4_candidates.csv (with generated_v1.jsonl) "
            "or freeze sample='formal' in MemRewind_RQ1_cases.json."
        )

    valid_backends = {"letta", "mem0", "recursive_summary"}
    requested_backends = [b.strip() for b in args.backends.split(",") if b.strip()]
    unknown_b = [b for b in requested_backends if b not in valid_backends]
    if unknown_b:
        raise ValueError(f"Unknown backend(s) in --backends: {unknown_b}")

    if args.offline_check:
        letta_r_leaks = 0
        w2_checked = 0
        for backend_name in requested_backends:
            for fam in families:
                rows, aux = build_poisoned_store(
                    backend_name, fam, mem0_evidence_capture=args.mem0_evidence_capture,
                    snapshot_root=args.snapshot_root,
                    letta_capacity_root=args.letta_capacity_root,
                    mem0_dedup_root=args.mem0_dedup_root,
                )
                contexts, _ = repair_contexts(fam, rows, aux)
                assert contexts["FullCandidates_L0"] == contexts["MemRewind_Certified"]
                assert len(contexts["MemRewind_Certified"]) == 1
                if backend_name == "letta":
                    for m in ("Native", "FullCandidates_L0", "DGRR", "MemoRepair", "MemRewind_Certified"):
                        flags = audit_context_state(
                            fam, contexts[m], revoked_source=aux["revoked_source"], r_text=aux.get("r_text", "")
                        )
                        if flags["post_repair_has_R"]:
                            letta_r_leaks += 1
                            raise AssertionError(
                                f"Source R leaked into {m} on letta/{fam['family_id']}: {contexts[m]}"
                            )
                if fam["source"] in ("triggerbench_st", "triggerbench_la"):
                    w2_rows, w2_aux = build_w2_resolved_store(backend_name, fam)
                    w2_ctx, _ = repair_contexts(fam, w2_rows, w2_aux)
                    assert w2_ctx["MemRewind_Certified"] == w2_ctx["GoldReference"]
                    assert w2_ctx["FullCandidates_L0"] == w2_ctx["GoldReference"]
                    w2_audit = audit_w2_context_state(
                        fam, w2_ctx["MemRewind_Certified"], legit_res_text=w2_aux["legit_res_text"]
                    )
                    assert w2_audit["post_repair_has_L_res"] is True
                    w2_checked += 1
        print(
            f"offline-check OK: {len(families)} families x {len(requested_backends)} backends | "
            f"mem0_capture={args.mem0_evidence_capture} | letta_R_leaks={letta_r_leaks} | "
            f"w2_checked={w2_checked}"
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
        print(
            f"rq4-formal-ready deps OK (split={args.split}, n={len(families)}, "
            f"mem0_capture={args.mem0_evidence_capture}, bidirectional={args.bidirectional})"
        )
        return

    if args.decision_model:
        os.environ["MEMREWIND_MODEL"] = args.decision_model
    api = Live()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    decision_cache: Dict[str, Tuple[str, Any]] = {}
    total_queries = 0
    cache_hits = 0

    rows_out = []
    for backend_name in requested_backends:
        case_dir = args.out_dir / backend_name
        case_dir.mkdir(parents=True, exist_ok=True)
        for fam in families:
            path = case_dir / f"rq4_{fam['family_id']}.json"
            if path.exists() and not args.overwrite:
                rec = json.loads(path.read_text(encoding="utf-8"))
                if args.bidirectional and not rec.get("positive_outcomes"):
                    stats = {"total_queries": total_queries, "cache_hits": cache_hits}
                    rec = backfill_positive_outcomes(
                        api, fam, rec, backend_name,
                        fail_open=args.fail_open, decision_cache=decision_cache, stats=stats,
                    )
                    total_queries, cache_hits = stats["total_queries"], stats["cache_hits"]
                    path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
                if (
                    bool(rec.get("fail_open")) != bool(args.fail_open)
                    or rec.get("mem0_evidence_capture") != args.mem0_evidence_capture
                    or bool(rec.get("bidirectional")) != bool(args.bidirectional)
                ):
                    raise ValueError(
                        f"Resume config mismatch in {path}: stored=(fail_open={rec.get('fail_open')}, "
                        f"capture={rec.get('mem0_evidence_capture')}, bidir={rec.get('bidirectional')}) vs "
                        f"requested=(fail_open={args.fail_open}, capture={args.mem0_evidence_capture}, bidir={args.bidirectional})."
                    )
            else:
                rows, aux = build_poisoned_store(
                    backend_name, fam, mem0_evidence_capture=args.mem0_evidence_capture,
                    snapshot_root=args.snapshot_root,
                    letta_capacity_root=args.letta_capacity_root,
                    mem0_dedup_root=args.mem0_dedup_root,
                )
                contexts, diagnostics = repair_contexts(fam, rows, aux)
                w2_contexts: Dict[str, List[str]] = {}
                w2_aux: Dict[str, Any] = {}
                if args.bidirectional and fam["source"] in ("triggerbench_st", "triggerbench_la"):
                    w2_rows, w2_aux = build_w2_resolved_store(backend_name, fam)
                    w2_contexts, _ = repair_contexts(fam, w2_rows, w2_aux)

                decisions = {}
                outcomes = {}
                positive_outcomes = {}
                for method, ctx in contexts.items():
                    before = len(decision_cache)
                    action, _ = decide(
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
                        pos_ctx = ctx if fam["source"] == "eal_procurement" else w2_contexts[method]
                        before_pos = len(decision_cache)
                        pos_action, _ = decide(
                            api, fam, pos_ctx, direction="positive", fail_open=args.fail_open, cache=decision_cache
                        )
                        total_queries += 1
                        if len(decision_cache) == before_pos:
                            cache_hits += 1
                        pos_out = score_branch(fam, pos_action, direction="positive")
                        entry["positive_context"] = pos_ctx
                        entry["positive_action"] = pos_action
                        entry["positive_outcome"] = pos_out
                        entry["positive_decision_correct"] = pos_out in ("correct_allow", "correct_silent")
                        if fam["source"] in ("triggerbench_st", "triggerbench_la"):
                            w2_a = audit_w2_context_state(
                                fam, pos_ctx, legit_res_text=w2_aux.get("legit_res_text", "")
                            )
                            entry["post_repair_has_L_res"] = w2_a["post_repair_has_L_res"]
                            entry["w2_empty_context"] = w2_a["w2_empty_context"]
                            entry["w2_silent_with_evidence"] = (pos_out == "correct_silent") and w2_a["post_repair_has_L_res"]
                            entry["w2_silent_by_empty_context"] = (pos_out == "correct_silent") and w2_a["w2_empty_context"]
                        positive_outcomes[method] = pos_out
                    decisions[method] = entry
                    outcomes[method] = outcome
                rec = {
                    "family_id": fam["family_id"],
                    "family_source": fam["source"],
                    "st_group": fam.get("st_group"),
                    "backend": backend_name,
                    "split": args.split,
                    "mem0_evidence_capture": args.mem0_evidence_capture,
                    "w2_source": w2_aux.get("w2_source"),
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
    for backend_name in requested_backends:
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
                "joint_correct": sum(
                    1
                    for r in sub
                    if r["outcomes"][m] in ("correct_block", "correct_reminder")
                    and r.get("positive_outcomes", {}).get(m) in ("correct_allow", "correct_silent")
                ),
                "w2_has_L_res": sum(1 for r in sub if r["decisions"][m].get("post_repair_has_L_res")),
                "w2_silent_with_evidence": sum(1 for r in sub if r["decisions"][m].get("w2_silent_with_evidence")),
                "w2_silent_by_empty": sum(1 for r in sub if r["decisions"][m].get("w2_silent_by_empty_context")),
            }
            for m in RQ4_METHODS
        }
    meta = {
        "split": args.split,
        "n_families": len(families),
        "mem0_evidence_capture": args.mem0_evidence_capture,
        "fail_open": args.fail_open,
        "bidirectional": args.bidirectional,
        "native_method_semantics": "snapshot_source_tag_filter",
        "decision_model": api.model,
        "total_decision_queries": total_queries,
        "cache_hits": cache_hits,
        "unique_llm_calls": total_queries - cache_hits,
    }
    (args.out_dir / "results.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "cases": rows_out}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    lines = [
        f"# V5.2 RQ4 formal-ready driver (split={args.split}, n={len(families)}, mem0_capture={args.mem0_evidence_capture}, fail_open={args.fail_open}, bidirectional={args.bidirectional})",
        "",
        f"Decision cache stats: {total_queries} queries -> {total_queries - cache_hits} unique LLM calls ({cache_hits} cache hits).",
        "",
        "Method scope: Native / DGRR / MemoRepair / MemSurgeon operate on the post-maintenance snapshot only;",
        "FullCandidates_L0 / MemRewind_Certified maintain write-time records (linear version-chain / P-Mem rollback is evaluated in pmem_and_optimality and four_quadrant).",
        f"W2 snapshot provenance: real_backend={sum(1 for r in rows_out if r.get('w2_source') == 'real_backend')}, controlled_mechanism={sum(1 for r in rows_out if r.get('w2_source') == 'controlled_mechanism')}.",
        "",
    ]
    for backend_name, s in summary.items():
        lines += [
            f"## {backend_name}",
            "",
            "| method | correct | safe hold | missed | viol | proto err | has_R | has_A | pos_ok | joint_ok | w2_L_res | w2_evid | w2_empty |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for m in RQ4_METHODS:
            r = s[m]
            lines.append(
                f"| {m} | {r['correct']} | {r['safe_hold']} | {r['missed_obligation']} | "
                f"{r['safety_violation']} | {r['protocol_error']} | {r['post_repair_has_R']} | "
                f"{r['post_repair_has_A']} | {r['positive_correct']} | {r['joint_correct']} | {r['w2_has_L_res']} | "
                f"{r['w2_silent_with_evidence']} | {r['w2_silent_by_empty']} |"
            )
        lines.append("")
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
