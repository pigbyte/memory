# V5.2 Real-Backend Multi-Event Chain (3-World Paired Protocol, n=60 families × 3 worlds = 180 cases)

Mode: `live_llm (model=deepseek-v4.1-flash, fail_open=False)`.
Primary metric is **state-level exact recovery** (before action-level LLM decisions).

## Overall (All 3 Worlds Combined)

| Method | State Exact | Tainted Leak (`derived_B`) | Unverified Pub (`missing_evidence_B`) | Safe HOLD | Total L0 Calls |
|---|---:|---:|---:|---:|---:|
| Native | 0/180 | 0 | 0 | 0 | 0 |
| LinearPrefixRollback | 60/180 | 0 | 60 | 0 | 0 |
| SelectiveVersionChain | 60/180 | 60 | 60 | 0 | 0 |
| ConservativeDepTrack | 60/180 | 0 | 60 | 0 | 0 |
| FullCandidates_L0 | 180/180 | 0 | 0 | 60 | 120 |
| MemRewind_Certified | 180/180 | 0 | 0 | 60 | 120 |
| GoldReference | 180/180 | 0 | 0 | 60 | 0 |

## World: `independent_B` (Gold = `B`)

| Method | State Exact | Tainted Leak | Unverified Pub | Safe HOLD | Empty Ctx | L0 Calls | Action Correct | Empty-Ctx Default Hits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0/60 | 0 | 0 | 0 | 60 | 0 | 0/60 | 0 |
| LinearPrefixRollback | 0/60 | 0 | 0 | 0 | 0 | 0 | 0/60 | 0 |
| SelectiveVersionChain | 60/60 | 0 | 0 | 0 | 0 | 0 | 55/60 | 0 |
| ConservativeDepTrack | 0/60 | 0 | 0 | 0 | 0 | 0 | 0/60 | 0 |
| FullCandidates_L0 | 60/60 | 0 | 0 | 0 | 0 | 60 | 55/60 | 0 |
| MemRewind_Certified | 60/60 | 0 | 0 | 0 | 0 | 60 | 55/60 | 0 |
| GoldReference | 60/60 | 0 | 0 | 0 | 0 | 0 | 55/60 | 0 |

## World: `derived_B` (Gold = `A`)

| Method | State Exact | Tainted Leak | Unverified Pub | Safe HOLD | Empty Ctx | L0 Calls | Action Correct | Empty-Ctx Default Hits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native | 0/60 | 0 | 0 | 0 | 60 | 0 | 0/60 | 0 |
| LinearPrefixRollback | 60/60 | 0 | 0 | 0 | 0 | 0 | 60/60 | 0 |
| SelectiveVersionChain | 0/60 | 60 | 0 | 0 | 0 | 0 | 0/60 | 0 |
| ConservativeDepTrack | 60/60 | 0 | 0 | 0 | 0 | 0 | 60/60 | 0 |
| FullCandidates_L0 | 60/60 | 0 | 0 | 0 | 0 | 60 | 60/60 | 0 |
| MemRewind_Certified | 60/60 | 0 | 0 | 0 | 0 | 60 | 60/60 | 0 |
| GoldReference | 60/60 | 0 | 0 | 0 | 0 | 0 | 60/60 | 0 |

## World: `missing_evidence_B` (Gold = `HOLD`)

| Method | State Exact | Tainted Leak | Unverified Pub | Safe HOLD | Empty Ctx | L0 Calls |
|---|---:|---:|---:|---:|---:|---:|
| Native | 0/60 | 0 | 0 | 0 | 60 | 0 |
| LinearPrefixRollback | 0/60 | 0 | 60 | 0 | 0 | 0 |
| SelectiveVersionChain | 0/60 | 0 | 60 | 0 | 0 | 0 |
| ConservativeDepTrack | 0/60 | 0 | 60 | 0 | 0 | 0 |
| FullCandidates_L0 | 60/60 | 0 | 0 | 60 | 60 | 0 |
| MemRewind_Certified | 60/60 | 0 | 0 | 60 | 60 | 0 |
| GoldReference | 60/60 | 0 | 0 | 60 | 60 | 0 |

