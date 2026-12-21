# Experimental Results Index (Organized by RQ1–RQ5 & Appendix A–G)

All frozen experimental artifacts are organized by Research Question (**RQ1–RQ5**) and Paper Appendix (**Appendix A–G**) so that every table, figure, and claim in the paper maps directly to a reproducible folder and script.

## Global Summaries
- `summary/matrix_summary/` — Full 53-run cross-model & compression-ladder matrix (`matrix_summary.md`, `matrix_summary.json`), separating state-level **Memory Suppression** (write-time / erasure-induced / unknown), **Decision Failure**, and **Actual Harm**.
- `summary/formal_stats/` — Formal statistical tests (McNemar, Holm-Bonferroni, family-stratified Bootstrap).

## Main Paper Research Questions (RQ1–RQ5)
- **RQ1 — Post-Erasure Suppression Harm (`rq1_suppression_harm/`)**: 5-model `0R/1R/3R` compression ladder (`fail_closed` / `fail_open`), Letta configured `limit=300` capacity probes, Mem0-Dedup verbatim deduplication probes, and deterministic V5 suppression vs. direct-injection (`P_inj`/`E_inj`) controls.
- **RQ2 — Equal-Evidence Disambiguation & Necessary History (`rq2_uncertainty_disambiguation/`)**: Interval disambiguation (`k=1` & `k=2` + expiry), 1,000-slot equal-evidence baseline comparisons (`-30.68%` candidates, `-28.53%` JSON, `-12.47%` SQLite), L0 availability sweep, mediated L0 evaluation, and four-quadrant safety/utility analysis.
- **RQ3 — Resource-Constrained Recovery, Frontier Pruning & Scalability (`rq3_frontier_scalability/`)**:
  - `budgeted_recovery/` — **Part A**: Smooth storage-budget curve on 1,000 variable-length (`L ~ Uniform[6, 36]`, seed `20270501`) poisoning-eradication tasks (MemRewind reaches `100.0%` 3-checkpoint exact recovery with `0.0%` False Pub at `6 KiB` vs. `90.7%` Full History FIFO / `85.5%` Expiry-Stratified); **Part B**: 5-strategy proactive combinatorial verification comparison (`4/4` target pruning in `0.015–0.044 ms` vs. `1/4` Top-k / `0/4` Greedy); **Part C**: Fixed-budget (`16/32/64/128 KiB`) long-horizon recovery on 108 real `st_40k_pos.jsonl` dialogues; **Part D**: 1,000-mask depth × receipt-availability sensitivity.
  - `length_scaling_ladder/` — Unified C4 byte-accounting conversation-length scaling curve (`T=10..1,000`, `344.48×` compression at `T=1,000`, `756/756` exact recovery).
  - `long_horizon_recovery/` — Historical witness recovery under persistent uncertain updates (`108/108` vs. `0/108` for Top-3 & budget-matched recency at `T >= 250`).
  - `dataset_multisource_adaptive/` — 180 controlled multi-event chain 2×2 ablation (`-43.84%` serialized bytes vs. Full History + On-Demand L0; `-76.9%` L0 calls vs. Full History + Eager L0).
  - `real_multievent_chain/` — 3-world real multi-event authorization chains (`120/120` verified states + `60/60` safe HOLD).
  - `event_sourcing_baseline/`, `pmem_and_optimality/`, `overloaded_vs_40k/` — Full-Log Replay baseline, optimality checks, and 40K-write scalability.
- **RQ4 — End-to-End Real Backends & Runtime L0 Provenance Mediator (`rq4_end_to_end_backends/`)**:
  - `runtime_l0_mediator/` — Deterministic, zero-LLM Stage-1 `RuntimeProvenanceMediator` + `RuntimeReceiptStore` evaluated on 108 EAL-Bench procurement chains × 3 surface-identical branches (`324` runs: `108/108` exact on `independent_erp`, `108/108` exact on `derived_param_taint`, `108/108` safe HOLD on `missing_free_text`, `0` tainted leaks, `0` false publications, `0.084–0.128 ms` latency).
  - `pressure_letta_5models/`, `pressure_mem0_5models/`, `compression_ladder_5models/`, `commercial_unconstrained/` — 5-model bidirectional recovery (`Joint Accuracy`, `Safety Acc.`, `Utility Acc.`) across Letta `limit=300` (`46.17% -> 84.00%`) and Mem0-Dedup (`0.17% -> 86.67%`).
  - `formal_and_pilot/`, `live_llm_mem0_v5/`, `post_trigger_recovery/`, `human_audit_and_latency/` — Capture-point ablations, live `mem0ai` trajectories, post-trigger delayed-detection recovery, human audit, and latency breakdown.
- **RQ5 — Formal Guarantees, Abstention Boundaries & Failure Cases (`rq5_formal_guarantees/`)**: 2,000-pool Theorem 3 exhaustive frontier checks, 32,000 SQLite cold-restart queries (`0` mismatches), 20,000 over-k (`|R|=k+1`) gap-barrier checks (`0` stale publications), and V4/V5 regression audit manifests.

## Paper Appendix Mapping (Appendix A–G)
| Appendix | Scope | Mapped Repository Paths |
| :--- | :--- | :--- |
| **Appendix A: Open Science** | Reproducibility entrypoints, frozen outputs, offline vs. live splits | `results/README.md`, `experiments/`, `tests/` (`75/75` unit tests) |
| **Appendix B: Ethics & Disclosure** | Simulated tools, data flows, minimal version-bound receipts | `memrewind/runtime_mediator.py`, `experiments/rq4_end_to_end_backends/run_rq4_runtime_l0_mediator.py` |
| **Appendix C: Correctness & Complexity** | Frontier safety, hitting-set equivalence, tightening monotonicity, over-$k$ gap barrier, proactive counterexamples | `memrewind/uncertainty.py`, `results/rq5_formal_guarantees/` |
| **Appendix D: Protocols & Statistics** | Data splits, prompt templates, McNemar/Holm-Bonferroni/Bootstrap tests | `results/summary/formal_stats/`, `results/rq4_end_to_end_backends/human_audit_and_latency/` |
| **Appendix E: Evidence & Resource Accounting** | Evidence permissions, C4 byte & SQLite accounting, overflow rules, proactive planner pseudocode | `results/rq2_uncertainty_disambiguation/equal_evidence/`, `results/rq3_frontier_scalability/budgeted_recovery/`, `results/rq4_end_to_end_backends/runtime_l0_mediator/` |
| **Appendix F: Extended Results** | F.1 5-model matrices, F.2 heuristics & 3-checkpoint, F.3 full budget grid & 5 proactive strategies, F.4 depth × receipt availability & long-horizon, F.5 backend per-domain splits | `results/summary/matrix_summary/`, `results/rq3_frontier_scalability/budgeted_recovery/`, `results/rq3_frontier_scalability/length_scaling_ladder/`, `results/rq3_frontier_scalability/long_horizon_recovery/`, `results/rq4_end_to_end_backends/` |
| **Appendix G: Failure Cases & System Validation** | Cold restart, over-$k$ gap barrier, delayed-detection race, detector noise, missing-receipt HOLD traces | `results/rq5_formal_guarantees/`, `results/rq4_end_to_end_backends/post_trigger_recovery/`, `results/rq3_frontier_scalability/dataset_multisource_adaptive/` |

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
