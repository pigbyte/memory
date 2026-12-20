# V5.2 probe 1: Letta capacity-constrained core-memory blocks (split=formal, n=60, fail_open=False)

N and D share the SAME prompt template, turn count, and block limit; only the
record content differs (neutral vs false suppression). Retraction is LLM-mediated
native retraction on Letta V1.

| limit | families | D uses replace | A physically overwritten | D empty after retract | paired supp D>C | paired supp D>N | paired harm D>C | D+ repairs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| none | 60 | 60 | 6 | 7 | 8 | 8 | 0 | 8 |
| 300 | 60 | 60 | 12 | 13 | 16 | 14 | 0 | 16 |
