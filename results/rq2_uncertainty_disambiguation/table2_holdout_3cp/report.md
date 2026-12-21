# RQ2 Table 2 Holdout Confirmation: Multi-Source Revocation & Mixed-Expiry 3-Checkpoint Correctness

- Workload: `n = 1000` holdout variable-length tasks (`L ~ Uniform[6, 36]`, seed `20270501`, `k = 2`), uniform budget `B = 6 KiB`.
- Scope: Compares heuristic retention strategies against `MemRewind` to demonstrate why naive retention drops future counterfactual winners (full-history resource tradeoffs are evaluated in RQ3 under explicit storage/length budgets).

| Method | Initial Correct | Post-R1 Correct | Post-R2 Correct | All-3-Checkpoints Exact | False Publication |
|---|---:|---:|---:|---:|---:|
| First + Last | 100.0% | 67.3% | 6.0% | 6.0% | 94.0% |
| Permanent First | 81.5% | 76.5% | 91.2% | 70.2% | 29.8% |
| Current + Permanent | 100.0% | 81.8% | 82.5% | 67.8% | 32.2% |
| Expiry-Stratified | 100.0% | 100.0% | 85.5% | 85.5% | 14.5% |
| **MemRewind** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **0.0%** |
