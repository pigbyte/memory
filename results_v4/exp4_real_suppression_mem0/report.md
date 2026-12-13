# Exp-4: Real-Backend Suppression Falsifiability + Mem0 v2.2.1 White-Box Attribution + Coverage Audit (`n=30`)

## Part 4A: Paired Clean vs. Poisoned Real-Backend Suppression Harm
| Backend (`n=30` paired) | Clean Exact ↑ | Poison Exact ↑ | Real Suppression Rate (`95% CI`) | Poison Missed | Poison Wrong | Naive-Del Plan Exists | Naive-Del Params Exact ↑ | Naive-Del False Release ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Mem0 v2.2.1 + Qdrant` | 100.0% | 0.0% | **100.0%** (`30/30`, (88.4, 100.0)) | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| `Rolling-Summary (SQLite)` | 100.0% | 6.7% | **93.3%** (`28/30`, (77.9, 99.2)) | 93.3% | 0.0% | 0.0% | 0.0% | 0.0% |
| **`MemRewind-Full`** (Tier-0) | — | — | — | — | — | **100.0%** | **100.0%** | **0.0%** (`Hold 0.0%`) |

## Part 4B: `Mem0 v2.2.1` White-Box Write-Path Failure Attribution (`mem0/memory/main.py` Instrumented + Cold Restart)
| Failure Cause | Default API (`metadata=None`) | Explicit `metadata={source_id}` |
|---|---:|---:|
| 1. Missing `source_id` Metadata in Vector Payload | **100.0%** (30/30) | 0.0% (0/30) |
| 2. Phase 5 MD5 Text-Hash Dedup Skip | 0.0% (0/30) | 0.0% (0/30) |
| 3. Phase 0/2 Single-Extract Multi-Source Fusion / Attribution Leak | **93.3%** (28/30) | **63.3%** (19/30) |
| 4. Phase 1/2 Overwrite or Suppression Drop (`Thursday` lost at write) | **50.0%** (15/30) | **36.7%** (11/30) |
| 5. Top-K Search Miss (stored in cold Qdrant, missed in Top-4) | 0.0% (0/30) | 0.0% (0/30) |
| Poison (`Friday`) Leak AFTER Exact `source_id='S_R'` Metadata Delete | — | **63.3%** (19/30) |

## Part 4C: Real Structured-Input Coverage Audit (0 LLM Calls)
| Task Suite | Tier-0 Structured % | Slow-Path Dialogue % | Scope Breakdown |
|---|---:|---:|---|
| RQ1 / Exp-2 Typed Enterprise Workflows (11 slots/ep, 60 eps) | 63.6% | 36.4% | 7 critical schema fields + GuardTable rule params typed at Tier-0; 4 chatter/external notes fall back to slow path |
| RQ2 / Cross-Template Mixed Digest Workflows (4 models x 125) | 33.3% | 66.7% | Entity deadline/policy structured; multi-clause policy memos & free-form notes stay in Slow-Path QDR |
| Real Conversational LoCoMo10 (10 convs, 1986 QAs) | 0.0% | 100.0% | Pure free dialogue (Cat1-4=1540, Temp Cat2=321): 100% routed to Slow-Path out-of-band anchors |
