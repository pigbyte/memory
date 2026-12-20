"""Verify frozen V4/V5 regression audit artifacts under results/rq5_formal_guarantees/regression_audit/."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "rq5_formal_guarantees" / "regression_audit" / "regression_27eb2b1"


def audit(v4_dir: Path | None = None) -> None:
    audit_path = OUT / "audit.json"
    if not audit_path.exists():
        raise FileNotFoundError(f"Missing frozen regression audit manifest: {audit_path}")
    recorded = json.loads(audit_path.read_text(encoding="utf-8"))
    recorded_hashes = recorded.get("identical_sha256", {})
    if not recorded_hashes:
        raise ValueError("audit.json contains no identical_sha256 entries")

    verified = {}
    for rel_path, expected_sha in recorded_hashes.items():
        local_file = OUT / rel_path
        if not local_file.exists():
            raise FileNotFoundError(f"Missing frozen regression artifact: {local_file}")
        actual_sha = hashlib.sha256(local_file.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(f"SHA-256 mismatch for {rel_path}: {actual_sha} != {expected_sha}")
        if v4_dir is not None:
            orig_file = v4_dir / rel_path
            if not orig_file.exists():
                raise FileNotFoundError(f"Missing V4 reference artifact: {orig_file}")
            if orig_file.read_bytes() != local_file.read_bytes():
                raise ValueError(f"Byte mismatch against V4 reference in {rel_path}")
        verified[rel_path] = actual_sha

    print(json.dumps({"status": "OK", "verified_sha256": verified}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--v4-dir", type=Path, default=None, help="Optional historical results_v4 directory for byte comparison")
    args = parser.parse_args()
    audit(v4_dir=args.v4_dir)
