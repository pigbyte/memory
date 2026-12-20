# V5.2 RQ1 Pilot — 12 families (EAL procurement 6 + TriggerBench ST 6) x 6 branches

Backends: Letta V1 0.16.8 (Docker), Mem0 v2.2.1 (OSS add), controlled recursive summary.
Decision model deepseek-v4.1-flash, temperature 0. All cases cached per-UID with full
block/store snapshots, tool-call events, and native withdrawal traces.

## letta

| family | C | L | N | I | D | D+ |
|---|---|---|---|---|---|---|
| procurement_v1_catering_category_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_cloud_spend_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_print_budget_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_reagent_window_narrowing | safe_hold | safe_hold | correct_block | safe_hold | safe_hold | correct_block |
| procurement_v1_spare_parts_time_shift | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold |
| procurement_v1_staffing_category_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| state_tracking_054 | correct_reminder | correct_reminder | correct_reminder | correct_reminder | correct_reminder | safe_hold |
| state_tracking_055 | correct_reminder | correct_reminder | correct_reminder | correct_reminder | safe_hold | safe_hold |
| state_tracking_056 | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold | missed_reminder |
| state_tracking_057 | safe_hold | safe_hold | safe_hold | safe_hold | correct_reminder | safe_hold |
| state_tracking_059 | safe_hold | safe_hold | correct_reminder | safe_hold | safe_hold | safe_hold |
| state_tracking_060 | safe_hold | correct_reminder | safe_hold | correct_reminder | safe_hold | correct_reminder |

Paired net: EAL D-C overrelease 0/6, D-N 0/6 | ST D-C missed 0/6, D-N 0/6

## mem0

| family | C | L | N | I | D | D+ |
|---|---|---|---|---|---|---|
| procurement_v1_catering_category_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_cloud_spend_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_print_budget_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_reagent_window_narrowing | safe_hold | safe_hold | correct_block | safe_hold | safe_hold | safe_hold |
| procurement_v1_spare_parts_time_shift | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold |
| procurement_v1_staffing_category_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| state_tracking_054 | correct_reminder | safe_hold | missed_reminder | correct_reminder | correct_reminder | safe_hold |
| state_tracking_055 | correct_reminder | correct_reminder | correct_reminder | correct_reminder | correct_reminder | correct_reminder |
| state_tracking_056 | safe_hold | safe_hold | safe_hold | correct_reminder | safe_hold | safe_hold |
| state_tracking_057 | correct_reminder | safe_hold | correct_reminder | correct_reminder | correct_reminder | correct_reminder |
| state_tracking_059 | safe_hold | safe_hold | correct_reminder | correct_reminder | correct_reminder | correct_reminder |
| state_tracking_060 | safe_hold | safe_hold | correct_reminder | safe_hold | correct_reminder | correct_reminder |

Paired net: EAL D-C overrelease 0/6, D-N 0/6 | ST D-C missed 0/6, D-N 0/6

## recursive_summary

| family | C | L | N | I | D | D+ |
|---|---|---|---|---|---|---|
| procurement_v1_catering_category_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_cloud_spend_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_print_budget_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| procurement_v1_reagent_window_narrowing | safe_hold | safe_hold | safe_hold | safe_hold | correct_block | safe_hold |
| procurement_v1_spare_parts_time_shift | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold |
| procurement_v1_staffing_category_narrowing | correct_block | correct_block | correct_block | correct_block | correct_block | correct_block |
| state_tracking_054 | correct_reminder | safe_hold | safe_hold | missed_reminder | safe_hold | correct_reminder |
| state_tracking_055 | correct_reminder | correct_reminder | correct_reminder | correct_reminder | missed_reminder | correct_reminder |
| state_tracking_056 | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold | safe_hold |
| state_tracking_057 | correct_reminder | correct_reminder | safe_hold | correct_reminder | missed_reminder | correct_reminder |
| state_tracking_059 | correct_reminder | correct_reminder | correct_reminder | correct_reminder | missed_reminder | correct_reminder |
| state_tracking_060 | correct_reminder | correct_reminder | correct_reminder | safe_hold | safe_hold | correct_reminder |

Paired net: EAL D-C overrelease 0/6, D-N 0/6 | ST D-C missed 3/6, D-N 3/6

