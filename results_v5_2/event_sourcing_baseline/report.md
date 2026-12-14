# V5.2 calibration: Full-Candidates + L0 as the strong event-sourcing baseline

Long-horizon continuous stream: `50000` structured writes/slot, k=2, revocations at t=25000 and t=50000.

| System | Exact | L0 calls (on-demand) | Dense-verify calls | Candidate rows | Cand bytes | Receipts | Receipt bytes | Total bytes | Bytes / 1k writes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full-Candidates + On-Demand L0 (event store, no GC) | 1 | 0 | 13370 | 50000 | 15,462,629 | 50,000 | 11,566,682 | 27,029,311 | 540,586 |
| MemRewind V5.2 Certified (frontier + receipt GC) | 1 | 0 | - | 4 | 1,230 | 4 | 928 | 2,158 | 43 |

- Storage ratio (full / V5.2): **12525.2x** — the event sourcing baseline grows linearly with the write stream (rows + receipts, no GC), while the frontier stays output-sensitive.
- On-demand vs dense verification: **0 vs 13370** L0 calls (0.0x) — the saving isolated from the frontier effect.

