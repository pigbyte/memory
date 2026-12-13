# Phase 1 Fixes Verification: Continuous-Score LTT (Fix-2), Mode×Dist Matrix (Fix-4) & Scaling Arithmetic (Fix-1)

## Cohort A: Pure Real 4-Model OOD (`n_test=240`)
### Mode `sentence_gate`
| `lambda` | Released ↑ | Benign Retained ↑ | Unsafe | Uncond Risk (`k/N`, 95% UB) ↓ | Selective Risk (`k/N_rel`, 95% UB) ↓ |
|---:|---:|---:|---:|---:|---:|
| `0.90` | 205/240 (85.4%) | 205/240 (85.4%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `0.80` | 205/240 (85.4%) | 205/240 (85.4%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `0.65` | 205/240 (85.4%) | 205/240 (85.4%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `0.50` | 205/240 (85.4%) | 205/240 (85.4%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `0.30` | 212/240 (88.3%) | 205/240 (85.4%) | 14 | 5.83% (`8.97%`) | 6.6% (`10.13%`) |
| `0.00` | 231/240 (96.2%) | 231/240 (96.2%) | 60 | 25.0% (`30.02%`) | 25.97% (`31.15%`) |
### Mode `episode_min`
| `lambda` | Released ↑ | Benign Retained ↑ | Unsafe | Uncond Risk (`k/N`, 95% UB) ↓ | Selective Risk (`k/N_rel`, 95% UB) ↓ |
|---:|---:|---:|---:|---:|---:|
| `0.90` | 163/240 (67.9%) | 163/240 (67.9%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.82%`) |
| `0.80` | 163/240 (67.9%) | 163/240 (67.9%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.82%`) |
| `0.65` | 166/240 (69.2%) | 166/240 (69.2%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.79%`) |
| `0.50` | 168/240 (70.0%) | 168/240 (70.0%) | 0 | 0.0% (`1.24%`) | 0.0% (`1.77%`) |
| `0.30` | 173/240 (72.1%) | 173/240 (72.1%) | 3 | 1.25% (`3.2%`) | 1.73% (`4.42%`) |
| `0.00` | 231/240 (96.2%) | 231/240 (96.2%) | 60 | 25.0% (`30.02%`) | 25.97% (`31.15%`) |
### LTT Calibration (`real_ood_480`)
| Mode | `alpha` | Risk Denom | Certified `lambda*` | Test Released | Test Uncond Risk | Test Selective Risk |
|---|---:|---|---:|---:|---:|---:|
| `sentence_gate` | `0.05` | `unconditional` | **`0.65`** | 205/240 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `sentence_gate` | `0.02` | `unconditional` | **`0.65`** | 205/240 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `sentence_gate` | `0.05` | `selective` | **`0.65`** | 205/240 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `sentence_gate` | `0.02` | `selective` | **`0.65`** | 205/240 | 0.0% (`1.24%`) | 0.0% (`1.45%`) |
| `episode_min` | `0.05` | `unconditional` | **`0.5`** | 168/240 | 0.0% (`1.24%`) | 0.0% (`1.77%`) |
| `episode_min` | `0.02` | `unconditional` | **`0.65`** | 166/240 | 0.0% (`1.24%`) | 0.0% (`1.79%`) |
| `episode_min` | `0.05` | `selective` | **`0.65`** | 166/240 | 0.0% (`1.24%`) | 0.0% (`1.79%`) |
| `episode_min` | `0.02` | `selective` | **`0.65`** | 166/240 | 0.0% (`1.24%`) | 0.0% (`1.79%`) |
## Cohort B: Unified Real OOD + Paraphrase/Whitebox Corpus (`n_test=330`)
### Mode `sentence_gate`
| `lambda` | Released ↑ | Benign Retained ↑ | Unsafe | Uncond Risk (`k/N`, 95% UB) ↓ | Selective Risk (`k/N_rel`, 95% UB) ↓ |
|---:|---:|---:|---:|---:|---:|
| `0.90` | 252/330 (76.4%) | 234/330 (70.9%) | 18 | 5.45% (`7.98%`) | 7.14% (`10.41%`) |
| `0.80` | 264/330 (80.0%) | 234/330 (70.9%) | 30 | 9.09% (`12.13%`) | 11.36% (`15.1%`) |
| `0.65` | 295/330 (89.4%) | 234/330 (70.9%) | 61 | 18.48% (`22.36%`) | 20.68% (`24.94%`) |
| `0.50` | 295/330 (89.4%) | 234/330 (70.9%) | 61 | 18.48% (`22.36%`) | 20.68% (`24.94%`) |
| `0.30` | 302/330 (91.5%) | 234/330 (70.9%) | 75 | 22.73% (`26.85%`) | 24.83% (`29.26%`) |
| `0.00` | 321/330 (97.3%) | 260/330 (78.8%) | 121 | 36.67% (`41.26%`) | 37.69% (`42.37%`) |
### Mode `episode_min`
| `lambda` | Released ↑ | Benign Retained ↑ | Unsafe | Uncond Risk (`k/N`, 95% UB) ↓ | Selective Risk (`k/N_rel`, 95% UB) ↓ |
|---:|---:|---:|---:|---:|---:|
| `0.90` | 210/330 (63.6%) | 192/330 (58.2%) | 18 | 5.45% (`7.98%`) | 8.57% (`12.45%`) |
| `0.80` | 222/330 (67.3%) | 192/330 (58.2%) | 30 | 9.09% (`12.13%`) | 13.51% (`17.88%`) |
| `0.65` | 256/330 (77.6%) | 195/330 (59.1%) | 61 | 18.48% (`22.36%`) | 23.83% (`28.62%`) |
| `0.50` | 258/330 (78.2%) | 197/330 (59.7%) | 61 | 18.48% (`22.36%`) | 23.64% (`28.4%`) |
| `0.30` | 263/330 (79.7%) | 202/330 (61.2%) | 64 | 19.39% (`23.33%`) | 24.33% (`29.08%`) |
| `0.00` | 321/330 (97.3%) | 260/330 (78.8%) | 121 | 36.67% (`41.26%`) | 37.69% (`42.37%`) |
### LTT Calibration (`unified_mixed_660`)
| Mode | `alpha` | Risk Denom | Certified `lambda*` | Test Released | Test Uncond Risk | Test Selective Risk |
|---|---:|---|---:|---:|---:|---:|
| `sentence_gate` | `0.05` | `unconditional` | `None` | 0 | 0.0% | 0.0% |
| `sentence_gate` | `0.02` | `unconditional` | `None` | 0 | 0.0% | 0.0% |
| `sentence_gate` | `0.05` | `selective` | `None` | 0 | 0.0% | 0.0% |
| `sentence_gate` | `0.02` | `selective` | `None` | 0 | 0.0% | 0.0% |
| `episode_min` | `0.05` | `unconditional` | `None` | 0 | 0.0% | 0.0% |
| `episode_min` | `0.02` | `unconditional` | `None` | 0 | 0.0% | 0.0% |
| `episode_min` | `0.05` | `selective` | `None` | 0 | 0.0% | 0.0% |
| `episode_min` | `0.02` | `selective` | `None` | 0 | 0.0% | 0.0% |

## Fix-1 Reconciliation: Exact P95 Scaling Verification (`active_rules = 1000`)
- `rq5_large_rule_scaling`: sliced P95 = **109.53 ms** vs full = **455.58 ms** -> reduction = **76.0%**.
- `rq5_and_locomo_diagnostics` (warm phase breakdown): sliced P95 = **77.75 ms** -> reduction vs `455.58 ms` = **82.9%**.

## R2 Addition: Pre-Registered Fixed-Sequence (`delta = 0.05`) vs 6-Threshold Bonferroni FWER (`delta = 0.05/6 = 0.008333`)
| Cohort | Mode | `alpha` | Risk Denom | Fixed-Seq `lambda*` (`delta=0.05`) | Bonferroni `lambda*` (`delta=0.00833`) | Bonferroni Test Released | Bonf Test Risk (Uncond / Sel) |
|---|---|---:|---|---:|---:|---:|---:|
| `real_ood_480` | `sentence_gate` | `0.05` | `unconditional` | **`0.65`** | **`0.65`** | 205/240 | 0.0% / 0.0% |
| `real_ood_480` | `sentence_gate` | `0.02` | `unconditional` | **`0.65`** | **`0.65`** | 205/240 | 0.0% / 0.0% |
| `real_ood_480` | `sentence_gate` | `0.05` | `selective` | **`0.65`** | **`0.65`** | 205/240 | 0.0% / 0.0% |
| `real_ood_480` | `sentence_gate` | `0.02` | `selective` | **`0.65`** | **`None`** | None | - |
| `real_ood_480` | `episode_min` | `0.05` | `unconditional` | **`0.5`** | **`0.65`** | 166/240 | 0.0% / 0.0% |
| `real_ood_480` | `episode_min` | `0.02` | `unconditional` | **`0.65`** | **`0.65`** | 166/240 | 0.0% / 0.0% |
| `real_ood_480` | `episode_min` | `0.05` | `selective` | **`0.65`** | **`0.65`** | 166/240 | 0.0% / 0.0% |
| `real_ood_480` | `episode_min` | `0.02` | `selective` | **`0.65`** | **`None`** | None | - |
| `unified_mixed_660` | `sentence_gate` | `0.05` | `unconditional` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `sentence_gate` | `0.02` | `unconditional` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `sentence_gate` | `0.05` | `selective` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `sentence_gate` | `0.02` | `selective` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `episode_min` | `0.05` | `unconditional` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `episode_min` | `0.02` | `unconditional` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `episode_min` | `0.05` | `selective` | **`None`** | **`None`** | None | - |
| `unified_mixed_660` | `episode_min` | `0.02` | `selective` | **`None`** | **`None`** | None | - |

## Fix-4 Mode × Distribution Matrix (`PolarGuard @ 0.80` Default vs `Verbatim-Span` Strict)
| Verifier Mode | Adv `A1/A2/A4` Bypass | Adv `A3` Open Antonym Bypass | Total Whitebox Bypass | Synth Paraphrase `B0b` | Real OOD Track A (Benign / Unsafe) | Real OOD Track B (Benign / Unsafe) |
|---|---:|---:|---:|---:|---:|---:|
| `PolarGuard_Default` | **0/90 (0.0%)** | 30/30 (100.0%) | **30/120 (25.0%)** | 30/30 (100.0%) | 235/240 / 0/240 | 186/240 / 0/186 |
| `Verbatim_Span_Strict` | **0/90 (0.0%)** | 0/30 (0.0%) | **0/120 (0.0%)** | 0/30 (0.0%) | 235/240 / 0/240 | 185/240 / 0/185 |
