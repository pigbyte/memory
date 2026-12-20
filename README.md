# MemRewind

Lossy-state selective intrusion recovery for LLM agent memory under suppression-type poisoning, erroneous enterprise writes, and uncertain provenance.

## Repository Structure

```text
.
├── memrewind/                       # Core MemRewind engine (4-phase recovery pipeline)
│   ├── uncertainty.py               # Phase 1–3: Interval provenance [must, may], Theorem 3 frontier, K3 Stop-on-U
│   ├── engine.py                    # Phase 2 & 4: Dominance frontier, rank-gap watermarks, epoch-isolated commit
│   ├── boolean_dag.py               # Dual CutSet / RepSet / Shared-DAG representation
│   ├── multisource_verify.py        # Multi-source verification helpers
│   ├── r2_verification.py           # R2 formal verification routines
│   └── oracle.py                    # Ground-truth Oracle resolver
├── baselines/                       # Baseline adapters
│   ├── dgrr_adapter.py              # Prefix Rollback / DGRR
│   ├── memorepair_mincut_adapter.py # MemoRepair (Min-Cut)
│   └── memsurgeon_adapter.py        # MemSurgeon
├── experiments/                     # Experiment drivers organized by Research Question
│   ├── common/                      # Shared backend harness, matrix summarizer, statistical analysis
│   ├── rq1_suppression_harm/        # RQ1: Post-revocation suppression harm & commercial probes
│   ├── rq2_uncertainty_disambiguation/ # RQ2: Uncertain dependency disambiguation & L0/L1 isolation
│   ├── rq3_frontier_scalability/    # RQ3: 2x2 ablation, multi-event chains, event-sourcing & 40K scaling
│   ├── rq4_end_to_end_backends/     # RQ4: 5-model x 3-backend bidirectional recovery & latency
│   └── rq5_formal_guarantees/       # RQ5: Theorem 3 exhaustive checks, SQLite cold-restart, over-k barrier
├── results/                         # Frozen experimental outputs indexed by RQ (see results/README.md)
│   ├── summary/                     # Cross-model matrix summary & formal statistical tables
│   ├── rq1_suppression_harm/
│   ├── rq2_uncertainty_disambiguation/
│   ├── rq3_frontier_scalability/
│   ├── rq4_end_to_end_backends/
│   └── rq5_formal_guarantees/
├── tests/                           # Offline regression & protocol unit tests (75 checks)
├── data/                            # Frozen evaluation datasets (EAL + TriggerBench ST/LA + 40K)
└── docs/                            # Method specification & 5-RQ evaluation report
```

## Quick Verification

```bash
# Run all 75 offline unit tests
python3 -m unittest discover -s tests -v

# Run RQ3 offline 2x2 ablation, multi-event chains & adaptive adversary suite
python3 experiments/rq3_frontier_scalability/run_rq3_dataset_ablation_adaptive.py
```

## Navigation by Research Question

| RQ | Focus | Code Directory | Results Directory |
| :--- | :--- | :--- | :--- |
| **RQ1** | Post-Revocation Suppression Harm (5-model compression ladder + Letta-300c / Mem0-Dedup probes) | `experiments/rq1_suppression_harm/` | `results/rq1_suppression_harm/` |
| **RQ2** | Uncertainty Disambiguation, Equal-Evidence Comparison, L0 Availability & Mediated Auditing | `experiments/rq2_uncertainty_disambiguation/` | `results/rq2_uncertainty_disambiguation/` |
| **RQ3** | 2x2 Component Ablation, Multi-Event Chains, Full-Log Replay Baseline & 40K Scalability | `experiments/rq3_frontier_scalability/` | `results/rq3_frontier_scalability/` |
| **RQ4** | End-to-End 5-Model x 3-Backend Bidirectional Recovery, Post-Commit Detection & Latency | `experiments/rq4_end_to_end_backends/` | `results/rq4_end_to_end_backends/` |
| **RQ5** | Theorem 3 Frontier Exhaustive Verification, SQLite Cold-Restart & Over-k Gap Barrier | `experiments/rq5_formal_guarantees/` | `results/rq5_formal_guarantees/` |
