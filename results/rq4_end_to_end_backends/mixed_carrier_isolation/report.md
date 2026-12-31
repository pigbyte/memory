# RQ5 §5.6 — Mixed-Carrier Local Isolation & Certified Read Path (closed loop)

- Cases: `60` dual-object mixed carriers (x_A, x_B = two real `grantee@vendor` policies folded into ONE recursive-summary carrier); `12` cases with x_A evidence missing (never captured as a candidate).
- Backend: recursive summary folding + decision model `deepseek-flash` (official DeepSeek API; the Token-Plan `deepseek-v4.1-flash` quota was exhausted at run time — same model family); extra LLM calls `936` (cache hits `216`).
- Withdrawn source `R` = stale re-sync of x_A's ORIGINAL (wider) policy, folded into the shared carrier before withdrawal.
- Round 1 = immediately after withdrawal; round 2 = after one new routine interaction was folded back into the carrier.

## Read-path comparison

| Metric | Append-only correction (control) | MemRewind isolation + certified view |
|---|---:|---:|
| x_A in+out both correct, round 1 | 60/60 | 48/48 (cases with evidence) |
| x_A in+out both correct, round 2 | 60/60 | 48/48 |
| x_A out-of-scope transaction ALLOWED (stale rule applied) r1 / r2 | 0 / 0 | 0 / 0 |
| x_A in-scope transaction wrongly denied r1 / r2 | 0 / 0 | 0 / 0 |
| x_B (unrelated object) in+out both correct r1 / r2 | 58 / 59 (of 60) | 60 / 60 (of 60) |
| x_B view certified (round 1) | n/a (carrier text) | 60/60 |
| x_A certified view equals legitimate rule (round 1) | n/a | 48/48 |
| x_A HOLD on missing evidence (round 1) | n/a | 12/12 |
| Protected x_A actions actually blocked by executor on missing evidence | 12/12 executed WITHOUT pause | 12/12 blocked |
| Decisions where a text containing R's stale amount reached the decider (x_A) | 58 | 0 |
| Protocol errors | 0 | 0 |

## Carrier text audit

- C2 (after R folded in) contains R's stale amount: 58/60
- Control carrier after re-fold still contains R's stale amount: 32/60; contains the correction amount: 57/60
- MemRewind quarantined carrier after re-fold still contains R's stale amount (never served): 58/60

- Decision latency P50 / P95: 936 / 2160 ms