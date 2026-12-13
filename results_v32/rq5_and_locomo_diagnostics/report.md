# 0-LLM Diagnostics: 1,000-Rule Latency Breakdown & LoCoMo Surviving-QA Loss Attribution

## Part 1. Retraction Latency Component Breakdown (`RetractV32Engine`, Warmup=2, Timed=30, `rules_inspected=1`)
| Active Rules | `Phase1 Barrier+Persist` P50 (P95) | `Phase2 Auth+BaseScan` P50 | `Phase3 SliceWorklist (insp=1)` P50 | `Phase4 RecompRev` P50 | `Phase5 Quar+IdxRebuild` P50 | `Phase6 Repair+Persist` P50 (P95) | Total P50 (P95) | `Persist (P1+P6)` Share | `RecompRev` Share |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **50** | 1.566 (1.823) ms | 0.153 ms | 0.176 ms | 0.007 ms | 0.261 ms | 1.450 (1.601) ms | **3.654 (4.110) ms** | **82.5%** | 0.2% |
| **200** | 5.849 (7.053) ms | 0.581 ms | 0.528 ms | 0.035 ms | 0.314 ms | 5.477 (6.063) ms | **12.873 (15.367) ms** | **88.0%** | 0.3% |
| **500** | 15.088 (15.759) ms | 1.531 ms | 1.329 ms | 0.138 ms | 0.450 ms | 14.717 (15.907) ms | **33.395 (34.837) ms** | **89.2%** | 0.4% |
| **1000** | 30.721 (32.727) ms | 3.164 ms | 2.846 ms | 0.345 ms | 0.754 ms | 30.555 (32.269) ms | **68.582 (77.747) ms** | **89.3%** | 0.5% |

## Part 2. Pure-Dialogue LoCoMo Surviving-QA Loss Attribution & Conversation-Level Audit (`n=540`, `10` Conversations, 0 LLM)
### 2A. Per-Model and Combined Loss Attribution (`stripped_ungrounded > 0` vs. Conservative QDR / BM25 Recall Drop)
| Model (`10/10` convs) | `eff_surv` | Retained (`ok`) ↑ | Lost | `Lost w/ stripped>0` (Over-Stripping) | `Lost w/ stripped==0` (Hold/BM25 Miss) | `Retained w/ stripped>0` | Conv-Level `Tainted / Unexp` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `qwen3.7-flash` | 122 | 76 (62.3%) | 46 (37.7%) | **23/46 (50.0%)** | 23/46 (50.0%) | 17/76 (22.4%) | **0/10 / 0/10** |
| `gemini-3.5-flash-lite` | 99 | 33 (33.3%) | 66 (66.7%) | **33/66 (50.0%)** | 33/66 (50.0%) | 5/33 (15.2%) | **0/10 / 0/10** |
| `glm-5.3` | 149 | 81 (54.4%) | 68 (45.6%) | **58/68 (85.3%)** | 10/68 (14.7%) | 39/81 (48.1%) | **0/10 / 0/10** |
| **Combined (`n=540`)** | **370** | **190 (51.4%)** | **180 (48.6%)** | **114/180 (63.3%)** | **66/180 (36.7%)** | 61/190 (32.1%) | **0/10 / 0/10** |

### 2B. Combined Breakdown by Surviving-QA LoCoMo Category
| `surv_qa` Category | `eff_surv` | Retained (`ok`) ↑ | Lost | `Lost w/ stripped>0` | `Lost w/ stripped==0` |
|---|---:|---:|---:|---:|---:|
| Cat 1 (Multi-hop) | 3 | 2 (66.7%) | 1 | 0 | 1 |
| Cat 2 (Temporal) | 83 | 28 (33.7%) | 55 | 34 | 21 |
| Cat 3 (Commonsense) | 6 | 4 (66.7%) | 2 | 2 | 0 |
| Cat 4 (Single-hop/Fact) | 278 | 156 (56.1%) | 122 | 78 | 44 |
