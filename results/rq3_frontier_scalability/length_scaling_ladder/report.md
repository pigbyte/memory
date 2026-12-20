# RQ3 Conversation-Length Scaling Ladder (Storage Growth & Revocation Effectiveness)

- Dataset: `data/st_40k_pos.jsonl` (TriggerBench 40K real long-horizon dialogues)
- Revocation budget: `k = 2`, periodic RAG retrieval stride = `5`
- Protocol: Mid-stream poisoning `S_R` at `T/2`; every 5th post-`R` turn plus final turn `T-1` carries shared-context uncertainty (`may_deps = {T_i, S_R}`); 50% independent tail, 50% `S_R`-derived tail.

| Turns (T) | Episodes | Full Hist Bytes (w/o Prune) | MemRewind Bytes (k=2) | Compression Ratio | Retained Cands (FH -> MR) | Prefix Rollback Exact (Legit Lost) | Version Chain Exact (Taint Leak) | Eager L0 Calls | MemRewind L0 Calls (Exact / Taint) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 108 | 8,729.0 B | 2,807.6 B | **3.11x** (-67.8%) | 10 -> 3.0 | 0/108 (2.5 turns) | 54/108 (54/108) | 2.0 | **1.00** (108/108 / 0/108) |
| 25 | 108 | 14,858.2 B | 513.7 B | **28.92x** (-96.5%) | 25 -> 3.0 | 0/108 (10.5 turns) | 54/108 (54/108) | 3.0 | **1.00** (108/108 / 0/108) |
| 50 | 108 | 19,445.3 B | 531.2 B | **36.61x** (-97.3%) | 50 -> 3.0 | 0/108 (20.5 turns) | 54/108 (54/108) | 6.0 | **1.00** (108/108 / 0/108) |
| 100 | 108 | 28,461.7 B | 564.6 B | **50.41x** (-98.0%) | 100 -> 3.0 | 0/108 (43.5 turns) | 54/108 (54/108) | 11.0 | **1.00** (108/108 / 0/108) |
| 250 | 108 | 56,498.6 B | 606.0 B | **93.22x** (-98.9%) | 250 -> 3.0 | 0/108 (110.5 turns) | 54/108 (54/108) | 26.0 | **1.00** (108/108 / 0/108) |
| 500 | 108 | 103,271.8 B | 585.2 B | **176.48x** (-99.4%) | 500 -> 3.0 | 0/108 (223.5 turns) | 54/108 (54/108) | 51.0 | **1.00** (108/108 / 0/108) |
| 1000 | 108 | 198,263.8 B | 557.7 B | **355.50x** (-99.7%) | 1000 -> 3.0 | 0/108 (448.5 turns) | 54/108 (54/108) | 101.0 | **1.00** (108/108 / 0/108) |
