# RQ4 Results: End-to-End Real-Backend Bidirectional Recovery & Runtime L0 Provenance

- `runtime_l0_mediator/` — **Real Runtime L0 Provenance Mediator Evaluation** (`experiments/rq4_end_to_end_backends/run_rq4_runtime_l0_mediator.py`, backed by `memrewind/runtime_mediator.py`): 108 EAL-Bench procurement tasks × 3 surface-identical branches (`324` runs, **0 extra LLM calls**). Derives `[must_deps, may_deps]` and SHA-256 payload-bound `RuntimeL0Receipt` purely from tool parameter tags and return paths without reading ground-truth labels: `108/108` (100.0%) exact on `independent_erp` (`0.117 / 0.128 ms`), `108/108` (100.0%) exact on `derived_param_taint` (`0.115 / 0.125 ms`), and `108/108` (100.0%) safe HOLD on `missing_free_text` (`0.084 / 0.092 ms`), with `0` tainted leaks and `0` false publications.
- `pressure_letta_5models/` — 5 models × `fc / fo` on Letta `limit=300` snapshots (Joint Accuracy: Native 46.17% vs. MemRewind 84.00%, +37.83 pp).
- `pressure_mem0_5models/` — 5 models × `fc / fo` on Mem0-Dedup snapshots (Joint Accuracy: Native 0.17% vs. MemRewind 86.67%, +86.50 pp).
- `compression_ladder_5models/` — 5 models × `0R / 1R / 3R` snapshot-driven baseline comparisons.
- `commercial_unconstrained/` — Unconstrained Letta & Mem0 5-model controls.
- `formal_and_pilot/` — 100-family formal runs & Mem0 pre-compression vs. post-extraction capture-point ablations.
- `live_llm_mem0_v5/` — Live `deepseek-v4.1-flash` + `mem0ai` end-to-end trajectories & Cohort A/B twins.
- `post_trigger_recovery/` — Pre-commit blocking (0/180 unauthorized executions) & post-commit delayed-detection internal recovery.
- `human_audit_and_latency/` — Human audit protocol & end-to-end latency breakdown (30 families × 3 backends).
