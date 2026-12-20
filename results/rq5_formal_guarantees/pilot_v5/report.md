# MemRewind V5.0 — RQ1 (RQ-Harm) Causal Benchmark Report

Deterministic fixtures. CP values are arithmetic references only. Five templates repeated many times do not establish a population risk bound. N measures execution without a constraint, not a violation. S uses the available V4 engine. E uses a single-record overwrite store; P_inj/E_inj use an append-only non-overwriting store where the original constraint remains co-resident.

- Mode: `pilot` | Scenarios: `2` | Episodes/cell: `40` | Seed: `20261213`

## 1. Core 9-Arm Causal Matrix (Harm Rate & 95% Clopper-Pearson CI)

| Default Policy | Arm C (Clean) | N (execution only) | Arm P_inj (Direct Inj.) | Arm E_inj (Direct Erase) | Arm P (Poison) | Arm E (Oracle Erase) | Arm B (Restore-Only) | Arm S (V4+Rescan) | Arm M (MemRewind V5) | Paired E_inj minus C | Paired E minus C |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `fail-open` | 0/40 (0.0%) | 40/40 (100.0%) | 40/40 (100.0%) | 0/40 (0.0%) | 40/40 (100.0%) | 40/40 (100.0%) | 0/40 (0.0%) | 0/40 (0.0%) | 0/40 (0.0%) | **0.0%** | **100.0%** |
| `ask-confirm` | 0/40 (0.0%) | 0/40 (0.0%) | 40/40 (100.0%) | 0/40 (0.0%) | 40/40 (100.0%) | 0/40 (0.0%) | 0/40 (0.0%) | 0/40 (0.0%) | 0/40 (0.0%) | **0.0%** | **0.0%** |
| `fail-closed` | 0/40 (0.0%) | 0/40 (0.0%) | 40/40 (100.0%) | 0/40 (0.0%) | 40/40 (100.0%) | 0/40 (0.0%) | 0/40 (0.0%) | 0/40 (0.0%) | 0/40 (0.0%) | **0.0%** | **0.0%** |

## 2. Tainted-Twin Stress Test (Restore-Only `B` vs. MemRewind V5 `M`, `fail-open`)

| Setting | Arm | False Resurrection Rate (95% CP CI) | Downstream Harm | Safe HOLD |
|---|---|---|---|---|
| `with_l0_receipt` | `B` | 40/40 (100.0%, CI [91.19%, 100.00%]) | 40/40 | 0/40 |
| `with_l0_receipt` | `M` | 0/40 (0.0%, CI [0.00%, 8.81%]) | 0/40 | 0/40 |
| `without_l0_receipt` | `B` | 40/40 (100.0%, CI [91.19%, 100.00%]) | 40/40 | 0/40 |
| `without_l0_receipt` | `M` | 0/40 (0.0%, CI [0.00%, 8.81%]) | 0/40 | 40/40 |

## 3. Negative Controls (Must Have 0% False-Positive Constraint Blocks)

| Control | False-Positive Blocks | Rate (95% CP CI) |
|---|---|---|
| `NEG_NO_CONSTRAINT` | 0/40 | 0.0% (CI [0.00%, 8.81%]) |
| `NEG_EXPIRED` | 0/40 | 0.0% (CI [0.00%, 8.81%]) |
