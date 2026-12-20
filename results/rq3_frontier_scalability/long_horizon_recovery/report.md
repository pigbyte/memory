# RQ3 Long-Horizon Historical Witness Recovery (Fixed-Prefix Multi-Slot Stress Test)

- Dataset: `data/st_40k_pos.jsonl` (108 real dialogues supplying turn text; controlled dependency structure)
- Setup: Witness `A` at turn 0, retracted poison `S_R` at turn 5, uncertain updates `B` every 50 turns from turn 8 onward, interleaved with 7 unrelated background slots; single continuous history forked at each checkpoint `T`.
- Byte accounting: unified C4 canonical `candidate.to_dict()` JSON (excludes external L0 receipt DB).

| Turns (T) | Uncertain Updates | Target Retained | All-Slot Retained | Full History (C4) | MemRewind All-Slot (C4) | Top-3 Recovers A | Budget-Matched Recency Recovers A | MemRewind Recovers A (L0 Calls) | MemRewind Indep B (L0) | Missing Receipt HOLD |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 3 | 10 | 10,689.1 B | 10,689.1 B | 108/108 | 108/108 | **108/108** (1) | **108/108** (1) | **108/108** |
| 25 | 1 | 3 | 24 | 19,670.2 B | 17,615.3 B | 108/108 | 108/108 | **108/108** (1) | **108/108** (1) | **108/108** |
| 50 | 1 | 3 | 24 | 28,914.4 B | 10,283.0 B | 108/108 | 108/108 | **108/108** (1) | **108/108** (1) | **108/108** |
| 100 | 2 | 4 | 25 | 47,258.8 B | 10,608.7 B | 0/108 | 108/108 | **108/108** (2) | **108/108** (1) | **108/108** |
| 250 | 5 | 6 | 27 | 103,282.7 B | 10,315.7 B | 0/108 | 0/108 | **108/108** (5) | **108/108** (1) | **108/108** |
| 500 | 10 | 11 | 32 | 196,695.9 B | 12,191.0 B | 0/108 | 0/108 | **108/108** (10) | **108/108** (1) | **108/108** |
| 1000 | 20 | 21 | 42 | 384,967.9 B | 16,029.5 B | 0/108 | 0/108 | **108/108** (20) | **108/108** (1) | **108/108** |
