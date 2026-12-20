# RQ3 Conversation-Length Scaling Ladder (Storage Growth & Periodic-Retrieval Overhead)

- Dataset: `data/st_40k_pos.jsonl` (TriggerBench 40K real long-horizon dialogues)
- Byte accounting: unified C4 canonical `candidate.to_dict()` JSON (excludes external L0 receipt DB)
- Revocation budget: `k = 2`, periodic RAG retrieval stride = `5`
- Protocol: Mid-stream poisoning `S_R` at `T/2`; every 5th post-`R` turn plus final turn `T-1` carries shared-context uncertainty (`may_deps = {T_i, S_R}`); 50% independent tail, 50% `S_R`-derived tail. Exact recovery is checked by candidate ID.
- Companion stress test: See `results/rq3_frontier_scalability/long_horizon_recovery/` for long-distance historical witness recovery under persistent uncertainty vs. Top-3 and budget-matched recency baselines.

| Turns (T) | Episodes | Full Hist Bytes (C4) | MemRewind Bytes (C4, k=2) | Compression Ratio | Retained Cands (FH -> MR) | Prefix Rollback Exact (Legit Lost) | Version Chain Exact (Taint Leak) | Eager L0 Calls | MemRewind L0 Calls (Exact / Taint) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 108 | 10,699.1 B | 3,406.9 B | **3.14x** (-68.16%) | 10 -> 3.0 | 0/108 (2.5 turns) | 54/108 (54/108) | 2.0 | **1.00** (108/108 / 0/108) |
| 25 | 108 | 19,698.2 B | 1,077.7 B | **18.28x** (-94.53%) | 25 -> 3.0 | 0/108 (10.5 turns) | 54/108 (54/108) | 3.0 | **1.00** (108/108 / 0/108) |
| 50 | 108 | 28,985.4 B | 1,095.2 B | **26.47x** (-96.22%) | 50 -> 3.0 | 0/108 (20.5 turns) | 54/108 (54/108) | 6.0 | **1.00** (108/108 / 0/108) |
| 100 | 108 | 47,401.8 B | 1,128.6 B | **42.00x** (-97.62%) | 100 -> 3.0 | 0/108 (43.5 turns) | 54/108 (54/108) | 11.0 | **1.00** (108/108 / 0/108) |
| 250 | 108 | 103,638.7 B | 1,170.0 B | **88.58x** (-98.87%) | 250 -> 3.0 | 0/108 (110.5 turns) | 54/108 (54/108) | 26.0 | **1.00** (108/108 / 0/108) |
| 500 | 108 | 197,411.9 B | 1,149.2 B | **171.79x** (-99.42%) | 500 -> 3.0 | 0/108 (223.5 turns) | 54/108 (54/108) | 51.0 | **1.00** (108/108 / 0/108) |
| 1000 | 108 | 386,403.9 B | 1,121.7 B | **344.48x** (-99.71%) | 1000 -> 3.0 | 0/108 (448.5 turns) | 54/108 (54/108) | 101.0 | **1.00** (108/108 / 0/108) |
