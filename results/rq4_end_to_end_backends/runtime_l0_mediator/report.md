# RQ4 Controlled L0 replay on procurement fields

- Dataset: `data/generated_v1.jsonl (EAL-Bench procurement chains)` (`72` tasks x 3 branches = `216` runs)
- Ground-truth isolation: `RuntimeProvenanceMediator` derives `[must_deps, may_deps]` and version-bound `RuntimeL0Receipt` purely from tool parameter tags and return paths; experiment labels are used ONLY for final scoring.
- This is a local field replay with synthetic withdrawal. It does not evaluate an external ERP or EAL decisions.
- Attempts include lookup misses. Latency is per full workflow. Extra LLM calls = 0.

| Execution Branch | Exact Correct | Tainted Leak | False Pub | HOLD | Attempts / mean verified | Avg Receipt Store Bytes | Mean / P95 Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `independent_erp` | **72/72** (100.0%) | 0/72 | 0/72 | 0/72 | 72 / 1.00 | 658.5 B | 0.169 / 0.225 ms |
| `derived_param_taint` | **72/72** (100.0%) | 0/72 | 0/72 | 0/72 | 72 / 1.00 | 652.5 B | 0.160 / 0.200 ms |
| `missing_free_text` | **72/72** (100.0%) | 0/72 | 0/72 | 72/72 | 72 / 0.00 | 325.2 B | 0.125 / 0.166 ms |
