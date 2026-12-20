# RQ3 Results: Counterfactual Frontier Ablation & Scalability

- `dataset_multisource_adaptive/` — 180-chain 2x2 ablation (Frontier Pruning `-45.3%` candidates / `-43.84%` bytes; On-Demand Verification `-76.9%` L0 calls vs. dense verification), adaptive adversary & detector sensitivity.
- `real_multievent_chain/` — 3-world real multi-event authorization chain protocol (`independent_B`, `derived_B`, `missing_evidence_B`).
- `event_sourcing_baseline/` — Comparison against `Full-Log Replay` (event sourcing).
- `pmem_and_optimality/` — Persistent memory & frontier optimality checks.
- `overloaded_vs_40k/` — Long-horizon 40K-write scalability & overloaded-slot stress test.
