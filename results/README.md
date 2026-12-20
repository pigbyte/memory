# Experimental Results Index (Organized by RQ)

All frozen experimental artifacts are grouped by Research Question so each paper table and figure maps directly to one folder.

## Global Summaries
- `summary/matrix_summary/` — Full 53-run cross-model & compression-ladder matrix (`matrix_summary.md`, `matrix_summary.json`).
- `summary/formal_stats/` — Formal statistical tests (McNemar, Holm-Bonferroni, family-stratified Bootstrap).

## Per-RQ Directories
- **`rq1_suppression_harm/`** — 5-model `0R/1R/3R` compression ladder (`fail_closed` / `fail_open`), Letta `limit=300` capacity probes, Mem0-Dedup verbatim deduplication probes, and deterministic V5 suppression vs. direct-injection (`P_inj`/`E_inj`) controls.
- **`rq2_uncertainty_disambiguation/`** — Interval disambiguation (`k=1` & `k=2` + expiry), 1,000-slot equal-evidence baseline comparisons, L0 availability sweep, mediated L0 evaluation, and four-quadrant safety/utility analysis.
- **`rq3_frontier_scalability/`** — 180 multi-event chain 2x2 ablation (frontier pruning `-45.3%` candidates / `-43.8%` bytes; demand-driven verification `-76.9%` audit queries), 3-world real multi-event chains, Full-Log Replay (event-sourcing) baseline, optimality checks, and 40K-write scalability.
- **`rq4_end_to_end_backends/`** — 5-model bidirectional recovery (`Joint Accuracy`, `Safety Acc.`, `Utility Acc.`) across Letta `limit=300` pressure, Mem0-Dedup pressure, recursive summarization ladder, unconstrained commercial baselines, post-trigger delayed-detection recovery, human audit, and end-to-end latency.
- **`rq5_formal_guarantees/`** — 2,000-pool Theorem 3 exhaustive frontier checks, 32,000 SQLite cold-restart queries (`0` mismatches), 20,000 over-k (`|R|=k+1`) gap-barrier checks (`0` stale publications), and V4/V5 regression audit manifests.

## Standard Paper Terminology Mapping
| Internal / Code Identifier | Paper Standard Name |
| :--- | :--- |
| `Native` | `Naive Erasure` |
| `DGRR` / `MemoRepair` / `MemSurgeon` | `Prefix Rollback` / `MemoRepair` / `MemSurgeon` |
| `VersionChain` / `SelectiveVersionChain` | `Selective Version Chain` |
| `V4+Uncertain-HOLD` / `ConservativeDepTrack` | `Conservative Taint` |
| `FullCandidates_L0` / `EventSourcing` | `Full-Log Replay` |
| `MemRewind_Certified` / `V5-Certified` | `MemRewind` |
| `GoldReference` | `Oracle` |
