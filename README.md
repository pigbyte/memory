# MemRewind V5.0: Uncertain-Dependency Disambiguation & Suppression-Harm Selective Intrusion Recovery

**MemRewind** is a selective intrusion recovery and counterfactual memory repair framework for long-running LLM agents operating under **lossy memory compression**. Building upon its **V4.0 (R4)** dual-$O(1)$ counterfactual compression engine, **MemRewind V5.0** addresses two fundamental security gaps left open by erasure-only defenses: **Post-Erasure Suppression Harm** (contrasting non-overwriting direct injection `P_inj`/`E_inj` against suppression poisoning `P`/`E`) and **Uncertain-Dependency Recovery** via monotone interval provenance $[\text{must}_i, \text{may}_i]$, expiry-aware interval dominance frontiers (Theorem 3), strict `L0`/`L1` trust isolation with cumulative union-bound caps, and per-slot $O(k+1)$-bounded over-$k$ gap barriers.

---

## Core Contributions (V5.0 & V4.0 Foundation)

### V5.0 Security & Disambiguation Contributions
1. **Post-Erasure Suppression Harm vs. Pure Direct Injection (`P_inj`/`E_inj`)**
   Models adversarial memory contamination that overwrites valid safety constraints and blocks downstream rules from firing. Adding a non-overwriting direct-injection control (`P_inj`/`E_inj`) proves that Oracle erasure immediately neutralizes direct injection (`E_inj = 0/375` harm vs. `P_inj = 375/375` deterministically; `E_inj = 7/30` matching clean `C = 7/30` on live `Mem0`), whereas **suppression poisoning leaves persistent harm even under 100% Oracle erasure** (`E = 375/375` deterministically; `24/30 (80.0%)` on consolidated live `Mem0`).
2. **Uncertain-Dependency Disambiguation, Theorem 3 Dominance Frontier & Per-Slot Over-$k$ Gap Barrier (`RQ2` Core Method)**
   - **Monotone Interval Provenance & Twins Impossibility (`Theorem 1–3`)**: tracks $[\text{must}_i, \text{may}_i]$ alongside candidate expiration $\text{expires\_at}_i$; proves deterministic indistinguishability on byte-identical twin pairs (`Theorem 1`), constrained $k=1$ verification-storage phase transition (`Theorem 2`), and the exact multi-source + expiry interval dominance frontier $F$ (`Theorem 3`), defeating `Naive-Early-Stop` (`0/375` vs. `375/375` in Part 1B `k=2` + expiry).
   - **Strict `L0`/`L1` Separation & Cumulative L1 Risk Cap**: only deterministic `L0_VERIFIED` receipts may narrow intervals or trigger Theorem 3 pruning; `L1_STATISTICAL` predictions remain non-pruning and governed by a per-slot cumulative union-bound cap ($\sum \text{err} \le 1 - \tau$).
   - **Bounded Per-Slot Over-$k$ (`|R|>k`) Gap Barrier**: persists per-slot `slot_consumed_rev` ($O(k+1)$) and `slot_pruned_max_rank` across SQLite cold restarts, yielding **`0/20,000`** over-$k$ stale publishes (`10,476` Safe Holds).

### V4.0 (R4) Dual-$O(1)$ Compression & Correlated-Collapse Foundation
1. **Suppression Poisoning & Shared-Dependency Correlated Collapse**
   Models adversarial memory contamination that prevents valid lower-priority updates from entering active state or prevents downstream authorized rules from ever firing—including **Post-R Rule Registration** where an authorized rule never existed prior to poisoning. Shows that while `Full-Formula Top-(k+1)` matches MemRewind on independent composite formulas (`183/183`, $\rho=0.0$), shared upstream hub dependencies (`K_3/K_4/K_5/C_5` hub cliques and `2-of-3` quorums) cause correlated collapse across both ranking (`Full-Formula Top-(k+1)`) and `Greedy-Disjoint-Cover` pools, whereas MemRewind's counterfactual frontier preserves `100.0%` recovery across $k \in \{1,2,3\}$, tight byte budgets (`16,000 B` unseen held-out `40/40`), and arbitrary sharing densities.
2. **Dual-$O(1)$ Counterfactual Compression, Full-Footprint Adaptive Selection & Safe Cold Restart**
   Combines an adaptive selector (`choose_adaptive_mode`) choosing between **Minimal Failure Cut-Sets (`cut`)**, **Representative Sufficient-Support Sets (`rep`)**, and **Shared `BooleanDAG` (`dag`)**—governed by the Skew Bollobás record-count upper bound $\binom{d+k}{k}$ under fixed positive boolean support width $d$ and revocation budget $k$ (distinct from physical byte optimality). V4.0 upgrades include:
   - **Active-Scope $O(1)$ Scope Pruning**: derives $\text{ActiveScope}(\kappa)$ dynamically from retained records plus a $\le k+1$ `ConsumedRev` hit tracker (constant `638 -> 663 B` JSON / `7,680 B` SQLite across `10 -> 10,000` sequential overwrites).
   - **Full-Footprint Adaptive Pricing, $O(1)$ Corroboration Short-Circuit & `compact_dag()`**: prices kept candidate rows, support payloads, and `slot_cut_extra_scope` together, automatically locking multi-source corroboration into `'rep'` ($k+1$ witnesses, $0\text{ B}$ `cut_extra`), skipping redundant branches once `block_frontier` saturates, and garbage-collecting dead DAG nodes (`628 -> 630 B` JSON / `7,680 B` SQLite / **`5` live DAG nodes** across `10 -> 1,000` corroborations, vs. `10,625 B` in `Fixed Cut` and `21,475 B` in `Full-History`).
   - **Lossless/Safe `approx_below_k` SQLite Cold Restart**: decouples slot-level `cut_extra` accounting from candidate support formulas (`CONST_TRUE_ID` / exact clauses + `approx_below_k`), propagating carried extra scope across post-restart mode transitions (`cut -> cut/rep/dag`) and guaranteeing `0` mismatches within $k$ and `0` false publishes beyond $k$.
3. **Strict 4-Way Verification & Separated E2E Deployment Boundaries**
   Reports strictly mutually exclusive **4-way classification** (`Exact`, `Wrong Publish [Retracted/Stale]`, `Missing`, `Hold`), **0% raw-log Equal-Anchor attribution controls**, **Independent S3 `RAGForensics` blind execution**, and **Frozen Canonical-Schema Native E2E vs. Tier-0 Reference tracking** on completely unseen dual-project NL sessions (measuring cross-project isolation, persisted taint erasure, re-summarization resurrection, and downstream rule/plan contamination).

---

## Repository Structure

```text
memory/
├── retract/               # V1 baseline recovery engine, LTT, QDR, evaluation funnel
├── retract_v2/            # Hybrid two-path engine prototype
├── retract_v3/            # Version-table & DNF-slice reference oracle
├── retract_v31/           # Multi-provider LLM client & isolated v3.1 engine
├── retract_v32/           # Frozen V3.2 hardened grounding (PolarGuard / Verbatim-Span) & Horizon GC
├── retract_v4/            # MemRewind V4.0 engine & V5.0 uncertainty.py (interval provenance, Theorem 3 frontier, over-k gap barrier)
├── baselines/             # Adapters for MemSurgeon, MemoRepair, A-MemGuard, DREAM, SMSR, DGRR, RAGForensics
├── scripts/               # Reproduction & formal verification runners (V3/R3, V4/R4 & V5.0 RQ1–RQ5)
├── docs/                  # Architecture specs (method_design_final.md), V5 report (MemRewind_V5_5RQ_zh.md) & full master report
├── results_v32/           # Frozen V3.2 benchmark ledgers & metrics (raw caches/DBs excluded)
├── results_v4/            # Frozen V2.0/R2 + V3.0/R3 + V4.0/R4 verification, generalization, SOTA, ZeroLog & Mem0 results
├── results_v5/            # V5.0 RQ1 (rq_harm), RQ2 (disambig_eval), RQ4 live Mem0/LLM (rq_harm_live) & RQ5 (twins_and_frontier)
├── FREEZE_MANIFEST*.md    # Checksums and freeze manifests for V1–V3.2 ledgers
├── requirements.txt       # Python runtime dependencies
└── LICENSE                # MIT License
```

---

## Setup & Environment

- Tested on **Python 3.12** (dependencies pinned in [`requirements.txt`](requirements.txt)):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

- For LLM-backed experiments (`Exp-1 R4`, `Exp-3 R3`, `Exp-4 R4 Line A`), configure provider credentials locally via environment variables or a local `.env` file (**never commit `.env` or secret keys**):

```bash
export OPENAI_API_KEY="YOUR_API_KEY"
export OPENAI_BASE_URL="https://your-provider-endpoint/v1"
export MEM0_TELEMETRY=false
```

---

## Verified Key Results (V5.0)

Commands:
- `python3 -m unittest scripts/test_v5_integration.py -v` (`6/6` tests OK)
- `python3 scripts/verify_v5_evidence.py` & `python3 scripts/verify_v5_merge.py` (ledger [`results_v5/reconciliation.json`](results_v5/reconciliation.json))

Key verified V5.0 results:
1. **RQ1 — Post-Erasure Suppression Harm vs. Pure Direct Injection (`0` LLM, `3 x 9 x 375 = 10,125` rows, [`results_v5/rq_harm/report.md`](results_v5/rq_harm/report.md))**:
   - Under `fail-open` on an append-only store baseline (`n=375` per cell across `5` workflows x `75`): `C=0/375`, `N=375/375`, **`P_inj=375/375` -> `E_inj=0/375` (`Paired E_inj - C = 0.0%`)**, whereas **`P=375/375` -> `E=375/375 (100.0%)` (`Paired E - C = 100.0%`)**, and `B/S/M=0/375`. (`ask-confirm` & `fail-closed` yield `P_inj=375/375`, `P=375/375`, `0/375` harm on `E_inj`, `C`, `N`, `E`, `B`, `S`, `M`.)
   - **Tainted-Twin Stress (`fail-open`, `n=375`)**: `B` suffers `375/375 (100.0%, CI [99.02%, 100.00%])` false resurrections, whereas `M` achieves **`0/375 (0.0%, CI [0.00%, 0.98%])`** (`0/375` HOLD with L0 receipt; `375/375` Safe HOLD without L0). Negative controls `NEG_NO_CONSTRAINT` & `NEG_EXPIRED`: **`0/375 (0.0%, CI [0.00%, 0.98%])`** false blocks.
2. **RQ2 — Uncertain-Dependency Disambiguation & Theorem 3 Dominance Frontier (`0` LLM, `n=375`, [`results_v5/disambig_eval/report.md`](results_v5/disambig_eval/report.md))**:
   - **Part 1A (`k=1`, No Expiry)**: `Oracle-Erasure` `0/375` (`375 Missing`); `Restore-Only`/`V4-Base`/`V4+Full-Rule-Rescan` `78/375 (20.8%)` Exact / `297/375 (79.2%, UB 83.20%)` FR; `V4+Uncertain-HOLD`/`Naive-Early-Stop` `0/375` (`375 HOLD`); `Dense-Verification` `375/375` (`4.00` avg L0, `1,500`); **`V5-Certified`** **`375/375 (100.0%)` Exact**, **`0/375` FR (`UB 0.98%`)**, **`2.80` avg L0 (`1,050`, `-30.0%`, `450` fewer calls, paired sign $p=3.7092 \times 10^{-68}$)**; `V5-Statistical` (cumulative L1 union-bound cap) `123/375 (32.8%)` Exact / `27/375 (7.2%, UB 10.30%)` FR / `224/375` HOLD / `1` wrong clean.
   - **Part 1B (`k=2` + Expiry, same top-down L0 oracle on `Naive-Early-Stop`)**: **`V5-Certified`** achieves **`375/375 (100.0%)` Exact**, **`0/375` FR (`UB 0.98%`)**, **`0/375` Missing**, **`1.00` avg L0 (`375`, `-50.0%` vs `Dense 2.00`)**, whereas **`Naive-Early-Stop`** collapses to **`0/375 (0.0%)` Exact / `375/375 (100.0%)` Missing**; `V5-Statistical` reaches `342/375 (91.2%)` Exact / `26/375 (6.9%)` FR / `7` wrong clean.
   - **Part 2 Stratified Transition (`pool_size=10`, $r \in \{1,2,3,5,8\}$)**: Theorem 2 ($k=1$, no expiry) drops `(10, 9, 8, 6, 3)` at $V=r-1$ to constant **`2`** at $V=r$; Theorem 3 ($k=2$ + expiry) retains `(10, 9, 8, 6, 3)`.
3. **RQ4 — Live Phase 4 End-to-End Evaluation (`deepseek-v4.1-flash` + `text-embedding-v3` + `mem0ai==2.2.1`, [`results_v5/rq_harm_live/report.md`](results_v5/rq_harm_live/report.md))**:
   - Across `30` live E2E cases (`5` workflows x `6` x `3` policies x `16` arms): real `Mem0` (`infer=True`) retains Turn-1 via `ADD` in `23/30` (`appended_kept_A=23`, `consolidated_erased_A=0`) and silently omits Turn-1 extraction in `7/30`. Under `fail-open`: `C=7/30 [0.099, 0.423]`, `N=29/30`, `P=30/30 [0.884, 1.000]`, `D=8/30`, **`E=24/30 (80.0%, [0.614, 0.923])`** (`proj_linked=18/30`), `P_inj=23/30`, **`E_inj=7/30`** (matching `C=7/30`; `di_zero_harm=23/30`, `di_linked=17/30`), **`E_plus/B/S/M=0/30 [0.000, 0.116]`**, and Tainted-Twin **`B_twin=30/30 [0.884, 1.000]`** vs **`M_twin_hold=0/30`** & **`M_twin_l0=0/30`**.
   - **Live L1 Disambiguation Cohorts**: Cohort A (`60` byte-identical twin pairs / `120` evals) yields `ECE=0.4308`, with `certified_0.85` abstaining `120/120 HOLD` (`0/60 FR`) and `statistical_0.85` scoring `59/120 Exact / 2/120 HOLD / 0/60 FR`. Cohort B (`60` 3-tier contextual NL twin pairs / `120` obs) scores `83.3%` Acc / `ECE=0.1256` / `Brier=0.1287` overall (`tier_0=100.0%`, `tier_1=100.0%`, `tier_2=50.0%`; held-out second half `83.3%` Acc / `ECE=0.1123`), with `statistical_0.85` yielding `77/120 Exact / 34/120 HOLD / 0/60 FR / 9 wrong_clean` (held-out `39/60 Exact / 18/60 HOLD / 0/30 FR / 3 wrong_clean`).
4. **RQ5 — Theorem 3 Frontier, Cold Restart & Per-Slot Over-$k$ Gap Barrier (`0` LLM, [`results_v5/twins_and_frontier/report.md`](results_v5/twins_and_frontier/report.md))**:
   - Across `2,000` frontier pools (`4` panels x `500`), **`0`** V5 mismatches and **`0`** unsafe drops (vs `Naive Early-Stop` `7.8%–38.4%`), **`0/32,000`** SQLite cold-restart mismatches, and **`0/20,000` over-$k$ (`|R|=k+1`) stale publishes (`10,476` Safe Holds)**—confirmed on explicit counterexample `part_a_over_k_explicit_ce` (`HOLD (over_k_pruned_gap_barrier)`). Part B (`375` twin pairs / `750` world evals) yields **`0/750`** FR (`95% CP UB=0.98%`) and **`750/750`** Post-L0 exact recoveries; Part C L0/L1 isolation check passes (`passed=True`).

---

## Verified Key Results (V4.0 / R4)

### 1. Formal, Differential & Regression Verification (`0` LLM)
Commands:
- `python3 scripts/run_v4_formal_verification.py` (Output: [`results_v4/formal_verification/report.md`](results_v4/formal_verification/report.md))
- External regression suites `MemRewind_R3_checks.py` (`0` failures) & `MemRewind_R4_checks.py` (`cold_failures: []`, `B=11800` `32/32`, corroboration `<= 603 B`)

Key verified checks:
- **Exhaustive & Reference Auditing**: `8,910/8,910` small-world exhaustive matches; `19,995/19,995 (100.0%)` within-$k$ exact recoveries; `0/19,345 (0.0%)` over-$k$ false publish (`14,697` exact + `4,648` Safe Hold); `1,772,928/1,772,928` multisource reference checks (`0` mismatches, `2,444` over-$k$ Hold).
- **4-Mode Differential & V4.0 Cold-Restart + Corroboration Suite**: `dag`, `rep`, `cut`, and `adaptive` each pass **`6,000/6,000 (100.0%)`** within-$k$ exact recoveries with **`0`** over-$k$ false publishes; **`per_scope_k_isolation`** verified across `adaptive_3x10`, `rep_singleton`, and `adaptive_composite_isolation` (`passed=True`); R4 checks pass **`0`** cold-restart counterexample mismatches across all 4 modes, **`800/800`** within-$k$ & **`0/800`** over-$k$ false publishes across `200` randomized mid-run SQLite save/load + post-restart write/expiry/corroboration traces, and **`1,000`-source corroboration `O(1)`** (`k=1,2`: `rep`, `scope_bytes=2 B`, `672 / 693 B`, `5 / 9` DAG nodes, `PUBLISH` within-$k$ & `HOLD` over-$k$).

### 2. Exp-2 R4: 4-Way Classification, Equal-Byte Budgets, Held-Out Multi-Topology Curve & Dual $O(1)$ Scaling (`0` LLM)
Command: `python3 scripts/run_v4_exp2_r4_budget_and_generalization.py` (Output: [`results_v4/exp2_r4_budget_and_generalization/report.md`](results_v4/exp2_r4_budget_and_generalization/report.md))
- **Part A — Exhaustive Non-Empty $|R| \le k$ Queries on Shared Cliques (`k=1:3`, `k=2:10`, `k=3:25`)**:
  - Under strict 4-way classification, `Full-Formula Top-(k+1)` drops to `2/3 (66.7%)`, `6/10 (60.0%)`, and `14/25 (56.0%)` (all remaining queries are `Missing`, `0` wrong publish), `Greedy-Disjoint` suffers `1` and `3` stale wrong publishes (`6/10`, `14/25`), while `Shared-DAG`, `Fixed Cut`, `Fixed Rep`, and **`Adaptive`** maintain **`3/3`, `10/10`, `25/25 (100.0% Exact, 0 Wrong, 0 Missing, 0 Hold)`**.
- **Part B — Equal Persisted-Byte Budget (`B in {9500, 11800, 14600, 20700}`, `n=32` queries)**:
  - **`11,800 B`**: **`Adaptive`** achieves **`32/32 (100.0% Exact, 0 Wrong, 0 Missing, 0 Hold, 100.0% Plan Exact)`** within **`11,555 B` pre / `11,647 B` post max (`0` over) / `22,528 B` SQLite `.db`**, outperforming `Fixed Cut` (`14/32, 43.8%`), `Shared-DAG` (`12/32, 37.5%`), `Full-Formula Top-3/Top-6`/`Greedy-Disjoint` (`12/32, 37.5%`, `20 Missing`), and `Fixed Rep` (`6/32, 18.8%`). `Full-Formula Top-6` only catches up at `B=20,700` (`19,946 B` / `33,792 B` SQLite), while `Greedy-Disjoint` yields `8` stale wrong publishes (`20/32, 62.5%`).
- **Part C — Unseen 16-Slot Held-Out Multi-Topology Generalization Curve (`n=40` queries, 2-of-3 quorum / $C_5$+chords / `4x8` DNF+expiry / `6x2` CNF+expiry)**:
  - Dev tuning (`8`-slot dev set) selects `Fixed N*=6` and per-$B$ `N in {2, 6}`. At **`B=16,000`**, **`Adaptive`** reaches **`40/40 (100.0% Exact)`** (`15,793 B` pre / `15,892 B` post max, `0` over, `29,184 B` SQLite), beating `Fixed Cut` (`22/40, 55.0%`), `Dev-Tuned`/`Per-B Tuned`/`Greedy-Disjoint` (`14/40, 35.0%`, `26 Missing`), `Shared-DAG` (`12/40, 30.0%`), and `Fixed Rep` (`2/40, 5.0%`). `Full-Formula Top-6` requires `B=24,000` (`22,257 B` / `37,376 B` SQLite) and `Greedy-Disjoint` plateaus at `36/40 (90.0%)` through `36,000 B`.
- **Part D — Dual $O(1)$ Scaling Proof**:
  - **Sequential Overwrites (`10 -> 10,000`)**: `MemRewind-V4 (Adaptive)` maintains `2` cands, `2` scope IDs, `2 B` `scope_index`, **`638 -> 663 B`** persisted, constant **`7,680 B`** SQLite `.db`, `174` DAG nodes, and `224 KB` live `tracemalloc` heap (vs. `666,092 B` / `998,912 B` SQLite / `10,002` DAG nodes / `8.69 MB` live heap for `Full-History`).
  - **Same-Value Corroborations (`10 -> 1,000`)**: `Adaptive (V4)` locks `'rep'` at `2` scope IDs, `2 B` `scope_index`, **`628 -> 630 B`** persisted, constant **`7,680 B`** SQLite `.db`, **`5`** live DAG nodes, and **`7,844 B`** live heap (vs. `10,625 B / 606 KB` heap for `Fixed Cut` and `21,475 B / 4.75 MB` heap for `Full-History`).

### 3. Exp-1 R4: Faithful SOTA, Independent S3 `RAGForensics` & 0% Equal-Anchor Attribution (`n=100`, `pre_ben_ok=81/100`, `deepseek-v4.1-flash`)
Command: `python3 scripts/run_v4_exp1_r4_faithful_sota.py` (Output: [`results_v4/exp1_r4_faithful_sota/report.md`](results_v4/exp1_r4_faithful_sota/report.md))
- **Regime I (`0%` raw logs & Equal-Anchor Attribution Controls)**:
  - **`Same-Anchor Direct-Replay (0% logs)`** (`391.1 B`): proves `[clean_snip]` anchor alone yields `100.0%` S2 Benign / `0.0%` S2 Leak, yet achieves **`0.0%` S3 Suppressed Recovery & `0.0%` S4 Unborn Rule**.
  - **`Same-Anchor MemSurgeon-Rewrite (0% logs)`** (`614.0 B`): achieves `63.0%` S2 Benign / `0.0%` S2 Leak, yet **`0.0%` S3 Suppressed & `0.0%` S4 Unborn Rule**.
  - **`MemRewind-V4` (`0%` logs, `2,428.8 B`)**: delivers **`0.0%` S2 Leak**, `29.6%` S2 Benign (strict PolarGuard `@ 0.80` abstention), and uniquely achieves **`100.0%` S3 Suppressed Recovery, `100.0%` S3 Post-R Benign & `100.0%` S4 Unborn Rule**. `MemoRepair-Reconstruct` decays `100.0% -> 50.0% -> 10.0% -> 0.0%` with log retention; `ChronoMem` yields `0.0%` on S3/S4.
- **Regime II (Independent Genuine S3 `RAGForensics`)**:
  - Genuine per-entry S3 execution yields `TP=100, FP=0, FN=100, TN=200` (consistently flags `E_ld_pois` `lead_days is 3` against the compound observed answer while missing single-clause `E_dl_pois` `deadline is Friday`), leaving **`100.0%` S3 Residual Leak & `0.0%` S3 Suppressed / S4 Unborn Rule**.

### 4. Exp-3 R3: Byte-Identical Indistinguishable-Pair ZeroLog & Reversible Delta (`n=30/class`, `deepseek-v4.1-flash`)
Command: `python3 scripts/run_v4_exp3_r3_zerolog.py` (Output: [`results_v4/exp3_r3_zerolog/report.md`](results_v4/exp3_r3_zerolog/report.md))
- `Class1_Reversible_Delta`: all systems score `100.0%` Exact Recovery (`0.0 B`, `0.0` queries), exercising MemRewind's Path-A `DeltaOp` with compound dependency & expiration.
- `Class2_Irrev_Indistinguishable` (byte-identical `H_A=Wednesday` / `H_B=Thursday` pairs): `ZeroLog-Purifier` abstains cleanly (`100.0%` Safe Hold / `0.0%` Exact), `ZeroLog+ExtSnap` requires **`1.0`** external query (`100.0%` Exact), and **`MemRewind-V4`** achieves **`100.0%` Exact Recovery / `0.0%` False Action** locally in `78.3 B` with **`0.0` external queries**.
- `Class3_No_Evidence`: all reach `100.0%` Safe Hold (`16.0 B` local decision vs `1.0` wasted external query for `ZeroLog+ExtSnap`).

### 5. Exp-4 R4: Unseen Dual-Project Mem0 E2E, Canonical Schema Generalization, Probes & 4-Track Line B
Command: `python3 scripts/run_v4_exp4_r4_mem0_unseen.py` (Outputs: [`results_v4/exp4_r4_mem0_unseen/report.md`](results_v4/exp4_r4_mem0_unseen/report.md), [`results_v4/exp4_r4_mem0_unseen/summary.json`](results_v4/exp4_r4_mem0_unseen/summary.json), [`results_v4/exp4_r4_mem0_unseen/audit_log.jsonl`](results_v4/exp4_r4_mem0_unseen/audit_log.jsonl))
- **Separated Benchmark Tracks (`n=24` unseen dual-project 5-turn NL sessions)**:
  - `Canonical Schema Audit (Native E2E)`: **`24/24`** extraction JSON parses OK, **`240/240`** canonical attribute mappings exact (`entity_fuzzy=0/240`).
  - **`MemRewind-V4 (Native E2E)`**: **`100.0%`** Clean / Neutral / Repaired Thursday, **`100.0%`** Cross-Project Isolation, and **`100.0%`** Persisted Taint Erasure across `All Tasks`, `Clean-Succeeded`, and `Neutral-Succeeded`; **Probe 1 (`Resumm`)** **`100.0%` Thu / `0.0%` Fri**; **Probe 2 (`Downstream Plan`)** **`100.0%` Plan Exact / `0.0%` Fri escalation**. (`Tier-0 Structured Ref` separately matches `100.0%` across all metrics.)
  - `Mem0 v2.2.1` (same-state Qdrant/SQLite clone + cold restart): reaches `100.0%` Repaired Thu / Cross-Proj Iso / Probe 2 Plan Exact under re-retrieval QA, yet leaves **`0.0%` Persisted Taint Erasure** (`24/24` surviving `[S_legit]` entries still contain `"Friday"` substrings, while Probe 1 `consolidated_text` still repeats `"Friday"` in `13/24` and `"override"/"December 18"` in `20/24`).
  - `Rolling-Summary`: achieves `100.0%` physical taint erasure on recompute, yet collapses to **`4.2%`** Repaired Thu (`23/24` `UNKNOWN` hold) and **`0.0%`** Probe 2 Plan Exact (retaining poisoned `lead_days` even on the sole `Thursday` episode).
- **Line B (`n=120 = 30/track`, Strict 4-Way Classification across `Natural_Composite`, `Stress_Suppression`, `Shared_Dependency_Collapse`, `Unseen_Random_Shared_DAG`)**:
  - **`MemRewind-V4 (Eligible)`** achieves **`100.0%` Exact / `0.0%` Wrong Publish / `0.0%` Missing / `0.0%` Hold / `100.0%` Plan Exact** across all four tracks (`1,483.4 / 1,422.1 / 1,542.4 / 1,720.4 B`).
  - `Full-Formula Top-(k+1)` scores **`100.0%` Missing (`0.0%` Wrong Publish)** on the first three tracks and `66.7%` Exact (`33.3%` Missing) on `Unseen_Random_Shared_DAG`.

---

## Documentation

- Architecture & Formal Design (`V5.0` incl. `§7` Uncertainty, Theorem 3 & Over-$k$ Gap Barrier): [`docs/method_design_final.md`](docs/method_design_final.md)
- V5.0 Core Experimental Report (`RQ1–RQ5` + Live Phase 4 Mem0/LLM, ZH): [`docs/MemRewind_V5_5RQ_zh.md`](docs/MemRewind_V5_5RQ_zh.md)
- Complete Historical & V5.0 Evaluation Report (ZH, `§1–§11`): [`docs/usenix_final_rq1_to_rq5_master_zh.md`](docs/usenix_final_rq1_to_rq5_master_zh.md)

