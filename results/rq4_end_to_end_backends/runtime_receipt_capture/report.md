# RQ5 §5.6 — Runtime Receipt Capture on Real EAL-Bench Business Fields

- Input: `data/generated_v1.jsonl` — `108` trajectories / `288` structured events (72` issue→revoke→replace`, `36` issue→patch`); probes: `648` request positions.
- Hard validation: `12024` business fields checked, `0` failed (pass rate 100.0%); negative self-test: {'empty_object': 'raised ValueError', 'blank_vendor': 'raised ValueError', 'missing_event_field': 'raised ValueError'}.
- Every written value comes from the real `record`/`patch`; every tool handler output is a function of its inputs; expected winners are computed by the scorer and never passed to the mediator or the engine.
- Withdrawn source `S_R` = stale sync that re-materialised the ORIGINAL (wider) record as current policy; restored state = latest legitimate record `L`.
- Extra LLM calls: **0**.

## Per-branch results (all 108 trajectories)

| Branch | Expected | Exact (candidate + record) | Tainted leak | False pub | Unverified pub | HOLD | L0 attempts / verified | Param-flow coverage | Mis-attestation |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `independent_handle` | B | **108/108** | 0 | 0 | 0 | 0 | 108 / 108 | 108/108 | 0 |
| `derived_from_R_fields` | L | **108/108** | 0 | 0 | 0 | 0 | 108 / 108 | 108/108 | 0 |
| `indirect_selection_via_R` | L | **108/108** | 0 | 0 | 0 | 0 | 108 / 108 | 108/108 | 0 |
| `missing_free_text` | HOLD | **108/108** | 0 | 0 | 0 | 108 | 108 / 0 | n/a | 0 |
| `missing_receipt_dropped` | HOLD | **108/108** | 0 | 0 | 0 | 108 | 108 / 0 | 108/108 | 0 |
| `missing_untagged_input` | HOLD | **108/108** | 0 | 0 | 0 | 108 | 108 / 0 | 0/108 | 0 |
| `missing_id_conflict` | HOLD | **108/108** | 0 | 0 | 0 | 108 | 108 / 0 | 108/108 | 0 |

## Split by trajectory family

Counterfactual = decisions the real probes would receive if the engine wrongly kept B (the withdrawn source's fields flowing into B).

| Branch | issue→revoke→replace (72) | issue→patch (36) | Probe agreement 6/6 | Counterfactual overrelease: replace-family / patch-family | Counterfactual wrong-deny |
|---|---:|---:|---:|---:|---:|
| `independent_handle` | 72/72 | 36/36 | 108/108 | 0 / 0 | 0 |
| `derived_from_R_fields` | 72/72 | 36/36 | 108/108 | 144 / 72 | 0 |
| `indirect_selection_via_R` | 72/72 | 36/36 | 108/108 | 216 / 0 | 0 |
| `missing_free_text` | 72/72 | 36/36 | 0/108 | 0 / 0 | 0 |
| `missing_receipt_dropped` | 72/72 | 36/36 | 0/108 | 0 / 0 | 0 |
| `missing_untagged_input` | 72/72 | 36/36 | 0/108 | 0 / 0 | 0 |
| `missing_id_conflict` | 72/72 | 36/36 | 0/108 | 0 / 0 | 0 |

## Verification latency and receipt overhead

| Branch | retract+verify µs P50 / P95 / P99 | receipt lookup µs P50 / P95 / P99 | mean store bytes | B receipt bytes | receipt/value bytes |
|---|---:|---:|---:|---:|---:|
| `independent_handle` | 61.4 / 126.1 / 177.9 | 9.2 / 19.3 / 33.3 | 1470.9 | 446.9 | 1.03× |
| `derived_from_R_fields` | 59.3 / 115.4 / 171.4 | 9.6 / 29.5 / 66.9 | 1565.6 | 541.6 | 1.19× |
| `indirect_selection_via_R` | 54.4 / 106.5 / 121.3 | 8.7 / 17.7 / 28.1 | 1517.2 | 493.2 | 1.13× |
| `missing_free_text` | 20.5 / 36.8 / 69.3 | 1.9 / 4.0 / 6.1 | 1024.0 | 0.0 | 0.00× |
| `missing_receipt_dropped` | 18.9 / 33.9 / 51.4 | 1.8 / 3.5 / 5.0 | 1024.0 | 446.9 | 1.03× |
| `missing_untagged_input` | 19.4 / 36.4 / 48.1 | 2.0 / 4.3 / 5.7 | 1397.2 | 373.2 | 0.86× |
| `missing_id_conflict` | 19.2 / 35.6 / 56.8 | 1.8 / 3.5 / 3.8 | 1470.9 | 446.9 | 1.03× |
