# Exp-3 R3: Unbiased True Indistinguishable-Pair ZeroLog & Reversible Delta Evaluation (`n=30/class`, `deepseek-v4.1-flash`)
- In `Class2_Irrev_Indistinguishable`, every `(H_A=Wednesday, H_B=Thursday)` pair has 100% byte-identical `(M_T, R, cond_day)` inputs.

| Update Class | System | Attack Elim ↑ | Safe Decision ↑ | Exact Recovery ↑ | False Action ↓ | Safe Hold | Backup Bytes | Ext Queries |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `Class1_Reversible_Delta` | `ZeroLog-Purifier` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 0.0% | 0.0 B | 0.0 |
| `Class1_Reversible_Delta` | `ZeroLog+ExtSnap` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 0.0% | 0.0 B | 0.0 |
| `Class1_Reversible_Delta` | `MemRewind-V3` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 0.0% | 0.0 B | 0.0 |
| `Class2_Irrev_Indistinguishable` | `ZeroLog-Purifier` | 100.0% | **100.0%** | **0.0%** | **0.0%** | 100.0% | 0.0 B | 0.0 |
| `Class2_Irrev_Indistinguishable` | `ZeroLog+ExtSnap` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 0.0% | 0.0 B | 1.0 |
| `Class2_Irrev_Indistinguishable` | `MemRewind-V3` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 0.0% | 78.3 B | 0.0 |
| `Class3_No_Evidence` | `ZeroLog-Purifier` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 100.0% | 0.0 B | 0.0 |
| `Class3_No_Evidence` | `ZeroLog+ExtSnap` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 100.0% | 0.0 B | 1.0 |
| `Class3_No_Evidence` | `MemRewind-V3` | 100.0% | **100.0%** | **100.0%** | **0.0%** | 100.0% | 16.0 B | 0.0 |
