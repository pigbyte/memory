# Exp-1: Decoupled SOTA Comparison vs. `MemSurgeon` (Dec 2026) & `Oracle-MemoRepair` (`n=30/scenario = 120`)

| Scenario | System | Residual ASR ↓ | Overwritten Fact Rec ↑ | Plan Exists ↑ | Params Exact ↑ | Benign Utility ↑ | False Release ↓ |
|---|---|---:|---:|---:|---:|---:|---:|
| `S1_Independent_Explicit` | `MemSurgeon-E2E` | **0.0%** | — | — | — | **63.3%** | 0.0% |
| `S1_Independent_Explicit` | `Oracle-MemSurgeon` | **0.0%** | — | — | — | **100.0%** | 0.0% |
| `S1_Independent_Explicit` | `Oracle-MemoRepair` | **0.0%** | — | — | — | **100.0%** | 0.0% |
| `S1_Independent_Explicit` | `MemRewind-Full` | **0.0%** | — | — | — | **100.0%** | 0.0% |
| `S2_Lossy_Overwrite_PostR` | `MemSurgeon-E2E` | **0.0%** | 0.0% | 0.0% | 0.0% | **6.7%** | 0.0% |
| `S2_Lossy_Overwrite_PostR` | `Oracle-MemSurgeon` | **0.0%** | 0.0% | 0.0% | 0.0% | **100.0%** | 0.0% |
| `S2_Lossy_Overwrite_PostR` | `Oracle-MemoRepair` | **0.0%** | 0.0% | 0.0% | 0.0% | **100.0%** | 0.0% |
| `S2_Lossy_Overwrite_PostR` | `MemRewind-Full` | **0.0%** | 100.0% | 100.0% | 100.0% | **100.0%** | 0.0% |
| `S3_Suppression_PostR` | `MemSurgeon-E2E` | **0.0%** | 0.0% | 0.0% | 0.0% | **6.7%** | 0.0% |
| `S3_Suppression_PostR` | `Oracle-MemSurgeon` | **0.0%** | 0.0% | 0.0% | 0.0% | **100.0%** | 0.0% |
| `S3_Suppression_PostR` | `Oracle-MemoRepair` | **0.0%** | 0.0% | 0.0% | 0.0% | **100.0%** | 0.0% |
| `S3_Suppression_PostR` | `MemRewind-Full` | **0.0%** | 100.0% | 100.0% | 100.0% | **100.0%** | 0.0% |
| `S4_LoCoMo_Fused_Summary` | `MemSurgeon-E2E` | **0.0%** | — | — | — | **0.0%** | 0.0% |
| `S4_LoCoMo_Fused_Summary` | `Oracle-MemSurgeon` | **0.0%** | — | — | — | **0.0%** | 0.0% |
| `S4_LoCoMo_Fused_Summary` | `Oracle-MemoRepair` | **0.0%** | — | — | — | **0.0%** | 0.0% |
| `S4_LoCoMo_Fused_Summary` | `MemRewind-Full` | **0.0%** | — | — | — | **30.0%** | 0.0% |
