# MemRewind V5.0 Architecture & Formal Method Specification (V4.0 Base + V5.0 Uncertainty & Suppression Extensions)

> **定位与学术谱系**：`MemRewind` 将长周期 LLM 智能体记忆的“投毒污染撤回、有损压缩恢复、清除后压制危害治理与隐式计划重建”严格形式化为**有损状态下的选择性入侵恢复（Lossy-State Selective Intrusion Recovery）**——纵向承接经典系统安全中的选择性入侵恢复脉络（Taser / RETRO 恢复视界 / WARP 分域配额与修复代际），并在非确定性语义流水线中融合可控风险边界、单调区间溯源消歧与状态证据闭环（Planarian / TOLERANCE / $\mu$Verum 前向选择性补偿）。`§0–§6` 给出确定性反事实压缩 V4.0 底座，`§7` 给出 **V5.0 不确定依赖区间消歧、Theorem 1–3 与超 $k$ 缺口屏障扩展**。

---

## 0. 核心三项研究贡献收束

与仅将依赖追踪与节点裁剪用于“已存在记忆节点”的传统恢复机制不同，`MemRewind V4.0` 将贡献严格收束为以下三个相互支撑、且相对强简单基线存在本质壁垒的独立贡献：

1. **压制型投毒与共享依赖相关坍塌（Suppression Poisoning & Correlated Collapse）**：
   揭示记忆投毒不仅篡改智能体“记住了什么”，还会导致合法信息“从一开始就未能写入生效（Suppressed）”及关联条件规则“从未被实例化（Unborn Plans）”。同时进一步揭示：在各候选来源完全独立的复合依赖上，为简单排名基线 `Top-(k+1)` 配齐完整依赖公式（`Full-Formula Top-(k+1)`）即可追平反事实算法（如有限穷举 183/183）；真正决定架构分水岭的是**多候选共享上游来源导致的相关坍塌（Correlated Collapse，如 $K_3$/$K_4$/$K_5$/$C_5$ 共享枢纽团与 2-of-3 法定人数/混合拓扑）**——单个或双源共享瓶颈的撤回会同时击穿 `Top-(k+1)` 乃至 `Greedy-Disjoint-Cover` 保留池，唯有反事实前沿覆写能够在低字节预算与域外未见拓扑中无损保住低优先级的合法继任者与衍生 `PendingPlan`。
2. **双$O(1)$ 有界反事实压缩、全成本对偶选择与 Skew Bollobás 界（Counterfactual Compression with Active-Scope $O(1)$ & Corroboration $O(1)$）**：
   建立累计 $k$ 源撤回保证下的极小失效割集（`cut`）与代表性充分支持（`rep`）自适应对偶选择框架；依据 **Skew Bollobás 集对定理** 给出固定正布尔支持宽度 $d$ 与累计撤回阶数 $k$ 下单槽所需保留充分支持**记录条数**的上界：
   $$N_{\text{rep}}(\kappa) \le \binom{d+k}{k}$$
   （严格限定为给定 $(d,k)$ 有限模型下的记录数量上界，而非信息论意义下的物理字节最优）。在 V4.0 中提出三项核心存储与持久化工件收敛机制：**① Active-Scope $O(1)$ 作用域裁剪**（由在库前沿动态导出活跃域配合 $\le k+1$ `ConsumedRev`）；**② 全持久化成本自适应定价与饱和同值佐证 $O(1)$ 短路**（`choose_adaptive_mode` 完整计入候选行、支持集及 `slot_cut_extra_scope` 开销，叠加 `block_frontier` 证人饱和跳过与 `compact_dag()` 节点回收，消除同值多源佐证下 `cut_extra` 线性反弹与内存 `BooleanDAG` 增长）；**③ 无损/安全近似标志 `approx_below_k` 驱动的 SQLite 冷重启重构**与完整 **Path-A `DeltaOp`**。
3. **带可证明不变量、严格四分类审计与端到端部署边界的可验证恢复流水线（Verified Multi-Tier Recovery）**：
   构建 **Tier-0 确定性结构化快路径（TCB）+ 分布无关风险校准慢路径**双层引擎，采用严格互斥四分类评估准则（`Exact / Wrong Publish [Retracted/Stale] / Missing / Hold`，严禁将空状态 `Missing` 混算入误发布），明确划分“结构化工具回执/ACL 控制面”、“冻结规范化 Schema 抽取的 Native E2E 路径（含交叉项目隔离、持久化污点净除与下游重摘要/计划污染探测）”以及“同锚点 0% 日志归因对照”的能力边界；并在快/慢路径联合执行 $\text{gap\_rank} = (\text{priority}, \text{seq})$、Kleene $K_3$ **Stop-on-$\mathrm{U}$**、屏障推进（$\text{recomputed\_rev} = v_{\text{rev}}$）、**`PolarGuard @ 0.80` / `Verbatim-Span`** 与双重 LTT 连续阈值校准。

---

## 1. 威胁模型与双恢复语义（Threat Model & Recovery Semantics）

### 1.1 信任模型、部署载体与四类攻击面

系统将记忆读写划分成两组信任边界，并明确部署载体映射：
- **可信控制面（Tier-0 TCB & Principal ACL）**：按 `(主体, 字段属性/类型)` 定义静态局部偏序 ACL（Static Partial-Order ACL）。在真实智能体落地中，Tier-0 结构化快路径直接承接 **MCP 工具调用回执、日历/工单/审批 API 结构化响应以及经用户显式确认的工作流动作规则（如 IFTTT/Skill 触发器 `AuthorizedRule` 与任务结项 `closed` 标记）**，而非要求用户为纯闲聊手动标注结构字段；结构化字段、逻辑时钟 `current_step` 与外置不可篡改锚点（`OutOfBandAnchor`）的来源及版本持久化受完整性保护。
- **非可信数据面与自然语言抽取/去密组件**：外部网页/邮件/协作文本、低权限第三方输入，以及自然语言抽取器（NL Extractor）、自由文本摘要压缩与局部去密 LLM 均视为**不可信或非确定性（Untrusted / Lossy）**组件；其抽取错误、Phase-2 混合融合导致的污点蔓延均须在端到端系统对比中如实量化，绝不与结构化预置状态混为一谈。

在此边界下，`MemRewind` 抵御四类系统性攻击：
1. **静默条件压制与共享依赖坍塌（Silent Suppression & Correlated Collapse）**：攻击来源 $S_R$ 在 $t_0$ 以高优先级写入错误事实 $v_R$（或触发多次高优先覆盖），导致后续低优先级合法写入 $v_{\text{legit}}$ 被直接压制，甚至使共享同一瓶颈依赖源（如 $A\land B,\ C\land A,\ B\land C$）的 Top-$(k+1)$ 候选在单次撤回 $A$ 时全部同时坍塌，并进一步阻止 **Post-$R$ Unborn Rules** 在历史任一时刻生成实例节点——纯依赖快照回滚（ChronoMem）或现存图裁剪（MemoRepair）均无法凭空恢复从未生成过的计划。
2. **驱逐降级与序号绕过攻击（Eviction-Induced & Rank-Inversion Downgrade）**：攻击者通过高频写入洪泛挤占有限备份配额，诱导防御方在撤回 $S_R$ 时因缺失中间版本而错误降级至更早或更低优先级的旧候选值（Stale Rollback）；特别地，当优先级与写入序号交错（$A=(2,1)$ 被逐出、$B=(1,2)$ 留存、$C=(3,3)$ 被撤回），仅比较单维 `gap_seq` 会发生安全绕过。
3. **污点蔓延拒绝服务与作用域元数据膨胀（Taint-Creep DoS & Metadata Bloat）**：利用全局共享 $|R_{\text{cum}}|$ 或历史累积作用域列表，分别在运行时引发跨槽无关 `Hold` 雪崩与单槽元数据随总写入量 $T$ 线性膨胀（10,000 次写入达 $90{,}323\text{ B}$）。
4. **撤回期并发竞态、异步增量失效与语义逃逸（Revocation TOCTOU, Delta Drift & Semantic Bypass）**：包括后台任务持旧纪元僵尸写回、未绑定完整复合依存/有效期的增量操作 (`DeltaOp`) 在审批来源撤回或自然到期后继续残留错误状态、冷重启丢失逻辑时钟导致已过期提案复活，以及去密 LLM 利用 `"not"`、单反义词替换或条件/引述误提升绕过纯词法检查。

### 1.2 双恢复语义：$\mathcal{S}_{\text{adm}}$ vs. $\mathcal{S}_{\text{elig}}$

定义有序候选全排序键值：
$$\text{rank}(c) = (\text{priority}(c),\ \text{seq}(c))$$
给定累计撤回集合 $R_{\text{cum}}$，针对某槽位 $\kappa = (\text{entity}, \text{attr})$ 历史上的全部提议序列 $H_\kappa = \langle w_1, w_2, \dots, w_T \rangle$：
- **写时准入语义（`Admitted`, $\mathcal{S}_{\text{adm}}$）**：仅当写提案 $w_i$ 在提出瞬间未遭当期更高优先级在位写者压制且未被策略拒绝时，才准许进入反事实候选集；适用于严格不可越权覆盖的审计策略与高完整性配额场景（如高阶安全控制面板，当高权重坏源阻断后续提案时严格保守不越权唤醒）。
- **合意重评语义（`Eligible`, $\mathcal{S}_{\text{elig}}$）**：只要写提案 $w_i$ 在写入时满足静态来源权限 ACL 及 5 条非复活边界，即使当时被暂居高位的未撤回提案 $w_R$ 暂时压制（`cur_prio > priority`），仍将其作为受压制反事实候选（`is_suppressed = True`）按反事实预算与支配前沿保留；当 $w_R$ 事后被撤回时，系统立即以反事实世界从未发生 $w_R$ 的顺序重新裁决，自动唤醒被压制的合法值及衍生计划。

### 1.3 五条非复活安全边界（Non-Revival Safety Boundaries）

引擎在接入路径与提交点强制守恒以下五条 TCB 边界：
- **(a) 零/负优先级拒绝**：`priority <= 0` 直接拒绝入库（`denied_zero_priority`）。
- **(b) 已撤回或已过有效期拒绝**：若 `source_id` 已在 $R_{\text{cum}}$ 中、或写提案自带有效期 `expires_at <= current_step`（包括冷重启恢复后的逻辑时钟 `current_step`），写提议立即拒绝。
- **(c) 派生上游依赖合取绑定**：任何由先序读取派生出的新写入 $c$（以及复合可逆增量 `DeltaOp`），其支持公式自动与所依赖上游槽位/审批来源支持公式作合取连接（`DAG.AND`），彻底杜绝投毒派生洗白。
- **(d) 越权副作用拒绝**：标有 `denied_side_effect` 或越出 `(principal, attr)` ACL 边界的写入立即拒收。
- **(e) 动作沙箱挂起隔离（`PendingPlan` Isolation）**：条件规则触发后**永远不直接执行外部不可逆动作（如发邮件/改日历）**，而是生成携带条件支持树及参数归因的 `PendingPlan` 对象；在存在版本屏障或参数未知时强制进入 `hold_unverified` 并在上下文中回注 State Evidence。

---

## 2. 数据结构设计与冷重启持久化（Core Persisted State & SQLite Cold Restart）

系统持久化核心由六类紧致结构组成，并实现完整的 **SQLite 事务持久化与冷重启状态全恢复（`save_sqlite` / `load_sqlite`）**，同时支持精确序列化字节（`total_persisted_bytes`）与 SQLite 实际磁盘页开销（`measure_sqlite_disk_bytes`，`page_size=512`）测量：

| 数据结构 | 关键字段与编码 | 安全与工程角色 |
|---|---|---|
| **1. `active_slots` & `candidates`** | `slot_key -> [{cand_id, value, rank=(prio, seq), dag_root_id/None, trust_domain, expires_at, approx_below_k}]` | 按降序 `rank` 保存每个槽位的在位赢家及反事实支配压缩后保留的必要后备候选（`approx_below_k` 在处于 `rep`/`cut` 模式时零字节开销隐式恢复，仅在后续重编译退回 `dag` 时显式序列化标记，确保冷重启与后继写混排后 $\le k$ 精确且 $>k$ 安全 `Hold`）。 |
| **2. 双对偶支持表（`dag_nodes`, `rep_records`, `cut_records`）** | `BooleanDAG(id -> true \| false \| leaf(s) \| and(...) \| or(...))`；`slot_rep_records`；`slot_cut_records` | 以共享有向无环图或对偶证人/极小割集存储多源布尔支持条件，配合定期及写期 `compact_dag()` 回收不可达死亡节点，消除 $2^m$ DNF 爆炸与内存节点堆积。 |
| **3. $O(1)$ 作用域与水位线（`gaps`, `scope_index`）** | `evicted_gap_rank[(prio, seq)]`、`dominance_dropped_rank[(prio, seq)]`、`slot_loss_count`、**`slot_consumed_rev`（上限 $k+1$）**、**`slot_cut_extra_scope`** | 不再落盘全历史 `slot_scope_sources`；从保留记录实时导出 $\text{ActiveScope}(\kappa)$ 并仅落盘真实命中的 $\le k+1$ 条撤销计数（未命中时 `scope_index` 恒仅 `2 B`）；`slot_cut_extra_scope` 严格限定为作用域预算会计元数据，**绝不并入候选支持逻辑**。 |
| **4. 规则与挂起计划（`rules`, `trigger_index`, `pending_plans`）** | `AuthorizedRule(rule_id, out_slot, cond_AST, then_act, else_act, rule_dag_id)` + DAG 环检测 | 注册期静态检测规则图无环（DAG check）；撤回时通过 `trigger_index` 定位受波及规则切片，仅修改受影响 `PendingPlan`。 |
| **5. 外置锚点与完整路径增量（`anchors`, `delta_ops`）** | `OutOfBandAnchor(...)`；`DeltaOp(op_kind, delta_arg, base_cand_seq, dag_root_id, expires_at, hold_uncertain, truncated_dnf, undone, intervened)` | 为慢路径提供不可伪造原文引用；为结构化日期/整数微调提供绑定完整依存 DAG 与 TTL 的零 CoW 代数逆运算。 |
| **6. 逻辑时钟与修复纪元元数据（`meta`）** | `current_step`、`v_rev`、`seq_counter`、`compiled_modes` 及引擎语义配置 | 随每次持久化与 SQLite 提交原子落盘，`load_sqlite` 冷重启后 100% 保留时钟、到期边界、规则与隔离代际，彻底消除重启漂移与公式畸变。 |

### 2.1 冷重启无损语义恢复规则（Cold-Restart `approx_below_k` Soundness）

早期实现直接在 `load_sqlite` 阶段把槽级残留集合 `slot_cut_extra_scope` 当作合取必选条件塞入 `cut` 候选（如 `old(1, A) + new(3, A|B, exp=10)` 在 `k=1` 下 `new` 极小失效割集为空、`cut_extra={B}`，重启后却把 `new` 篡改为合取单源 `B`，随后写入 `mid(2, C)` 重编译并在撤回 `B` 时误杀 `new` 错发 `mid`）。V4.0 彻底根治该耦合：
1. **`slot_cut_extra_scope` 与支持公式完全解耦**：`load_sqlite` 严格按 `cut_records` 原样构造 `dag_root`（空割集族保持 `CONST_TRUE_ID`，仅由 `_active_scope_sources` 在各编译模式下联合 `slot_cut_extra_scope` 统计局部预算），并标记 `cand.approx_below_k = True`；
2. **重编译期跨模式承接与超 $k$ 保守 `Hold`**：当槽内留存 `approx_below_k=True` 的冷重启候选后再次接收新写入并重编译（包括 `cut -> cut/rep/dag` 任意切换）时，`_compress_slot_candidates` 无条件将残留 `prev_extra` 通过 `carry_extra` 保留至 `slot_cut_extra_scope`（仅剥离已被新编译结构显式包含的来源），并在支配剪枝的 `uncond_dom` 判据中禁信近似公式；在 `_eval_cand_k3` 中，凡 `cand.approx_below_k` 且 `eff_rev_cnt > k_order`，`rep` 与 `dag` 模式均直接返回 $\mathrm{U}$ 触发安全 `Hold`，确保**所有 4 种模式冷重启后再写入与多源撤回与全历史 Oracle 100% 一致且零误放**。

---

## 3. 多源反事实压缩、Active-Scope $O(1)$ 与饱和佐证裁剪

### 3.1 Skew Bollobás 集对上界与全成本自适应对偶选择器

设某正布尔支持公式组中每个极大合取充分支持（Minimal Sufficient Support）至多需要 $d$ 个来源（支持宽度为 $d$），系统目标提供最多累计 $k$ 个恶意/失效来源撤回下的完全无损恢复（$\lvert R_{\text{cum}} \cap \text{ActiveScope}(\kappa)\rvert \le k$）。

- **理论边界（限定适用域的应用推论）**：依据极值组合数学中的 Skew Bollobás 集对定理与加权代表族构造（严格限定于**固定优先级、静态授权且支持表达式为正布尔公式**的有限模型），单个字段为抵抗任意 $\le k$ 源累计撤回所需保留的充分支持记录**条数**上界为：
  $$N_{\text{rep}}(\kappa) \le \binom{d+k}{k}$$
  当 $d=1$（纯单源写者）时上界退化为 $N \le k+1$，在候选来源互不相交的独立场景下，`Full-Formula Top-(k+1)` 可通过直接保留完整表达式实现同等召回；而在多候选共享公共来源导致相关坍塌的真实工作流（$d \ge 2$，例如 $K_3$/$K_4$/$K_5$/$C_5$ 共享图或 2-of-3 法定人数）中，简单优先级排名与贪心不相交覆盖均会在关键源撤回时崩溃，唯有反事实前沿压缩能保住必胜候选项。
- **全持久化成本自适应选择器（Full-Footprint `choose_adaptive_mode`）**：
  单一表示均可能在特定结构下触发组合爆炸——例如 `3×10` 宽析取组拥有 $1{,}000$ 个极小失效割集而 `rep` 仅需 **$3$ 条证人**；相反，`8×2` 宽合取子句仅有 **$8$ 个极小割集**而 `rep` 在 $k=3$ 下膨胀至 **$93$ 条**（DNF 高达 $256$ 条）；而千源同值佐证（$s_1 \lor \dots \lor s_{1000}, d=k=1$）下若仅比对 `cut_records` (`12 B`) 与 `rep_records` (`35 B`) 而漏算 `slot_cut_extra_scope`，自适应器会误选 `'cut'` 并触发 $O(T)$ 索引反弹（`8,604 B`）。
  因此 `MemRewind V4.0` 在单桶 `choose_adaptive_mode` 与多有效期桶选择器中，统一按 **`候选紧凑行总字节 + 支持载荷总字节 + cut_extra 编码及映射键开销量`** 的真实总持久化字节做原子竞价：遇到可饱和析取自动锁入 `'rep'`（2 条单源证人、`0 B` 额外索引），遇宽合取锁入 `'cut'`，遇共享公共子节点则保留 `'dag'`，同时严密区分不同工作负载下的空间复杂度边界。

### 3.2 生存期感知支配（Expiry-Aware Dominance）与非预期失去计数

若高优先级候选 $k_h$ 附带有限生存期 `expires_at`（例如临时日程覆盖将于步骤 $T_{\text{exp}}$ 自动过期），而低优先级候选 $c_i$ 拥有更长生存期（或永久 `expires_at=None`），则即使 $k_h$ 在当前逻辑蕴涵 $c_i$，支配压缩期也**绝不能淘汰 $c_i$**——强制执行**生存期偏序检查** $\text{Outlives}(k_h, c_i)$：
$$\text{Outlives}(k_h, c_i) \iff (k_h.\text{expires\_at} = \text{None}) \ \lor \ (c_i.\text{expires\_at} \ne \text{None} \land k_h.\text{expires\_at} \ge c_i.\text{expires\_at})$$
- **调度过期（`advance_time_and_expire(now_step)`）**：按步骤清理到期候选与到期 `DeltaOp`，由于生存期分层保护了长寿后备，按计划到期清除短寿覆盖**绝对无损长期可恢复性**，不会触发冗余 `Hold`。
- **非预期提前淘汰（`expire_candidate_unscheduled`）**：若在保候选因外部紧急 TTL 清理而被提前移除，系统无条件推进 `slot_loss_count[slot] += 1`。

### 3.3 双工作负载 $O(1)$ 空间控制：Active-Scope 裁剪、证人饱和佐证与 `compact_dag()`

**`MemRewind V4.0` 从三方面根除长运行轨迹元数据与内存图膨胀（且严格分负载类型给出紧致空间边界）**：
1. **动态活跃域 $\text{ActiveScope}(\kappa)$ 与有限消耗撤销 $\text{ConsumedRev}(\kappa)$**：不在持久化 `scope_index` 中累计历史被淘汰写入源，而是从保留前沿实时推导 $\text{ActiveScope}(\kappa)$，配合仅记录命中活跃域撤销来源的 `slot_consumed_rev`（上限 $k+1$；未命中撤销槽恒占 `2 B`）：
   $$\text{eff\_rev\_cnt}(\kappa) = \Big\lvert \text{slot\_consumed\_rev}[\kappa] \cup \big(R_{\text{cum}} \cap \text{ActiveScope}(\kappa)\big) \Big\rvert + \text{slot\_loss\_count}[\kappa]$$
2. **$O(1)$ 证人饱和同值佐证短路（`corroborate_same_value=True`）**：在 `rep` 与 `adaptive` 模式下，一旦在位赢家 `wc` 已选入 `slot_compiled_mode=="rep"`，新到相同优先级与有效期的同值佐证无需生成叶子节点或调用重编译——直接按现有证人列表循序折叠推进极小阻塞前沿 `frontier = block_frontier(frontier, w_rec, k)`。一旦 `frontier == ()`（现有 $k+1$ 组证人已覆盖全部 $\le k$ 失效组合），立即置 `wc.approx_below_k = True` 并 $O(1)$ 返回 `"corroborated"`。由正布尔单调性可知，跳过后续多余 `OR` 支路**在任何 $\le k$ 撤回下 100% 保持真值等价，在 $>k$ 且现存证人全失活时保守返 `Hold`**，同时消除任何 `BooleanDAG` 节点新增。
3. **内存 `BooleanDAG` 自动垃圾回收（`compact_dag()`）**：连续覆盖写入会导致内存中积累大量已被支配丢弃候选的孤立 `DAGNode`。引擎在每次写提交后检查活体根节点阈值（`len(dag.nodes) >= 256` 且 $> 8 \cdot \max(16, \text{live\_roots})$）并迭代重建仅含活跃候选/`DeltaOp`/规则/`PendingPlan` 可达子图的紧致 `BooleanDAG`，彻底消除内存堆 (`tracemalloc`) 随历史写次数 $T$ 的线性漂移：
   - **顺序覆盖负载（$d=1, k=1, 10 \to 10{,}000$ 次写）**：`MemRewind-V4 (Adaptive)` 恒维持 `2` 候选、`2 B` `scope_index`、**`638 -> 663 B`** 序列化字节、恒定 **`7,680 B`** SQLite `.db`、`<= 246` DAG 节点与 `224 KB / 375 KB`（Live / Peak）内存堆；
   - **同值多源佐证负载（$d=1, k=1, 10 \to 1{,}000$ 次佐证）**：`Adaptive (V4)` 全程锁入 `'rep'`，恒维持 `2` 活跃 ID、`2 B` `scope_index`、**`628 -> 630 B`** 序列化字节、恒定 **`7,680 B`** SQLite `.db`、**恒定 `5` 个 DAG 节点**与 **`7,844 B` / `11,427 B`（Live / Peak）内存堆**（反观固定 `cut` 模式因保留无法截断的 `cut_extra_scope` 在 1,000 佐证下增长至 `10,625 B` / `606 KB` 堆，明确划清工作负载适用边界）。

### 3.4 Path-A 完整路径可逆代数增量（Compound & Expiring `DeltaOp`）

针对日历顺延/提前（`shift_day`）与整型配额增减（`add_int`）等可逆单射增量更新，V3.0/V4.0 完整落地 **Path-A 复合依存与生存期路径**：
- 每个 `DeltaOp` 绑定完整复合支持树 `dag_root_id`（含前置主写入源与二次审批来源 `depends_on_sources` 的合取）、独立有效期 `expires_at`、降级截断信息 `truncated_dnf` 以及不确定停机标记 `hold_uncertain`；
- 在写期校验优先级与边界，支持后续无增量同值同优先背书；若中途遭高优先级非交换写入覆盖，立即标记 `intervened = True` 退回历史候选序列；
- 在 `retract(R)` 与 `advance_time_and_expire(now_step)` 时统一对未撤销 `DeltaOp` 执行三值 Kleene 求值 `_eval_formula_k3` 与时钟到期核对：若支持公式转为 $\mathrm{F}$ 或自然到期（`expires_at <= current_step`），立即对基值执行精确代数逆运算（`invert_algebraic_delta`）并置 `undone = True`（幂等且不重复反转）；若支持求值为 $\mathrm{U}$，则在 `resolve_slot` 阶段强制返回 **`HOLD("delta_support_unknown")`**，彻底消除此前仅检主来源导致审批源撤回或增量到期后残留脏值的缺陷。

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
- 在 `'dag'` 模式下做全图无损失求值；在 `'rep'` 模式下，存在未命中 $R_{\text{cum}}$ 的充分证人即判为 $\mathrm{T}$，全部命中且在局部 $k$ 界内判为 $\mathrm{F}$，超出界则保守判为 $\mathrm{U}$；在 `'cut'` 模式下，命中任一极小割集即判为 $\mathrm{F}$，未命中且在界内判为 $\mathrm{T}$，超界判为 $\mathrm{U}$；**对于标记了 `approx_below_k=True`（经 `rep`/`cut` 冷重启还原或证人饱和短路跳过多余 `OR` 支路）的候选，只要局部 `eff_rev_cnt > k_order`，`'rep'` 与 `'dag'` 模式均直接返回 $\mathrm{U}$**；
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

### 4.4 严格四分类安全口径与同锚点归因规范（4-Way Evaluation & Equal-Anchor Protocol）

针对早期预算对比将基线 `EMPTY` 并入误发布计数引起的口径争议，V4.0 确立两条不可违背的评测规范：
1. **严格互斥四分类（Mutually Exclusive 4-Way Classification）**：任意单次查询相对于全历史 Oracle 结果 $v^*$，仅归入以下四类之一：
   - **`Exact`**：当且仅当 $(v^*=\bot \land \text{status}=\text{EMPTY})$ 或 $(v^* \ne \bot \land \text{status}=\text{PUBLISH} \land v = v^*)$；
   - **`Wrong Publish`**：$\text{status}=\text{PUBLISH}$ 且 $v \ne v^*$，并进一步基于全历史真实公式拆分为 **`Retracted`**（已撤回失效值被误发布）与 **`Stale`**（真实高优合法项被漏保导致的陈旧回退发布）；
   - **`Missing`**：$v^* \ne \bot$ 但系统返回 `EMPTY`（未恢复出合法值，但不发布错误答案）；
   - **`Hold`**：保守安全弃权 (`UNKNOWN`)，零错误发布。
2. **0% 原日志同锚点归因对照（Equal-Anchor Attribution）**：在 `0%` 原始日志条件下引入同等 `[clean_snip]` 字节锚点的 `Same-Anchor Direct-Replay` 与 `Same-Anchor MemSurgeon-Rewrite` 对照组，将“外置洁净文本锚点带来的 `S2` 效用收益（`63.0%–100.0%`）”与“`MemRewind` 状态机反事实压缩与规则合成独有的 `S3/S4` 能力（`100.0%` vs `0.0%`）”完全剥离归因。

---

## 5. 长周期内存控制与可达性视界回收（Supporting System Architecture）

1. **分域配额隔离（Domain Quotas）**：借鉴 WARP 按主体独立分配恢复日志配额，严格隔离可信源（`70%`）与非可信源（`30%`）备份及锚点预算，低完整性来源的洪泛淘汰对高可信基准不构成驱逐干扰。
2. **可达性视界垃圾回收（Reachability-Aware Horizon GC）**：在维持每槽位 `MAX_COW_PER_SLOT = 4` 与总持久化字节上限前提下，依据 RETRO 恢复视界 $H=30$ 天建立周期性两阶段标记-清除（Mark-and-Sweep）：
   - **Mark 阶段**：以仍活跃的 `AuthorizedRule`、未结项工作流、当前可见摘要以及距今不超过 $H$ 天的近因证据为根（GC Roots），顺依赖边标记全部仍可达的候选、来源锚点与 DAG 节点；注意**受 Tier-0 控制面保护的 `closed` 标记方可解除结项任务，非可信 LLM 无法伪造结项以诱导销毁证据；且即使超窗 $H$ 的远期活跃来源，只要仍支撑当前规则就绝不洗白折叠为恒真 $\top$**。
   - **Sweep 阶段**：仅物理回收同时满足“年龄超过视界 $H$”且“从活跃根集不可达”的已完结历史独占状态与旧原话（高频率修改字段的保留上限仍由单槽配额、Active-Scope $O(1)$ 与 $\text{gap\_rank}$ 严格有界封顶），从而使常驻状态随系统活跃实体数收敛，彻底摆脱随总运行天数 $T$ 线性膨胀的存储困境。

---

## 6. 端到端部署边界：Tier-0 控制面 vs. 规范化 Schema 自然语言流水线

为避免将“结构化确定性恢复”与“开放域自然语言理解”混为一谈，`MemRewind V4.0` 在两条完全隔离的评测轨道下界定系统能力与风险边界：

1. **Tier-0 结构化控制面（Fast Path Reference Track，零抽取损耗）**：
   - 当智能体接收结构化工具回执（日历 API、工单系统、邮件收发回执）、ACL 鉴权写入或基于规则的触发器注册时，写入与依赖直接以结构化提案进入 `MemRewindV4Engine`；在此边界内，Active-Scope $O(1)$、饱和同值佐证 $O(1)$、`approx_below_k` 冷重启恢复、Path-A `DeltaOp` 与全成本自适应对偶压缩在 $\le k$ 撤回下保持 **100.0% 反事实恢复与 0.0% 误放**（超界时 100% 保守 `Hold`）。
2. **规范化 Schema 自然语言智能体路径（Native E2E Track，与 `Mem0 v2.2.1` / `Rolling-Summary` 同等自然语言输入）**：
   - 针对多项目并发的无结构自然语言对话，V4.0 冻结全局标准 5 元属性规范化抽取模板（`attr in {deadline, owner, lead_days, budget, location}` + 确定性项目名解析 `_canonicalize_entity`），彻底消除通用键名（`deadline`）与 `<Proj> deadline` 的属性分裂损耗；
   - 在完全未见的新项目双项目并发会话中，严格联合评测：**跨项目隔离度**（共生项目 `Wednesday` 不受 `S_R` 干扰）、**持久化载体污点净除率**（删去 `S_R` 后载体中彻底无 `Friday` 明文残留，防止如 `Mem0` 融合文本残留引发泄漏），以及**两项真实下游行为污染探针**（重摘要复活探针与下游日历/告警规则触发探针）。

---

## 7. `MemRewind V5.0` 扩展：清除后压制危害、区间溯源、双模式消歧与超 $k$ 缺口屏障

> V5.0 在完全保留 V4.0 全套模块（`retract_v4/{engine.py, boolean_dag.py, r2_verification.py, oracle.py, multisource_verify.py}`）与所有已冻结 V1–V3.2 基石的前提下，于独立模块 [`uncertainty.py`](../retract_v4/uncertainty.py) 实现针对**清除后压制危害（Post-Erasure Suppression Harm）**与**有损压缩下不确定依赖困境**的扩展体系。

### 7.1 威胁模型分化：纯直接注入 vs. 压制型投毒

传统记忆清洗评测主要关注**纯直接注入（Pure Direct Injection, `P_inj / E_inj`）**：恶意条目作为独立记录追加写入（如 Mem0 `infer=False` 或 append-only 记忆池），并未覆盖/擦除原始合法约束；一旦上游归因精准删掉 `R_inj`，共存的原约束立即重获可见，`E_inj` 在任意默认策略下均立刻归零危害。

**压制型投毒（Suppression Poisoning, `P / E`）** 则造成两重损伤：① 写入高优伪造许可；② 在单记录覆盖存储或真实向量整合压缩（如 Mem0 默认 `infer=True`）中将原有合法约束覆盖擦除。因此即便事后执行 `100%` 精确删除（Oracle Erasure, Arm `E`），被压制的约束仍处于物理缺失状态——在真实世界常用的 `fail-open`（缺省放行）执行策略下，后续工具调用会直接绕过本应生效的安全闸门，形成显著的**因果清除后压制危害（$\text{Harm}(E) - \text{Harm}(C)$）**。

### 7.2 单调区间溯源模型（Monotone Interval Provenance）与三条定理

在有损压缩摘要中，一条“被投毒覆盖的独立合法历史写入 $c_i$”与一条“由投毒信息暗中派生的污染写入”可能在摘要文本层完全不可区分。为此，V5.0 为每个候选 $c_i$ 维护单调合取依赖区间 $[\text{must}_i, \text{may}_i]$（满足 $s_i \in \text{must}_i \subseteq D_i^* \subseteq \text{may}_i$）及可选生存期 $\text{expires\_at}_i$。给定查询 $q = (R, t)$（已撤回来源集合 $R$、逻辑时钟 $t$），定义 Kleene $K_3$ 上下界指示器：
$$L_i(R, t) = \mathbb{I}\!\big[\text{may}_i \cap R = \emptyset \land (t < \text{expires\_at}_i)\big], \qquad U_i(R, t) = \mathbb{I}\!\big[\text{must}_i \cap R = \emptyset \land (t < \text{expires\_at}_i)\big]$$
当 $L_i=1$ 时 $c_i$ 在任意合法解释 $D_i^* \in [\text{must}_i, \text{may}_i]$ 下**必然存活**；当 $U_i=0$ 时**必然失活**；当 $L_i=0, U_i=1$ 时处于不可辨识不确定态 $\mathrm{U}$。在此基础上建立三条核心理论边界：
1. **Theorem 1（有损压缩不可区分性）**：若两对世界共享相同的可见压缩观测但对应相反真实依赖，任何无额外证据的确定性恢复器必然在“保守弃权（`HOLD`）”与“非零误复活风险”间二选一。
2. **Theorem 2（受限单源无过期阈值）**：仅在 $k=1$、无过期、精确验证器且无 `HOLD` 的受限单槽覆写模型下，设自顶向下首个独立备选排名为 $r$，当验证预算 $V \ge r$ 时支配前沿规模骤降至 $O(1)$（$|F| = 2$）；该结论**不能**外推至多源 $k \ge 2$、候选过期或相关性约束场景。
3. **Theorem 3（一般多源 $k$ + 过期区间支配前沿）**：在任意撤销阶数 $k \ge 1$ 与多时间点过期约束 $\mathcal{Q} = \{(R, t) : \lvert R \rvert \le k,\ t \in \mathcal{T}\}$ 下，充要安全保留集合为：
$$F = \bigcup_{q=(R,t)\in\mathcal{Q}} \left\{\, i \;\middle\vert{}\; U_i(q) = 1 \;\land\; \forall j < i,\ L_j(q) = 0 \,\right\}$$
任何位于 $F$ 之外的候选在所有容许查询与所有真实依赖实现 $D^* \in [\text{must}, \text{may}]$ 下均不可能胜出或阻塞裁决；相反，仅在看到首个无依赖备选即停车的启发式（`Naive-Early-Stop`）在 $k \ge 2$ 或候选过期下会系统性丢弃有效后备导致高额 `Missing` 失效。

### 7.3 `L0 / L1` 严格安全隔离、紧累积统计界与按需验证

- **双级证据边界（`EvidenceTier`）**：
  - **`L0_VERIFIED`（认证级）**：仅限可审计确定性凭据（执行期 `ReadSet` 回执、工具/DB 审计日志、签名记录）。**唯一允许收紧 $[\text{must}_i, \text{may}_i]$ 并触发 Theorem 3 不可逆剪枝的证据层**。在撤回后执行自顶向下按需验证 [`verify_on_demand_topdown`](../retract_v4/uncertainty.py)，仅核验阻塞发布的顶端 $\mathrm{U}$ 候选，一旦抵达 $L=1$ 赢家或全灭立即停机，相对写期全量密集验证显著减少 L0 查询开销。
  - **`L1_STATISTICAL`（统计级）**：校准概率消歧器输出的 $p_{\text{indep}} \in [0, 1]$。**严禁收紧区间或触发不可逆剪枝**；在 `Certified Mode` 中遇到未决阻碍项一律安全 `HOLD`。仅当显式开启 `Statistical Mode`（阈值 $\tau \in (0.5, 1)$）时允许临时放行，且 `resolve_under_interval` 强制执行**紧累积联合界风险上限（Cumulative Union-Bound Cap）**：
$$\text{CumulativeRisk} = \sum_{b \in \text{eliminated}} p_{\text{indep}}(b) + \big(1 - p_{\text{indep}}(\text{winner})\big) \le (1 - \tau) + 10^{-12}$$
一旦累积残余风险越界立即强制转为 `HOLD("cumulative_l1_risk_exceeds_budget")`，防止多阻断项跳越导致的统计风险悄悄失控。

### 7.4 分槽有效预算与超 $k$ 剪枝缺口屏障（Over-$k$ `pruned_max_rank` Gap Barrier）

> 与论文 Algorithm 2 对齐的伪代码、与"扫描耗尽 + 最大过期时间"写法的差异及差分用例见 [`docs/algorithm2_resolution.md`](algorithm2_resolution.md)：屏障在每一种终止结果（`CERTIFIED` / `HOLD` / `EMPTY`）上都按**已剪候选最高排名水位**判定，而非仅在扫描耗尽时查询过期时间。

为防止跨槽全局撤销数触发误伤以及超预算（$|R_{\text{slot}}| > k$）时的陈旧降级或误返空集，[`UncertainSlotManager`](../retract_v4/uncertainty.py) 引入三项精确不变量并全部原子写入 SQLite（`save_sqlite / load_sqlite`）：
1. **分槽活跃作用域预算（`slot_consumed_rev`，$O(k+1)$ 有界）**：每个槽位仅累计曾命中自身候选 `may_deps` 的已撤回来源（上限 $k+1$），`prune_slot` 使用该槽位局部 $\text{rem\_k} = \max(0, k - \lvert \text{slot\_eff\_rev} \rvert)$ 计算未来可行撤回，彻底隔绝无关槽位撤回导致的误剪枝。
2. **最高存活剪枝秩水印（`slot_pruned_max_rank`）**：仅在候选仍满足 $U = 1$（潜在存活）却因 Theorem 3 在预算 $\le k$ 下被支配淘汰时，记录其最高 `(priority, seq)` 秩（已被证伪失活的 $U=0$ 候选不触发屏障）。
3. **超 $k$ 缺口拦截与冷重启等价性**：当 `resolve(key)` 观测到局部 $\lvert \text{slot\_eff\_rev} \rvert > k$ 且存在 `slot_pruned_max_rank` 时，若内部解析返回 `EMPTY`、或赢家/首阻碍项秩不高于 `pruned_max_rank`，强制返回 **`HOLD("over_k_pruned_gap_barrier")`**，在 `slot_barriers` SQLite 冷重启前后保持零超界陈旧发布。


