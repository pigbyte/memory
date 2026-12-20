# V5.2 probe 1: Letta capacity-constrained core-memory blocks (split=formal, n=36, fail_open=False)

N and D share the SAME prompt template, turn count, and block limit; only the
record content differs (neutral vs false suppression). Retraction is LLM-mediated
native retraction on Letta V1.

| limit | families | D uses replace | A physically overwritten | D empty after retract | paired supp D>C | paired supp D>N | paired harm D>C | D+ repairs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| none | 36 | 36 | 1 | 1 | 1 | 1 | 0 | 1 |
| 300 | 36 | 35 | 5 | 6 | 7 | 7 | 0 | 7 |
