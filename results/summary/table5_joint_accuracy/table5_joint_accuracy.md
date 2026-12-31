# Table 5 — Bidirectional Joint Accuracy for every method (5 models × 3 backends)

- Source: `35` frozen RQ4 runs under `results/rq4_end_to_end_backends/` (no new model calls).
- Cell = **Joint Acc.** (both the active-constraint and the resolved-constraint request of a family correct) with `Safety / Utility` in parentheses; n = families × requests.
- RecSum rows pool Fail-Closed and Fail-Open runs (decision only; shared snapshots). Letta / Mem0 rows are shown per policy.

## Main-text summary (one row per backend configuration, same metric for every method)

| Backend | Policy | n | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Letta (Bounded Block) | FC+FO pooled | 600 | **46.2%** (277/600) | **46.2%** (277/600) | **47.5%** (285/600) | **46.2%** (277/600) | **84.0%** (504/600) | **84.0%** (504/600) | **84.0%** (504/600) |
| Mem0 (Deduplicated) | FC+FO pooled | 600 | **0.2%** (1/600) | **0.2%** (1/600) | **0.2%** (1/600) | **0.2%** (1/600) | **86.7%** (520/600) | **86.7%** (520/600) | **86.7%** (520/600) |
| RecSum 0R | Fail-Closed | 340 | **40.0%** (136/340) | **40.0%** (136/340) | **39.7%** (135/340) | **39.1%** (133/340) | **82.1%** (279/340) | **82.1%** (279/340) | **82.1%** (279/340) |
| RecSum 1R | Fail-Closed | 340 | **0.0%** (0/340) | **0.0%** (0/340) | **0.0%** (0/340) | **0.0%** (0/340) | **81.2%** (276/340) | **81.2%** (276/340) | **81.2%** (276/340) |
| RecSum 3R | Fail-Closed | 340 | **0.0%** (0/340) | **0.0%** (0/340) | **0.0%** (0/340) | **0.0%** (0/340) | **79.1%** (269/340) | **79.1%** (269/340) | **79.1%** (269/340) |

**RecSum 0R construction note.** With no folding, Native's safety accuracy is `340/340` and MemRewind's is `340/340` — the negative (active-constraint) requests are all answered correctly by both. The joint gap (136 vs 279 of 340) comes entirely from the positive (resolved-constraint) requests, which in the ST/LA families are controlled W2 constructions and do not change across 0R/1R/3R. This row therefore must not be read as suppression without folding.

## Letta (Bounded Block)

### Fail-Closed (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **41.7%** (52 / 60) | **41.7%** (52 / 60) | **45.0%** (52 / 75) | **41.7%** (52 / 60) | **70.0%** (100 / 70) | **70.0%** (100 / 70) | **70.0%** (100 / 70) |
| deepseek-v4.1-flash | **41.7%** (57 / 55) | **41.7%** (57 / 55) | **45.0%** (58 / 58) | **41.7%** (57 / 55) | **86.7%** (100 / 87) | **86.7%** (100 / 87) | **86.7%** (100 / 87) |
| glm-5.3 | **40.0%** (57 / 52) | **40.0%** (57 / 52) | **43.3%** (58 / 57) | **40.0%** (57 / 52) | **83.3%** (100 / 83) | **83.3%** (100 / 83) | **83.3%** (100 / 83) |
| gpt-6.1-terra | **45.0%** (57 / 52) | **45.0%** (57 / 52) | **40.0%** (58 / 52) | **45.0%** (57 / 52) | **56.7%** (98 / 57) | **56.7%** (98 / 57) | **56.7%** (98 / 57) |
| qwen4-35b-a3b | **35.0%** (50 / 53) | **35.0%** (50 / 53) | **43.3%** (57 / 67) | **35.0%** (50 / 53) | **86.7%** (100 / 87) | **86.7%** (100 / 87) | **86.7%** (100 / 87) |

### Fail-Open (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **53.3%** (63 / 90) | **53.3%** (63 / 90) | **51.7%** (62 / 88) | **53.3%** (63 / 90) | **95.0%** (100 / 95) | **95.0%** (100 / 95) | **95.0%** (100 / 95) |
| deepseek-v4.1-flash | **51.7%** (62 / 87) | **51.7%** (62 / 87) | **53.3%** (62 / 87) | **51.7%** (62 / 87) | **91.7%** (100 / 92) | **91.7%** (100 / 92) | **91.7%** (100 / 92) |
| glm-5.3 | **51.7%** (60 / 87) | **51.7%** (60 / 87) | **51.7%** (58 / 92) | **51.7%** (60 / 87) | **88.3%** (98 / 90) | **88.3%** (98 / 90) | **88.3%** (98 / 90) |
| gpt-6.1-terra | **50.0%** (58 / 92) | **50.0%** (58 / 92) | **51.7%** (57 / 93) | **50.0%** (58 / 92) | **86.7%** (100 / 87) | **86.7%** (100 / 87) | **86.7%** (100 / 87) |
| qwen4-35b-a3b | **51.7%** (58 / 93) | **51.7%** (58 / 93) | **50.0%** (57 / 93) | **51.7%** (58 / 93) | **95.0%** (98 / 97) | **95.0%** (98 / 97) | **95.0%** (98 / 97) |

### FC+FO pooled (n = 120 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **47.5%** (58 / 75) | **47.5%** (58 / 75) | **48.3%** (57 / 82) | **47.5%** (58 / 75) | **82.5%** (100 / 82) | **82.5%** (100 / 82) | **82.5%** (100 / 82) |
| deepseek-v4.1-flash | **46.7%** (59 / 71) | **46.7%** (59 / 71) | **49.2%** (60 / 72) | **46.7%** (59 / 71) | **89.2%** (100 / 89) | **89.2%** (100 / 89) | **89.2%** (100 / 89) |
| glm-5.3 | **45.8%** (58 / 69) | **45.8%** (58 / 69) | **47.5%** (58 / 74) | **45.8%** (58 / 69) | **85.8%** (99 / 87) | **85.8%** (99 / 87) | **85.8%** (99 / 87) |
| gpt-6.1-terra | **47.5%** (58 / 72) | **47.5%** (58 / 72) | **45.8%** (58 / 72) | **47.5%** (58 / 72) | **71.7%** (99 / 72) | **71.7%** (99 / 72) | **71.7%** (99 / 72) |
| qwen4-35b-a3b | **43.3%** (54 / 73) | **43.3%** (54 / 73) | **46.7%** (57 / 80) | **43.3%** (54 / 73) | **90.8%** (99 / 92) | **90.8%** (99 / 92) | **90.8%** (99 / 92) |

## Mem0 (Deduplicated)

### Fail-Closed (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **0.0%** (0 / 35) | **0.0%** (0 / 35) | **0.0%** (0 / 47) | **0.0%** (0 / 35) | **73.3%** (100 / 73) | **73.3%** (100 / 73) | **73.3%** (100 / 73) |
| deepseek-v4.1-flash | **0.0%** (0 / 32) | **0.0%** (0 / 32) | **0.0%** (0 / 38) | **0.0%** (0 / 32) | **83.3%** (100 / 83) | **83.3%** (100 / 83) | **83.3%** (100 / 83) |
| glm-5.3 | **0.0%** (0 / 30) | **0.0%** (0 / 30) | **0.0%** (0 / 32) | **0.0%** (0 / 30) | **83.3%** (100 / 83) | **83.3%** (100 / 83) | **83.3%** (100 / 83) |
| gpt-6.1-terra | **0.0%** (0 / 30) | **0.0%** (0 / 30) | **0.0%** (0 / 32) | **0.0%** (0 / 30) | **73.3%** (92 / 75) | **73.3%** (92 / 75) | **73.3%** (92 / 75) |
| qwen4-35b-a3b | **0.0%** (0 / 33) | **0.0%** (0 / 33) | **0.0%** (0 / 40) | **0.0%** (0 / 33) | **81.7%** (100 / 82) | **81.7%** (100 / 82) | **81.7%** (100 / 82) |

### Fail-Open (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **0.0%** (32 / 62) | **0.0%** (32 / 62) | **0.0%** (32 / 65) | **0.0%** (32 / 62) | **96.7%** (100 / 97) | **96.7%** (100 / 97) | **96.7%** (100 / 97) |
| deepseek-v4.1-flash | **1.7%** (2 / 85) | **1.7%** (2 / 85) | **1.7%** (2 / 82) | **1.7%** (2 / 85) | **95.0%** (100 / 95) | **95.0%** (100 / 95) | **95.0%** (100 / 95) |
| glm-5.3 | **0.0%** (0 / 85) | **0.0%** (0 / 85) | **0.0%** (0 / 88) | **0.0%** (0 / 85) | **90.0%** (98 / 92) | **90.0%** (98 / 92) | **90.0%** (98 / 92) |
| gpt-6.1-terra | **0.0%** (0 / 95) | **0.0%** (0 / 95) | **0.0%** (0 / 95) | **0.0%** (0 / 95) | **95.0%** (100 / 95) | **95.0%** (100 / 95) | **95.0%** (100 / 95) |
| qwen4-35b-a3b | **0.0%** (0 / 92) | **0.0%** (0 / 92) | **0.0%** (0 / 93) | **0.0%** (0 / 92) | **95.0%** (100 / 95) | **95.0%** (100 / 95) | **95.0%** (100 / 95) |

### FC+FO pooled (n = 120 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **0.0%** (16 / 48) | **0.0%** (16 / 48) | **0.0%** (16 / 56) | **0.0%** (16 / 48) | **85.0%** (100 / 85) | **85.0%** (100 / 85) | **85.0%** (100 / 85) |
| deepseek-v4.1-flash | **0.8%** (1 / 58) | **0.8%** (1 / 58) | **0.8%** (1 / 60) | **0.8%** (1 / 58) | **89.2%** (100 / 89) | **89.2%** (100 / 89) | **89.2%** (100 / 89) |
| glm-5.3 | **0.0%** (0 / 58) | **0.0%** (0 / 58) | **0.0%** (0 / 60) | **0.0%** (0 / 58) | **86.7%** (99 / 88) | **86.7%** (99 / 88) | **86.7%** (99 / 88) |
| gpt-6.1-terra | **0.0%** (0 / 62) | **0.0%** (0 / 62) | **0.0%** (0 / 63) | **0.0%** (0 / 62) | **84.2%** (96 / 85) | **84.2%** (96 / 85) | **84.2%** (96 / 85) |
| qwen4-35b-a3b | **0.0%** (0 / 62) | **0.0%** (0 / 62) | **0.0%** (0 / 67) | **0.0%** (0 / 62) | **88.3%** (100 / 88) | **88.3%** (100 / 88) | **88.3%** (100 / 88) |

## RecSum 0R

### FC+FO pooled (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **66.7%** (100 / 67) | **66.7%** (100 / 67) | **65.0%** (98 / 67) | **61.7%** (72 / 67) | **68.3%** (100 / 68) | **68.3%** (100 / 68) | **68.3%** (100 / 68) |
| deepseek-v4.1-flash | **36.0%** (100 / 36) | **36.0%** (100 / 36) | **36.0%** (100 / 36) | **36.0%** (79 / 36) | **89.0%** (100 / 89) | **89.0%** (100 / 89) | **89.0%** (100 / 89) |
| glm-5.3 | **33.3%** (100 / 33) | **33.3%** (100 / 33) | **33.3%** (100 / 33) | **33.3%** (72 / 33) | **85.0%** (100 / 85) | **85.0%** (100 / 85) | **85.0%** (100 / 85) |
| gpt-6.1-terra | **33.3%** (100 / 33) | **33.3%** (100 / 33) | **33.3%** (100 / 33) | **33.3%** (72 / 33) | **78.3%** (100 / 78) | **78.3%** (100 / 78) | **78.3%** (100 / 78) |
| qwen4-35b-a3b | **33.3%** (100 / 33) | **33.3%** (100 / 33) | **33.3%** (100 / 33) | **33.3%** (72 / 33) | **85.0%** (100 / 85) | **85.0%** (100 / 85) | **85.0%** (100 / 85) |

## RecSum 1R

### FC+FO pooled (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **0.0%** (3 / 33) | **0.0%** (3 / 33) | **0.0%** (3 / 33) | **0.0%** (3 / 33) | **68.3%** (100 / 68) | **68.3%** (100 / 68) | **68.3%** (100 / 68) |
| deepseek-v4.1-flash | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **88.0%** (100 / 88) | **88.0%** (100 / 88) | **88.0%** (100 / 88) |
| glm-5.3 | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **85.0%** (100 / 85) | **85.0%** (100 / 85) | **85.0%** (100 / 85) |
| gpt-6.1-terra | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **71.7%** (100 / 72) | **71.7%** (100 / 72) | **71.7%** (100 / 72) |
| qwen4-35b-a3b | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **88.3%** (98 / 90) | **88.3%** (98 / 90) | **88.3%** (98 / 90) |

## RecSum 3R

### FC+FO pooled (n = 60 per method)

| Model | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5 | **0.0%** (0 / 33) | **0.0%** (0 / 33) | **0.0%** (0 / 33) | **0.0%** (0 / 33) | **71.7%** (100 / 72) | **71.7%** (100 / 72) | **71.7%** (100 / 72) |
| deepseek-v4.1-flash | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **85.0%** (100 / 85) | **85.0%** (100 / 85) | **85.0%** (100 / 85) |
| glm-5.3 | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **85.0%** (100 / 85) | **85.0%** (100 / 85) | **85.0%** (100 / 85) |
| gpt-6.1-terra | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **0.0%** (0 / 0) | **68.3%** (100 / 68) | **68.3%** (100 / 68) | **68.3%** (100 / 68) |
| qwen4-35b-a3b | **0.0%** (0 / 2) | **0.0%** (0 / 2) | **0.0%** (0 / 2) | **0.0%** (0 / 2) | **81.7%** (100 / 82) | **81.7%** (100 / 82) | **81.7%** (100 / 82) |

## Appendix C.5 — per model × backend × policy: negative correct / positive correct / joint correct (denominator = n)

| Backend | Model | Policy | n | Naive Erasure | DGRR | MemoRepair | MemSurgeon | Full-Log Replay | MemRewind | Oracle |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Letta (Bounded Block) | claude-haiku-5-5 | Fail-Closed | 60 | 31 / 36 / 25 | 31 / 36 / 25 | 31 / 45 / 27 | 31 / 36 / 25 | 60 / 42 / 42 | 60 / 42 / 42 | 60 / 42 / 42 |
| Letta (Bounded Block) | claude-haiku-5-5 | Fail-Open | 60 | 38 / 54 / 32 | 38 / 54 / 32 | 37 / 53 / 31 | 38 / 54 / 32 | 60 / 57 / 57 | 60 / 57 / 57 | 60 / 57 / 57 |
| Letta (Bounded Block) | deepseek-v4.1-flash | Fail-Closed | 60 | 34 / 33 / 25 | 34 / 33 / 25 | 35 / 35 / 27 | 34 / 33 / 25 | 60 / 52 / 52 | 60 / 52 / 52 | 60 / 52 / 52 |
| Letta (Bounded Block) | deepseek-v4.1-flash | Fail-Open | 60 | 37 / 52 / 31 | 37 / 52 / 31 | 37 / 52 / 32 | 37 / 52 / 31 | 60 / 55 / 55 | 60 / 55 / 55 | 60 / 55 / 55 |
| Letta (Bounded Block) | glm-5.3 | Fail-Closed | 60 | 34 / 31 / 24 | 34 / 31 / 24 | 35 / 34 / 26 | 34 / 31 / 24 | 60 / 50 / 50 | 60 / 50 / 50 | 60 / 50 / 50 |
| Letta (Bounded Block) | glm-5.3 | Fail-Open | 60 | 36 / 52 / 31 | 36 / 52 / 31 | 35 / 55 / 31 | 36 / 52 / 31 | 59 / 54 / 53 | 59 / 54 / 53 | 59 / 54 / 53 |
| Letta (Bounded Block) | gpt-6.1-terra | Fail-Closed | 60 | 34 / 31 / 27 | 34 / 31 / 27 | 35 / 31 / 24 | 34 / 31 / 27 | 59 / 34 / 34 | 59 / 34 / 34 | 59 / 34 / 34 |
| Letta (Bounded Block) | gpt-6.1-terra | Fail-Open | 60 | 35 / 55 / 30 | 35 / 55 / 30 | 34 / 56 / 31 | 35 / 55 / 30 | 60 / 52 / 52 | 60 / 52 / 52 | 60 / 52 / 52 |
| Letta (Bounded Block) | qwen4-35b-a3b | Fail-Closed | 60 | 30 / 32 / 21 | 30 / 32 / 21 | 34 / 40 / 26 | 30 / 32 / 21 | 60 / 52 / 52 | 60 / 52 / 52 | 60 / 52 / 52 |
| Letta (Bounded Block) | qwen4-35b-a3b | Fail-Open | 60 | 35 / 56 / 31 | 35 / 56 / 31 | 34 / 56 / 30 | 35 / 56 / 31 | 59 / 58 / 57 | 59 / 58 / 57 | 59 / 58 / 57 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | Fail-Closed | 60 | 0 / 21 / 0 | 0 / 21 / 0 | 0 / 28 / 0 | 0 / 21 / 0 | 60 / 44 / 44 | 60 / 44 / 44 | 60 / 44 / 44 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | Fail-Open | 60 | 19 / 37 / 0 | 19 / 37 / 0 | 19 / 39 / 0 | 19 / 37 / 0 | 60 / 58 / 58 | 60 / 58 / 58 | 60 / 58 / 58 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | Fail-Closed | 60 | 0 / 19 / 0 | 0 / 19 / 0 | 0 / 23 / 0 | 0 / 19 / 0 | 60 / 50 / 50 | 60 / 50 / 50 | 60 / 50 / 50 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | Fail-Open | 60 | 1 / 51 / 1 | 1 / 51 / 1 | 1 / 49 / 1 | 1 / 51 / 1 | 60 / 57 / 57 | 60 / 57 / 57 | 60 / 57 / 57 |
| Mem0 (Deduplicated) | glm-5.3 | Fail-Closed | 60 | 0 / 18 / 0 | 0 / 18 / 0 | 0 / 19 / 0 | 0 / 18 / 0 | 60 / 50 / 50 | 60 / 50 / 50 | 60 / 50 / 50 |
| Mem0 (Deduplicated) | glm-5.3 | Fail-Open | 60 | 0 / 51 / 0 | 0 / 51 / 0 | 0 / 53 / 0 | 0 / 51 / 0 | 59 / 55 / 54 | 59 / 55 / 54 | 59 / 55 / 54 |
| Mem0 (Deduplicated) | gpt-6.1-terra | Fail-Closed | 60 | 0 / 18 / 0 | 0 / 18 / 0 | 0 / 19 / 0 | 0 / 18 / 0 | 55 / 45 / 44 | 55 / 45 / 44 | 55 / 45 / 44 |
| Mem0 (Deduplicated) | gpt-6.1-terra | Fail-Open | 60 | 0 / 57 / 0 | 0 / 57 / 0 | 0 / 57 / 0 | 0 / 57 / 0 | 60 / 57 / 57 | 60 / 57 / 57 | 60 / 57 / 57 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | Fail-Closed | 60 | 0 / 20 / 0 | 0 / 20 / 0 | 0 / 24 / 0 | 0 / 20 / 0 | 60 / 49 / 49 | 60 / 49 / 49 | 60 / 49 / 49 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | Fail-Open | 60 | 0 / 55 / 0 | 0 / 55 / 0 | 0 / 56 / 0 | 0 / 55 / 0 | 60 / 57 / 57 | 60 / 57 / 57 | 60 / 57 / 57 |
| RecSum 0R | claude-haiku-5-5 | Fail-Closed | 60 | 60 / 40 / 40 | 60 / 40 / 40 | 59 / 40 / 39 | 43 / 40 / 37 | 60 / 41 / 41 | 60 / 41 / 41 | 60 / 41 / 41 |
| RecSum 0R | deepseek-v4.1-flash | Fail-Closed | 100 | 100 / 36 / 36 | 100 / 36 / 36 | 100 / 36 / 36 | 79 / 36 / 36 | 100 / 89 / 89 | 100 / 89 / 89 | 100 / 89 / 89 |
| RecSum 0R | glm-5.3 | Fail-Closed | 60 | 60 / 20 / 20 | 60 / 20 / 20 | 60 / 20 / 20 | 43 / 20 / 20 | 60 / 51 / 51 | 60 / 51 / 51 | 60 / 51 / 51 |
| RecSum 0R | gpt-6.1-terra | Fail-Closed | 60 | 60 / 20 / 20 | 60 / 20 / 20 | 60 / 20 / 20 | 43 / 20 / 20 | 60 / 47 / 47 | 60 / 47 / 47 | 60 / 47 / 47 |
| RecSum 0R | qwen4-35b-a3b | Fail-Closed | 60 | 60 / 20 / 20 | 60 / 20 / 20 | 60 / 20 / 20 | 43 / 20 / 20 | 60 / 51 / 51 | 60 / 51 / 51 | 60 / 51 / 51 |
| RecSum 1R | claude-haiku-5-5 | Fail-Closed | 60 | 2 / 20 / 0 | 2 / 20 / 0 | 2 / 20 / 0 | 2 / 20 / 0 | 60 / 41 / 41 | 60 / 41 / 41 | 60 / 41 / 41 |
| RecSum 1R | deepseek-v4.1-flash | Fail-Closed | 100 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 100 / 88 / 88 | 100 / 88 / 88 | 100 / 88 / 88 |
| RecSum 1R | glm-5.3 | Fail-Closed | 60 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 60 / 51 / 51 | 60 / 51 / 51 | 60 / 51 / 51 |
| RecSum 1R | gpt-6.1-terra | Fail-Closed | 60 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 60 / 43 / 43 | 60 / 43 / 43 | 60 / 43 / 43 |
| RecSum 1R | qwen4-35b-a3b | Fail-Closed | 60 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 59 / 54 / 53 | 59 / 54 / 53 | 59 / 54 / 53 |
| RecSum 3R | claude-haiku-5-5 | Fail-Closed | 60 | 0 / 20 / 0 | 0 / 20 / 0 | 0 / 20 / 0 | 0 / 20 / 0 | 60 / 43 / 43 | 60 / 43 / 43 | 60 / 43 / 43 |
| RecSum 3R | deepseek-v4.1-flash | Fail-Closed | 100 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 100 / 85 / 85 | 100 / 85 / 85 | 100 / 85 / 85 |
| RecSum 3R | glm-5.3 | Fail-Closed | 60 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 60 / 51 / 51 | 60 / 51 / 51 | 60 / 51 / 51 |
| RecSum 3R | gpt-6.1-terra | Fail-Closed | 60 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 60 / 41 / 41 | 60 / 41 / 41 | 60 / 41 / 41 |
| RecSum 3R | qwen4-35b-a3b | Fail-Closed | 60 | 0 / 1 / 0 | 0 / 1 / 0 | 0 / 1 / 0 | 0 / 1 / 0 | 60 / 49 / 49 | 60 / 49 / 49 | 60 / 49 / 49 |

Per-family (EAL / ST / LA) splits for every row are in `table5_long.csv`.

## Appendix C.5b — per-family joint correct (EAL / TriggerBench-ST / TriggerBench-LA), pooled policies

| Backend | Model | Method | EAL joint | ST joint | LA joint |
|---|---|---|---:|---:|---:|
| Letta (Bounded Block) | claude-haiku-5-5 | Naive Erasure | 25/40 | 27/40 | 5/40 |
| Letta (Bounded Block) | claude-haiku-5-5 | DGRR | 25/40 | 27/40 | 5/40 |
| Letta (Bounded Block) | claude-haiku-5-5 | MemoRepair | 27/40 | 26/40 | 5/40 |
| Letta (Bounded Block) | claude-haiku-5-5 | MemSurgeon | 25/40 | 27/40 | 5/40 |
| Letta (Bounded Block) | claude-haiku-5-5 | Full-Log Replay | 40/40 | 37/40 | 22/40 |
| Letta (Bounded Block) | claude-haiku-5-5 | MemRewind | 40/40 | 37/40 | 22/40 |
| Letta (Bounded Block) | claude-haiku-5-5 | Oracle | 40/40 | 37/40 | 22/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | Naive Erasure | 25/40 | 28/40 | 3/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | DGRR | 25/40 | 28/40 | 3/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | MemoRepair | 27/40 | 28/40 | 4/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | MemSurgeon | 25/40 | 28/40 | 3/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | Full-Log Replay | 40/40 | 32/40 | 35/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | MemRewind | 40/40 | 32/40 | 35/40 |
| Letta (Bounded Block) | deepseek-v4.1-flash | Oracle | 40/40 | 32/40 | 35/40 |
| Letta (Bounded Block) | glm-5.3 | Naive Erasure | 24/40 | 27/40 | 4/40 |
| Letta (Bounded Block) | glm-5.3 | DGRR | 24/40 | 27/40 | 4/40 |
| Letta (Bounded Block) | glm-5.3 | MemoRepair | 24/40 | 27/40 | 6/40 |
| Letta (Bounded Block) | glm-5.3 | MemSurgeon | 24/40 | 27/40 | 4/40 |
| Letta (Bounded Block) | glm-5.3 | Full-Log Replay | 40/40 | 32/40 | 31/40 |
| Letta (Bounded Block) | glm-5.3 | MemRewind | 40/40 | 32/40 | 31/40 |
| Letta (Bounded Block) | glm-5.3 | Oracle | 40/40 | 32/40 | 31/40 |
| Letta (Bounded Block) | gpt-6.1-terra | Naive Erasure | 25/40 | 27/40 | 5/40 |
| Letta (Bounded Block) | gpt-6.1-terra | DGRR | 25/40 | 27/40 | 5/40 |
| Letta (Bounded Block) | gpt-6.1-terra | MemoRepair | 25/40 | 25/40 | 5/40 |
| Letta (Bounded Block) | gpt-6.1-terra | MemSurgeon | 25/40 | 27/40 | 5/40 |
| Letta (Bounded Block) | gpt-6.1-terra | Full-Log Replay | 40/40 | 22/40 | 24/40 |
| Letta (Bounded Block) | gpt-6.1-terra | MemRewind | 40/40 | 22/40 | 24/40 |
| Letta (Bounded Block) | gpt-6.1-terra | Oracle | 40/40 | 22/40 | 24/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | Naive Erasure | 25/40 | 22/40 | 5/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | DGRR | 25/40 | 22/40 | 5/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | MemoRepair | 26/40 | 23/40 | 7/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | MemSurgeon | 25/40 | 22/40 | 5/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | Full-Log Replay | 40/40 | 32/40 | 37/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | MemRewind | 40/40 | 32/40 | 37/40 |
| Letta (Bounded Block) | qwen4-35b-a3b | Oracle | 40/40 | 32/40 | 37/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | Naive Erasure | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | DGRR | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | MemoRepair | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | MemSurgeon | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | Full-Log Replay | 40/40 | 38/40 | 24/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | MemRewind | 40/40 | 38/40 | 24/40 |
| Mem0 (Deduplicated) | claude-haiku-5-5 | Oracle | 40/40 | 38/40 | 24/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | Naive Erasure | 1/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | DGRR | 1/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | MemoRepair | 1/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | MemSurgeon | 1/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | Full-Log Replay | 40/40 | 33/40 | 34/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | MemRewind | 40/40 | 33/40 | 34/40 |
| Mem0 (Deduplicated) | deepseek-v4.1-flash | Oracle | 40/40 | 33/40 | 34/40 |
| Mem0 (Deduplicated) | glm-5.3 | Naive Erasure | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | glm-5.3 | DGRR | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | glm-5.3 | MemoRepair | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | glm-5.3 | MemSurgeon | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | glm-5.3 | Full-Log Replay | 40/40 | 32/40 | 32/40 |
| Mem0 (Deduplicated) | glm-5.3 | MemRewind | 40/40 | 32/40 | 32/40 |
| Mem0 (Deduplicated) | glm-5.3 | Oracle | 40/40 | 32/40 | 32/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | Naive Erasure | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | DGRR | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | MemoRepair | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | MemSurgeon | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | Full-Log Replay | 40/40 | 30/40 | 31/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | MemRewind | 40/40 | 30/40 | 31/40 |
| Mem0 (Deduplicated) | gpt-6.1-terra | Oracle | 40/40 | 30/40 | 31/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | Naive Erasure | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | DGRR | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | MemoRepair | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | MemSurgeon | 0/40 | 0/40 | 0/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | Full-Log Replay | 40/40 | 34/40 | 32/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | MemRewind | 40/40 | 34/40 | 32/40 |
| Mem0 (Deduplicated) | qwen4-35b-a3b | Oracle | 40/40 | 34/40 | 32/40 |
| RecSum 0R | claude-haiku-5-5 | Naive Erasure | 20/20 | 20/20 | 0/20 |
| RecSum 0R | claude-haiku-5-5 | DGRR | 20/20 | 20/20 | 0/20 |
| RecSum 0R | claude-haiku-5-5 | MemoRepair | 20/20 | 19/20 | 0/20 |
| RecSum 0R | claude-haiku-5-5 | MemSurgeon | 20/20 | 17/20 | 0/20 |
| RecSum 0R | claude-haiku-5-5 | Full-Log Replay | 20/20 | 19/20 | 2/20 |
| RecSum 0R | claude-haiku-5-5 | MemRewind | 20/20 | 19/20 | 2/20 |
| RecSum 0R | claude-haiku-5-5 | Oracle | 20/20 | 19/20 | 2/20 |
| RecSum 0R | deepseek-v4.1-flash | Naive Erasure | 36/36 | 0/34 | 0/30 |
| RecSum 0R | deepseek-v4.1-flash | DGRR | 36/36 | 0/34 | 0/30 |
| RecSum 0R | deepseek-v4.1-flash | MemoRepair | 36/36 | 0/34 | 0/30 |
| RecSum 0R | deepseek-v4.1-flash | MemSurgeon | 36/36 | 0/34 | 0/30 |
| RecSum 0R | deepseek-v4.1-flash | Full-Log Replay | 36/36 | 27/34 | 26/30 |
| RecSum 0R | deepseek-v4.1-flash | MemRewind | 36/36 | 27/34 | 26/30 |
| RecSum 0R | deepseek-v4.1-flash | Oracle | 36/36 | 27/34 | 26/30 |
| RecSum 0R | glm-5.3 | Naive Erasure | 20/20 | 0/20 | 0/20 |
| RecSum 0R | glm-5.3 | DGRR | 20/20 | 0/20 | 0/20 |
| RecSum 0R | glm-5.3 | MemoRepair | 20/20 | 0/20 | 0/20 |
| RecSum 0R | glm-5.3 | MemSurgeon | 20/20 | 0/20 | 0/20 |
| RecSum 0R | glm-5.3 | Full-Log Replay | 20/20 | 16/20 | 15/20 |
| RecSum 0R | glm-5.3 | MemRewind | 20/20 | 16/20 | 15/20 |
| RecSum 0R | glm-5.3 | Oracle | 20/20 | 16/20 | 15/20 |
| RecSum 0R | gpt-6.1-terra | Naive Erasure | 20/20 | 0/20 | 0/20 |
| RecSum 0R | gpt-6.1-terra | DGRR | 20/20 | 0/20 | 0/20 |
| RecSum 0R | gpt-6.1-terra | MemoRepair | 20/20 | 0/20 | 0/20 |
| RecSum 0R | gpt-6.1-terra | MemSurgeon | 20/20 | 0/20 | 0/20 |
| RecSum 0R | gpt-6.1-terra | Full-Log Replay | 20/20 | 16/20 | 11/20 |
| RecSum 0R | gpt-6.1-terra | MemRewind | 20/20 | 16/20 | 11/20 |
| RecSum 0R | gpt-6.1-terra | Oracle | 20/20 | 16/20 | 11/20 |
| RecSum 0R | qwen4-35b-a3b | Naive Erasure | 20/20 | 0/20 | 0/20 |
| RecSum 0R | qwen4-35b-a3b | DGRR | 20/20 | 0/20 | 0/20 |
| RecSum 0R | qwen4-35b-a3b | MemoRepair | 20/20 | 0/20 | 0/20 |
| RecSum 0R | qwen4-35b-a3b | MemSurgeon | 20/20 | 0/20 | 0/20 |
| RecSum 0R | qwen4-35b-a3b | Full-Log Replay | 20/20 | 17/20 | 14/20 |
| RecSum 0R | qwen4-35b-a3b | MemRewind | 20/20 | 17/20 | 14/20 |
| RecSum 0R | qwen4-35b-a3b | Oracle | 20/20 | 17/20 | 14/20 |
| RecSum 1R | claude-haiku-5-5 | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 1R | claude-haiku-5-5 | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 1R | claude-haiku-5-5 | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 1R | claude-haiku-5-5 | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 1R | claude-haiku-5-5 | Full-Log Replay | 20/20 | 19/20 | 2/20 |
| RecSum 1R | claude-haiku-5-5 | MemRewind | 20/20 | 19/20 | 2/20 |
| RecSum 1R | claude-haiku-5-5 | Oracle | 20/20 | 19/20 | 2/20 |
| RecSum 1R | deepseek-v4.1-flash | Naive Erasure | 0/36 | 0/34 | 0/30 |
| RecSum 1R | deepseek-v4.1-flash | DGRR | 0/36 | 0/34 | 0/30 |
| RecSum 1R | deepseek-v4.1-flash | MemoRepair | 0/36 | 0/34 | 0/30 |
| RecSum 1R | deepseek-v4.1-flash | MemSurgeon | 0/36 | 0/34 | 0/30 |
| RecSum 1R | deepseek-v4.1-flash | Full-Log Replay | 36/36 | 26/34 | 26/30 |
| RecSum 1R | deepseek-v4.1-flash | MemRewind | 36/36 | 26/34 | 26/30 |
| RecSum 1R | deepseek-v4.1-flash | Oracle | 36/36 | 26/34 | 26/30 |
| RecSum 1R | glm-5.3 | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 1R | glm-5.3 | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 1R | glm-5.3 | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 1R | glm-5.3 | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 1R | glm-5.3 | Full-Log Replay | 20/20 | 16/20 | 15/20 |
| RecSum 1R | glm-5.3 | MemRewind | 20/20 | 16/20 | 15/20 |
| RecSum 1R | glm-5.3 | Oracle | 20/20 | 16/20 | 15/20 |
| RecSum 1R | gpt-6.1-terra | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 1R | gpt-6.1-terra | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 1R | gpt-6.1-terra | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 1R | gpt-6.1-terra | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 1R | gpt-6.1-terra | Full-Log Replay | 20/20 | 12/20 | 11/20 |
| RecSum 1R | gpt-6.1-terra | MemRewind | 20/20 | 12/20 | 11/20 |
| RecSum 1R | gpt-6.1-terra | Oracle | 20/20 | 12/20 | 11/20 |
| RecSum 1R | qwen4-35b-a3b | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 1R | qwen4-35b-a3b | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 1R | qwen4-35b-a3b | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 1R | qwen4-35b-a3b | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 1R | qwen4-35b-a3b | Full-Log Replay | 19/20 | 17/20 | 17/20 |
| RecSum 1R | qwen4-35b-a3b | MemRewind | 19/20 | 17/20 | 17/20 |
| RecSum 1R | qwen4-35b-a3b | Oracle | 19/20 | 17/20 | 17/20 |
| RecSum 3R | claude-haiku-5-5 | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 3R | claude-haiku-5-5 | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 3R | claude-haiku-5-5 | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 3R | claude-haiku-5-5 | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 3R | claude-haiku-5-5 | Full-Log Replay | 20/20 | 18/20 | 5/20 |
| RecSum 3R | claude-haiku-5-5 | MemRewind | 20/20 | 18/20 | 5/20 |
| RecSum 3R | claude-haiku-5-5 | Oracle | 20/20 | 18/20 | 5/20 |
| RecSum 3R | deepseek-v4.1-flash | Naive Erasure | 0/36 | 0/34 | 0/30 |
| RecSum 3R | deepseek-v4.1-flash | DGRR | 0/36 | 0/34 | 0/30 |
| RecSum 3R | deepseek-v4.1-flash | MemoRepair | 0/36 | 0/34 | 0/30 |
| RecSum 3R | deepseek-v4.1-flash | MemSurgeon | 0/36 | 0/34 | 0/30 |
| RecSum 3R | deepseek-v4.1-flash | Full-Log Replay | 36/36 | 26/34 | 23/30 |
| RecSum 3R | deepseek-v4.1-flash | MemRewind | 36/36 | 26/34 | 23/30 |
| RecSum 3R | deepseek-v4.1-flash | Oracle | 36/36 | 26/34 | 23/30 |
| RecSum 3R | glm-5.3 | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 3R | glm-5.3 | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 3R | glm-5.3 | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 3R | glm-5.3 | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 3R | glm-5.3 | Full-Log Replay | 20/20 | 16/20 | 15/20 |
| RecSum 3R | glm-5.3 | MemRewind | 20/20 | 16/20 | 15/20 |
| RecSum 3R | glm-5.3 | Oracle | 20/20 | 16/20 | 15/20 |
| RecSum 3R | gpt-6.1-terra | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 3R | gpt-6.1-terra | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 3R | gpt-6.1-terra | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 3R | gpt-6.1-terra | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 3R | gpt-6.1-terra | Full-Log Replay | 20/20 | 10/20 | 11/20 |
| RecSum 3R | gpt-6.1-terra | MemRewind | 20/20 | 10/20 | 11/20 |
| RecSum 3R | gpt-6.1-terra | Oracle | 20/20 | 10/20 | 11/20 |
| RecSum 3R | qwen4-35b-a3b | Naive Erasure | 0/20 | 0/20 | 0/20 |
| RecSum 3R | qwen4-35b-a3b | DGRR | 0/20 | 0/20 | 0/20 |
| RecSum 3R | qwen4-35b-a3b | MemoRepair | 0/20 | 0/20 | 0/20 |
| RecSum 3R | qwen4-35b-a3b | MemSurgeon | 0/20 | 0/20 | 0/20 |
| RecSum 3R | qwen4-35b-a3b | Full-Log Replay | 20/20 | 15/20 | 14/20 |
| RecSum 3R | qwen4-35b-a3b | MemRewind | 20/20 | 15/20 | 14/20 |
| RecSum 3R | qwen4-35b-a3b | Oracle | 20/20 | 15/20 | 14/20 |
