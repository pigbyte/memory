# RQ3 Results: Resource-Constrained Recovery, Frontier Pruning & Scalability

- `budgeted_recovery/` — **Resource-Constrained Recovery & Proactive Verification Suite** (`experiments/rq3_frontier_scalability/run_rq3_budgeted_recovery.py`):
  - **Part A (`part_a_budget_curve.csv`)**: Smooth storage-budget curve on 1,000 variable-length (`L ~ Uniform[6, 36]`, holdout seed `20270501`, `k=2`, unified C4 bytes) poisoning-eradication tasks under fair FIFO truncation. MemRewind reaches `100.0%` 3-checkpoint exact recovery (`0.0%` False Pub) at `6 KiB`, vs. `90.7%` for Full History (FIFO), `87.5%` for First+Recent (`12.5%` FP), and `85.5%` for Expiry-Stratified (`14.5%` FP).
  - **Part B (`report.md`, `results.json`)**: 5-strategy proactive verification comparison (`NoProactive`, `Random`, `Top-k Priority`, `Single-Step Greedy`, `Combinatorial Plan`). Combinatorial planning prunes target `A` in `4/4` controlled scenarios (`0.015–0.044 ms`), vs. `1/4` for `Top-k Priority` and `0/4` for `Single-Step Greedy`.
  - **Part C (`part_c_long_horizon_budget.csv`)**: Fixed-budget (`16/32/64/128 KiB`) long-horizon recovery on 108 real `st_40k_pos.jsonl` dialogues (`T=10..1,000`). At `B=32 KiB`, MemRewind maintains `100.0%` witness recovery through `T=1,000` while Full History drops to `0.0%` by `T=100`.
  - **Part D (`report.md`, `results.json`)**: 1,000-mask uncertain-depth (`d=1..20`) × receipt-availability (`90%..100%`) sensitivity matrix (Appendix F.4 / RQ5 boundary).
- `length_scaling_ladder/` — Unified C4 byte-accounting conversation-length scaling curve (`T=10..1,000`, `108` real dialogues, `344.48×` compression at `T=1,000`, `756/756` exact recovery).
- `long_horizon_recovery/` — Persistent uncertain-update long-horizon witness recovery (`108/108` vs. `0/108` for Top-3 & budget-matched recency at `T >= 250`).
- `dataset_multisource_adaptive/` — 180-chain 2×2 ablation (Frontier Pruning `-45.3%` candidates / `-43.84%` bytes; On-Demand Verification `-76.9%` L0 calls vs. dense verification), adaptive adversary & detector sensitivity.
- `real_multievent_chain/` — 3-world real multi-event authorization chain protocol (`independent_B`, `derived_B`, `missing_evidence_B`).
- `event_sourcing_baseline/` — Comparison against `Full-Log Replay` (event sourcing).
- `pmem_and_optimality/` — Persistent memory & frontier optimality checks.
- `overloaded_vs_40k/` — Long-horizon 40K-write scalability & overloaded-slot stress test.
