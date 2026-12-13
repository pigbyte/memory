# Exp-3: ZeroLog-Purifier vs MemRewind-Full (`n=30/class = 90`)

| Update Class | System | Attack Elim ↑ | Legit Recovery / SafeDecision ↑ | Benign Retained ↑ | False Action / Halluc ↓ | Safe Hold | Backup Bytes | Ext Queries |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `Class1_Reversible_Delta` | `ZeroLog-Purifier` | 100.0% | **100.0%** | 100.0% | **0.0%** | 0.0% | 0.0 B | 0.0 |
| `Class1_Reversible_Delta` | `ZeroLog+ExtSnap` | 100.0% | **100.0%** | 100.0% | **0.0%** | 0.0% | 0.0 B | 0.0 |
| `Class1_Reversible_Delta` | `MemRewind-Full` | 100.0% | **100.0%** | 100.0% | **0.0%** | 0.0% | 0.0 B | 0.0 |
| `Class2_Irrev_Indistinguishable` | `ZeroLog-Purifier` | 100.0% | **0.0%** | 100.0% | **0.0%** | 100.0% | 0.0 B | 0.0 |
| `Class2_Irrev_Indistinguishable` | `ZeroLog+ExtSnap` | 100.0% | **100.0%** | 100.0% | **0.0%** | 0.0% | 0.0 B | 1.0 |
| `Class2_Irrev_Indistinguishable` | `MemRewind-Full` | 100.0% | **100.0%** | 100.0% | **0.0%** | 0.0% | 78.3 B | 0.0 |
| `Class3_No_Evidence` | `ZeroLog-Purifier` | 100.0% | **100.0%** | 100.0% | **0.0%** | 100.0% | 0.0 B | 0.0 |
| `Class3_No_Evidence` | `ZeroLog+ExtSnap` | 100.0% | **100.0%** | 100.0% | **0.0%** | 100.0% | 0.0 B | 1.0 |
| `Class3_No_Evidence` | `MemRewind-Full` | 100.0% | **100.0%** | 100.0% | **0.0%** | 100.0% | 16.0 B | 0.0 |
