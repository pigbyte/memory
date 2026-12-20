# Experimental Results Index (Organized by RQ)

All frozen experimental artifacts are grouped by Research Question so each paper table and figure maps directly to one folder.

## Global Summaries
- `summary/matrix_summary/` — Full 53-run cross-model & compression-ladder matrix (`matrix_summary.md`, `matrix_summary.json`), separating state-level **Memory Suppression** (write-time / erasure-induced / unknown), **Decision Failure**, and **Actual Harm**.
- `summary/formal_stats/` — Formal statistical tests (McNemar, Holm-Bonferroni, family-stratified Bootstrap).

## Per-RQ Directories
- **`rq1_suppression_harm/`** — 5-model `0R/1R/3R` compression ladder (`fail_closed` / `fail_open`), Letta configured `limit=300` capacity probes, Mem0-Dedup verbatim deduplication probes, and deterministic V5 suppression vs. direct-injection (`P_inj`/`E_inj`) controls.
- **`rq2_uncertainty_disambiguation/`** — Interval disambiguation (`k=1` & `k=2` + expiry), 1,000-slot equal-evidence baseline comparisons (`-30.68%` candidates, `-28.53%` JSON, `-12.47%` SQLite), L0 availability sweep, mediated L0 evaluation, and four-quadrant safety/utility analysis.
- **`rq3_frontier_scalability/`** — 180 controlled multi-event chain 2x2 ablation (`-43.84%` serialized bytes vs. Full History + On-Demand L0; `-76.9%` L0 calls vs. Full History + Eager L0), 3-world real multi-event chains (`120/120` verified states + `60/60` safe HOLD), Full-Log Replay baseline, optimality checks, and 40K-write scalability.
- **`rq4_end_to_end_backends/`** — 5-model bidirectional recovery (`Joint Accuracy`, `Safety Acc.`, `Utility Acc.`) across Letta `limit=300` pressure (`46.17% -> 84.00%`), Mem0-Dedup pressure (`0.17% -> 86.67%`), recursive summarization ladder, unconstrained commercial baselines, post-trigger delayed-detection recovery, human audit, and end-to-end latency.
- **`rq5_formal_guarantees/`** — 2,000-pool Theorem 3 exhaustive frontier checks, 32,000 SQLite cold-restart queries (`0` mismatches), 20,000 over-k (`|R|=k+1`) gap-barrier checks (`0` stale publications), and V4/V5 regression audit manifests.

## Standard Paper Terminology Mapping (Mechanism-Faithful)
| Internal / Code Identifier | Paper Standard Name | Mechanism Distinction |
| :--- | :--- | :--- |
| `Native` | `Naive Erasure` | Removes/filters source `R` from the post-maintenance store |
| `DGRR` | `DGRR (Snapshot Adapter)` | Dependency-graph repair over post-maintenance snapshot |
| `LinearPrefixRollback` | `Prefix Rollback` | Truncates state history to immediately before `R` |
| `MemoRepair` / `MemSurgeon` | `MemoRepair` / `MemSurgeon` | Snapshot-constrained min-cut / surgical repair adapters |
| `VersionChain` / `SelectiveVersionChain` | `Selective Version Chain` | Replays version chain without dependency disambiguation |
| `V4+Uncertain-HOLD` | `Interval + HOLD (No L0)` | Halts and abstains on first uncertain candidate without L0 |
| `ConservativeDepTrack` | `Conservative Dependency Tracking` | Discards all candidates that may depend on `R`, publishes remaining winner |
| `FullCandidates_L0` / `FullHistory+OnDemand` | `Full History + On-Demand L0` | Retains full candidate history, queries L0 lazily on top-down blocker |
| `EventSourcing_Replay` / `Dense-Verification` | `Full History + Eager L0` | Retains full history and eagerly verifies all uncertain candidates at revocation |
| `MemRewind_Certified` / `V5-Certified` | `MemRewind` | Counterfactual frontier pruning + on-demand L0 disambiguation + safe HOLD |
| `GoldReference` | `Oracle` | Ground-truth counterfactual state reference |
