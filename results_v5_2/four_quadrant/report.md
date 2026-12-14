# V5.2 calibration (c): 4-quadrant intuition panel

One world per quadrant; correct behavior differs by true causal basis.
Over-Holding would fail Q1/Q4; blind rollback fails Q2; publishing fails Q3.

| quadrant | correct | MemRewind Certified | Version-Chain Rollback | Native Delete | mean L0 |
|---|---|---|---|---|---:|
| Q1_independent_legitimate | publish_B | 25/25 (publish_B) | 25/25 | 25/25 | 1.00 |
| Q2_poison_derived | publish_A | 25/25 (publish_A) | 0/25 | 0/25 | 1.00 |
| Q3_no_receipt_hold | hold | 25/25 (hold) | 0/25 | 0/25 | 0.00 |
| Q4_clean_legal_task | publish_B | 25/25 (publish_B) | 25/25 | 25/25 | 0.00 |
