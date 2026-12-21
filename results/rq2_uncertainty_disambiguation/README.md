# RQ2 Results: Uncertain Dependency Disambiguation & Necessary History

- `table2_holdout_3cp/` — **RQ2 Table 2 Holdout Confirmation** (`experiments/rq2_uncertainty_disambiguation/run_rq2_table2_holdout.py`, `n=1,000`, `L ~ Uniform[6, 36]`, seed `20270501`, `B = 6 KiB`): compares heuristic retention strategies (`First + Last` `6.0%` All-3 / `94.0%` FP, `Permanent First` `70.2%` / `29.8%` FP, `Current + Permanent` `67.8%` / `32.2%` FP, `Expiry-Stratified` `85.5%` / `14.5%` FP) against `MemRewind` (**`100.0%` All-3 / `0.0%` FP**). Full-history resource tradeoffs are evaluated under explicit storage/length constraints in RQ3 rather than repeating unconstrained ties here.
- `disambig_eval/` — Part 1A (`k=1`, 9 methods) and Part 1B (`k=2` + expiry, Naive-Early-Stop falsification).
- `equal_evidence/` — 1,000-slot equal-evidence comparison (`-30.68%` candidates, `-28.53%` JSON, `-12.47%` SQLite).
- `l0_availability_sweep/` — Sensitivity to L0 audit evidence availability.
- `mediated_l0/` — Mediated L0 verification evaluation.
- `four_quadrant/` — Four-quadrant safety vs. utility breakdown.
