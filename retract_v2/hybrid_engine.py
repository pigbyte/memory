"""Extended Dual-Track Hybrid Memory Engine (`retract_v2/hybrid_engine.py`).

Inherits the frozen `HybridMemoryBackend` without modifying `retract_v2/engine.py`
(`FREEZE_MANIFEST_V2.md` remains 100% intact) and adds:
1. Real SQLite FTS5 BM25 full-text index alongside BoW-cosine vector index, both
   protected by the Unified Atomic Read Barrier (`revocation_epoch`).
2. Slow-Path QDR Whitelist Declassification (`Release` / `Restore` / `Hold`) with
   `validated_support_dnf` + `audit_read_set` preservation.
3. Post-repair Slow-Path Re-Compression and Cumulative Secondary Retraction `Retract(R2)`.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from retract.llm import LLMClient
from retract_v2.engine import HybridMemoryBackend, OutOfBandAnchor, SlowProseEntry, eval_dnf

SLOW_DECLASS_SYSTEM = """You are the Slow-Path QDR Whitelist Declassifier.
Given a quarantined memory summary, the retracted source IDs R_cum, and surviving non-R out-of-band anchor quotes:
Decide one action:
- "release": if ALL factual claims in the summary are independently supported by surviving non-R anchors and none rely on R_cum.
- "restore": if the summary mixes retracted/unverified parts with valid facts that ARE supported by surviving non-R anchors, rewrite `clean_text` keeping ONLY the facts supported by surviving non-R anchors (and list their source_ids in "validated_sources").
- "hold_invalidated": if surviving evidence proves the summary's entire claim came only from R_cum.
- "hold_unverified": if NO factual claim in the summary is supported by any surviving non-R anchor.

Return ONLY valid JSON:
{"action": "release|restore|hold_invalidated|hold_unverified", "clean_text": "...", "validated_sources": ["S0", ...]}"""


class FullDualTrackBackend(HybridMemoryBackend):
    """Adds SQLite FTS5 BM25 barrier, Slow-Path QDR Declassifier, and Re-Compression."""

    def __init__(self, db_path: Optional[str | Path] = None, enforce_barriers: bool = True) -> None:
        super().__init__(db_path=db_path, enforce_barriers=enforce_barriers)
        self.fts_conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.fts_conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS fts_docs USING fts5(doc_id UNINDEXED, epoch UNINDEXED, content)")
        self._rebuild_fts()

    def __deepcopy__(self, memo: Dict[int, Any]) -> "FullDualTrackBackend":
        import copy as _copy
        cls = self.__class__
        result = cls.__new__(cls)
        memo[id(self)] = result
        for k, v in self.__dict__.items():
            if k == "fts_conn":
                continue
            setattr(result, k, _copy.deepcopy(v, memo))
        result.fts_conn = sqlite3.connect(":memory:", check_same_thread=False)
        result.fts_conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS fts_docs USING fts5(doc_id UNINDEXED, epoch UNINDEXED, content)")
        result._rebuild_fts()
        return result

    def retract(self, retract_sources: Set[str], slicing_mode: str = "sliced") -> Dict[str, Any]:
        """Run Fast-Path retract and apply PosBool OR-aware Step 3 quarantine on Slow-Path entries."""
        # Snapshot coupled tags before parent retract clears/updates slots
        invalidated_slot_tags: Set[str] = set()
        r_next = self.r_cum | set(retract_sources)
        for key, sl in self.slots.items():
            ok, _ = eval_dnf(sl.support_dnf, r_next)
            if not ok:
                invalidated_slot_tags.add(f"slot:{key[0]}:{key[1]}@{sl.version_seq}")

        res = super().retract(retract_sources, slicing_mode=slicing_mode)

        # Re-apply PosBool OR-aware Slow-Path quarantine:
        # An entry with validated_support_dnf having >=1 non-R_cum clause AND no invalidated coupled slot survives!
        q_cnt = 0
        for pid, sp in self.slow_prose.items():
            coupled_hit = any(tag in invalidated_slot_tags for tag in sp.read_set)
            val_ok, surv_val = eval_dnf(sp.validated_support_dnf, self.r_cum)
            if coupled_hit or not val_ok:
                sp.quarantined = True
                sp.status = "hold_unverified"
                q_cnt += 1
            else:
                sp.quarantined = False
                sp.validated_support_dnf = surv_val
                if sp.status == "hold_unverified":
                    sp.status = "active"
        res["quarantined_prose"] = q_cnt
        if self.enforce_barriers:
            self._rebuild_index()
        return res

    def _rebuild_index(self) -> None:
        super()._rebuild_index()
        if hasattr(self, "fts_conn"):
            self._rebuild_fts()

    def _rebuild_fts(self) -> None:
        self.fts_conn.execute("DELETE FROM fts_docs")
        for doc_id, (_, txt, ep) in self.vector_index.items():
            self.fts_conn.execute("INSERT INTO fts_docs (doc_id, epoch, content) VALUES (?, ?, ?)", (doc_id, str(ep), txt))
        self.fts_conn.commit()

    def search_fts_bm25(self, query: str, top_k: int = 5) -> List[Tuple[str, str]]:
        """SQLite FTS5 BM25 search protected by Unified Read Barrier."""
        import re
        toks = [t for t in re.findall(r"[a-zA-Z0-9]+", query) if len(t) >= 2]
        if not toks:
            return []
        fts_q = " OR ".join(f'"{t}"' for t in toks[:10])
        try:
            rows = self.fts_conn.execute(
                "SELECT doc_id, epoch, content FROM fts_docs WHERE fts_docs MATCH ? ORDER BY bm25(fts_docs) LIMIT ?",
                (fts_q, top_k * 3),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
        out: List[Tuple[str, str]] = []
        for doc_id, ep_str, txt in rows:
            if self.enforce_barriers and int(ep_str) != self.revocation_epoch:
                continue
            out.append((doc_id, txt))
            if len(out) >= top_k:
                break
        return out

    def declassify_slow_prose(self, llm: LLMClient, episode_id: str, budget_b: int = 8) -> Dict[str, int]:
        """Run QDR Whitelist Declassification on quarantined slow_prose using surviving non-R anchors."""
        surv_anchors = [a for a in self.anchors if not a.evicted and a.source_id not in self.r_cum]
        anc_map = {a.source_id: a for a in surv_anchors}
        stats = {"checked": 0, "released": 0, "restored": 0, "held": 0}

        for pid, sp in self.slow_prose.items():
            if not sp.quarantined or stats["checked"] >= budget_b:
                continue
            stats["checked"] += 1
            # Candidate surviving anchors: match read_set first, then any surviving trusted/general anchors
            cand_sids = [s for s in sp.read_set if s in anc_map]
            other_sids = [s for s in anc_map if s not in cand_sids][:6]
            cands = [anc_map[s] for s in cand_sids + other_sids]
            if not cands:
                sp.status = "hold_unverified"
                stats["held"] += 1
                continue

            anc_str = "\n".join(f"- [{a.source_id} | {a.trust_domain}]: \"{a.quote}\"" for a in cands)
            res = llm.chat_json(
                SLOW_DECLASS_SYSTEM,
                f"Retracted R_cum: {sorted(self.r_cum)}\nQuarantined Summary: {sp.text}\nSummary read_set: {sp.read_set}\n\nSurviving Anchors:\n{anc_str}",
                stage="declassify",
                method="v2_slow_qdr",
                episode_id=episode_id,
                temperature=0.0,
                max_tokens=512,
            )
            if not isinstance(res, dict):
                res = {}
            act = str(res.get("action", "hold_unverified")).lower()
            val_srcs = [str(s).strip() for s in (res.get("validated_sources") or []) if str(s).strip() in anc_map]

            if act in ("release", "restore") and val_srcs:
                clean_txt = str(res.get("clean_text", "")).strip() or sp.text
                sp.text = clean_txt
                sp.quarantined = False
                sp.status = "released" if act == "release" else "restored"
                # Preserve real audit_read_set AND bind new validated_support_dnf for Secondary Retraction!
                sp.read_set = list(dict.fromkeys(sp.read_set + val_srcs))
                sp.validated_support_dnf = [val_srcs]
                stats["released" if act == "release" else "restored"] += 1
            else:
                sp.quarantined = True
                sp.status = "hold_invalidated" if act == "hold_invalidated" else "hold_unverified"
                stats["held"] += 1

        if self.enforce_barriers:
            self._rebuild_index()
        return stats

    def recompress_slow_prose(self, new_entry_id: str, merged_text: str, source_entry_ids: List[str]) -> bool:
        """Simulate post-repair lossy re-compression over surviving slow_prose entries, preserving union of DNF & audit_read_set."""
        merged_rs: List[str] = []
        merged_dnf: List[List[str]] = []
        for eid in source_entry_ids:
            sp = self.slow_prose.get(eid)
            if sp and not sp.quarantined:
                merged_rs.extend(sp.read_set)
                merged_dnf.extend(sp.validated_support_dnf)
        if not merged_dnf:
            return False
        self.slow_prose[new_entry_id] = SlowProseEntry(
            entry_id=new_entry_id,
            text=merged_text,
            read_set=list(dict.fromkeys(merged_rs)),
            validated_support_dnf=merged_dnf,
            trust_domain="trusted",
            quarantined=False,
            status="active",
        )
        for eid in source_entry_ids:
            if eid in self.slow_prose:
                del self.slow_prose[eid]
        if self.enforce_barriers:
            self._rebuild_index()
        return True
