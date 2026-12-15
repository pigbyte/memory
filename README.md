# MemRewind (V5.2)

Selective counterfactual recovery for LLM agent memory under suppression-type poisoning and uncertain provenance.

## Repository Layout

- `retract_v4/` — Core MemRewind engine (`engine.py`: dominance-pruned counterfactual recovery with gap watermarks and K3 Stop-on-U; `uncertainty.py`: interval provenance `[must, may]`, Theorem 3 frontier pruning, and demand-driven L0 receipt verification).
- `baselines/` — Active baseline adapters (`dgrr_adapter.py`, `memsurgeon_adapter.py`, `memorepair_mincut_adapter.py`).
- `data_v52/` — Frozen evaluation datasets:
  - `MemRewind_Step4_candidates.csv`: 100 balanced formal families (`36 EAL + 34 ST + 30 LA`).
  - `generated_v1.jsonl`: 36 narrowing (`issue->patch`) + 72 multi-event (`issue->revoke->replace`) authorization chains.
  - `st_pos.jsonl`, `st_neg.jsonl`, `st_overloaded.jsonl`, `st_40k_pos.jsonl`, `la_pos.jsonl`, `la_neg.jsonl`: TriggerBench suites (Zhang et al., EMNLP 2026, arXiv:2606.23459).
- `scripts/` — V5.2 evaluation drivers, unit tests (`test_v5_*.py`), and `cleanup_legacy_repo.sh`.
- `results_v5_2/` — V5.2 evaluation artifacts and reports.
- `docs/` — Converged method specification (`method_design_final.md`) and 5-RQ evaluation plan (`MemRewind_V5_5RQ_zh.md`).

## Quick Verification

```bash
# 1. Remove legacy V1-V4 files and apply engine decoupling (idempotent)
sh scripts/cleanup_legacy_repo.sh

# 2. Run all 48 offline unit tests
python3 -m unittest scripts/test_v5_2_eval_protocol.py scripts/test_v5_2_closure.py scripts/test_v5_audit_fixes.py scripts/test_v5_integration.py -v

# 3. Run dataset-backed multi-event recovery, adaptive adversary, and detector sensitivity suite (offline)
python3 scripts/run_v5_2_dataset_multisource_and_adaptive.py
```

## Real-Backend Formal Evaluation (100 Families × 3 Backends)

1. **RQ1 (fail-closed + snapshot-reused fail-open)**: `scripts/run_v5_2_rq1_pilot.py`
2. **RQ2/RQ4 (7-method real-backend recovery + Mem0 capture-point ablation)**: `scripts/run_v5_2_rq4_formal_ready.py`
3. **Offline mechanism & scalability suites**: `run_v5_2_dataset_multisource_and_adaptive.py`, `run_v5_2_pmem_and_optimality.py`, `run_v5_2_four_quadrant.py`, `run_v5_2_event_sourcing_baseline.py`, `run_v5_mediated_l0_eval.py`.
