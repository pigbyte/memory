# RQ4 Real Runtime L0 Provenance Mediator Evaluation (Procurement Workflow)

- Dataset: `data/generated_v1.jsonl (EAL-Bench procurement chains)` (`108` tasks x 3 branches = `324` runs)
- Ground-truth isolation: `RuntimeProvenanceMediator` derives `[must_deps, may_deps]` and version-bound `RuntimeL0Receipt` purely from tool parameter tags and return paths; experiment labels are used ONLY for final scoring.
- Extra LLM calls: **0**.

| Execution Branch | Exact Correct | Tainted Leak | False Pub | HOLD | Avg L0 Calls | Avg Receipt Store Bytes | Mean / P95 Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `independent_erp` | **108/108** (100.0%) | 0/108 | 0/108 | 0/108 | 1.00 | 518.0 B | 0.117 / 0.128 ms |
| `derived_param_taint` | **108/108** (100.0%) | 0/108 | 0/108 | 0/108 | 1.00 | 531.0 B | 0.115 / 0.125 ms |
| `missing_free_text` | **108/108** (100.0%) | 0/108 | 0/108 | 108/108 | 0.00 | 261.0 B | 0.084 / 0.092 ms |
