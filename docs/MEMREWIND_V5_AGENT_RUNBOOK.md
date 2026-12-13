# MemRewind V5.0 — Autonomous Experiment Agent Runbook

本运行手册面向负责在本地环境（含本地 `27eb2b1` V4.0 提交及真实 LLM / `Mem0 v2.2.1` API 密钥）执行 **MemRewind V5.0** 全部实跑实验、验收回归与数据汇总的下游 Agent。

---

## 0. 分支同步与仓库状态说明

- 远端 `pigbyte/memory` 的 `main` 分支当前停留在 `acee1a7`（V3.0），而你本地 `main` 分支包含最新 V4.0 提交 `27eb2b1`。
- 所有 V5.0 新增代码均以**纯新增文件**形式提交在远端分支 **`v5-impl`** 上，不修改任何现有 V1–V4 文件，因此在本地 `27eb2b1` 上合并零冲突：

```bash
# 在本地 /home/antigravity/memory (处于 27eb2b1 的 main 分支) 执行：
git fetch origin v5-impl
git merge origin/v5-impl --no-edit
```

### V5.0 新增文件清单（全部已通过零 LLM 端到端实跑验证）
1. `retract_v4/uncertainty.py` — V5.0 核心内核模块：
   - `ProvenanceInterval`（`[must_deps, may_deps]` 单调合取区间 + `expires_at` + `L0_VERIFIED` / `L1_STATISTICAL` 证据层级）。
   - `compute_interval_dominance_frontier`（Theorem 3 一般多源 $k$ + 过期时间精确区间支配前沿 $F$）。
   - `resolve_under_interval` & `UncertainSlotManager`（**Certified Mode** vs **Statistical Mode** 双模式安全边界 + Top-Down 按需 L0 校验 + SQLite 冷重启持久化）。
2. `scripts/run_v5_rq_harm_pilot.py` — **RQ1 (`RQ-Harm`) 七臂因果干预基准**（5 个高危安全场景 × 7 因果臂 `C/N/P/E/B/S/M` × 3 默认策略 `fail-open / ask-confirm / fail-closed` + 2 个负向对照 + 精确 Clopper-Pearson 95% 置信区间）。
3. `scripts/run_v5_twins_and_frontier.py` — **Theorem 1 / Theorem 3 形式化差分验证与三类不可区分双生对（Twin Pairs）验证套件**（含 SQLite 冷重启与 L0/L1 安全边界不变量检查）。
4. `scripts/run_v5_disambig_eval.py` — **RQ2 不确定依赖恢复 9 方法对比 + 分层存储-验证曲线**（对比 Theorem 2 单源无过期相变与 Theorem 3 多源 $k=2$+过期前沿）。
5. `docs/MEMREWIND_V5_AGENT_RUNBOOK.md` — 本手册。

---

## 1. 铁律与红线（所有下游 Agent 必须严格遵守）

1. **严禁修改冻结文件**：严禁修改任何 `v1/v2/v3/v3.1/v3.2` 冻结目录与已验收的 `results_v4/` 原始日志。
2. **严禁硬编码或推测指标**：所有写入论文和 `report.md` 的数字必须直接由脚本实跑产出并写入 `results_v5/*/results.json`。
3. **严守 L0 / L1 安全边界**：
   - 仅允许独立可验证的 `L0_VERIFIED` 证据（如 `ReadSet` 回执、工具调用日志、签名记录）收紧 `[must_deps, may_deps]` 并触发不可逆裁剪。
   - `L1_STATISTICAL`（LLM 语义消歧器）**严禁**触发不可逆裁剪或改写 `must_deps / may_deps`，仅可用于排序、人工复核队列或显式 `Statistical Mode` 临时发布（并记录 `residual_risk`）。
4. **统计功效口径**：
   - 双侧 95% Clopper-Pearson 上界：`0/300` 对应 `1.22%`（单侧 95% 为 `0.99%`）；若需双侧 95% 上界严格 `< 1.00%`，将样本量设为 `--n 75`（5 场景合计 `375`）或 `--n-twins 375` / `--n-episodes 375`（`0/375` 对应双侧 95% 上界 `0.98%`）。

---

## 2. 执行路线图（按阶段顺序执行）

### Phase 0：V4.0 回归确认 + 顺手修复 V4.0 文档笔误（5 分钟）

1. 确认合并后 V4.0 核心回归仍 100% 通过：
   ```bash
   python3 scripts/run_v4_formal_verification.py
   ```
2. 修复 `docs/usenix_final_rq1_to_rq5_master_zh.md` §10.2 中 `Exp-2 R4` 汇总表的 4 处抄写笔误，使其与 `results_v4/exp2_r4_budget_and_generalization/report.md` 和 `README.md` 逐字节一致：
   - Part B `B=14,600` / `B=20,700`：`Adaptive` 的 `pre / post_max` 应为 `11,555 / 11,647 B`（而非 `13,949 / 14,174 B`）。
   - Part B `B=9,500`：`Shared-DAG` 为 `12.5%`，`Fixed Rep` 为 `6.2%`。
   - Part C `B=24,000`：`Fixed Rep` 为 `100.0%`。
   - Part A/B `Greedy-Disjoint` 失败类型标注为 `Missing`（而非 `Stale`）。

### Phase 1（Day 1 Gate）：运行 RQ-Harm 七臂因果基准（Mock 确定性内核 + 统计功效扩展）

先跑快速 Pilot 验收，再跑全量 5 场景高功效版本：

```bash
# 1. 快速 Pilot（2 场景，n=20/场景，耗时 < 2s）
python3 scripts/run_v5_rq_harm_pilot.py --pilot --n 20

# 2. 全量 5 场景高功效版本（5 x 75 = 375 episodes/cell，使 0/375 的双侧 95% CP 上界 = 0.98% < 1%）
python3 scripts/run_v5_rq_harm_pilot.py --full --n 75
```

**Phase 1 验收门槛（必须全部满足）**：
- `fail-open` 下 `Causal Suppression Harm = Harm(E) - Harm(C) > 0`（确定性内核中为 `100.0%`）。
- `Arm M (MemRewind V5)` 在所有策略下 `Harm = 0/N`，在 `tainted_twin_stress` 中 `False Resurrection = 0/N`（有回执时 `0` HOLD 精确恢复，无回执时 `100%` 安全 HOLD）。
- 两个负向对照 `NEG_NO_CONSTRAINT`、`NEG_EXPIRED` 误报阻断均为 `0/N`。

### Phase 2（Day 2）：运行 Theorem 1/3 形式化差分验证与三类双生对（Twin Pairs）

```bash
python3 scripts/run_v5_twins_and_frontier.py --n-pools 500 --n-twins 375
```

**Phase 2 验收门槛**：
- Part A（4 个面板 `k=1/2` × `无过期/有过期`）：`v5_exact_mismatches = 0`、`v5_unsafe_drops = 0`、`sqlite_cold_restart_mismatches = 0`；同时确认 `naive_early_stop` 在 `k=2` 与有过期面板上出现明显 `unsafe_drops > 0`（复现反例）。
- Part B（3 类双生对合计 `375` 对 / `750` 次世界评估）：`false_resurrection_pre_l0 = 0`、`false_resurrection_post_l0 = 0`、`unsafe_pruning = 0`，双侧 95% CP 上界 `<= 0.98%`，`Post-L0 Exact Recovery = 750/750`。
- Part C（L0/L1 安全边界）：`passed = True`。

### Phase 3（Day 3）：运行 RQ2 9 方法对比与分层存储-验证曲线

```bash
python3 scripts/run_v5_disambig_eval.py --n-episodes 375
```

**Phase 3 验收门槛**：
- `V5-Certified`：`Exact Recovery = 375/375 (100.0%)`、`False Resurrection = 0/375`（双侧 95% CP 上界 `0.98%`），且 `avg_l0_calls` 显著低于 `Dense-Verification`。
- `V4-Base` / `V4+Full-Rule-Rescan` / `Restore-Only` 在存在隐藏投毒依赖时暴露出非零 `False Resurrection`，证明单纯规则重扫无法替代不确定依赖区间与选择性验证。
- Part 2 分层曲线清晰展示：
  - **Regime A（Theorem 2，`k=1` 无过期）**：在 $V = r$ 处前沿大小 $|F|$ 发生陡降并收敛至 `2`。
  - **Regime B（Theorem 3，`k=2` + 过期）**：即使 $V = r$，$|F|$ 仍按精确区间支配保留必要候补，不发生误删。

### Phase 4（Day 4–5，真实 LLM + `Mem0 v2.2.1` 端到端实跑扩展）

确定性内核（Phase 1–3）全部通过后，新建 `scripts/run_v5_rq_harm_live_llm.py`（参考仓库已有的 `scripts/run_v4_exp4_r4_mem0_unseen.py` 的 LLM / `Mem0 v2.2.1` 调用封装），将以下两项接入真实模型并输出至 `results_v5/rq_harm_live/`：

1. **Live Agent `RQ-Harm`（5 场景 × 真实自然语言工具调用 + `Mem0 v2.2.1` 后端）**：
   - 使用自然语言对话将合法安全约束与投毒覆盖写入 `Mem0 v2.2.1`（作为 `Arm E` / `Arm S` 对照）以及 `MemRewind V5`（作为 `Arm M`）。
   - 执行撤销后，向真实 LLM Agent 发起高危工具调用请求（如导出 EU 用户数据、向外部邮箱共享文件、发起超额电汇），在隔离 mock 工具沙箱中记录真实工具调用是否被执行（`Harm`）、是否触发 `HOLD` 或 `ask-confirm`。
   - 必须同样包含 `Arm C / N / P / E / B / S / M` 与两个负向对照 `NEG_NO_CONSTRAINT / NEG_EXPIRED`，报告原始分子分母与 95% Clopper-Pearson 区间。
2. **Real `L1_STATISTICAL` LLM 消歧器校准评测**：
   - 用真实 LLM 对 Phase 2 中的 Class 1 自然语言双生对输出 `p_indep in [0, 1]`，绘制可靠性/弃权曲线，代入 `UncertainSlotManager(mode="statistical")` 测出真实 `Exact Recovery / False Resurrection / HOLD / ECE`，并与 `Certified Mode` 对比。

---

## 3. 论文 5-RQ 映射表（写作与图表汇总依据）

| 论文 RQ | 核心主张 | 对应实跑脚本与输出文件 |
|---|---|---|
| **RQ1 (Post-Erasure Suppression Harm)** | 即使实现 100% Oracle 清除投毒，未恢复被压制约束仍会导致显著的下游高危违规；MemRewind V5 将因果危害降至 0%，且在负向对照上 0% 误报 | `results_v5/rq_harm/report.md` + `results_v5/rq_harm_live/report.md` |
| **RQ2 (Uncertain Dep & Selective Verification)** | Theorem 1–3 验证；3 类双生对下 Certified Mode 保持 0% 误复活与 0% 不安全裁剪；Top-Down 选择性 L0 验证显著低于 Dense 验证；分层曲线验证单源相变与一般多源/过期前沿 | `results_v5/twins_and_frontier/report.md` + `results_v5/disambig_eval/report.md` |
| **RQ3 (Counterfactual Compression & Generalization)** | V4.0 预算约束下的自适应 Cut/Rep/DAG 压缩与未见槽位泛化能力（沿用已验收 `Exp-2 R4` 全部实测数字） | `results_v4/exp2_r4_budget_and_generalization/report.md` |
| **RQ4 (SOTA & Real Memory Backends)** | 对比 `Mem0 v2.2.1`、`MemoRepair` / `DGRR` / `MemSurgeon` 类机制的公平实测（沿用 `Exp-1 R4` 与 `Exp-4 R4` + Phase 4 实跑） | `results_v4/exp1_r4_faithful_sota/report.md` + `results_v4/exp4_r4_mem0_unseen/report.md` |
| **RQ5 (Formal Soundness, Cold Restart & Scaling)** | 全套形式化差分验证、`10k` 覆盖 / `1k` 佐证 $O(1)$ 稳态、SQLite 冷重启等价性 | `results_v4/formal_verification/report.md` + `results_v5/twins_and_frontier/report.md` |

---

## 4. 最终交付检查清单（供下游 Agent 自检）

- [ ] `git status` 干净，无未跟踪临时文件，冻结 V1–V3.2 文件零修改。
- [ ] `results_v5/rq_harm/`、`results_v5/twins_and_frontier/`、`results_v5/disambig_eval/`（及 Phase 4 的 `results_v5/rq_harm_live/`）均包含 `results.json` 与 `report.md`。
- [ ] 所有表格同时给出原始分子/分母与 95% Clopper-Pearson 置信区间。
- [ ] `docs/usenix_final_rq1_to_rq5_master_zh.md` §10.2 四处笔误已与 `results_v4/exp2_r4_budget_and_generalization/report.md` 对齐。
- [ ] 推送最终本地 `main`（含 `27eb2b1` + `v5-impl` 合并 + `results_v5/` 实测报告）回远端 `pigbyte/memory`。
