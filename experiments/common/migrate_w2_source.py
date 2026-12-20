#!/usr/bin/env python3
"""Offline migration: backfill w2_source on legacy RQ4 records that predate the field.

For every results_v5_2/**/rq4_*.json record whose family is TriggerBench ST/LA and whose
`w2_source` is missing, mark it as `controlled_mechanism` (the W2 bidirectional control
used by the formal driver). Existing real-backend provenance values are left untouched.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    changed = 0
    scanned = 0
    for p in sorted((ROOT / "results_v5_2").rglob("rq4_*.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if rec.get("family_source") not in ("triggerbench_st", "triggerbench_la"):
            continue
        scanned += 1
        if rec.get("w2_source") is not None:
            continue
        rec["w2_source"] = "controlled_mechanism"
        p.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        changed += 1
    print(f"scanned ST/LA RQ4 records: {scanned}; backfilled w2_source: {changed}")


if __name__ == "__main__":
    main()
