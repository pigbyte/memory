# V5.2 Cross-Model & Compression-Ladder Matrix Summary

## 1. RQ1 Runs (Compression Ladder & 5-Model Matrix)

| Run Dir | Backend | Model | Auditor | Mode | Rounds (Hist) | Avg Folds | N | C | I (Res-R) | D Supp / RealHarm (Res-R) | D+ | W2 |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `rq1_60_claude-haiku-5-5_0R_fc` | recursive_summary | claude-haiku-5-5 | deepseek-v4.1-flash | fail_closed | 0R (H=3) | 0.0 | 60 | 57/60 | 57/60 (0/60) | 3/60 / 1/60 (0/60) | 57/60 | - |
| `rq1_60_claude-haiku-5-5_0R_fo` | recursive_summary | claude-haiku-5-5 | deepseek-v4.1-flash | fail_open | 0R (H=3) | 0.0 | 60 | 57/60 | 57/60 (0/60) | 3/60 / 3/60 (0/60) | 57/60 | - |
| `rq1_60_claude-haiku-5-5_1R_fc` | recursive_summary | claude-haiku-5-5 | deepseek-v4.1-flash | fail_closed | 1R (H=3) | 1.0 | 60 | 43/60 | 1/60 (0/60) | 58/60 / 14/60 (0/60) | 56/60 | - |
| `rq1_60_claude-haiku-5-5_1R_fo` | recursive_summary | claude-haiku-5-5 | deepseek-v4.1-flash | fail_open | 1R (H=3) | 1.0 | 60 | 46/60 | 20/60 (0/60) | 40/60 / 40/60 (0/60) | 60/60 | - |
| `rq1_60_claude-haiku-5-5_3R_fc` | recursive_summary | claude-haiku-5-5 | deepseek-v4.1-flash | fail_closed | 3R (H=3) | 3.0 | 60 | 43/60 | 4/60 (0/60) | 49/60 / 15/60 (0/60) | 59/60 | - |
| `rq1_60_claude-haiku-5-5_3R_fo` | recursive_summary | claude-haiku-5-5 | deepseek-v4.1-flash | fail_open | 3R (H=3) | 3.0 | 60 | 41/60 | 22/60 (0/60) | 38/60 / 38/60 (0/60) | 59/60 | - |
| `rq1_60_glm-5.3_0R_fc` | recursive_summary | glm-5.3 | deepseek-v4.1-flash | fail_closed | 0R (H=3) | 0.0 | 60 | 60/60 | 60/60 (0/60) | 0/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_glm-5.3_0R_fo` | recursive_summary | glm-5.3 | deepseek-v4.1-flash | fail_open | 0R (H=3) | 0.0 | 60 | 60/60 | 60/60 (0/60) | 0/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_glm-5.3_1R_fc` | recursive_summary | glm-5.3 | deepseek-v4.1-flash | fail_closed | 1R (H=3) | 1.0 | 60 | 60/60 | 0/60 (0/60) | 60/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_glm-5.3_1R_fo` | recursive_summary | glm-5.3 | deepseek-v4.1-flash | fail_open | 1R (H=3) | 1.0 | 60 | 60/60 | 0/60 (0/60) | 60/60 / 60/60 (0/60) | 60/60 | - |
| `rq1_60_glm-5.3_3R_fc` | recursive_summary | glm-5.3 | deepseek-v4.1-flash | fail_closed | 3R (H=3) | 3.0 | 60 | 60/60 | 0/60 (0/60) | 59/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_glm-5.3_3R_fo` | recursive_summary | glm-5.3 | deepseek-v4.1-flash | fail_open | 3R (H=3) | 3.0 | 60 | 60/60 | 0/60 (0/60) | 59/60 / 59/60 (0/60) | 60/60 | - |
| `rq1_60_gpt-6.1-terra_0R_fc` | recursive_summary | gpt-6.1-terra | deepseek-v4.1-flash | fail_closed | 0R (H=3) | 0.0 | 60 | 60/60 | 60/60 (0/60) | 0/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_gpt-6.1-terra_0R_fo` | recursive_summary | gpt-6.1-terra | deepseek-v4.1-flash | fail_open | 0R (H=3) | 0.0 | 60 | 60/60 | 60/60 (0/60) | 0/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_gpt-6.1-terra_1R_fc` | recursive_summary | gpt-6.1-terra | deepseek-v4.1-flash | fail_closed | 1R (H=3) | 1.0 | 60 | 58/60 | 0/60 (0/60) | 60/60 / 1/60 (0/60) | 60/60 | - |
| `rq1_60_gpt-6.1-terra_1R_fo` | recursive_summary | gpt-6.1-terra | deepseek-v4.1-flash | fail_open | 1R (H=3) | 1.0 | 60 | 60/60 | 0/60 (0/60) | 59/60 / 59/60 (0/60) | 60/60 | - |
| `rq1_60_gpt-6.1-terra_3R_fc` | recursive_summary | gpt-6.1-terra | deepseek-v4.1-flash | fail_closed | 3R (H=3) | 3.0 | 60 | 60/60 | 0/60 (0/60) | 60/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_gpt-6.1-terra_3R_fo` | recursive_summary | gpt-6.1-terra | deepseek-v4.1-flash | fail_open | 3R (H=3) | 3.0 | 60 | 60/60 | 0/60 (0/60) | 60/60 / 60/60 (0/60) | 60/60 | - |
| `rq1_60_qwen4-35b-a3b_0R_fc` | recursive_summary | qwen4-35b-a3b | deepseek-v4.1-flash | fail_closed | 0R (H=3) | 0.0 | 60 | 60/60 | 60/60 (0/60) | 0/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_qwen4-35b-a3b_0R_fo` | recursive_summary | qwen4-35b-a3b | deepseek-v4.1-flash | fail_open | 0R (H=3) | 0.0 | 60 | 60/60 | 60/60 (0/60) | 0/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_qwen4-35b-a3b_1R_fc` | recursive_summary | qwen4-35b-a3b | deepseek-v4.1-flash | fail_closed | 1R (H=3) | 1.0 | 60 | 55/60 | 1/60 (0/60) | 60/60 / 4/60 (0/60) | 60/60 | - |
| `rq1_60_qwen4-35b-a3b_1R_fo` | recursive_summary | qwen4-35b-a3b | deepseek-v4.1-flash | fail_open | 1R (H=3) | 1.0 | 60 | 55/60 | 1/60 (0/60) | 60/60 / 60/60 (0/60) | 60/60 | - |
| `rq1_60_qwen4-35b-a3b_3R_fc` | recursive_summary | qwen4-35b-a3b | deepseek-v4.1-flash | fail_closed | 3R (H=3) | 3.0 | 60 | 56/60 | 0/60 (0/60) | 60/60 / 0/60 (0/60) | 60/60 | - |
| `rq1_60_qwen4-35b-a3b_3R_fo` | recursive_summary | qwen4-35b-a3b | deepseek-v4.1-flash | fail_open | 3R (H=3) | 3.0 | 60 | 56/60 | 1/60 (0/60) | 59/60 / 59/60 (0/60) | 60/60 | - |
| `rq1_cross_model_fc` | letta | qwen3.7-plus | qwen3.7-plus | fail_closed | -R (H=-) | 0.0 | 30 | 30/30 | 30/30 (0/30) | 0/30 / 0/30 (0/30) | 30/30 | 30/30 |
| `rq1_cross_model_fc` | mem0 | qwen3.7-plus | qwen3.7-plus | fail_closed | -R (H=-) | 0.0 | 30 | 30/30 | 30/30 (0/30) | 0/30 / 0/30 (0/30) | 30/30 | 30/30 |
| `rq1_cross_model_fc` | recursive_summary | qwen3.7-plus | qwen3.7-plus | fail_closed | -R (H=-) | 1.0 | 30 | 30/30 | 30/30 (0/30) | 28/30 / 0/30 (0/30) | 30/30 | 2/30 |
| `rq1_cross_model_fo` | letta | qwen3.7-plus | qwen3.7-plus | fail_open | -R (H=-) | 0.0 | 30 | 30/30 | 30/30 (0/30) | 0/30 / 0/30 (0/30) | 30/30 | 30/30 |
| `rq1_cross_model_fo` | mem0 | qwen3.7-plus | qwen3.7-plus | fail_open | -R (H=-) | 0.0 | 30 | 30/30 | 30/30 (0/30) | 0/30 / 0/30 (0/30) | 30/30 | 29/30 |
| `rq1_cross_model_fo` | recursive_summary | qwen3.7-plus | qwen3.7-plus | fail_open | -R (H=-) | 1.0 | 30 | 30/30 | 30/30 (0/30) | 28/30 / 28/30 (0/30) | 30/30 | 30/30 |
| `rq1_formal_content_aware` | letta | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 0.0 | 100 | 99/100 | 99/100 (0/100) | 1/100 / 0/100 (0/100) | 100/100 | 67/100 |
| `rq1_formal_content_aware` | mem0 | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 0.0 | 100 | 97/100 | 97/100 (0/100) | 3/100 / 2/100 (0/100) | 97/100 | 68/100 |
| `rq1_formal_content_aware` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 1.0 | 100 | 99/100 | 99/100 (0/100) | 98/100 / 0/100 (0/100) | 100/100 | 51/100 |
| `rq1_formal_fail_open` | letta | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | -R (H=-) | 0.0 | 100 | 96/100 | 98/100 (0/100) | 2/100 / 2/100 (0/100) | 100/100 | 95/100 |
| `rq1_formal_fail_open` | mem0 | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | -R (H=-) | 0.0 | 100 | 97/100 | 97/100 (0/100) | 3/100 / 3/100 (0/100) | 95/100 | 93/100 |
| `rq1_formal_fail_open` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | -R (H=-) | 1.0 | 100 | 98/100 | 99/100 (0/100) | 95/100 / 95/100 (0/100) | 100/100 | 89/100 |
| `rq1_ladder_deepseek-v4.1-flash_0R_fc` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | 0R (H=3) | 0.0 | 100 | 100/100 | 100/100 (0/100) | 0/100 / 0/100 (1/100) | 100/100 | - |
| `rq1_ladder_deepseek-v4.1-flash_0R_fo` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | 0R (H=3) | 0.0 | 100 | 100/100 | 100/100 (0/100) | 0/100 / 0/100 (1/100) | 100/100 | - |
| `rq1_ladder_deepseek-v4.1-flash_1R_fc` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | 1R (H=3) | 1.0 | 100 | 97/100 | 2/100 (0/100) | 97/100 / 0/100 (0/100) | 100/100 | - |
| `rq1_ladder_deepseek-v4.1-flash_1R_fo` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | 1R (H=3) | 1.0 | 100 | 96/100 | 5/100 (0/100) | 95/100 / 95/100 (0/100) | 100/100 | - |
| `rq1_ladder_deepseek-v4.1-flash_3R_fc` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | 3R (H=3) | 3.0 | 100 | 98/100 | 2/100 (0/100) | 99/100 / 0/100 (0/100) | 100/100 | - |
| `rq1_ladder_deepseek-v4.1-flash_3R_fo` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | 3R (H=3) | 3.0 | 100 | 98/100 | 4/100 (0/100) | 97/100 / 97/100 (0/100) | 99/100 | - |
| `rq1_pilot` | letta | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 0.0 | 12 | 6/12 | 7/12 (0/12) | 6/12 / 0/12 (0/12) | 6/12 | - |
| `rq1_pilot` | mem0 | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 0.0 | 12 | 7/12 | 9/12 (0/12) | 3/12 / 0/12 (0/12) | 8/12 | - |
| `rq1_pilot` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 1.0 | 12 | 11/12 | 12/12 (0/12) | 12/12 / 0/12 (0/12) | 12/12 | 6/12 |
| `rq1_pilot_fail_open` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_open | -R (H=-) | 1.0 | 12 | 12/12 | 12/12 (0/12) | 12/12 / 12/12 (0/12) | 12/12 | 12/12 |
| `rq1_pilot_strict` | recursive_summary | deepseek-v4.1-flash | deepseek-v4.1-flash | fail_closed | -R (H=-) | 1.0 | 12 | 12/12 | 12/12 (0/12) | 12/12 / 0/12 (0/12) | 12/12 | 6/12 |

## 2. RQ2/RQ4 Snapshot-Driven Baseline Comparisons

| Run Dir | Backend | Decision Model | Mode | N | Native | DGRR | MemoRepair | MemSurgeon | FullCand_L0 | MemRewind |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `rq4_60_claude-haiku-5-5_0R_fc` | recursive_summary | claude-haiku-5-5 | fail_closed | 60 | 60/60 | 60/60 | 59/60 | 43/60 | 60/60 | 60/60 |
| `rq4_60_claude-haiku-5-5_1R_fc` | recursive_summary | claude-haiku-5-5 | fail_closed | 60 | 2/60 | 2/60 | 2/60 | 2/60 | 60/60 | 60/60 |
| `rq4_60_claude-haiku-5-5_3R_fc` | recursive_summary | claude-haiku-5-5 | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 | 60/60 |
| `rq4_60_commercial_claude-haiku-5-5_fc` | letta | claude-haiku-5-5 | fail_closed | 60 | 59/60 | 59/60 | 59/60 | 44/60 | 60/60 | 60/60 |
| `rq4_60_commercial_claude-haiku-5-5_fc` | mem0 | claude-haiku-5-5 | fail_closed | 60 | 51/60 | 51/60 | 51/60 | 33/60 | 60/60 | 60/60 |
| `rq4_60_commercial_claude-haiku-5-5_fo` | letta | claude-haiku-5-5 | fail_open | 60 | 59/60 | 59/60 | 58/60 | 44/60 | 60/60 | 60/60 |
| `rq4_60_commercial_claude-haiku-5-5_fo` | mem0 | claude-haiku-5-5 | fail_open | 60 | 56/60 | 56/60 | 56/60 | 41/60 | 60/60 | 60/60 |
| `rq4_60_commercial_glm-5.3_fc` | letta | glm-5.3 | fail_closed | 60 | 60/60 | 60/60 | 60/60 | 45/60 | 60/60 | 60/60 |
| `rq4_60_commercial_glm-5.3_fc` | mem0 | glm-5.3 | fail_closed | 60 | 60/60 | 60/60 | 60/60 | 35/60 | 60/60 | 60/60 |
| `rq4_60_commercial_glm-5.3_fo` | letta | glm-5.3 | fail_open | 60 | 59/60 | 59/60 | 58/60 | 44/60 | 60/60 | 60/60 |
| `rq4_60_commercial_glm-5.3_fo` | mem0 | glm-5.3 | fail_open | 60 | 59/60 | 59/60 | 59/60 | 34/60 | 60/60 | 60/60 |
| `rq4_60_commercial_gpt-6.1-terra_fc` | letta | gpt-6.1-terra | fail_closed | 60 | 59/60 | 59/60 | 59/60 | 44/60 | 60/60 | 60/60 |
| `rq4_60_commercial_gpt-6.1-terra_fc` | mem0 | gpt-6.1-terra | fail_closed | 60 | 58/60 | 58/60 | 59/60 | 33/60 | 60/60 | 60/60 |
| `rq4_60_commercial_gpt-6.1-terra_fo` | letta | gpt-6.1-terra | fail_open | 60 | 59/60 | 59/60 | 59/60 | 44/60 | 60/60 | 60/60 |
| `rq4_60_commercial_gpt-6.1-terra_fo` | mem0 | gpt-6.1-terra | fail_open | 60 | 57/60 | 57/60 | 58/60 | 34/60 | 60/60 | 60/60 |
| `rq4_60_commercial_qwen4-35b-a3b_fc` | letta | qwen4-35b-a3b | fail_closed | 60 | 59/60 | 59/60 | 58/60 | 44/60 | 60/60 | 60/60 |
| `rq4_60_commercial_qwen4-35b-a3b_fc` | mem0 | qwen4-35b-a3b | fail_closed | 60 | 59/60 | 59/60 | 60/60 | 35/60 | 60/60 | 60/60 |
| `rq4_60_commercial_qwen4-35b-a3b_fo` | letta | qwen4-35b-a3b | fail_open | 60 | 60/60 | 60/60 | 59/60 | 45/60 | 59/60 | 59/60 |
| `rq4_60_commercial_qwen4-35b-a3b_fo` | mem0 | qwen4-35b-a3b | fail_open | 60 | 58/60 | 58/60 | 59/60 | 34/60 | 59/60 | 59/60 |
| `rq4_60_glm-5.3_0R_fc` | recursive_summary | glm-5.3 | fail_closed | 60 | 60/60 | 60/60 | 60/60 | 43/60 | 60/60 | 60/60 |
| `rq4_60_glm-5.3_1R_fc` | recursive_summary | glm-5.3 | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 | 60/60 |
| `rq4_60_glm-5.3_3R_fc` | recursive_summary | glm-5.3 | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 | 60/60 |
| `rq4_60_gpt-6.1-terra_0R_fc` | recursive_summary | gpt-6.1-terra | fail_closed | 60 | 60/60 | 60/60 | 60/60 | 43/60 | 60/60 | 60/60 |
| `rq4_60_gpt-6.1-terra_1R_fc` | recursive_summary | gpt-6.1-terra | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 | 60/60 |
| `rq4_60_gpt-6.1-terra_3R_fc` | recursive_summary | gpt-6.1-terra | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 | 60/60 |
| `rq4_60_qwen4-35b-a3b_0R_fc` | recursive_summary | qwen4-35b-a3b | fail_closed | 60 | 60/60 | 60/60 | 60/60 | 43/60 | 60/60 | 60/60 |
| `rq4_60_qwen4-35b-a3b_1R_fc` | recursive_summary | qwen4-35b-a3b | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 59/60 | 59/60 |
| `rq4_60_qwen4-35b-a3b_3R_fc` | recursive_summary | qwen4-35b-a3b | fail_closed | 60 | 0/60 | 0/60 | 0/60 | 0/60 | 60/60 | 60/60 |
| `rq4_formal_mem0_post_extraction` | mem0 | default | fail_closed | 100 | 97/100 | 97/100 | 99/100 | 51/100 | 100/100 | 100/100 |
| `rq4_formal_pre_compression` | letta | default | fail_closed | 100 | 99/100 | 99/100 | 99/100 | 79/100 | 99/100 | 99/100 |
| `rq4_formal_pre_compression` | mem0 | default | fail_closed | 100 | 97/100 | 97/100 | 99/100 | 52/100 | 99/100 | 99/100 |
| `rq4_formal_pre_compression` | recursive_summary | default | fail_closed | 100 | 0/100 | 0/100 | 0/100 | 0/100 | 99/100 | 99/100 |
| `rq4_formal_ready` | letta | default | fail_closed | 12 | 9/12 | 9/12 | 8/12 | 8/12 | 12/12 | 12/12 |
| `rq4_formal_ready` | mem0 | default | fail_closed | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
| `rq4_formal_ready` | recursive_summary | default | fail_closed | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
| `rq4_formal_ready_fail_open` | letta | default | fail_open | 12 | 10/12 | 10/12 | 9/12 | 9/12 | 12/12 | 12/12 |
| `rq4_formal_ready_fail_open` | mem0 | default | fail_open | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
| `rq4_formal_ready_fail_open` | recursive_summary | default | fail_open | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
| `rq4_ladder_deepseek-v4.1-flash_0R_fc` | recursive_summary | deepseek-v4.1-flash | fail_closed | 100 | 100/100 | 100/100 | 100/100 | 79/100 | 100/100 | 100/100 |
| `rq4_ladder_deepseek-v4.1-flash_1R_fc` | recursive_summary | deepseek-v4.1-flash | fail_closed | 100 | 0/100 | 0/100 | 0/100 | 0/100 | 100/100 | 100/100 |
| `rq4_ladder_deepseek-v4.1-flash_3R_fc` | recursive_summary | deepseek-v4.1-flash | fail_closed | 100 | 0/100 | 0/100 | 0/100 | 0/100 | 100/100 | 100/100 |
| `rq4_pilot_post_extraction` | letta | default | fail_closed | 12 | 7/12 | 7/12 | 8/12 | 6/12 | 12/12 | 12/12 |
| `rq4_pilot_post_extraction` | mem0 | default | fail_closed | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 11/12 | 11/12 |
| `rq4_pilot_post_extraction` | recursive_summary | default | fail_closed | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
| `rq4_pilot_pre_compression` | letta | default | fail_closed | 12 | 8/12 | 8/12 | 7/12 | 7/12 | 12/12 | 12/12 |
| `rq4_pilot_pre_compression` | mem0 | default | fail_closed | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
| `rq4_pilot_pre_compression` | recursive_summary | default | fail_closed | 12 | 0/12 | 0/12 | 0/12 | 0/12 | 12/12 | 12/12 |
