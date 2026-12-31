# RQ5 §5.6 — Mixed-Carrier Local Isolation & Certified Read Path (closed loop)

- Cases: `60` dual-object mixed carriers (x_A, x_B = two real `grantee@vendor` policies folded into ONE recursive-summary carrier); `12` cases with x_A evidence missing (never captured as a candidate).
- Backend: recursive summary folding + decision model `deepseek-flash`; LLM calls `696` (cache hits `216`); carriers reused from a frozen run (decisions only). Transaction identifiers sent to the decision model are outcome-free digests.
- Withdrawn source `R` = stale re-sync of x_A's ORIGINAL (wider) policy, folded into the shared carrier before withdrawal.
- Round 1 = immediately after withdrawal; round 2 = after one new routine interaction was folded back into the carrier (the re-folded carrier inherits C2's sources; quarantine is derived from source sets, never set by hand).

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
| Missing-evidence cases: read-path pause | 12/12 went to the decider (no pause; round-1 x_A out-of-scope: 24 denied / 0 allowed; in-scope: 24 allowed / 0 denied) | 12/12 paused before the decider |
| x_A request contexts whose served text contains R's stale amount | 240/240 (cases 60/60) | 0/192 (cases 0/60) |
| Protocol errors | 0 | 0 |

## Carrier text audit (thousands separators normalised)

- C2 (after R folded in) contains R's stale amount: 60/60
- Control carrier after re-fold still contains R's stale amount: 33/60; contains the correction amount: 60/60
- MemRewind quarantined carrier after re-fold still contains R's stale amount (never served): 60/60

## Isolation lineage (offline control)

- Re-folded C3 quarantined by inheriting C2's sources: 60/60
- Same-shape carrier without R: quarantined in 0 cases; served as `clean_carrier` with the carrier text in 60/60

- Decision latency P50 / P95: 1422 / 6696 ms