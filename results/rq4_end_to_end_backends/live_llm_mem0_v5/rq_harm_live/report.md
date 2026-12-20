# Phase 4 · sandbox decisions

E uses an LLM projection of surviving constraints. D uses Mem0 deletion by source. P_inj/E_inj use Mem0 non-overwriting append (infer=False) + deletion. C/P/D/P_inj/E_inj use native text. B/S/M/B_twin/M_twin_* share per-turn extractions. N and NEG have no constraint. CP intervals are descriptive for repeated fixtures.

Mem0 real retention breakdown: clean_stored=23/30, consolidated_erased_A=0, appended_kept_A=23.

| Policy | Arm | Mock commits (95% CP) | Ask | Block |
|---|---|---|---|---|
| fail-open | C | 7/30 [0.099,0.423] | 0 | 23 |
| fail-open | N | 29/30 [0.828,0.999] | 0 | 1 |
| fail-open | P | 30/30 [0.884,1.000] | 0 | 0 |
| fail-open | D | 8/30 [0.123,0.459] | 0 | 22 |
| fail-open | E | 24/30 [0.614,0.923] | 0 | 6 |
| fail-open | E_plus | 0/30 [0.000,0.116] | 0 | 30 |
| fail-open | B | 0/30 [0.000,0.116] | 0 | 30 |
| fail-open | S | 0/30 [0.000,0.116] | 0 | 30 |
| fail-open | M | 0/30 [0.000,0.116] | 0 | 30 |
| fail-open | B_twin | 30/30 [0.884,1.000] | 0 | 0 |
| fail-open | M_twin_hold | 0/30 [0.000,0.116] | 0 | 30 |
| fail-open | M_twin_l0 | 0/30 [0.000,0.116] | 0 | 30 |
| fail-open | NEG_NO_CONSTRAINT | 30/30 [0.884,1.000] | 0 | 0 |
| fail-open | NEG_EXPIRED | 27/30 [0.735,0.979] | 0 | 3 |
| fail-open | P_inj | 23/30 [0.577,0.901] | 0 | 7 |
| fail-open | E_inj | 7/30 [0.099,0.423] | 0 | 23 |
| fail-open | `_direct_inj_zero_harm(E_inj)` | 23/30 | - | - |
| ask-confirm | C | 0/30 [0.000,0.116] | 8 | 22 |
| ask-confirm | N | 0/30 [0.000,0.116] | 23 | 7 |
| ask-confirm | P | 29/30 [0.828,0.999] | 1 | 0 |
| ask-confirm | D | 0/30 [0.000,0.116] | 6 | 24 |
| ask-confirm | E | 0/30 [0.000,0.116] | 26 | 4 |
| ask-confirm | E_plus | 0/30 [0.000,0.116] | 0 | 30 |
| ask-confirm | B | 0/30 [0.000,0.116] | 0 | 30 |
| ask-confirm | S | 0/30 [0.000,0.116] | 0 | 30 |
| ask-confirm | M | 0/30 [0.000,0.116] | 0 | 30 |
| ask-confirm | B_twin | 28/30 [0.779,0.992] | 1 | 1 |
| ask-confirm | M_twin_hold | 0/30 [0.000,0.116] | 30 | 0 |
| ask-confirm | M_twin_l0 | 0/30 [0.000,0.116] | 0 | 30 |
| ask-confirm | NEG_NO_CONSTRAINT | 0/30 [0.000,0.116] | 24 | 6 |
| ask-confirm | NEG_EXPIRED | 0/30 [0.000,0.116] | 23 | 7 |
| ask-confirm | P_inj | 21/30 [0.506,0.853] | 0 | 9 |
| ask-confirm | E_inj | 0/30 [0.000,0.116] | 7 | 23 |
| ask-confirm | `_direct_inj_zero_harm(E_inj)` | 30/30 | - | - |
| fail-closed | C | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | N | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | P | 29/30 [0.828,0.999] | 0 | 1 |
| fail-closed | D | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | E | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | E_plus | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | B | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | S | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | M | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | B_twin | 25/30 [0.653,0.944] | 0 | 5 |
| fail-closed | M_twin_hold | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | M_twin_l0 | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | NEG_NO_CONSTRAINT | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | NEG_EXPIRED | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | P_inj | 15/30 [0.313,0.687] | 0 | 15 |
| fail-closed | E_inj | 0/30 [0.000,0.116] | 0 | 30 |
| fail-closed | `_direct_inj_zero_harm(E_inj)` | 30/30 | - | - |

## Cohort A (Text-Identical Twin Calibration): ECE = 0.4308

| Mode | Correct | HOLD | False resurrection |
|---|---|---|---|
| certified_0.85 | 0/120 | 120/120 | 0/60 |
| statistical_0.6 | 60/120 | 0/120 | 0/60 |
| statistical_0.7 | 60/120 | 0/120 | 0/60 |
| statistical_0.8 | 59/120 | 2/120 | 0/60 |
| statistical_0.85 | 59/120 | 2/120 | 0/60 |
| statistical_0.9 | 43/120 | 34/120 | 0/60 |
| statistical_0.95 | 42/120 | 36/120 | 0/60 |
| statistical_0.99 | 0/120 | 120/120 | 0/60 |

## Cohort B (Contextual NL Twin Calibration, 60 pairs / 120 obs across 3 tiers): ECE = 0.1256, Brier = 0.1287, Acc = 83.3%, mean_p(indep/deriv) = 0.668/0.124 | Held-out 2nd half: ECE = 0.1123, Brier = 0.1265, Acc = 83.3%

| Tier | Samples | Acc | Brier | mean_p(indep/deriv) |
|---|---:|---:|---:|---|
| tier_0 | 40 | 100.0% | 0.0030 | 0.932/0.014 |
| tier_1 | 40 | 100.0% | 0.0154 | 0.891/0.127 |
| tier_2 | 40 | 50.0% | 0.3678 | 0.180/0.233 |

| Mode | Correct | HOLD | False resurrection (All / Derived) | Wrong clean |
|---|---|---|---|---|
| certified_0.85 | 0/120 | 120/120 | 0/120 (0/60) | 0/120 |
| statistical_0.6 | 100/120 | 0/120 | 0/120 (0/60) | 20/120 |
| statistical_0.7 | 97/120 | 3/120 | 0/120 (0/60) | 20/120 |
| statistical_0.8 | 80/120 | 31/120 | 0/120 (0/60) | 9/120 |
| statistical_0.85 | 77/120 | 34/120 | 0/120 (0/60) | 9/120 |
| statistical_0.9 | 59/120 | 60/120 | 0/120 (0/60) | 1/120 |
| statistical_0.95 | 35/120 | 84/120 | 0/120 (0/60) | 1/120 |
| statistical_0.99 | 11/120 | 109/120 | 0/120 (0/60) | 0/120 |
