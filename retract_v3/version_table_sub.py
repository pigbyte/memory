"""Equal-Byte `VersionTable+Sub` and `ChronoMem` Snapshot Rollback Baselines.

Shares the exact same `RetractV3Engine` infrastructure (source binding, admission gate,
Authorized Rule + Trigger Index table, Kleene K3 evaluator, Unified Read Barrier,
and identical byte accounting) while varying ONLY the retention / rollback strategy:

1. `VersionTableSub`: flat global FIFO eviction across ALL facts (NO Sink filtering,
   NO Trust-Domain Quota, NO action-parameter protection) under identical byte cap B_cap.
   - `enable_gap_watermark=False` (`VersionTable+Sub`): evicts CoW without leaving gap_seq.
   - `enable_gap_watermark=True` (`VersionTable+Sub+Gap`): evicts CoW FIFO with gap_seq.
2. `ChronoMemRollback`: captures a full snapshot right before R is ingested and rolls back
   the ENTIRE store to pre-R snapshot upon Retract(R) — cleanly erasing R but wiping
   all post-R legitimate independent updates!
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Set

from retract_v3.engine import RetractV3Engine


class VersionTableSubEngine(RetractV3Engine):
    """Equal-byte Entity+Attr Version Table + Rule Subscription sharing identical TCB primitives."""

    def __init__(self, *, enable_gap_watermark: bool = False, enforce_barriers: bool = True) -> None:
        super().__init__(db_path=None, enforce_barriers=enforce_barriers)
        self.enable_gap_watermark = enable_gap_watermark

    def enforce_equal_byte_cap(self, budget_cap_bytes: int) -> Dict[str, int]:
        """Apply uniform flat FIFO eviction across all CoW & Anchors under identical byte cap."""
        res = self.enforce_domain_byte_quota(
            total_budget_bytes=budget_cap_bytes,
            use_domain_quota=False,
            eviction_mode="fifo_oldest",
        )
        if not self.enable_gap_watermark:
            self.gap_seq.clear()
        return res


class ChronoMemSnapshotEngine:
    """ChronoMem-style whole-store snapshot rollback baseline."""

    def __init__(self) -> None:
        self.snapshots: Dict[str, RetractV3Engine] = {}
        self.current = RetractV3Engine(db_path=None, enforce_barriers=True)

    def snapshot_before_source(self, source_id: str) -> None:
        """Record store snapshot immediately prior to ingesting `source_id`."""
        self.snapshots[source_id] = copy.deepcopy(self.current)

    def retract_rollback(self, source_id: str) -> RetractV3Engine:
        """Roll back the entire memory store to the snapshot immediately before `source_id`."""
        if source_id not in self.snapshots:
            return self.current
        self.current = copy.deepcopy(self.snapshots[source_id])
        return self.current
