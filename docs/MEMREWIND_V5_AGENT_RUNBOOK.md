# MemRewind V5 集成版复现手册

本地分支 `v5-integrated` 已合并 V4 `27eb2b1` 和 V5 `0570620`。评测修订与原提交分开保留。原始方案可用 `git show 0570620:docs/MEMREWIND_V5_AGENT_RUNBOOK.md` 查看。实测口径见 [五个研究问题](MemRewind_V5_5RQ_zh.md)。

## 从交付包开始

在包所在目录执行第一行。已有检出可直接进入仓库。

```bash
git clone -b v5-integrated MemRewind_V5_integrated.bundle memory-v5
cd memory-v5
git merge-base --is-ancestor 27eb2b1 HEAD
git merge-base --is-ancestor 0570620 HEAD
git diff --exit-code 27eb2b1 HEAD -- retract retract_v2 retract_v3 retract_v31 retract_v32 results_v4 results_v32
```

## Phase 0 与离线复核

使用 Python 3.12。默认校验已保存证据，不调用外部服务。最后一行可选，在临时目录导出 HEAD 的代码并重跑两组 V4 实验，复跑输出写到 `results_v5/regression_27eb2b1`。原件保留在 `results_v4`。校验采用逐字节比较，若环境改变，先检查 SQLite 文件大小与 tracemalloc 列。

```bash
python3 scripts/test_v5_integration.py -v
python3 scripts/verify_v5_merge.py
python3 scripts/verify_v5_evidence.py
python3 scripts/verify_v5_merge.py --rerun
```

## Phase 1–3

以下命令重新生成集成版的离线证据，覆盖相应的 results_v5 文件。

```bash
python3 scripts/run_v5_rq_harm_pilot.py --pilot --n 20 --out-dir results_v5/pilot
python3 scripts/run_v5_rq_harm_pilot.py --full --n 75
python3 scripts/run_v5_twins_and_frontier.py --n-pools 500 --n-twins 375
python3 scripts/run_v5_disambig_eval.py --n-episodes 375
python3 scripts/verify_v5_evidence.py
```

## Phase 4

需要 `mem0ai==2.2.1`、`openai`、`qdrant-client` 以及兼容的模型与嵌入服务。通过环境提供 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`MEMREWIND_MODEL`、`MEMREWIND_EMBED_MODEL`、`MEMREWIND_EMBED_DIM`。不要将凭据写入仓库。预检仅检查包和配置。后两行会向所选服务发送合成任务并产生调用费用，模拟工具只记录决策。

```bash
python3 scripts/run_v5_rq_harm_live_llm.py --preflight
python3 scripts/run_v5_rq_harm_live_llm.py --n 1 --twins 1 --out-dir results_v5/live_smoke
python3 scripts/run_v5_rq_harm_live_llm.py --n 75 --twins 125
```

完整运行可用相同配置续跑。已完成的运行需换新目录。仅当 `results_v5/rq_harm_live/results.json` 的状态为 `complete` 时使用在线指标。本次交付的预检状态为 `blocked`，在线样本为零。冻结的 V4 Mem0 日志单独计数。
