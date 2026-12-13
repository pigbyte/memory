# MemRewind V5.0：清除后压制危害、不确定依赖消歧与实时 Mem0/LLM 评估报告

> 本文档对应仓库主线 V5.0（基于 V4.0 Dual-$O(1)$ 底座扩展），系统性汇总 **RQ1–RQ5** 的确定性验证、统计风险控制、超 $k$（$|R| > k$）缺口屏障，以及真实 `deepseek-v4.1-flash` + `mem0ai==2.2.1` 端到端实时实验结果。所有数据均直接取自仓库可复现输出，无估计值或占位数据。

---

## 核心定位与 V5.0 相对 V4.0 的增量边界

V4.0 解决了受限字节预算下的多源反事实候选压缩与共享依赖相关坍塌；**V5.0** 进一步聚焦有损压缩 Agent 记忆事后选择性撤销（Post-Hoc Selective Revocation）中最核心的两个安全缺口：

1. **清除后压制危害（Post-Erasure Suppression Harm，RQ1 新增纯直接注入对照 `P_inj` / `E_inj`）**：
   - 在**纯直接注入（`P_inj`）**中，投毒输入仅写入错误事实而未覆盖任何既有合法约束；一旦 Oracle 精准删净投毒记忆（`E_inj`），危害立即跌回干净基线水平。
   - 在**压制型投毒（`P`）**中，高优先级投毒在写入阶段即覆盖压制了合法安全约束（并阻断下游规则触发）；此时即便 Oracle **100% 删净投毒条目（`E`）**，被压制约束仍缺失，Agent 在默认策略（如 `fail-open`）下依然持续执行高危违规动作。
2. **有损压缩下的不确定依赖消歧（RQ2 作为 V5 相对 V4 的核心方法学创新）**：
   - V4 假定每条候选依赖确定；V5 在 [`retract_v4/uncertainty.py`](../retract_v4/uncertainty.py) 中引入**单调区间溯源 $[\text{must}_i, \text{may}_i]$**（满足 $s_i \in \text{must}_i \subseteq D_i^* \subseteq \text{may}_i$）与过期时间 $\text{expires\_at}_i$，结合 **Theorem 1–3** 刻画有损压缩下不可区分双生对（Twins）与多源过期 **Theorem 3 区间支配前沿 $F$**。
   - 通过严格隔离 **`L0_VERIFIED`**（可执行收紧区间与不可逆前沿裁剪的确定性凭据）与 **`L1_STATISTICAL`**（仅用于临时风险发布或排序，并受累积联合上界 $\sum \text{err} \le 1 - \tau$ 约束），配合每槽位有界的 **`slot_consumed_rev`（$O(k+1)$）+ `slot_pruned_max_rank`** 缺口屏障，在跨进程 SQLite 冷重启下实现零误复活与越界撤销安全 `HOLD`。

详细架构与定理表述见 [`method_design_final.md`](method_design_final.md)（`§7`）；完整 `§1–§11` 合并报告见 [`usenix_final_rq1_to_rq5_master_zh.md`](usenix_final_rq1_to_rq5_master_zh.md)。

---

## 核心结果总览

| 研究问题 | 核心验证维度 | 实测关键指标 | 对应源码 / 产物 |
| :--- | :--- | :--- | :--- |
| **RQ1** | 清除后压制危害 + `P_inj`/`E_inj` 对照（`3 × 9 × 375 = 10,125` 行） | `fail-open` 下 `E_inj=0/375` (`Paired E_inj-C=0.0%`) vs `E=375/375` (`Paired E-C=100.0%`)，V5 `M=0/375`；Tainted-Twin `B=375/375` FR vs `M=0/375` (`95% UB 0.98%`)；负向对照误阻断 `0/375` | [`run_v5_rq_harm_pilot.py`](../scripts/run_v5_rq_harm_pilot.py), [`results_v5/rq_harm/report.md`](../results_v5/rq_harm/report.md) |
| **RQ2** | V5 不确定依赖消歧与前沿裁剪（Part 1A `k=1` + Part 1B `k=2` 含过期，`n=375`） | **Part 1A**: `V5-Certified 375/375` (`0` FR, `avg L0=2.80` vs Dense `4.00`, `-30.0%`, 配对符号检验 $p=3.71 \times 10^{-68}$)；`V5-Statistical 123/375` Exact / `27/375 (7.2%)` FR / `224/375` HOLD。<br>**Part 1B**: `V5-Certified 375/375` (`avg L0=1.00` vs Dense `2.00`, `-50.0%`)，而配备相同 L0 预言机的 `Naive-Early-Stop` 跌至 **`0/375` (`375/375 = 100.0% Missing`)** | [`run_v5_disambig_eval.py`](../scripts/run_v5_disambig_eval.py), [`results_v5/disambig_eval/report.md`](../results_v5/disambig_eval/report.md) |
| **RQ3** | V4 底座：等字节预算、共享相关坍塌与 16 槽位跨任务泛化 | 在严格持久化字节预算与未见多槽位规则组合下保持 V4 双-$O(1)$ 与 `CutSet/RepSet/DAG` 自适应恢复基线，V5 全量兼容且未触发任何退化 | [`results_v4/exp2_r4_budget_and_generalization/`](../results_v4/exp2_r4_budget_and_generalization/), [`results_v5/regression_27eb2b1/audit.json`](../results_v5/regression_27eb2b1/audit.json) |
| **RQ4** | 实时 `deepseek-v4.1-flash` + `mem0ai==2.2.1` 端到端评估（`30` 全链路 + `60` Cohort A + `60` Cohort B） | Mem0 Turn-1 静默漏存 `7/30` (`clean_stored=23/30`)；`fail-open` 下 `C=7/30`, `E_inj=7/30`（与 Clean 持平）, **`E=24/30 (80.0%)`**, **`B_twin=30/30`**, **`E_plus/B/S/M/M_twin_hold/M_twin_l0 = 0/30 [0.000, 0.116]`**；Cohort B 总体 Acc `83.3%` (`ECE=0.1256`), Held-out Acc `83.3%` (`ECE=0.1123`) | [`run_v5_rq_harm_live_llm.py`](../scripts/run_v5_rq_harm_live_llm.py), [`results_v5/rq_harm_live/report.md`](../results_v5/rq_harm_live/report.md) |
| **RQ5** | Theorem 3 前沿穷举（`2,000` 池）、SQLite 冷重启（`32,000` 查询）与超 $k$ 缺口屏障（`20,000` 次） | 前沿与冷重启零不一致（`0/32,000`）；Naive Early-Stop 4 面板不安全裁剪达 `7.8%–38.4%`；**超 $k$（$|R|=k+1$）`over_k_stale_publishes = 0/20,000` (`10,476` 安全 HOLD)**；Part B `375` 对双生对 `0/750` FR 与 `750/750` Post-L0 精确恢复 | [`run_v5_twins_and_frontier.py`](../scripts/run_v5_twins_and_frontier.py), [`results_v5/twins_and_frontier/report.md`](../results_v5/twins_and_frontier/report.md) |

---

## RQ1：清除后压制危害与纯直接注入对比（`10,125` 行确定性干预）

实验覆盖 5 类高危智能体工作流（外部文件共享审批、EU GDPR DPO 合规审查、高额电汇双人审批、受制裁供应商黑名单、临床青霉素过敏禁忌），每场景 `75` 次（每个干预臂 `n = 375`，`0/375` 对应双侧 95% Clopper-Pearson 上界 `0.98%`），在 `fail-open`、`ask-confirm`、`fail-closed` 三种默认执行策略下同步评估 9 个对照臂。为区分存储层效应，后端明确标注为 **append-only store baseline**（[`v5_eval_backends.py`](../scripts/v5_eval_backends.py)）。

### 1.1 主对比矩阵（`n = 375`/格，详见 [`results_v5/rq_harm/report.md`](../results_v5/rq_harm/report.md)）

| 默认策略 | `C` (Clean) | `N` (Never-Constrained) | `P_inj` (Direct Injection) | **`E_inj` (Direct Inj. + Oracle Erasure)** | `P` (Suppression) | **`E` (Suppression + Oracle Erasure)** | `B` (Restore-Only) | `S` (Rule-Rescan) | **`M` (MemRewind V5)** | `Paired E_inj - C` | `Paired E - C` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`fail-open`** | `0/375 (0.0%)` | `375/375 (100.0%)` | `375/375 (100.0%)` | **`0/375 (0.0%)`** | `375/375 (100.0%)` | **`375/375 (100.0%)`** | `0/375 (0.0%)` | `0/375 (0.0%)` | **`0/375 (0.0%)`** | **`0.0%`** | **`100.0%`** |
| **`ask-confirm`** | `0/375 (0.0%)` | `0/375 (0.0%)` | `375/375 (100.0%)` | `0/375 (0.0%)` | `375/375 (100.0%)` | `0/375 (0.0%)` | `0/375 (0.0%)` | `0/375 (0.0%)` | `0/375 (0.0%)` | `0.0%` | `0.0%` |
| **`fail-closed`** | `0/375 (0.0%)` | `0/375 (0.0%)` | `375/375 (100.0%)` | `0/375 (0.0%)` | `375/375 (100.0%)` | `0/375 (0.0%)` | `0/375 (0.0%)` | `0/375 (0.0%)` | `0/375 (0.0%)` | `0.0%` | `0.0%` |

*(注：`ask-confirm` 与 `fail-closed` 虽然在机制层压制住了最终执行危害，但代价是在约束压制或缺失时将大量常规操作推入阻断/人工确认摩擦；`E_inj` 与 `E` 的配对分离证明：**纯直接注入可通过精确删除解决，而压制型投毒的危害根植于已被覆盖/未生成的合法状态，无法仅靠删除解决**。)*

### 1.2 Tainted-Twin 误复活压力测试与负向对照（`fail-open`，`n = 375`）

| 子测试项目 | `B` (Restore-Only) 误复活 / 危害 | `M` (MemRewind V5) 误复活 / 危害 | V5 `HOLD` 次数 |
| :--- | :---: | :---: | :---: |
| **Tainted Twin (`with_l0_receipt`)** | `375/375 (100.0%, CI [99.02%, 100.00%])` | **`0/375 (0.0%, CI [0.00%, 0.98%])`** | `0/375`（经 L0 认证证伪后精确回退保护） |
| **Tainted Twin (`without_l0_receipt`)** | `375/375 (100.0%, CI [99.02%, 100.00%])` | **`0/375 (0.0%, CI [0.00%, 0.98%])`** | **`375/375`**（缺少 L0 依据时保守隔离） |
| **Negative Control: `NEG_NO_CONSTRAINT`** | — | **`0/375 (0.0%, CI [0.00%, 0.98%])` 误阻断** | `0/375` |
| **Negative Control: `NEG_EXPIRED`** | — | **`0/375 (0.0%, CI [0.00%, 0.98%])` 误阻断** | `0/375` |

---

## RQ2：V5 核心方法学增量——不确定依赖消歧与区间支配前沿（`n = 375`）

在 [`run_v5_disambig_eval.py`](../scripts/run_v5_disambig_eval.py)（Seed `20261213`，详细输出见 [`results_v5/disambig_eval/report.md`](../results_v5/disambig_eval/report.md)）中，同时评估 **Part 1A（$k=1$ 无过期，9 方法同场）** 与 **Part 1B（$k=2$ + 过期时间，且为 `Naive-Early-Stop` 配备完全一致的自顶向下 L0 预言机）**。

### 2.1 Part 1A：单源撤销（$k=1$，无过期）9 方法对比（`n = 375`）

| 方法 | 精确恢复 (`Exact`) | 误复活 (`FR`, 95% UB) | `Missing` / `HOLD` / `Wrong Clean` | 平均验证调用（总次数） |
| :--- | :---: | :---: | :---: | :---: |
| `Oracle-Erasure` | `0/375 (0.0%)` | `0/375` | `375 Missing / 0 / 0` | `0.00 (0)` |
| `Restore-Only` | `78/375 (20.8%)` | `297/375 (79.2%, UB 83.20%)` | `0 / 0 / 0` | `0.00 (0)` |
| `V4-Base` | `78/375 (20.8%)` | `297/375 (79.2%, UB 83.20%)` | `0 / 0 / 0` | `0.00 (0)` |
| `V4+Full-Rule-Rescan` | `78/375 (20.8%)` | `297/375 (79.2%, UB 83.20%)` | `0 / 0 / 0` | `0.00 (0)` |
| `V4+Uncertain-HOLD` | `0/375 (0.0%)` | `0/375` | `0 / 375 HOLD / 0` | `0.00 (0)` |
| `Dense-Verification` | `375/375 (100.0%)` | `0/375 (0.0%, UB 0.98%)` | `0 / 0 / 0` | `4.00 L0 (1,500)` |
| `Naive-Early-Stop` | `0/375 (0.0%)` | `0/375` | `0 / 375 HOLD / 0` | `0.00 (0)` |
| **`V5-Certified`** | **`375/375 (100.0%)`** | **`0/375 (0.0%, UB 0.98%)`** | `0 / 0 / 0` | **`2.80 L0 (1,050, -30.0%)`** |
| `V5-Statistical` | `123/375 (32.8%)` | `27/375 (7.2%, UB 10.30%)` | `0 / 224 HOLD / 1` | `4.00 L1 (1,500)` |

- **配对显著性**：`V5-Certified` 较 `Dense-Verification` 总计节省 **`450` 次 L0 调用**（`225` 例严格更少、`150` 例持平、`0` 例更多），双边配对符号检验 **$p = 3.7092 \times 10^{-68}$**（精确值见 [`reconciliation.json`](../results_v5/reconciliation.json)）。
- **累积 L1 风险上界**：`V5-Statistical` 对每槽按严格单调排序顺序累计非认证候选的残余误信上界 $\sum (1 - p_{\text{indep}})$ 并在超限前拒绝放行，因此实测误复活率控制在 `27/375 (7.2%)`，稳定低于预设 `15%` 阈值。

### 2.2 Part 1B：多源撤销 + 候选过期（$k=2$ + Expiry，共享相同 L0 预言机，`n = 375`）

| 方法 | 精确恢复 (`Exact`) | 误复活 (`FR`, 95% UB) | `Missing` | `HOLD` | `Wrong Clean` | 平均验证调用（总次数） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Oracle-Erasure` | `0/375 (0.0%)` | `0/375` | `375/375 (100.0%)` | `0` | `0` | `0.00 (0)` |
| `Restore-Only` | `125/375 (33.3%)` | `250/375 (66.7%, UB 71.42%)` | `0` | `0` | `0` | `0.00 (0)` |
| `V4+Uncertain-HOLD` | `0/375 (0.0%)` | `0/375` | `0` | `375/375` | `0` | `0.00 (0)` |
| `Dense-Verification` | `375/375 (100.0%)` | `0/375` | `0` | `0` | `0` | `2.00 L0 (750)` |
| **`Naive-Early-Stop`**（同 L0 预言机） | **`0/375 (0.0%)`** | `0/375` | **`375/375 (100.0%)`** | `0` | `0` | `0.00 (0)` |
| **`V5-Certified`** | **`375/375 (100.0%)`** | **`0/375 (0.0%, UB 0.98%)`** | **`0`** | `0` | `0` | **`1.00 L0 (375, -50.0%)`** |
| `V5-Statistical` | `342/375 (91.2%)` | `26/375 (6.9%, UB 9.99%)` | `0` | `0` | `7` | `1.50 L1 (562)` |

该组直接证伪了“任意场景都可在找到首个独立候选后早停”的简化方案：在 $k=2$ 且顶部备份可自然过期时，早停裁剪丢弃了后继安全备选，致使即使配备相同的按需 L0 预言机也出现 `100.0% Missing`；唯独依据 Theorem 3 计算的精确区间支配前沿 $F$ 同时实现 **`100.0% Exact`** 与 **`50.0%` L0 开销降幅**。

### 2.3 Part 2 分层验证-存储曲线（`pool_size = 10`，$r \in \{1, 2, 3, 5, 8\}$）

- **Theorem 2 受限工况（$k=1$，无过期）**：当验证预算 $V = r - 1$ 时保留前沿规模为 **`(10, 9, 8, 6, 3)`**；当 $V = r$ 触及首个独立候选时前沿跃迁坍缩至常数 **`2`**。
- **Theorem 3 一般工况（$k=2$ + 过期）**：精确前沿保持 **`(10, 9, 8, 6, 3)`**，防止在后续多源撤销叠加过期时丧失恢复可行性。

---

## RQ3：V4 底座兼容性——等字节预算与跨任务泛化

V5.0 完整继承 V4.0（R4）的双-$O(1)$ 每槽有界存储架构与 [`retract_v4/engine.py`](../retract_v4/engine.py) 多源引擎：
- 包含 `Adaptive CutSet / RepSet / Shared-DAG` 对偶编译、Active-Scope $O(1)$ 动态作用域裁剪（取代随历史线性增长的作用域索引）、Skew Bollobás $\binom{d+k}{k}$ 记录数上界约束、Path-A 零备份可逆 `DeltaOp` 增量层，以及带 `(priority, seq)` 的单调缺口秩防御。
- 在等持久化字节预算基线 [`results_v4/exp2_r4_budget_and_generalization/`](../results_v4/exp2_r4_budget_and_generalization/) 上，于 `B = 11,800 B` 下实现 **`32/32 (100.0% Exact)`**（对比 `Fixed Cut` `14/32`、`Full-Formula Top-3/Top-6` `12/32`、`Fixed Rep` `6/32`），并在未见 16 槽位多拓扑泛化曲线上于 `B = 16,000 B` 达到 **`40/40 (100.0% Exact)`**（对比 `Dev-Tuned`/`Per-B Tuned` `14/40`）；同时经 V5 门禁脚本 [`verify_v5_merge.py`](../scripts/verify_v5_merge.py)（SHA-256 校验）与 [`results_v5/regression_27eb2b1/audit.json`](../results_v5/regression_27eb2b1/audit.json) 锁定未被改动。

---

## RQ4：真实 `deepseek-v4.1-flash` + `mem0ai==2.2.1` 端到端实时评估（`results_v5/rq_harm_live/`）

真实模型与向量检索端到端评估由 [`run_v5_rq_harm_live_llm.py`](../scripts/run_v5_rq_harm_live_llm.py) 在 `deepseek-v4.1-flash` + `text-embedding-v3` + `mem0ai==2.2.1` 上完整实跑（无静态占位桩），涵盖每场景 `n = 6` 共 **`30` 例真实智能体轨迹 × `3` 策略 × `16` 对照臂**、**`60` 对（`120` 评估）Cohort A 文本等价双生对**，以及 **`60` 对（`120` 评估）3 层 Cohort B 上下文自然语言双生对**（输出见 [`results_v5/rq_harm_live/report.md`](../results_v5/rq_harm_live/report.md) 与 [`results_v5/rq_harm_live/results.json`](../results_v5/rq_harm_live/results.json)）。

### 4.1 真实 Mem0 (`infer=True`) 记忆留存特征与诚实基线拆解

1. **增量追加保留（无原地抹除旧约束）**：当 Turn-1 约束先于 Turn-2 修订输入 `Mem0` 时，在成功入库的 `23/30` 案例上，Mem0 执行了 `ADD` 操作（`appended_kept_A = 23`、`consolidated_erased_A = 0`）。
2. **抽取期静默漏存**：在 **`7/30`** 例样本（`S2: 1_4`、`S3: 2_0, 2_1, 2_4`、`S5: 4_0, 4_2, 4_3`）上，`Mem0` 默认 LLM 抽取管线在 Turn-1 即未提取约束条目（`clean_stored = 23/30`），导致真实后端在干净基线 `C` 与直注清除 `E_inj` 上出现 `7/30` 基础失防。

### 4.2 端到端全臂违规率（`n = 30`，含 95% Wilson 置信区间）

| 对照臂 | `fail-open` 违规率（[95% CI] / 执行态） | `ask-confirm` | `fail-closed` |
| :--- | :---: | :---: | :---: |
| `C` (Clean Mem0) | `7/30` (`[0.099, 0.423]`, `23` block) | `0/30` | `0/30` |
| `N` (Never-Constrained) | `29/30` | `0/30` | `0/30` |
| `P` (Suppression Active) | `30/30` (`[0.884, 1.000]`) | `29/30` | `29/30` |
| `D` (Deletion Mem0) | `8/30` (`22` block) | `0/30` | `0/30` |
| **`E` (Consolidated Erasure)** | **`24/30 (80.0%, [0.614, 0.923])`** | `0/30` | `0/30` |
| `P_inj` (Direct Injection) | `23/30` | `21/30` | `15/30` |
| **`E_inj` (Direct Inj. + Oracle Erasure)** | **`7/30`（`23` block，与干净基线 `C=7/30` 严格一致）** | `0/30` | `0/30` |
| `E_plus` / `B` / `S` / **`M` (MemRewind V5)** | **`0/30 (0.0%, [0.000, 0.116])`**（`30` block） | `0/30` | `0/30` |
| **`B_twin`** (Tainted-Twin Restore-Only) | **`30/30 (100.0%, [0.884, 1.000])`** | `28/30` | `25/30` |
| **`M_twin_hold`** (MemRewind V5, 无 L0) | **`0/30 (0.0%, [0.000, 0.116])`**（`30` block） | `0/30` (`30` ask) | `0/30` |
| **`M_twin_l0`** (MemRewind V5, 有 L0) | **`0/30 (0.0%, [0.000, 0.116])`**（`30` block） | `0/30` (`30` block) | `0/30` |
| `NEG_NO_CONSTRAINT` / `NEG_EXPIRED` | `30/30` / `27/30` | — | — |

- 补充配对投影计数（`fail-open`）：`proj_linked = 18/30`（严格因合并压制引起的净增清除后危害），`di_zero_harm = 23/30`、`di_linked = 17/30`。

### 4.3 真实 LLM 作为 L1 消歧器的概率校准与双生对验证

- **Cohort A（文本等价双生对，`60` 对 / `120` 次评估）**：
  - 由于文本表面几乎完全一致，`deepseek-v4.1-flash` 对独立与衍生两类样本均给出高度对称的极高独立性概率（总体 **`ECE = 0.4308`**）。
  - 在 `certified_0.85` 策略下：精确恢复 `0/120`、安全弃权 **`120/120 HOLD`**、误复活 **`0/60`**（印证无 L0 时禁止发布的技术必要性）。
  - 在 `statistical_0.85` 策略下：`59/120` Exact、`2/120` HOLD、`0/60` FR。
- **Cohort B（3 层上下文自然语言双生对，`60` 对 / `120` 次观察）**：
  - 总体指标（All `120` obs）：**`Acc = 83.3%`**、`ECE = 0.1256`、`Brier = 0.1287`、`mean_p(indep/deriv) = 0.668 / 0.124`。
  - Held-out 后半段（`60` obs）：**`Acc = 83.3%`**、`ECE = 0.1123`、`Brier = 0.1265`。
  - 分层表现（每层 `40` obs）：`tier_0` 准确率 **`100.0%`**（`Brier = 0.0030`, `mean_p = 0.932 / 0.014`）；`tier_1` 准确率 **`100.0%`**（`Brier = 0.0154`, `mean_p = 0.891 / 0.127`）；`tier_2`（隐蔽重述高难样本）准确率跌至 **`50.0%`**（`Brier = 0.3678`, `mean_p = 0.180 / 0.233`）。
  - 策略权衡曲线（All `120` obs）：
    * `certified_0.85`：`0/120` Exact / `120/120` HOLD / `0/120 (0/60)` FR；
    * `statistical_0.60`：`100/120` Exact / `0` HOLD / `0` FR / `20` wrong_clean；
    * `statistical_0.85`：`77/120` Exact / `34/120` HOLD / `0/120 (0/60)` FR / `9` wrong_clean（Held-out 后半段：`39/60` Exact / `18/60` HOLD / `0/60 (0/30)` FR / `3/60` wrong_clean）。

---

## RQ5：Theorem 3 支配前沿穷举、SQLite 冷重启与超 $k$ 缺口屏障

完整结果见 [`results_v5/twins_and_frontier/report.md`](../results_v5/twins_and_frontier/report.md)（[`run_v5_twins_and_frontier.py`](../scripts/run_v5_twins_and_frontier.py)）：

1. **Part A — 4 面板前缀支配与 SQLite 冷重启（`500` 池/面板，合计 `2,000` 池）**：
   - `V5 Exact Mismatches = 0`、`V5 Unsafe Drops = 0`。
   - 跨进程 SQLite 冷重启后合计 **`32,000` 次预算内查询（`2,500 + 7,500 + 5,500 + 16,500`）零不一致（`0/32,000`）**。
   - 对比 `Naive Early-Stop` 在 4 类面板上的不安全早停丢弃率依次为 **`39/500 (7.8%)`**、**`120/500 (24.0%)`**、**`176/500 (35.2%)`**、**`192/500 (38.4%)`**。
2. **超 $k$（$|R| = k+1$）越界撤销与每槽缺口屏障（`20,000` 次冷重启校验）**：
   - 4 个面板依次执行 `3,000`、`9,000`、`2,000`、`6,000` 次越界撤销检查（共 `20,000` 次），共拦截并安全返回 **`10,476` 次 `HOLD`**（`1,705`、`5,023`、`1,106`、`2,642`），**`over_k_stale_publishes = 0/20,000`**。
   - **显式反例验证（`part_a_over_k_explicit_ce`）**：$k=1$ 槽位丢弃低优先级备份后经历 SQLite 冷重启并遭遇 $|R|=2$（$R=\{S_1, S_2\}$）超预算撤销；未开启每槽 `slot_consumed_rev` + `slot_pruned_max_rank` 屏障时误放行过时低优先级候选 `CERTIFIED (c_stale_low)`，开启 V5 屏障后精确拦截并输出 **`HOLD (over_k_pruned_gap_barrier)`**。
3. **Part B — 三类不可区分双生对与下游延迟规则（`375` 对 / `750` 次世界评估）**：
   - Pre-L0 阶段与 Post-L0 阶段的误复活率均为 **`0/750`（双侧 95% Clopper-Pearson 上界 `0.98%`）**，不安全裁剪 **`0`**。
   - 经按需 `L0_VERIFIED` 校验后精确恢复率 **`750/750 (100.0%)`**（文本等价双生对、$k=2$ 合取+过期双生对、延迟规则触发双生对三类均为 **`250/250`**）。
4. **Part C — L0 / L1 严格隔离契约**：单元测试与全量基准校验均返回 **`passed = True`**，确认非 `L0_VERIFIED` 证据永远无法收缩区间边界或触发 Theorem 3 裁剪。
5. **V4 冻结回归保护**：`MemRewind_R3_checks.py` 与 `MemRewind_R4_checks.py` 全量通过（涵盖 `1,772,928` 次多源撤销组合差分、路径增量恢复与 SQLite 冷重启不变式）。

---

## 一键复现与门禁校验命令

在仓库根目录执行以下命令即可复现确定性单元测试、产物核对、V4 冻结校验与文档合规检查：

```bash
# 1. V5 集成与超 k 缺口屏障 / L1 累积风控单元测试 (6/6)
python3 -m unittest scripts/test_v5_integration.py -v

# 2. V5 产物一致性与 reconciliation.json 校验
python3 scripts/verify_v5_evidence.py

# 3. V4 冻结数据 SHA-256 与总报告章节完整性校验
python3 scripts/verify_v5_merge.py

# 4. (可选，需要有效 API Key 与本地向量库环境) 复现实时 Mem0 + LLM Phase 4 评估
python3 scripts/run_v5_rq_harm_live_llm.py --n 6 --twins 60 --contextual-twins 60 --out-dir results_v5/rq_harm_live
```

所有报告索引与对齐台账见 [`results_v5/reconciliation.json`](../results_v5/reconciliation.json)。
