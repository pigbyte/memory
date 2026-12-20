# RQ4 Results: End-to-End Real-Backend Bidirectional Recovery

- `pressure_letta_5models/` — 5 models x `fc / fo` on Letta `limit=300` snapshots (Joint Accuracy: Native 46.17% vs. MemRewind 84.00%, +37.83 pp).
- `pressure_mem0_5models/` — 5 models x `fc / fo` on Mem0-Dedup snapshots (Joint Accuracy: Native 0.17% vs. MemRewind 86.67%, +86.50 pp).
- `compression_ladder_5models/` — 5 models x `0R / 1R / 3R` snapshot-driven baseline comparisons.
- `commercial_unconstrained/` — Unconstrained Letta & Mem0 5-model controls.
- `formal_and_pilot/` — 100-family formal runs & Mem0 pre-compression vs. post-extraction capture-point ablations.
- `live_llm_mem0_v5/` — Live `deepseek-v4.1-flash` + `mem0ai` end-to-end trajectories & Cohort A/B twins.
- `post_trigger_recovery/` — Pre-commit blocking (0/180 unauthorized executions) & post-commit delayed-detection internal recovery.
- `human_audit_and_latency/` — Human audit protocol & end-to-end latency breakdown (30 families x 3 backends).
