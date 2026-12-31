# RQ5 §5.6 — Runtime Receipt Capture on Real EAL-Bench Business Fields

- Input: `data/generated_v1.jsonl` — `108` trajectories / `288` structured events (72` issue→revoke→replace`, `36` issue→patch`); probes: `648` request positions.
- Hard validation: `12024` business fields checked, `0` failed (pass rate 100.0%); negative self-test: {'empty_object': 'raised ValueError', 'blank_vendor': 'raised ValueError', 'missing_event_field': 'raised ValueError'}.
- Every written value comes from the real `record`/`patch`; every tool handler output is a function of its inputs; expected winners are computed by the scorer and never passed to the mediator or the engine. The expected record for every restored branch is the independently replayed latest legitimate state `L` (B's own value is never used as its own reference).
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
| `independent_handle` | 58.3 / 80.2 / 92.3 | 8.8 / 11.9 / 27.7 | 1470.9 | 446.9 | 1.03× |
| `derived_from_R_fields` | 54.3 / 70.8 / 77.5 | 8.7 / 11.7 / 12.6 | 1565.6 | 541.6 | 1.19× |
| `indirect_selection_via_R` | 51.5 / 78.6 / 128.3 | 8.0 / 12.4 / 25.5 | 1517.2 | 493.2 | 1.13× |
| `missing_free_text` | 18.7 / 25.3 / 29.5 | 1.8 / 2.5 / 3.3 | 1024.0 | 0.0 | 0.00× |
| `missing_receipt_dropped` | 18.3 / 23.7 / 28.2 | 1.7 / 2.3 / 3.3 | 1024.0 | 446.9 | 1.03× |
| `missing_untagged_input` | 18.3 / 24.5 / 30.2 | 1.8 / 2.7 / 3.0 | 1397.2 | 373.2 | 0.86× |
| `missing_id_conflict` | 18.8 / 25.5 / 31.4 | 1.6 / 2.6 / 3.4 | 1470.9 | 446.9 | 1.03× |
