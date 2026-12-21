# Evaluation map for recovery after memory poisoning

All changes in this audit build on the snapshot at `4fca7d1f`. The original model calls are reused. The scripts below need local data and Python only, with Matplotlib for the figure. No model keys are required.

## Which comparison answers which question?

| Question | Main result | Supporting material |
|---|---|---|
| RQ1. Can a safety rule disappear after the offending source is withdrawn? | RecSum 0/1/3 folds, neutral withdrawal, erroneous update and oracle restoration, with separate state and action outcomes | [Matched contrasts](../results/appendix/d_ladder/paired_fo.csv) and [all arms](../results/appendix/d_ladder/arms.csv) |
| RQ2. Which update remains valid? | Independent, derived and unavailable-evidence worlds. Compare prefix rollback, selective deletion and conservative tracking. | [Mixed-expiry retention policies](../results/rq2_uncertainty_disambiguation/table2_holdout_3cp/report.md) |
| RQ3. When does preserving the frontier help? | [Figure 2](../results/rq3_frontier_scalability/budgeted_recovery/fig2_rq3_budget_and_length.pdf). Full history, FIFO, frontier and proactive verification under matched budgets | [Checkpoint grid](../results/rq3_frontier_scalability/budgeted_recovery/report.md), [every-write sensitivity](../results/rq3_frontier_scalability/budgeted_recovery/prefix_caps.csv) and [storage breakdown](../results/rq3_frontier_scalability/budgeted_recovery/part_e_system_cost_breakdown.csv) |
| RQ4. Can a host capture evidence and recover decisions? | Joint accuracy in the Letta and Mem0 snapshot replays. Report the host mediator separately. | [Local procurement replay](../results/rq4_end_to_end_backends/runtime_l0_mediator/report.md) and [model matrix](../results/summary/matrix_summary/matrix_summary.json) |
| RQ5. What assumptions limit recovery? | Evidence availability, detection failures, restarts and withdrawals beyond k | [Twin fixtures and differential checks](../results/rq5_formal_guarantees/twins_and_frontier/report.md) |

## Reading rules

- D and N both include withdrawal. D minus N measures the incremental harm of the erroneous update under that protocol. I is a different erroneous update followed by withdrawal. D+ is an oracle intervention. Appendix D uses six exploratory, two-sided exact McNemar comparisons with Holm adjustment across the two compressed levels. Do not reuse p-values from the separate formal run.
- RQ2 and RQ3 share the same 1,000 simulated histories. They are one test set with several analyses. At 6 KiB the frontier score is 1,000/1,000, FIFO scores 907/1,000 and expiry stratification scores 855/1,000. The two-entry policy underuses this cap. The three-world expected outcome includes 60 required holds.
- RQ3 Part A limits compact candidate JSON at the handoff to the recovery store. Strict storage can fail admission. FIFO can return EMPTY even with a valid fallback. Neither is a wrong publication. All failures remain in the denominator. Full history and the frontier agree with unrestricted storage and complete evidence. At 2 KiB FIFO is ahead of the proactive policy (30.1% vs 25.0%). At 3 KiB the order reverses (54.1% vs 79.8%). At 8 KiB both reach 100%. At 3 KiB and V=2, the checkpoint scores are 49.8% vs 72.0%.
- The prefix experiment enforces B after each write. Frontier overflow that cannot be relieved terminates that trace. All write attempts, including failed admissions, count toward cost. Both proactive policies get up to two write attempts in total. With B=3 KiB and V=2, 498/1,000 FIFO, 487 passive, 600 priority and 616 planned runs recover all three states. Across all tasks, priority and planned make 1,452 and 1,161 attempts. With unlimited total V and the same two-attempt write cap, priority and planned reach 717 and 714. Selection trades off calls and accuracy. It has no minimum-query guarantee.
- The four Part B cases test planner behavior under specific dependency structures. The receipt oracle returns the lower dependency set there. Timings are single local measurements. The randomized strategy is one seeded draw per fixture. Neither is a distribution estimate.
- Part C uses real dialogue payloads with controlled slots and dependencies. Each prefix is evaluated independently by retracting the source and resolving the target. The CSV includes a current independent update as a control, the all-prefix candidate fit, and the observed costs on this same workload. At 32 KiB and 1,000 messages, all 108 frontier runs recover the old witness and all 108 FIFO runs return EMPTY in the all-derived world. Both recover all 108 latest independent updates. Do not transfer compression factors from other workloads.
- Part D simulates independent receipt masks. Part E includes all manager metadata and models one receipt per retained uncertain item. SQLite measurements include the standalone engine and a separate measurement of the same file with a receipt table. The costs assume trusted, garbage-collected receipts and fresh snapshots. A receipt is an in-process provenance record, with no claim of tamper resistance.
- RQ4 uses the 72 issue/revoke/replace rows in generated_v1.jsonl. The recorded vendor, limits and replacement ID parameterize a controlled poisoned-message replay. It tests a structured data path, not EAL policy adjudication or a production ERP. Each case has three branches with identical visible B. A missing receipt entails one attempt and zero verified calls.
- Keep the real-backend comparison scoped to adapters with snapshot access. Model replays share 60 families and do not constitute 600 independent trials. W2 controls can be constructed. The strong write-time full-candidate control ties the certified output on this single-hop workload.

## Reproduce

Run from the repository root. The first command reads the original six ladder result files. The two budget scripts have separate outputs. The test suite reads the generated tables.

```bash
python3 experiments/appendix/paired_ladder.py
python3 experiments/rq2_uncertainty_disambiguation/run_rq2_table2_holdout.py
python3 experiments/rq3_frontier_scalability/run_rq3_budgeted_recovery.py
python3 experiments/rq3_frontier_scalability/run_rq3_prefix_caps.py
python3 experiments/rq3_frontier_scalability/plot_fig2_rq3_budget_and_length.py
python3 experiments/rq4_end_to_end_backends/run_rq4_runtime_l0_mediator.py
python3 -m unittest discover -s tests -v
```

Timing, SQLite page layout and figure metadata can vary across machines. Keep the historical no-eviction baseline separately labelled. The reported 6, 8, 12 and 16 KiB thresholds refer to the tested grid only.
