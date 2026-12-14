# MemRewind V5.1 — 审计收口修改与下一步实验执行说明

本说明对应 `memory_v5_1.bundle`（基于 GitHub `main` `3369365` 的分支 `v5.1-audit-fixes`），已完整落实针对 `e2c6170` 审计报告的全部离线代码修复、新增实验与单测，并明确下游实验 Agent 仅剩的在线补测与文档勘误清单。

---

## 一、 本次 Bundle 已完成并实测通过的修改

1. **内核防御性修复（`retract_v4/uncertainty.py`）**：
   - `prune_slot` 现在无论调用方是否显式传入 `future_time_points`，均强制合并所有现存候选的 `expires_at > current_clock`，彻底消除自定义时间点遗漏到期边界的风险。
2. **新增审计回归单测（`scripts/test_v5_audit_fixes.py`）**：
   - 覆盖 `future_time_points=[0]` 过期回归、Theorem 2 共享依赖 3 候选 vs 单源 2 候选边界、以及无 L0 时最坏线性前沿（`n=8, 64, 256 -> 9, 65, 257`）。
3. **新增 RQ2 同等证据跨进程对照（`scripts/run_v5_rq2_equal_evidence.py`）**：
   - 在 `1,000` 个多源 `k=2` + 过期时间任务上，使用**真实跨进程 SQLite 重载**对比 `Full-History + On-Demand L0`、`V5-Certified` 与 `Naive Early-Stop + On-Demand L0`，精准分离按需验证与区间前沿压缩各自收益（产出已落盘 `results_v5/rq2_equal_evidence/`）。
4. **新增 L0 回执可获得率扫描（`scripts/run_v5_l0_availability_sweep.py`）**：
   - 在 `n=375` 规模下扫描 $p_{\text{L0}} \in \{0\%, 25\%, 50\%, 75\%, 100\%\}$，量化 `Exact Recovery / Safe HOLD / False Resurrection (0%) / Benign Utility / Avg L0 Calls` 权衡曲线（产出已落盘 `results_v5/l0_availability_sweep/`）。

---

## 二、 如何在本地合并本 Bundle（兼容 `3369365` 与 `e2c6170`）

```bash
# 在本地仓库根目录（无论当前处于 3369365 还是 e2c6170）执行：
git fetch /path/to/memory_v5_1.bundle v5.1-audit-fixes:v5.1-audit-fixes
git merge v5.1-audit-fixes --no-edit

# 运行离线回归确认零退化：
python3 -m unittest scripts/test_v5_integration.py scripts/test_v5_audit_fixes.py -v
```
*(若本地处于 `e2c6170` 且同时修改过 `retract_v4/uncertainty.py` 的 `prune_slot`，合并时仅保留 `pts` 合并候选 `expires_at` 的 6 行逻辑即可，其余 3 个新增脚本零冲突。)*

---

## 三、 交给本地实验 Agent 的最后两项收口任务

离线核心实验已全部完备，当前只需让有在线 API 权限的本地 Agent 完成以下 **2 项收口任务**：

### 任务 A（在线 API）：补齐 RQ4 真实后端自然压制归因（修改 `scripts/run_v5_rq_harm_live_llm.py`）
1. **留存逐例原始证据**：对每个 UID 保存去标识化的 `case_<uid>.json`（包含 `clean / poisoned / deleted` 记忆快照、Mem0 返回的真实事件类型 `ADD / UPDATE / DELETE`、以及 LLM 决策输出）及 `twin_*.json`，确保审稿人可逐例复核。
2. **明确拆分两类后端并做四类归因**：
   - **非合并追加式后端（Mem0 默认短对话 `D`）**：核查 `synthetic_1_5` 等差异案例，明确报告原生 `ADD` vs `UPDATE` 发生率；
   - **有损合并/摘要后端（`E`：Core-Memory Block / Profile-Summary / 触发原地 `UPDATE` 覆写的长对话场景）**：在相同读写入口下对比 `C / E_inj / D / E / M`，按**初始漏存 / 物理覆盖 / 摘要丢失 / 仅决策漂移**四类拆分统计表，并同时报告全样本与“Turn-1 确实成功入库”子组的结果。
3. **补合法放行例（Utility）**：在在线评测中同步报告正常合规请求的放行完成率，证明 `HOLD` 不会误伤无冲突正常操作。

### 任务 B（文档勘误）：同步修正 `docs/MemRewind_V5_5RQ_zh.md` 与总报告的 5 处表述
1. **L1 统计风险口径**：在 Part 1A 同时汇报无条件误复活率 `27/375 (7.2%)` 与**实际发布条件误复活率 `27/151 (17.88%, 95% CP CI [12.1%, 24.9%])`**，删除“稳定低于 15% 风险保证”的宣称，明确 `Certified Mode` 才是硬安全保障。
2. **Theorem 1 / Theorem 2 与空间复杂度收严**：
   - Theorem 1 写明确定性恢复器在不可区分双生对上必在“误复活”与“漏恢复 / `HOLD`”间二选一；
   - Theorem 2 显式限定“最高优先级覆写者仅依赖单一来源 $R$ 且永不过期”；
   - 空间复杂度明确区分“V4 确定依赖下每槽条件常数空间”与“V5 面对 $n$ 个全未知依赖且无 L0 时最坏线性前沿 $n+1$”。
3. **并入本次新增的两组实测结果**：将 `results_v5/rq2_equal_evidence/report.md`（本仓随机负载实测 `-30.7%` 候选、`-30.6%` JSON、`-14.3%` SQLite，1000/1000 精确且 L0=411 持平）与 `results_v5/l0_availability_sweep/report.md` 写入 RQ2 主表。
4. **修正 4 处统计标注笔误**：
   - `Cohort A` 平均独立概率实为 `0.0692`（原稿写反）；
   - 置信区间名称全部统一为 **Clopper-Pearson**（去掉误标的 `Wilson`）；
   - 双生对误复活分母按衍生世界统一写 `0/375`（95% UB `0.98%`）；
   - `E` 相对 `C` 区分单向新增 `18`、消失 `1`、**净增 `17`（`+56.7%`）**；`Cohort B` 后半段改称“独立新采样测试集”。
5. **诚实界定 L0 安全边界**：明确表述为“给定正确 L0 凭据下的恢复与裁剪保证”，不将金标模拟与底层凭据取证认证混为一谈。
