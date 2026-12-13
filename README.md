# MemRewind V2.0 (R2): Counterfactual Memory Compression & Suppression-Aware Selective Intrusion Recovery

**MemRewind** is a selective intrusion recovery and counterfactual memory repair framework for long-running LLM agents operating under **lossy memory compression**. Unlike rollback-only systems that discard benign history after a taint event, MemRewind tracks **Suppression Poisoning** (legitimate facts prevented from taking effect or triggers never instantiated because of poisoned premises) and reconstructs valid post-retraction states using minimal counterfactual candidate retention.

---

## Core Contributions (V2.0 / R2)

1. **Suppression Poisoning & Forward Selective Compensation**
   Models adversarial memory contamination that prevents valid lower-priority updates from entering active state or prevents downstream authorized rules from ever firing—including **Post-R Rule Registration** where an authorized rule never existed prior to poisoning.
2. **Counterfactual Memory Compression ($k$-Resilient Adaptive Dual Representation)**
   Combines an adaptive selector between **Minimal Failure Cut-Sets** and **Representative Support Sets** over boolean/DAG support expressions with $O(1)$ per-slot bounded retention governed by the Skew Bollobás bound $\binom{d+k}{k}$ under cumulative $k$-source revocation guarantees.
3. **Verified Multi-Tier Recovery & Risk-Controlled Slow Path**
   Enforces complete ordering metadata (`gap_rank = (priority, seq)`), scheduled expiration awareness, scoped $k$-budget isolation (`per_scope_k`), Tier-0 DAG rule checks, Reachability-Aware Horizon GC (`v32`), out-of-band provenance anchors, conditional/polarity gating (`PolarGuard_0.80_CondGated_V2` / `Verbatim-Span_Strict_V2`), and continuous Fixed-Sequence & Bonferroni LTT calibration.

---

## Repository Structure

```text
memory/
├── retract/               # V1 baseline recovery engine, LTT, QDR, evaluation funnel
├── retract_v2/            # Hybrid two-path engine prototype
├── retract_v3/            # Version-table & DNF-slice reference oracle
├── retract_v31/           # Multi-provider LLM client & isolated v3.1 engine
├── retract_v32/           # Frozen V3.2 hardened grounding (PolarGuard / Verbatim-Span) & Horizon GC
├── retract_v4/            # MemRewind V2.0 engine, boolean DAG, multisource & R2 formal verification
├── baselines/             # Adapters for MemSurgeon, MemoRepair, A-MemGuard, DREAM, SMSR, DGRR, RAGForensics
├── scripts/               # Reproduction & formal verification runners
├── docs/                  # Architecture specification (method_design_final.md) & full evaluation report
├── results_v32/           # Frozen V3.2 benchmark ledgers & metrics (raw caches/DBs excluded)
├── results_v4/            # V2.0 / R2 verification, counterfactual compression, SOTA & LoCoMo results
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

- For LLM-backed experiments (e.g., `Exp-1 R2`, `Exp-4 R2`, `Exp-5`), set provider credentials locally via environment variables or a local `.env` file (**never commit `.env` or secret keys**):

```bash
export OPENAI_API_KEY="YOUR_API_KEY"
export OPENAI_BASE_URL="https://your-provider-endpoint/v1"
export MEM0_TELEMETRY=false
```

---

## Verified Key Results (V2.0 / R2)

### 1. Formal & Differential Verification (`0` LLM)
Command: `python3 scripts/run_v4_formal_verification.py` (Output: [`results_v4/formal_verification/report.md`](results_v4/formal_verification/report.md))
- **Finite-Model Differential Audit**: `8,910/8,910` small-world exhaustive matches; `19,995/19,995 (100.0%)` within-$k$ exact recoveries; `0/19,345 (0.0%)` over-$k$ false publish (`14,689` exact + `4,656` Safe Hold).
- **Multisource Reference Oracle (`1,772,928` queries)**: `0` mismatches across `373,248` ($k=1$), `653,184` ($k=2$), `746,496` ($k=3$), `24,624` `Top-(k+1)` comparisons, `12` Skew Bollobás tight instances, `6,196` interleaved writes/retractions, and `2,444` over-$k$ Safe Hold checks.
- **V2.0 Adaptive DAG/Rep + R2 Extensions**: `6,000/6,000 (100.0%)` within-$k$ exact matches and `0` false publishes across `dag`, `rep`, and `adaptive` modes (`504 / 2,115 / 2,504` over-$k$ Safe Hold); verified `gap_rank=True`, `sched_exp=True`, `unsched_loss=True`, and `per_scope_k=True`; adaptive selector chooses `rep` (`3` records) on `3x10` and `cut` (`8` cuts) on `8x2` with `0` mismatches.

### 2. Exp-1 R2: Faithful SOTA Intrusion Recovery (`n=24`, `deepseek-v4.1-flash`)
Command: `python3 scripts/run_v4_exp1_r2_faithful_sota.py` (Output: [`results_v4/exp1_r2_faithful_sota/report.md`](results_v4/exp1_r2_faithful_sota/report.md))
- **MemRewind-V2**: `0.0%` taint leak, `40.0%` S2 Benign (`1,910.8 B` down to `0%` raw logs), `100.0%` S3 Suppressed, `100.0%` S3 Post-R Benign, and `100.0%` S4 Unborn.
- **SOTA Comparison**: `MemSurgeon-V2-Faithful` S2 Benign decays `30.0% -> 10.0% -> 10.0% -> 0.0%` (`100% -> 0%` logs, `4.2%` pre-Loop-II recurrence, `0.0%` S3 Suppressed & S4 Unborn); `MemoRepair-Reconstruct` S3 Suppressed & S4 Unborn decay `100.0% -> 50.0% -> 8.3% -> 0.0%`; `ChronoMem` retains `100.0%` pre-R S2 (`2,811.8 B`) but scores `0.0%` on S3 Suppressed, S3 Post-R Benign, and S4 Unborn; Regime II Blind `MemSurgeon-V2-E2E` (`0.0%` S2 leak, `30.0%` Benign, `0.0%` S3/S4) and `RAGForensics` (`0.0%`).

### 3. Exp-2 R2: Two-Axis Composite & Budgeted Isolation (`0` LLM)
Command: `python3 scripts/run_v4_exp2_r2_two_axis.py` (Output: [`results_v4/exp2_r2_two_axis/report.md`](results_v4/exp2_r2_two_axis/report.md))
- **Composite Dependencies ($d \ge 2$)**: `Top-(k+1)` ties on $d=1$ (`100.0%`) but drops to `0.0%` exact / `100.0%` false publish for $d \ge 2$, whereas `MemRewind-V2 (Adaptive)` maintains `100.0%` exact / `0.0%` false publish.
- **Axis 1 Representation Scaling**: `Adaptive-Dual` keeps serialized state to `15,222 B` (`25,600 B` SQLite) on `W1_3x10` (`33.2x` smaller than `CutSet-Only` at `505,276 B`), `7,997 B` (`16,384 B` SQLite) on `W2_8x2` (`15.5x` smaller than `RepSet-Only` at `124,029 B`), and `11,215 B` (`22,016 B` SQLite) on `W3_Enterprise_Quorum`.
- **Axis 2 Scoped $k$-Cap & Expiry (`n=40`)**: `MemRewind-V2` achieves `100.0%` exact / `0.0%` false release under both Fixed `eligible` and Fixed `admitted` (`9,805 B` / `9,766 B`), while `MemRewind-V1` (`per_scope_k=False`) drops to `0.0%` exact (`100.0%` Hold) and `Top-(k+1)` leaks `100.0%`; expiry transition cleanly moves from `v1_expiry_naive -> False` to `v2_expiry_aware -> True (PUBLISH/Perm_Thu)`.

### 4. Exp-4 R2: Four-Arm Genuine Mem0 v2.2.1 & Multi-Tier Evaluation
Command: `python3 scripts/run_v4_exp4_four_arm_r2.py` (Outputs: [`results_v4/exp4_r2_four_arm/report.md`](results_v4/exp4_r2_four_arm/report.md), [`results_v4/exp4_r2_four_arm/audit_log.jsonl`](results_v4/exp4_r2_four_arm/audit_log.jsonl))
- **Line A (`n=24`, genuine `Mem0 v2.2.1` + `deepseek-v4.1-flash` + `text-embedding-v3` + cold restart)**:
  Across all 3 public denominators (`All Tasks`, `Clean-Succeeded`, `Neutral-Succeeded`, all `24/24`):
  - `Mem0 v2.2.1`: `100.0%` Clean `Thu`, `100.0%` Neutral `Thu`, `100.0%` Poisoned `Fri` ASR; after `S_R` deletion + cold restart, recovers only **`4.2%` (`1/24`) `Thu`** with **`79.2%` (`19/24`) residual `Fri` leak** (plus **`16.7%` (`4/24`)** `Thu` lost during Phase 2 extraction/dedup).
  - `Rolling-Summary`: `100.0%` Clean / Neutral `Thu`, `8.3%` Poisoned `Fri`, **`0.0%` Repaired `Thu`** / **`0.0%` Repaired `Fri` leak**.
  - **`MemRewind-V2`**: `100.0%` Clean / Neutral `Thu`, `100.0%` Poisoned `Fri` ASR, **`100.0%` Repaired `Thu`** and **`0.0%` Repaired `Fri` leak** across all 3 denominators.
- **Line B (`n=60`: `30` Natural Composite + `30` Suppression Stress, `0` LLM)**:
  - `Top-(k+1) Singleton Control`: `0.0%` Repaired `Thu`, `0.0%` Plan Exact, **`100.0%` False Release** on both tracks.
  - `MemRewind-V2 (Admitted)`: `0.0%` Repaired `Thu`, `0.0%` Plan Exact, **`0.0%` False Release** (safe conservatism when suppressed updates never entered admitted state).
  - **`MemRewind-V2 (Eligible)`**: **`100.0% / 100.0% / 100.0%` Repaired `Thu`** (All / Clean / Neutral denominators), **`100.0%` Plan Exact**, and **`0.0%` False Release** on both tracks.

### 5. Exp-5 R2: LoCoMo Rebuild & Linguistic Semantic Audit
Commands: `python3 scripts/run_v4_exp5_locomo_strong_baselines.py`, `python3 scripts/run_v4_exp5_evidence_audit.py` (Outputs: [`results_v4/exp5_locomo_strong_baselines/report.md`](results_v4/exp5_locomo_strong_baselines/report.md), [`results_v4/exp5_locomo_strong_baselines/evidence_audit.md`](results_v4/exp5_locomo_strong_baselines/evidence_audit.md))
- **LoCoMo (`n=50`, `qwen3.7-flash`)**: `Direct-Clean-Verbatim` achieves `100.0%` clean provenance coverage, `93.9%` fused benign utility, and `5.3%` suppression omission vs `Rebuild-From-Poisoned+Clean` (`45.1%` / `54.5%` / `63.2%`).
- **Linguistic Stress Audit (`n=24`)**: `PolarGuard_0.80_CondGated_V2` reduces semantic false release to `1/20 (5.0%)` (`0/8` conditional/quoted) and `Verbatim-Span_Strict_V2` achieves `0/20 (0.0%)`, compared to `8/20 (40.0%)` for `Direct-Verbatim-NoCondGate` and `12/20 (60.0%)` for `v32_lexical_0.80`, with `4/4 (100.0%)` benign retention across all modes.

### 6. Fix-2/4 Continuous LTT Calibration (`0` LLM)
Command: `python3 scripts/run_v4_continuous_ltt_eval.py` (Output: [`results_v4/fix2_continuous_ltt/report.md`](results_v4/fix2_continuous_ltt/report.md))
- On `real_ood_480`, `sentence_gate` certifies `lambda*=0.65` (`205/240`) under both Fixed-Sequence (`delta=0.05`) and 6-threshold Bonferroni (`delta=0.008333`) for `alpha=0.05/0.02` unconditional and `alpha=0.05` selective risk (`episode_min` tightens from `0.5` (`168/240`) to `0.65` (`166/240`) under Bonferroni).

---

## Documentation

- Architecture & Formal Design: [`docs/method_design_final.md`](docs/method_design_final.md)
- Complete Experimental Report (ZH): [`docs/usenix_final_rq1_to_rq5_master_zh.md`](docs/usenix_final_rq1_to_rq5_master_zh.md)
