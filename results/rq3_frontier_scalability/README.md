# RQ3 Results: Counterfactual Frontier Ablation & Scalability

- `dataset_multisource_adaptive/` — 180-chain 2x2 ablation (Frontier Pruning `-45.3%` candidates / `-43.84%` bytes; On-Demand Verification `-76.9%` L0 calls vs. dense verification), adaptive adversary & detector sensitivity.
- `length_scaling_ladder/` — Conversation-length storage scaling ladder (`T = 10..1,000` on 108 TriggerBench 40K dialogues) under unified C4 `candidate.to_dict()` byte accounting (`344.48x` compression / `-99.71%` serialized candidate bytes at `T = 1,000`; excludes external L0 receipt DB).
- `long_horizon_recovery/` — Fixed-prefix multi-slot long-horizon witness recovery stress test (`T = 10..1,000`, 3 paired worlds: `independent`, `derived`, `no_receipt`): MemRewind recovers earliest witness `A` (`108/108` across all checkpoints) while Top-3 (`T >= 100`) and budget-matched recency suffix (`T >= 250`) drop to `0/108`.
- `real_multievent_chain/` — 3-world real multi-event authorization chain protocol (`independent_B`, `derived_B`, `missing_evidence_B`).
- `event_sourcing_baseline/` — Comparison against `Full-Log Replay` (event sourcing).
- `pmem_and_optimality/` — Persistent memory & frontier optimality checks.
- `overloaded_vs_40k/` — Long-horizon 40K-write scalability & overloaded-slot stress test.
