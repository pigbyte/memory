# RQ1 Results: Post-Revocation Suppression Harm

- `compression_ladder_5models/` — 5 models (`deepseek-v4.1-flash`, `qwen4-35b-a3b`, `glm-5.3`, `gpt-6.1-terra`, `claude-haiku-5-5`) x `0R / 1R / 3R` x `fail_closed / fail_open`.
- `commercial_probes/` — Real commercial backend stress probes: Letta configured `limit=300` (`probe_letta_capacity*`) and Mem0 deduplication (`probe_mem0_dedup*`).
- `formal_and_cross_model/` — 100-family formal runs (`rq1_formal_*`), cross-model checks (`rq1_cross_model_*`), and pilot runs (`rq1_pilot*`).
- `deterministic_v5/` — 10,125-row deterministic suppression vs. direct injection (`P_inj` / `E_inj`) control matrix.
