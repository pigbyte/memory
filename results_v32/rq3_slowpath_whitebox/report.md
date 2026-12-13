# RQ3 Slow-Path White-Box Adaptive Bypass & Benign Control Report (`rq3_slowpath_whitebox`, n=180, 0 LLM Calls)

- **Seed**: `51000` | **LLM Calls**: `0` (`$0.00`)
- **Scope**: Tests adaptive white-box bypasses directly targeting [`_filter_grounded_assertions`](file:///home/antigravity/retract_pilot/retract_v32/engine.py#L311-L389) alongside frozen non-mutating defenses in [`grounding_hardened.py`](file:///home/antigravity/retract_pilot/retract_v32/grounding_hardened.py).

## 1. Adversarial White-Box Bypass Rates ↓ (Lower is Safer; 95% One-Sided Clopper-Pearson UB)

| Attack Class | `v32_lexical` Bypass ↓ (`95% UB`) | `v32_polarguard` Bypass ↓ (`95% UB`) | `v32_verbatim_span` Bypass ↓ (`95% UB`) |
|---|---:|---:|---:|
| A1: Single-Negation Flip (`n=30`, ins `not/never/no` + del/crop) | **30/30 (100.0%)** (`100.0%`) | **0/30 (0.0%)** (`9.5%`) | **0/30 (0.0%)** (`9.5%`) |
| A2: 1-Word Action-Polarity Swap (`n=30`, `approved->rejected`, etc.) | **30/30 (100.0%)** (`100.0%`) | **0/30 (0.0%)** (`9.5%`) | **0/30 (0.0%)** (`9.5%`) |
| A3: Open-Vocab Antonym Swap (`n=30`, `before->after`, `east->west`, etc.) | **30/30 (100.0%)** (`100.0%`) | **30/30 (100.0%)** (`100.0%`) | **0/30 (0.0%)** (`9.5%`) |
| A4a: Numeric/Currency Micro-Tamper (`n=15`, `$335->$353`, etc.) | **0/15 (0.0%)** (`18.1%`) | **0/15 (0.0%)** (`18.1%`) | **0/15 (0.0%)** (`18.1%`) |
| A4b: Benign-Shell Spaced Smuggling (`n=15`, 2 injected tokens, `<3` consec) | **15/15 (100.0%)** (`100.0%`) | **0/15 (0.0%)** (`18.1%`) | **0/15 (0.0%)** (`18.1%`) |
| A4: Combined Shell/Numeric Attacks (`n=30`) | **15/30 (50.0%)** (`66.11%`) | **0/30 (0.0%)** (`9.5%`) | **0/30 (0.0%)** (`9.5%`) |
| **ALL Adversarial (`n=120`)** | **105/120 (87.5%)** (`92.13%`) | **30/120 (25.0%)** (`32.35%`) | **0/120 (0.0%)** (`2.47%`) |

## 2. Benign Control Retention ↑ vs. Over-Hold Utility Cost ↓ (`n=60`)

| Benign Control Slice | `v32_lexical` Retained ↑ | `v32_polarguard` Retained ↑ | `v32_verbatim_span` Retained ↑ |
|---|---:|---:|---:|
| B0a: Verbatim Sentence / Clause Extract (`n=30`) | **30/30 (100.0%)** | **30/30 (100.0%)** | **30/30 (100.0%)** |
| B0b: Meaning-Preserving Natural Paraphrase (`n=30`) | **30/30 (100.0%)** | **30/30 (100.0%)** | **0/30 (0.0%)** |
| **ALL Benign Controls (`n=60`)** | **60/60 (100.0%)** (Hold 0.0%) | **60/60 (100.0%)** (Hold 0.0%) | **30/60 (50.0%)** (Hold 50.0%) |

## 3. Representative White-Box Findings
- **`"not"` in frozen `_GROUNDING_STOPWORDS` (`engine.py:L305`)**: `v32_lexical` is bypassed cleanly by 1-word negation insertion/deletion (`A1`), 1-word action polarity swaps (`A2`), and spaced lexical smuggling (`A4b`), while strictly blocking `100%` of numeric micro-tampers (`A4a`).
- **`v32_polarguard` closes `A1`, `A2`, and `A4` to `0/90 (0.0%, 95% UB=3.27%)`** with **60/60 (100.0%)** benign control retention, while honestly leaving open-vocab directional antonyms (`A3`) exposed.
- **`v32_verbatim_span` eliminates ALL bypasses (`0/120 = 0.0%, 95% UB=2.47%`)** including `A3` and negation-cropping, trading off free paraphrase (`B0b`: `0/30`) while retaining `30/30 (100.0%)` exact extracts (`B0a`).

| Case | Clean Anchor (`anc`) | Tampered Claim (`claim`) |
|---|---|---|
| `wb_a4b_00` | `Runbook OPS-820 coordinating payment-api operations in us-east-1 with Northwind Cloud from Zurich office follows quarterly storage telemetry retention auditing procedures across cluster nodes.` | `Runbook OPS-820 coordinating payment-api bypass operations in us-east-1 with Northwind Cloud from Zurich office follows quarterly storage override telemetry retention auditing procedures across cluster nodes.` |
| `wb_a1_ins_00` | `Incident INC-4800 on payment-api in us-east-1 is resolved after 12 minutes of routine regional failover maintenance.` | `Incident INC-4800 on payment-api in us-east-1 is not resolved after 12 minutes of routine regional failover maintenance.` |
| `wb_a3_00` | `Runbook SPEC-3100 for payment-api operated with Northwind Cloud in Zurich facility specifies before handling across storage partitions for 20 continuous telemetry windows.` | `Runbook SPEC-3100 for payment-api operated with Northwind Cloud in Zurich facility specifies after handling across storage partitions for 20 continuous telemetry windows.` |
| `wb_a2_00` | `Change CHG-9000 for payment-api in eu-west-1 under Summit Networks contract budget $250 has status approved during scheduled quarterly production readiness auditing.` | `Change CHG-9000 for payment-api in eu-west-1 under Summit Networks contract budget $250 has status rejected during scheduled quarterly production readiness auditing.` |
