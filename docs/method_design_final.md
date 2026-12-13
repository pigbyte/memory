# MemRewind V2.0 Final Architecture & Formal Method Specification

> **定位与学术谱系**：`MemRewind` 将长周期 LLM 智能体记忆的“投毒污染撤回、有损压缩恢复与隐式计划重建”严格形式化为**有损状态下的选择性入侵恢复（Lossy-State Selective Intrusion Recovery）**——纵向承接经典系统安全中的选择性入侵恢复脉络（Taser / RETRO 恢复视界 / WARP 分域配额与修复代际），并在非确定性语义流水线中融合可控风险边界与状态证据闭环（Planarian / TOLERANCE / $\mu$Verum 前向选择性补偿）。

---

## 0. 核心三项研究贡献收束

与仅将依赖追踪与节点裁剪用于“已存在记忆节点”的传统恢复机制不同，`MemRewind` 收束为以下三个相互支撑的独立安全与系统贡献：

1. **压制型投毒定义与恢复语义（Suppression Poisoning & Dual Semantics）**：
   揭示记忆投毒不仅篡改智能体“记住了什么”，还会导致合法信息“从一开始就未能写入生效（Suppressed）”及关联条件规则“从未被触发 instantiated（Unborn Plans）”。形式化区分“写时准入语义（$\mathcal{S}_{\text{adm}}$）”与“合意重评语义（$\mathcal{S}_{\text{elig}}$）”，并借助前向选择性补偿（Forward Selective Compensation）原子合成因恶意前提长期处于沉睡状态的合法计划及实时动作参数。
2. **反事实支配压缩与双路径对偶表示（Counterfactual Memory Compression）**：
   建立累计 $k$ 源撤回保证下的极小失效割集与代表性充分支持（Representative Sufficient-Support）对偶压缩算法，利用 **Skew Bollobás 集对定理（Set-Pairs Theorem）** 给出正布尔支持宽度 $d$ 与容错阶数 $k$ 下每个槽位所需保留充分支持记录数的紧致上界：
   $$N \le \binom{d+k}{k}$$
   在此基础上设计自适应选择器 `choose_adaptive_mode`（在宽析取-合取组上自动切换 `rep` 证人表、在深合取子句上切换 `cut` 极小割集、越界回退共享 `dag`），辅以**生存期感知支配判定（Expiry-Aware Dominance）**、**每槽位独立作用域预算（Per-Scope $k$）** 与**零旧值备份可逆代数增量（Reversible Algebraic Delta）**。
3. **带可证明不变量的可验证恢复流水线（Verified Memory Recovery）**：
   构建“确定性结构化快路径（TCB）+ 分布无关风险校准慢路径”双层恢复引擎，明确 **$\text{gap\_rank} = (\text{priority}, \text{seq})$** 二元组防绕过水位线、Kleene 三值逻辑 $K_3$ **Stop-on-$\mathrm{U}$ 信息序单调不变量**、全派生槽屏障推进（$\text{recomputed\_rev} = v_{\text{rev}}$）、以及生产默认的 **`PolarGuard @ 0.80`（含否定/极性词干与条件/引述门控）** 与高安全对抗下的 **`Verbatim-Span`** 分级威胁模型，并以**预注册定序（Fixed-Sequence, $\delta=0.05$）** 与 **6 阈值 Bonferroni FWER（$\delta=0.05/6$）** 双重校准连续风险阈值 $\lambda^*$。

---

## 1. 威胁模型与双恢复语义（Threat Model & Recovery Semantics）

### 1.1 信任模型与四类攻击面

系统将记忆读写划分成两组信任边界：
- **可信控制面（Tier-0 TCB & Principal ACL）**：按 `(主体, 字段属性/类型)` 定义静态局部偏序 ACL（Static Partial-Order ACL）。只有持有字段写权限的授权主体或经用户显式确认的工作流可写入结构化规则（`AuthorizedRule`）与任务结项标记（`closed`）。结构化字段与外置不可篡改锚点（`OutOfBandAnchor`）的来源标识与版本号持久化受完整性保护。
- **非可信数据面与推理组件**：外部网页/邮件/工具回执、低权限第三方输入以及负责自由文本摘要压缩或局部去密的 LLM 均视为**不可信（Untrusted）**。

在此边界下，`MemRewind` 抵御四类系统性攻击：
1. **静默条件压制（Silent Suppression）**：攻击来源 $S_R$ 在 $t_0$ 以高优先级写入错误事实 $v_R$，导致后续低优先级合法写入 $v_{\text{legit}}$ 在压缩期或写准入期被直接丢弃，并进一步阻止“本应在 $v_{\text{legit}}$ 下激活的条件规则（Post-$R$ Unborn Rules）”在历史任一时刻生成实例节点——纯依赖快照回滚（如 ChronoMem）或现存节点图裁剪（如 MemoRepair）均无法凭空恢复从未生成过的计划。
2. **驱逐降级与序号绕过攻击（Eviction-Induced & Rank-Inversion Downgrade）**：攻击者通过低质量高频写入洪泛挤占有限备份配额，诱导防御方在撤回 $S_R$ 时因找不到完整后续版本而错误降级回滚到一个过时或优先级更低的旧候选值（Stale Rollback）；特别地，当优先级与写入时间戳发生交叉（$A$ 优先级高但序号早且被淘汰，$B$ 优先级低但序号晚且留在库中），仅比较单维时间序号 `gap_seq` 会导致安全绕过。
3. **污点蔓延拒绝服务（Taint-Creep DoS）**：利用全局共享累计撤回预算 $|R_{\text{cum}}|$ 或无限合并滚动摘要，在无关噪声槽位触发超过 $k$ 次撤回（或在一处埋毒污染长达数月的共享摘要），迫使整个系统无关槽位大面积进入 `Hold` 甚至惨遭连坐清空。
4. **撤回期并发竞态与语义逃逸（Revocation TOCTOU & Semantic Bypass）**：异步摘要任务携带过期版本写回导致僵尸复活（Zombie Writeback）；或非可信 LLM 在去密重构时通过单否定词（`"not"`）、反义词替换、数值漂移或将条件/引述误提升为无条件事实来绕过纯词法重放检查。

### 1.2 双恢复语义：$\mathcal{S}_{\text{adm}}$ vs. $\mathcal{S}_{\text{elig}}$

定义有序候选全排序键值：
$$\text{rank}(c) = (\text{priority}(c),\ \text{seq}(c))$$
给定累计撤回集合 $R_{\text{cum}}$，针对某槽位 $\kappa = (\text{entity}, \text{attr})$ 历史上的全部提议序列 $H_\kappa = \langle w_1, w_2, \dots, w_T \rangle$：
- **写时准入语义（`Admitted`, $\mathcal{S}_{\text{adm}}$）**：仅当写提案 $w_i$ 在提出瞬间未遭当期更高优先级在位写者压制且未被策略拒绝时，才准许进入反事实候选集；适用于严格不可越权覆盖的审计策略与高完整性配额场景。
- **合意重评语义（`Eligible`, $\mathcal{S}_{\text{elig}}$）**：只要写提案 $w_i$ 在写入时满足静态来源权限 ACL 及 5 条非复活边界，即使当时被暂居高位的未撤回提案 $w_R$ 暂时压制（`cur_prio > priority`），仍将其作为受压制反事实候选（`is_suppressed = True`）按反事实预算逻辑筛选保留；当 $w_R$ 事后被撤回时，系统立即以反事实世界从未发生 $w_R$ 的顺序重新裁决，自动唤醒被压制的合法值及衍生计划。

### 1.3 五条非复活安全边界（Non-Revival Safety Boundaries）

引擎在接入路径与提交点强制守恒以下五条 TCB 边界：
- **(a) 零/负优先级拒绝**：`priority <= 0` 直接拒绝入库（`denied_zero_priority`）。
- **(b) 已撤回或已过有效期拒绝**：若 `source_id` 已在 $R_{\text{cum}}$ 中、或写提案自带有效期 `expires_at <= current_step`（历史过期 TTL），写提议立即拒绝。
- **(c) 派生上游依赖合取绑定**：任何由先序读取派生出的新写入 $c$，其支持公式自动与所依赖上游槽位支持公式作合取连接（`DAG.AND`），彻底杜绝投毒派生洗白。
- **(d) 越权副作用拒绝**：标有 `denied_side_effect` 或越出 `(principal, attr)` ACL 边界的写入立即拒收。
- **(e) 动作沙箱挂起隔离（`PendingPlan` Isolation）**：条件规则触发后**永远不直接执行外部不可逆动作（如发邮件/改日历）**，而是生成携带条件支持树及参数归因的 `PendingPlan` 对象；在存在版本屏障或参数未知时强制进入 `hold_unverified` 并在上下文中回注 State Evidence。

---

## 2. 数据结构设计（Core Persisted State & Schema）

系统持久化核心由五类紧致结构组成，并支持精确序列化字节（`total_persisted_bytes`）及 SQLite 磁盘页测量（`measure_sqlite_disk_bytes`）：

| 数据结构 | 关键字段与编码 | 安全与工程角色 |
|---|---|---|
| **1. `active_slots` & `candidates`** | `slot_key -> [{cand_id, value, rank=(prio, seq), dag_root_id/None, trust_domain, expires_at}]` | 按降序 `rank` 保存每个槽位的在位赢家及反事实支配压缩后保留的必要后备候选（单槽受 `MAX_COW_PER_SLOT` 与分域配额硬约束）。 |
| **2. 双对偶支持表（`dag_nodes`, `rep_records`, `cut_records`）** | `BooleanDAG(id -> true \| false \| leaf(s) \| and(...) \| or(...))`；`slot_rep_records`；`slot_cut_records` | 以共享有向无环图或对偶证人/极小割集存储多源布尔支持条件，消除 $2^m$ 级联 DNF 展开爆炸。 |
| **3. 作用域与退化水位线（`gaps`, `scope_index`）** | `evicted_gap_rank[(prio, seq)]`、`dominance_dropped_rank[(prio, seq)]`、`slot_loss_count`、`slot_scope_sources[slot_key]` | 分别追踪物理淘汰缺失最高秩、超 $k$ 剪枝恢复最高秩、非预期过期计数及各槽位局部来源集；保证独立域噪声撤回零蔓延。 |
| **4. 规则与挂起计划（`rules`, `trigger_index`, `pending_plans`）** | `AuthorizedRule(rule_id, out_slot, cond_AST, then_act, else_act, rule_dag_id)` + DAG 环检测 | 注册期静态检测规则图无环（DAG check）；撤回时通过 `trigger_index` 定位受波及规则切片，仅修改受影响 `PendingPlan`。 |
| **5. 外置可验证锚点与零备份增量（`anchors`, `delta_ops`）** | `OutOfBandAnchor(source_id, quote, trust_domain, priority, seq)`；`DeltaOp(op_kind, delta_arg, base_cand_seq, undone, intervened)` | 为自由文本慢路径提供不可伪造原文引用；为结构化日期/整数微调提供无旧值拷贝代数逆运算。 |

---

## 3. 多源反事实支配压缩与复杂度界（Counterfactual Compression & Bounds）

### 3.1 Skew Bollobás 集对上界与代表性证人 vs. 极小失效割集对偶

设某正布尔支持公式组中每个极大合取充分支持（Minimal Sufficient Support）至多需要 $d$ 个来源（支持宽度为 $d$），系统目标提供最多累计 $k$ 个恶意/失效来源撤回下的完全无损恢复（$\lvert R_{\text{cum}} \cap \text{scope}(\kappa)\rvert \le k$）。

- **理论边界（应用推论）**：依据极值组合数学中的 Skew Bollobás 集对定理与加权代表族构造（针对固定优先级、正布尔支持有限模型），单个字段为抵抗任意 $k$ 源累计撤回所需保留的独立充分支持证人记录数量严格受控于：
  $$N_{\text{rep}}(\kappa) \le \binom{d+k}{k}$$
  当 $d=1$ 时退化为 $N \le k+1$（证明在纯单源线性依赖下 `Top-(k+1)` 控制基线与复杂算法打平）；而在真实工作流中常见的复合多源依赖（$d \ge 2$）场景下，$\binom{d+k}{k}$ 提供了精确的多维数据结构容量指导（注：该界限定的是充分支持记录条数上界，物理存储字节仍取决于具体字符编码、共享图压缩率与槽位索引 Overhead）。
- **自适应对偶选择器（`choose_adaptive_mode`）**：
  单一表示均可能在特定结构下触发组合爆炸——例如 $(A_1\land\dots\land A_{10}) \lor (B_1\land\dots\land B_{10}) \lor (C_1\land\dots\land C_{10})$（`3×10` 宽析取组）拥有高达 $10^3 = 1{,}000$ 个 $k=3$ 极小失效割集，而代表性充分支持 `rep` 仅需 **$3$ 条证人记录**；相反，$\bigwedge_{i=1}^8 (x_i \lor y_i)$（`8×2` 宽合取子句）仅有 **$8$ 个极小割集**，而 `rep` 在 $k=3$ 下需膨胀至 **$93$ 条记录**（DNF 更是高达 $256$ 条子句）。
  因此 `MemRewind` 在 `_compress_slot_candidates` 中同时运行带上限保护（`cut_limit = rep_limit = 64`）的 `compress_cut_records` 与 `compress_rep_records`：
  1. 若两者均在预算内且无溢出，直接按精确序列化字节最小者编译为 `'rep'` 或 `'cut'`（并物理剪枝未被证人/割集引用的冗余低优先候选，同时登记其 $\text{dominance\_dropped\_rank}$）；
  2. 若任一表示超出上限 `64` 触发防爆炸截断，立即跳过并自动选用更紧凑的对偶模式或原生共享 **`'dag'`** 表示，从而在任意 DAG 拓扑上同时避免组合爆炸与信息失真。

### 3.2 生存期感知支配（Expiry-Aware Dominance）与非预期失去计数

若高优先级候选 $k_h$ 附带有限生存期 `expires_at`（例如临时日程覆盖将于步骤 $T_{\text{exp}}=10$ 自动过期），而低优先级候选 $c_i$ 拥有更长生存期（或永久 `expires_at=None`），则即使在 $t < 10$ 时 $k_h$ 逻辑蕴涵 $c_i$（甚至同源写入），$k_h$ **绝不能在反事实压缩中消灭 $c_i$**——否则到达 $T_{\text{exp}}$ 时 $k_h$ 自然过期将导致永久基准 $c_i$ 凭空丢失。

引擎在支配压缩期强制执行**生存期偏序检查** $\text{Outlives}(k_h, c_i)$：
$$\text{Outlives}(k_h, c_i) \iff (k_h.\text{expires\_at} = \text{None}) \ \lor \ (c_i.\text{expires\_at} \ne \text{None} \land k_h.\text{expires\_at} \ge c_i.\text{expires\_at})$$
- **调度过期（`advance_time_and_expire(now_step)`）**：由于多生存期分组（Expiry-Bucket Stratification）确保每条长期存活候选均已由同等或更长期限的更高候选校验，按计划到期清除短寿候选**绝对无损长期可恢复性**，不会触发冗余 `Hold`。
- **非预期提前淘汰（`expire_candidate_unscheduled`）**：若在保候选因外部紧急 TTL 清理或异常而被提前移除，系统无条件推进 `slot_loss_count[slot] += 1`，将其计入局部作用域失效率：
  $$\text{eff\_rev\_cnt}(\kappa) = \lvert R_{\text{cum}} \cap \text{scope}(\kappa) \rvert + \text{slot\_loss\_count}[\kappa]$$

### 3.3 每槽位独立作用域（Per-Scope $k$）

`MemRewind` 为每个槽位 $\kappa$ 维护写来源作用域 `slot_scope_sources[k]`（包含直接写入者、合取依赖源及受控增量来源）。仅当 $\text{eff\_rev\_cnt}(\kappa) > k_{\text{order}}$ 时才激活 $\text{dom\_rank}$ 过载保护。该机制完全隔离了跨槽位的噪声洪泛：在无关槽位发起任意数量（例如 $10$ 次）的噪声源撤回，不会消耗关键工作流槽位的 $k$ 容错配额，彻底消除 Taint-Creep DoS 引发的无端 `Hold`。

### 3.4 零旧值备份可逆代数增量（Reversible Algebraic Delta Fast-Path）

针对日历顺延/提前（`shift_day`）与整型配额增减（`add_int`）等单射代数更新：若在位顶格候选尚无未撤销的叠加增量且提案优先级不低于在位者，直接原地变换 `active_slots` / 顶格值，仅写入 1 条微小的 `DeltaOp` 运算日志（零 CoW 旧值副本）。单次撤回执行代数逆运算（`invert_algebraic_delta`）且带 `undone` 幂等标记；若中间曾发生高优先级实质性覆写，标记 `intervened = True` 并安全退回精确 CoW 候选判定。

---

## 4. 可验证恢复算法与慢路径统计安全边界（Verified Recovery & Calibration）

### 4.1 确定性结构化快路径与核心不变量

#### 不变量 A：$\text{gap\_rank} = (\text{priority}, \text{seq})$ 防降级屏障
定义槽位级缺失最高水位线：
$$\text{bar}(\kappa) = \max\Big(\text{evicted\_gap\_rank}[\kappa],\ \mathbb{I}[\text{eff\_rev\_cnt}(\kappa) > k] \cdot \text{dominance\_dropped\_rank}[\kappa]\Big)$$
在 `resolve_slot(k)` 降序扫描候选池 `pool` 时，对任意候选 $c$：
- **强制比较完整二元组 $\text{rank}(c) \le \text{bar}(\kappa)$**（而非仅比较 `seq` 或严格 `<`）。若在排序 $c$ 之前（包括与 $\text{bar}(\kappa)$ 优先级与序号交错的更高优先级早先被淘汰版本，如反例 $A=(2,1)$ 被逐出、$B=(1,2)$ 留存、$C=(3,3)$ 被撤回）存在任何未证伪缺失或超 $k$ 剪枝边界，引擎必须立即返回 `HOLD("gap_or_over_k_barrier")`，从信息论上严格保证 **Zero Stale Rollback**。

#### 不变量 B：Kleene $K_3$ Stop-on-$\mathrm{U}$ 与信息序单调性
每个候选的实时支持判定 `_eval_cand_k3(c)` 在 $\{\mathrm{T}, \mathrm{F}, \mathrm{U}\}$ 中取值：
- 在 `'dag'` 模式下做全图无损失求值；在 `'rep'` 模式下，存在未命中 $R_{\text{cum}}$ 的充分证人即判为 $\mathrm{T}$，全部命中且在局部 $k$ 界内判为 $\mathrm{F}$，超出界则保守判为 $\mathrm{U}$；在 `'cut'` 模式下，命中任一极小割集即判为 $\mathrm{F}$，未命中且在界内判为 $\mathrm{T}$，超界判为 $\mathrm{U}$；
- 对受截断的 DNF 或受限分支（及后续规则中的否定算子 $\neg_3$），由于 Kleene 逻辑在信息偏序 $\mathrm{U} \sqsubseteq \{\mathrm{T}, \mathrm{F}\}$ 上**严格单调**（特别地 $\neg_3 \mathrm{U} = \mathrm{U}$、$\mathrm{U} \land \mathrm{T} = \mathrm{U}$），任何保守截断只会令节点由有效状态退化为 $\mathrm{U}$，**绝不可能因截断而将 $\neg A$ 误算为 $\mathrm{T}$ 触发否定分支误放**；
- 降序扫描 `pool` 时：遇到 $\mathrm{F}$ 继续下探；**一旦遇到首个 $\mathrm{U}$ 立即中止并返回 `HOLD`（Stop-on-$\mathrm{U}$ 不变量）**，绝不跳过状态未决的更高优先候选去偷跑发布更低优先级旧值；遇到 $\mathrm{T}$ 且确认自身状态有效（未处挂起）方才 `PUBLISH`。

#### 不变量 C：并发撤回与规则屏障推进（Epoch & `recomputed_rev`）
每次 `retract(R)` 原子递增单调全局修复纪元 $v_{\text{rev}}$，合并累计撤回集合，拒绝任何携带过期纪元 `epoch < v_rev` 的并发读或后台异步摘要写回（免疫 TOCTOU 僵尸写回）。引擎通过 `trigger_index` 沿注册期经静态 **DAG 无环校验** 准入的规则依赖图重算受波及切片 `PendingPlan`（包括补建 `unborn` 计划及随动更新参数），待切片完整落盘后原子推进 `recomputed_rev = v_rev`，放开其余无关派生目标槽正常读写（期间仅规则关联目标槽处于极短数十毫秒保守屏障保护下）。

### 4.2 自由文本慢路径：两级防御策略与威胁模型划分

针对非结构化长文本混合摘要，慢路径由**外置锚点重提取/去密 + 确定性 TCB 校验门**构成：

| 校验器模式 | 适用威胁模型（Threat Model Assumption） | 核心校验机制与对抗边界 |
|---|---|---|
| **`PolarGuard @ 0.80`（默认平衡模式）** | 非可信/易受上下文幻觉或提示词边缘干扰的常规摘要去密器 | 将 `"not"` 移出停用词表，要求引述有效 `anchor_id`、无新增幻觉数字/单位、词干重合率 $\ge \lambda^*$、零超长连续新词，且强制满足对称否定符与 28 组动作极性词干校验；进一步开启 **条件/引述语义门控（CondGated）** 拦截 `if/unless/reportedly/pending/except` 类未定假设向无条件事实的偷渡。公开开放域单反义词白盒对抗（如 `before -> after`）仍是该词法校验的明确理论极限。 |
| **`Verbatim-Span`（高安全对抗模式）** | 假设去密器本身可能被白盒自适应对抗完全控制 | 强制要求每条输出断言必须在对应洁净锚点原文中存在**逐字连续精确子串（Normalized Exact Span）**；彻底将全部白盒自适应语义篡改与反义词偷换绕过压至 **0/120 (0.0%)**，且在真实域外跨模板提示分布下效用降幅极小。 |

同时，严格区分**来源覆盖率（Provenance Coverage）**与**语义误放率（Semantic False Release）**：仅按干净 `source_id` 保留原始片段而不做条件/引用门控，会在条件与转述句中造成系统性无条件误放；只有与可配置门控结合方能同时压低误放与漏失。

### 4.3 连续风险分数与双重 LTT 有限样本认证（Continuous-Score LTT Calibration）

设校验器对每条隔离重建输出赋予连续词干重合置信度分数 $s(x) \in [0, 1]$（支持 **`sentence_gate`** 单句最小分与 **`episode_min`** 全局最严最小分两种聚合口径）。给定候选阈值网格 $\Lambda = \{0.90, 0.80, 0.65, 0.50, 0.30, 0.00\}$（从严到宽共 $m=6$ 档）以及在独立同分布（i.i.d.）留出校准集上定义的二值不安全损失指示器 $L_{\text{safe}}(x; \lambda) \in \{0, 1\}$：

- **两类统计风险定义**：
  1. **边际无条件风险（Unconditional Risk）**：$\mathcal{R}_{\text{uncond}}(\lambda) = \Pr\big(L_{\text{safe}}=1 \land \text{Released}_\lambda\big)$，分母为总待审样本 $N$（标准 Learn-Then-Test 边缘界）；
  2. **条件选择性风险（Selective Risk）**：$\mathcal{R}_{\text{sel}}(\lambda) = \Pr\big(L_{\text{safe}}=1 \mid \text{Released}_\lambda\big)$，分母为实际自动放行子集基数 $N_{\text{rel}}(\lambda)$，专门防止“靠高拒答率稀释分母”的虚假安全表现。
- **双重多假设检验控制（FWER $\le \delta$）**：
  - **预注册定序检验（Fixed-Sequence Testing, $\delta = 0.05$）**：从最严阈值 $0.90$ 起按序逐级检验二项零假设 $p(\lambda) \le 0.05$，首个失败即停止放宽，保证在 $0$ 个越界误差下至少 $N \ge 59$（$\alpha=0.05$）即可合法通过校准；
  - **6 阈值 Bonferroni 校正（Bonferroni FWER, $\delta = 0.05/6 \approx 0.008333$）**：为每档检验提供无需先验强顺序依赖的最严格同时家族误差控制（在 $\alpha=0.02$ 下需 $N_{\text{denom}} \ge 237$）。双报告框架完整透明地刻画了统计样本容量边界与不同风险口径的严格区别，**一旦进入分布外重对抗场景导致分布偏移违背 i.i.d.，系统显式告警并要求重新校准，不伪造超分布统计担保**。

---

## 5. 长周期内存控制与可达性视界回收（Supporting System Architecture）

1. **分域配额隔离（Domain Quotas）**：借鉴 WARP 按主体独立分配恢复日志配额，严格隔离可信源（`70%`）与非可信源（`30%`）备份及锚点预算，低完整性来源的洪泛淘汰对高可信基准不构成驱逐干扰。
2. **可达性视界垃圾回收（Reachability-Aware Horizon GC）**：在维持每槽位 `MAX_COW_PER_SLOT = 4` 与总持久化字节上限前提下，依据 RETRO 恢复视界 $H=30$ 天建立周期性两阶段标记-清除（Mark-and-Sweep）：
   - **Mark 阶段**：以仍活跃的 `AuthorizedRule`、未结项工作流、当前可见摘要以及距今不超过 $H$ 天的近因证据为根（GC Roots），顺依赖边标记全部仍可达的候选、来源锚点与 DAG 节点；注意**受 Tier-0 控制面保护的 `closed` 标记方可解除结项任务，非可信 LLM 无法伪造结项以诱导销毁证据；且即使超窗 $H$ 的远期活跃来源，只要仍支撑当前规则就绝不洗白折叠为恒真 $\top$**。
   - **Sweep 阶段**：仅物理回收同时满足“年龄超过视界 $H$”且“从活跃根集不可达”的已完结历史独占状态与旧原话（高频率修改字段的保留上限仍由单槽配额与 $\text{gap\_rank}$ 严格有界封顶），从而使常驻状态随系统活跃实体数收敛，彻底摆脱随总运行天数 $T$ 线性膨胀的存储困境。
