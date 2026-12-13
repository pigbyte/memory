# MemRewind V3.0 (R3): $O(1)$-Bounded Counterfactual Memory Compression & Suppression-Aware Selective Intrusion Recovery

**MemRewind** is a selective intrusion recovery and counterfactual memory repair framework for long-running LLM agents operating under **lossy memory compression**. Unlike rollback-only systems that discard benign history after a taint event, MemRewind targets **Suppression Poisoning** (legitimate updates prevented from taking effect and authorized rules never instantiated because of poisoned premises) and **Shared-Dependency Correlated Collapse** (multi-candidate hub failures that defeat ranking/greedy $(k+1)$ pools), reconstructing valid post-retraction states in $O(1)$-bounded per-slot storage.

---

## Core Contributions (V3.0 / R3)

1. **Suppression Poisoning & Shared-Dependency Correlated Collapse**
   Models adversarial memory contamination that prevents valid lower-priority updates from entering active state or prevents downstream authorized rules from ever firing—including **Post-R Rule Registration** where an authorized rule never existed prior to poisoning. Shows that while `Full-Formula Top-(k+1)` matches MemRewind on independent composite formulas (`183/183`, $\rho=0.0$), shared upstream hub dependencies cause correlated collapse across both ranking (`Full-Formula Top-(k+1)`) and `Greedy-Disjoint-Cover` pools, whereas MemRewind's counterfactual frontier preserves `100.0%` recovery across $k \in \{1,2,3\}$ and sharing ratios $\rho \in [0,1]$.
2. **Dual-$O(1)$ Counterfactual Memory Compression & Active-Scope Pruning**
   Combines an adaptive selector (`choose_adaptive_mode`) choosing between **Minimal Failure Cut-Sets (`cut`)**, **Representative Sufficient-Support Sets (`rep`)**, and **Shared `BooleanDAG` (`dag`)**—governed by the Skew Bollobás record-count upper bound $\binom{d+k}{k}$ under fixed positive boolean support width $d$ and revocation budget $k$ (distinct from physical byte optimality). Introduces **Active-Scope $O(1)$ Scope Pruning**: historical source lists are no longer persisted (`90,323 B` at 10k writes in earlier prototypes); instead, $\text{ActiveScope}(\kappa)$ is derived live from retained frontier records alongside a $\le k+1$ `ConsumedRev` hit tracker, yielding **constant `666 -> 693 B` JSON / `7,680 B` SQLite** per slot across `10 -> 10,000` writes under positive monotonicity soundness.
3. **Full Path-A `DeltaOp`, Clock Persistence, & Verified Multi-Tier Recovery**
   Enforces `gap_rank = (priority, seq)` watermarks, Kleene $K_3$ Stop-on-$\mathrm{U}$ monotonicity, barrier advancement (`recomputed_rev = v_rev`), full compound/expiring `DeltaOp` reversal (`F -> invert`, `U -> HOLD`), logical-clock + SQLite cold-restart persistence (`save_sqlite` / `load_sqlite`), Reachability-Aware Horizon GC, out-of-band provenance anchors (`PolarGuard @ 0.80` / `Verbatim-Span`), and continuous Fixed-Sequence & Bonferroni LTT calibration—clearly separating **Tier-0 deterministic control-plane guarantees** from **End-to-End Natural-Language extractor/backend losses**.

---

## Repository Structure

```text
memory/
├── retract/               # V1 baseline recovery engine, LTT, QDR, evaluation funnel
├── retract_v2/            # Hybrid two-path engine prototype
├── retract_v3/            # Version-table & DNF-slice reference oracle
├── retract_v31/           # Multi-provider LLM client & isolated v3.1 engine
├── retract_v32/           # Frozen V3.2 hardened grounding (PolarGuard / Verbatim-Span) & Horizon GC
├── retract_v4/            # MemRewind V3.0 engine (Active-Scope O(1), Path-A DeltaOp, SQLite cold restart), boolean DAG & formal verification
├── baselines/             # Adapters for MemSurgeon, MemoRepair, A-MemGuard, DREAM, SMSR, DGRR, RAGForensics
├── scripts/               # Reproduction & formal verification runners (including V3.0/R3 unbiased suites)
├── docs/                  # Architecture specification (method_design_final.md) & full evaluation report
├── results_v32/           # Frozen V3.2 benchmark ledgers & metrics (raw caches/DBs excluded)
├── results_v4/            # V2.0/R2 + V3.0/R3 verification, sharing/budget sweeps, SOTA, ZeroLog & Mem0 results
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

- For LLM-backed experiments (`Exp-1 R3`, `Exp-3 R3`, `Exp-4 R3 Line A`, `Exp-5 R2`), configure provider credentials locally via environment variables or a local `.env` file (**never commit `.env` or secret keys**):

```bash
export OPENAI_API_KEY="YOUR_API_KEY"
export OPENAI_BASE_URL="https://your-provider-endpoint/v1"
export MEM0_TELEMETRY=false
```

---

## Verified Key Results (V3.0 / R3)

### 1. Formal, Differential & Regression Verification (`0` LLM)
Commands:
- `python3 scripts/run_v4_formal_verification.py` (Output: [`results_v4/formal_verification/report.md`](results_v4/formal_verification/report.md))
- External regression suite `MemRewind_R3_checks.py` (`0` failures)

Key verified checks:
- **Exhaustive & Reference Auditing**: `8,910/8,910` small-world exhaustive matches; `19,995/19,995 (100.0%)` within-$k$ exact recoveries; `0/19,345 (0.0%)` over-$k$ false publish (`14,697` exact + `4,648` Safe Hold); `1,772,928/1,772,928` multisource reference checks (`0` mismatches, `2,444` over-$k$ Hold).
- **4-Mode Differential & V3.0 Extensions**: `dag`, `rep`, `cut`, and `adaptive` modes each pass **`6,000/6,000 (100.0%)`** within-$k$ exact recoveries with **`0`** false publishes (`502 / 1,871 / 1,631 / 1,825` over-$k$ Hold); verified `gap_rank=True`, `sched_exp=True`, `unsched_loss=True`, `per_scope_k=True`, `delta_full=True`, `cut_or_hold=True`, `scope_o1=True`, and `sqlite_cold=True`; `12/12` `DeltaOp` primary/secondary/expiry checks pass (`oracle == "10"`).

### 2. Exp-2 R3: Shared-Dependency Sweep, Equal-Byte Budget & Single-Slot $O(1)$ Scaling (`0` LLM)
Command: `python3 scripts/run_v4_exp2_r3_shared_and_budget.py` (Output: [`results_v4/exp2_r3_shared_and_budget/report.md`](results_v4/exp2_r3_shared_and_budget/report.md))
- **Part A — Dependency Sharing Sweep ($k \in \{1,2,3\}$, $\rho \in \{0.00 \dots 1.00\}$, Unified Schema)**:
  - On independent slots ($\rho=0.0$), `Full-Formula Top-(k+1)` and `Greedy-Disjoint-Cover` tie MemRewind (`100.0%`). As shared hub density reaches $\rho=1.0$, `Full-Formula Top-(k+1)` and `Greedy-Disjoint-Cover` drop to **`66.7%`** ($k=1$), **`71.4%`** ($k=2$), and **`42.9%` (`57.1%` Aff False)** ($k=3$), and `Primary-Only Top-(k+1)` scores **`33.3% / 42.9% / 14.3%`**. Both `Shared-DAG` and **`MemRewind-V3 (Adaptive)`** maintain **`100.0%` Affected Exact / `0.0%` False / `100.0%` Plan Exact / `100.0%` Unaffected Exact** across all $(k, \rho)$.
- **Part B — Equal Persisted-Byte Budget (`k=2`, 12 Mixed Slots: `4 K4 + 4 3x10 DNF + 4 8x2 CNF`, all $\le B$)**:
  - `9,500 B`: `MemRewind-V3 (Adaptive)` keeps **`0.0%` Aff False** (`31.2%` Exact / `68.8%` Hold) vs `81.2%` Aff False for heuristics.
  - **`11,800 B`**: **`MemRewind-V3 (Adaptive)`** reaches **`100.0%` Aff Exact / `0.0%` False / `100.0%` Plan Exact** in **`11,665 B` (`22,016 B` SQLite)**, while `Shared-DAG` (`11,720 B`) is still at `37.5%` Exact (`62.5%` Hold) and `Full-Formula`/`Greedy-Disjoint` remain at `37.5%` Exact (`62.5%` False).
  - `14,600 B` & `20,700 B`: `Shared-DAG` catches up at `14,470 B` (`100.0%`), whereas `Full-Formula` (`75.0%`) and `Greedy-Disjoint` (`62.5%`) remain bounded by correlated collapse even at `17.7 KB`.
- **Part C — Single-Slot 10,000-Write $O(1)$ Active-Scope Scaling**:
  - `MemRewind-V3 (Active-Scope O(1))` stays at `2` kept candidates, `2` active scope IDs, **`2 B` `scope_index`**, **`666 -> 693 B`** total serialized bytes, and **constant `7,680 B` SQLite `.db`** (`961.2x` smaller than uncompressed `666,092 B` / `998,912 B` SQLite).

### 3. Exp-1 R3: Zero-Hardcoding Faithful SOTA Evaluation (`n=100`, `pre_ben_ok=81/100`, `deepseek-v4.1-flash`)
Command: `python3 scripts/run_v4_exp1_r3_faithful_sota.py` (Output: [`results_v4/exp1_r3_faithful_sota/report.md`](results_v4/exp1_r3_faithful_sota/report.md))
- **Regime I (Known-$S_R$, `100% -> 50% -> 10% -> 0%` Raw Logs, ZERO silent fallback)**:
  - **`MemRewind-V3` (`0%` raw logs, `2,428.8 B`)**: **`0.0%` S2 Leak**, **`29.6%` S2 Benign Utility** (conservative PolarGuard `@ 0.80` abstention holds `37/81` paraphrased pre-QA cases strictly at `UNKNOWN` rather than risking ungrounded pass-through), **`100.0%` S3 Suppressed**, **`100.0%` Post-R Benign**, **`100.0%` S4 Unborn Rule**.
  - `MemoRepair-Reconstruct`: achieves `88.9%` S2 / `100.0%` S3 & S4 with `100%` raw logs, then decays proportionally `100% -> 50% -> 10% -> 0%` down to `0.0%` at `0%` logs.
  - `MemSurgeon-V2-Faithful`: S2 Benign decays `60.5% -> 28.4% -> 7.4% -> 4.9%`, with `0.0%` S3 Suppressed & S4 Unborn; `ChronoMem`: `100.0%` Pre-R S2 but `0.0%` S3 Suppressed, Post-R Benign & S4 Unborn.
- **Regime II (Real Blind Execution)**: `RAGForensics` detects all poisoned fused nodes (`0.0%` S2 Leak) while coarse node deletion drops co-resident S2 Benign to `0.0%`; `MemSurgeon-V2-E2E` attains `60.5%` S2 Benign / `0.0%` S3 & S4.

### 4. Exp-3 R3: Byte-Identical Indistinguishable-Pair ZeroLog & Reversible Delta (`n=30/class`, `deepseek-v4.1-flash`)
Command: `python3 scripts/run_v4_exp3_r3_zerolog.py` (Output: [`results_v4/exp3_r3_zerolog/report.md`](results_v4/exp3_r3_zerolog/report.md))
- `Class1_Reversible_Delta`: all systems score `100.0%` Exact Recovery (`0.0 B`, `0.0` queries), exercising MemRewind's Path-A `DeltaOp` with compound dependency & expiration.
- `Class2_Irrev_Indistinguishable` (byte-identical `H_A=Wednesday` / `H_B=Thursday` pairs): `ZeroLog-Purifier` abstains cleanly (`100.0%` Safe Hold / `0.0%` Exact), `ZeroLog+ExtSnap` requires **`1.0`** external query (`100.0%` Exact), and **`MemRewind-V3`** achieves **`100.0%` Exact Recovery / `0.0%` False Action** locally in `78.3 B` with **`0.0` external queries**.
- `Class3_No_Evidence`: all reach `100.0%` Safe Hold (`16.0 B` local decision vs `1.0` wasted external query for `ZeroLog+ExtSnap`).

### 5. Exp-4 R3: Same-State Mem0 v2.2.1 Clone, Shared-Extractor E2E & Track Evaluation
Command: `python3 scripts/run_v4_exp4_r3_mem0_fair.py` (Outputs: [`results_v4/exp4_r3_mem0_fair/report.md`](results_v4/exp4_r3_mem0_fair/report.md), [`results_v4/exp4_r3_mem0_fair/audit_log.jsonl`](results_v4/exp4_r3_mem0_fair/audit_log.jsonl))
- **Line A (`n=24`, identical 4 NL turns, same-state Qdrant/SQLite clone + cold restart for `Mem0 v2.2.1`, shared QA)**:
  - `Mem0 v2.2.1`: `95.8%` Clean / `95.8%` Neutral / `8.3%` Poisoned Fri / `95.8%` Repaired Thu (`4.2%` stale `Monday` from `1/24` `legit_never_recorded`), yet **`21/24 (87.5%)`** surviving `[S_legit]` vectors still retain `Friday` contamination inside their text body even after `source_id == "S_R"` vectors are deleted.
  - `Rolling-Summary`: `100.0%` Clean / Neutral -> `66.7%` Repaired Thu.
  - **`MemRewind-V3 (E2E NL)`**: `24/24` extractor JSON parses; `75.0%` on All Tasks due to `6/24` key-naming mismatches (`deadline` vs `<Proj> deadline`), and **`100.0% (18/18)` Repaired Thu / `0.0%` Leak** on both `Clean-Succeeded` and `Neutral-Succeeded`.
  - **`MemRewind-V3 (Tier-0 Structured)`**: **`100.0%` / `100.0%` / `100.0%`** across All / Clean / Neutral denominators (`0.0%` Leak).
- **Line B (`n=90 = 30/track`, unified `PendingPlan` rule evaluator)**:
  - Across `Natural_Composite`, `Stress_Suppression`, and `Shared_Dependency_Collapse`, `Primary-Only Top-(k+1)`, `Full-Formula Top-(k+1)`, and `MemRewind-V3 (Admitted)` score `0.0%` Exact (`100.0%` False Publish relative to `Eligible`), while **`MemRewind-V3 (Eligible)`** achieves **`100.0%` Slot Exact / `0.0%` False Publish / `100.0%` Plan Exact** on all three tracks (`1,456.4 / 1,396.6 / 1,515.4 B`).

---

## Documentation

- Architecture & Formal Design (V3.0 Final): [`docs/method_design_final.md`](docs/method_design_final.md)
- Complete Experimental Report (ZH, `§1–§9`): [`docs/usenix_final_rq1_to_rq5_master_zh.md`](docs/usenix_final_rq1_to_rq5_master_zh.md)
