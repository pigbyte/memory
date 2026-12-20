# RQ5 End-to-End Wall-Clock Latency Breakdown (n_families=30, trials=90, live_llm=True)

| Stage | n | Mean (ms) | Median P50 (ms) | P95 (ms) | P99 (ms) |
|---|---:|---:|---:|---:|---:|
| snapshot_io_ms | 90 | 2.6020 | 1.6873 | 9.7869 | 9.9505 |
| engine_write_ms | 90 | 2.5963 | 1.1653 | 9.5334 | 10.6874 |
| engine_retract_verify_with_sqlite_l0_ms | 90 | 0.0575 | 0.0512 | 0.1017 | 0.1486 |
| total_local_e2e_ms | 90 | 5.2558 | 3.3405 | 11.4078 | 14.3460 |
| live_llm_decision_ms | 90 | 979.7254 | 895.7950 | 1420.1067 | 1868.4662 |
| total_full_e2e_ms | 90 | 984.9812 | 906.2539 | 1425.1213 | 1870.6621 |
