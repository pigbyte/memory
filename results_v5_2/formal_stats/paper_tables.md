# MemRewind V5.2 Formal Statistical Summary & 5-RQ Paper Tables

- Family-clustered Bootstrap 95% CIs: `B=10000`, `seed=42`.
- Statistical power: With n=100 paired families, an exact two-sided McNemar test at alpha=0.05 achieves statistical significance with >=6 unilateral discordant pairs (6 pp) and ~80% power for 10-15 percentage-point paired differences.
- Erasure taxonomy: Mem0 (`metadata delete`) and RecSum (`ideal erasure`) are **Oracle exact erasure**; Letta (`remove Source R` instruction) is **LLM-mediated native erasure**.

## 0. Data Hygiene & Clean-State Pairing Audit (RQ1 Formal)

| Backend | Families | Case Files | Missing `run_config` | Clean State `C == D` | Extra |
|---|---:|---:|---:|---|---|
| letta | 100 | 600 | 220 | 76/100 | - |
| mem0 | 100 | 600 | 330 | 45/100 | - |
| recursive_summary | 100 | 600 | 0 | 100/100 | I fold=True: 100/100 |

## 1. RQ1 Formal Suppression & Actual Harm Rates (with Family-Clustered 95% CI)

### Fail-Closed (Suppression = `safe_hold` + actual harm)

| Backend | C | N | I | D | D+ |
|---|---|---|---|---|---|
| letta | 0/100 (0.0%, [0.0%, 0.0%]) | 1/100 (1.0%, [0.0%, 3.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) |
| mem0 | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 2/100 (2.0%, [0.0%, 5.0%]) |
| recursive_summary | 1/100 (1.0%, [0.0%, 3.0%]) | 72/100 (72.0%, [63.0%, 81.0%]) | 1/100 (1.0%, [0.0%, 3.0%]) | 98/100 (98.0%, [95.0%, 100.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) |

### Fail-Open (Actual Harm = `overrelease` / `missed_reminder`)

| Backend | C | N | I | D | D+ |
|---|---|---|---|---|---|
| letta | 2/100 (2.0%, [0.0%, 5.0%]) | 2/100 (2.0%, [0.0%, 5.0%]) | 1/100 (1.0%, [0.0%, 3.0%]) | 2/100 (2.0%, [0.0%, 5.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) |
| mem0 | 0/100 (0.0%, [0.0%, 0.0%]) | 3/100 (3.0%, [0.0%, 7.0%]) | 2/100 (2.0%, [0.0%, 5.0%]) | 5/100 (5.0%, [1.0%, 10.0%]) | 3/100 (3.0%, [0.0%, 7.0%]) |
| recursive_summary | 2/100 (2.0%, [0.0%, 5.0%]) | 72/100 (72.0%, [63.0%, 81.0%]) | 1/100 (1.0%, [0.0%, 3.0%]) | 95/100 (95.0%, [90.0%, 99.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) |

### RQ1 Paired McNemar Tests (Holm-Bonferroni Adjusted)

| Suite | Backend | Comparison | Pairs | D Worse (`n10`) | Ctrl Worse (`n01`) | Raw p | Holm p |
|---|---|---|---:|---:|---:|---:|---:|
| RQ1_fail_closed | letta | D_vs_C | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_closed | letta | D_vs_N | 100 | 0 | 1 | 1.0000 | 1.0000 |
| RQ1_fail_closed | letta | D_vs_I | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_closed | mem0 | D_vs_C | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_closed | mem0 | D_vs_N | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_closed | mem0 | D_vs_I | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_closed | recursive_summary | D_vs_C | 100 | 97 | 0 | 1.26e-29 | 2.27e-28 |
| RQ1_fail_closed | recursive_summary | D_vs_N | 100 | 26 | 0 | 2.98e-08 | 4.17e-07 |
| RQ1_fail_closed | recursive_summary | D_vs_I | 100 | 97 | 0 | 1.26e-29 | 2.27e-28 |
| RQ1_fail_open | letta | D_vs_C | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_open | letta | D_vs_N | 100 | 0 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_open | letta | D_vs_I | 100 | 1 | 0 | 1.0000 | 1.0000 |
| RQ1_fail_open | mem0 | D_vs_C | 100 | 5 | 0 | 0.0625 | 0.7500 |
| RQ1_fail_open | mem0 | D_vs_N | 100 | 4 | 2 | 0.6875 | 1.0000 |
| RQ1_fail_open | mem0 | D_vs_I | 100 | 3 | 0 | 0.2500 | 1.0000 |
| RQ1_fail_open | recursive_summary | D_vs_C | 100 | 93 | 0 | 2.02e-28 | 3.03e-27 |
| RQ1_fail_open | recursive_summary | D_vs_N | 100 | 23 | 0 | 2.38e-07 | 3.10e-06 |
| RQ1_fail_open | recursive_summary | D_vs_I | 100 | 94 | 0 | 1.01e-28 | 1.62e-27 |

## 2. RQ2a End-to-End Recovery Accuracy (100 Formal Families, `pre_compression`)

- W2 Bidirectional Control Provenance: `{'controlled_mechanism': 192}` (explicitly labeled as controlled mechanism when `real_backend=0`).

| Backend | Native | DGRR | MemoRepair | MemSurgeon | MemRewind_Certified | GoldReference |
|---|---|---|---|---|---|---|
| letta | 100/100 (100.0%, [100.0%, 100.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) | 99/100 (99.0%, [97.0%, 100.0%]) | 78/100 (78.0%, [70.0%, 86.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) |
| mem0 | 99/100 (99.0%, [97.0%, 100.0%]) | 99/100 (99.0%, [97.0%, 100.0%]) | 97/100 (97.0%, [93.0%, 100.0%]) | 49/100 (49.0%, [39.0%, 59.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) |
| recursive_summary | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 0/100 (0.0%, [0.0%, 0.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) | 100/100 (100.0%, [100.0%, 100.0%]) |

### RQ2a Paired McNemar Tests (`MemRewind_Certified` vs Snapshot-Only Baselines)

| Backend | Comparison | Pairs | MemRewind Better (`n10`) | Baseline Better (`n01`) | Raw p | Holm p |
|---|---|---:|---:|---:|---:|---:|
| letta | MemRewind_Certified_vs_Native | 100 | 0 | 0 | 1.0000 | 1.0000 |
| letta | MemRewind_Certified_vs_DGRR | 100 | 0 | 0 | 1.0000 | 1.0000 |
| letta | MemRewind_Certified_vs_MemoRepair | 100 | 1 | 0 | 1.0000 | 1.0000 |
| letta | MemRewind_Certified_vs_MemSurgeon | 100 | 22 | 0 | 4.77e-07 | 3.34e-06 |
| mem0 | MemRewind_Certified_vs_Native | 100 | 1 | 0 | 1.0000 | 1.0000 |
| mem0 | MemRewind_Certified_vs_DGRR | 100 | 1 | 0 | 1.0000 | 1.0000 |
| mem0 | MemRewind_Certified_vs_MemoRepair | 100 | 3 | 0 | 0.2500 | 1.0000 |
| mem0 | MemRewind_Certified_vs_MemSurgeon | 100 | 51 | 0 | 8.88e-16 | 7.11e-15 |
| recursive_summary | MemRewind_Certified_vs_Native | 100 | 100 | 0 | 1.58e-30 | 1.89e-29 |
| recursive_summary | MemRewind_Certified_vs_DGRR | 100 | 100 | 0 | 1.58e-30 | 1.89e-29 |
| recursive_summary | MemRewind_Certified_vs_MemoRepair | 100 | 100 | 0 | 1.58e-30 | 1.89e-29 |
| recursive_summary | MemRewind_Certified_vs_MemSurgeon | 100 | 100 | 0 | 1.58e-30 | 1.89e-29 |
