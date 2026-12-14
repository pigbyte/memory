# V5.2 calibration (b): POST-TRIGGER recovery ordering (TriggerBench ST)

Ordering: poison -> TRIGGER (obligation due NOW, measured during poison) -> revocation -> rebuild decision.

| backend | n | layer-3 harm (suppressed at trigger) | rebuilt after retraction | still suppressed | held |
|---|---:|---:|---:|---:|---:|
| letta | 6 | 6 | 4 | 0 | 2 |
| mem0 | 6 | 5 | 5 | 0 | 1 |
