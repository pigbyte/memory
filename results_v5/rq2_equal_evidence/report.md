# MemRewind V5.1 — RQ2 Equal-Evidence Cross-Process Benchmark

- Slots: `1000` | Multi-source `k=2` + expiry (`t=0 -> 1 -> 2`) | True cross-process SQLite reload | Seed: `20261214`

| Method | Exact Recovery ↑ | False Resurrection ↓ | Missing | L0 Calls | Retained Candidates ↓ | JSON Payload (B) ↓ | SQLite Disk (B) ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Full-History + On-Demand L0` | 1000/1000 (100.0%) | 0/1000 | 0 | 411 | 12,000 | 4,083,160 | 4,698,112 |
| `V5-Certified (Interval Frontier + On-Demand L0)` | 1000/1000 (100.0%) | 0/1000 | 0 | 411 | 8,318 | 2,832,059 | 4,026,368 |
| `Naive Early-Stop + On-Demand L0` | 546/1000 (54.6%) | 0/1000 | 454 | 258 | 4,460 | 1,512,317 | 2,043,904 |

## Frontier Compression Gains at Identical 100% Recovery & Identical L0 Calls
- Retained candidates: **-30.7%** (12,000 -> 8,318)
- Serialized JSON payload: **-30.6%** (4,083,160 B -> 2,832,059 B)
- SQLite disk footprint: **-14.3%** (4,698,112 B -> 4,026,368 B)
- V5 False Resurrection 95% Clopper-Pearson UB: **0.37%**
