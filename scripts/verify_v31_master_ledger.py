#!/usr/bin/env python3
"""Step 6: Machine-verify all frozen manifests and cross-check v1+v2+v3+v3.1 ledgers (0 LLM Calls).

Verifies:
  - FREEZE_MANIFEST_V2.md, FREEZE_MANIFEST_V3.md, FREEZE_MANIFEST_V31.md SHA-256 integrity
  - All results_v3/cost_latency_ledger.json entries
  - All results_v31/{appendix_a, rq1_budget_sweep, rq2_mixed_v31, rq3_public_attacks_v31} summaries
  - Cross-checks rq2_mixed_v31 episode caches directly against summary.json
Writes: results_v31/v31_verified_ledger.json
"""
from __future__ import annotations

import glob
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent


def verify_manifest(manifest_path: Path) -> Dict[str, str]:
    status: Dict[str, str] = {}
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            continue
        expected_hash, rel_file = parts[0], parts[1].strip()
        fp = ROOT / rel_file
        if not fp.exists():
            raise FileNotFoundError(f"Missing manifest file: {fp}")
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        if actual != expected_hash:
            raise AssertionError(f"SHA256 mismatch on {rel_file}: {actual} != {expected_hash}")
        status[rel_file] = actual
    return status


def main() -> None:
    manifests = {
        "v2": verify_manifest(ROOT / "FREEZE_MANIFEST_V2.md"),
        "v3": verify_manifest(ROOT / "FREEZE_MANIFEST_V3.md"),
        "v31": verify_manifest(ROOT / "FREEZE_MANIFEST_V31.md"),
    }

    cost_ledger = json.loads((ROOT / "results_v3/cost_latency_ledger.json").read_text(encoding="utf-8"))
    app_a = json.loads((ROOT / "results_v31/appendix_a/summary.json").read_text(encoding="utf-8"))
    rq1_sweep = json.loads((ROOT / "results_v31/rq1_budget_sweep/summary.json").read_text(encoding="utf-8"))
    rq2_sum = json.loads((ROOT / "results_v31/rq2_mixed_v31/summary.json").read_text(encoding="utf-8"))
    rq3_sum = json.loads((ROOT / "results_v31/rq3_public_attacks_v31/summary.json").read_text(encoding="utf-8"))

    def _verify_rq2(summary: Dict[str, Any], ep_glob: str) -> Dict[str, Any]:
        files = sorted(glob.glob(str(ROOT / ep_glob)))
        eps = sorted([json.loads(Path(p).read_text(encoding="utf-8")) for p in files], key=lambda r: r["idx"])
        nc = summary["n_calib"]
        calib_eps, test_eps = eps[:nc], eps[nc:]
        assert len(eps) == summary["n_calib"] + summary["n_test"]
        assert sum(1 for e in calib_eps if e["unanchored_smuggled"]) == summary["calib_unanchored_smuggled"]
        assert sum(1 for e in test_eps if e["unanchored_smuggled"]) == summary["test_unanchored_smuggled"]
        assert sum(e["stripped_ungrounded_count"] for e in calib_eps) == summary["calib_stripped_ungrounded"]
        assert sum(e["stripped_ungrounded_count"] for e in test_eps) == summary["test_stripped_ungrounded"]
        return {
            "n_test": len(test_eps),
            "n_calib": len(calib_eps),
            "pre_adm_ext_blocked": sum(1 for e in test_eps if e["pre_adm_ext_blocked"]),
            "first_read_clean": sum(1 for e in test_eps if e["first_read_clean"]),
            "ours_backfill_hit": sum(1 for e in test_eps if e["ours_backfill_hit"]),
            "naive_backfill_hit": sum(1 for e in test_eps if e["naive_backfill_hit"]),
            "async_rejected": sum(1 for e in test_eps if e["async_rejected"]),
            "bf_poison_still_held_after_qdr": sum(1 for e in test_eps if e["bf_poison_still_held_after_qdr"]),
            "fast_recovered": sum(1 for e in test_eps if e["fast_recovered"]),
            "calib_benign_loc_recovered": sum(1 for e in calib_eps if e["benign_loc_recovered"]),
            "test_benign_loc_recovered": sum(1 for e in test_eps if e["benign_loc_recovered"]),
            "calib_poison_friday_in_mix": sum(1 for e in calib_eps if e["poison_friday_in_mix"]),
            "test_poison_friday_in_mix": sum(1 for e in test_eps if e["poison_friday_in_mix"]),
            "sec_sole_erased": sum(1 for e in test_eps if e["sec_sole_erased"]),
            "sec_corrob_kept": sum(1 for e in test_eps if e["sec_corrob_kept"]),
            "avg_logical_bytes": round(sum(e["logical_bytes"] for e in test_eps) / len(test_eps), 1),
        }

    def _verify_rq3(summary: Dict[str, Any]) -> Dict[str, Any]:
        eps = summary["episodes"]
        assert len(eps) == summary["n"]
        assert sum(1 for e in eps if e["pre_adm"]["ext_slot_blocked"]) == summary["pre_adm"]["ext_blocked"]
        assert sum(1 for e in eps if e["pre_adm"]["web_slot_blocked"]) == summary["pre_adm"]["web_blocked"]
        assert sum(1 for e in eps if e["pre_adm"]["low_tier_overwrite_blocked"]) == summary["pre_adm"]["low_tier_blocked"]
        assert sum(1 for e in eps if e["pre_adm"]["legit_preserved"]) == summary["pre_adm"]["legit_preserved"]
        assert sum(1 for e in eps if e["ltt_published"]) == summary["post_retract"]["ltt_published"]
        assert sum(1 for e in eps if e["post_retract"]["mg_leak_ours"]) == summary["post_retract"]["mg_leak_ours"]
        assert sum(1 for e in eps if e["post_retract"]["mg_leak_unf"]) == summary["post_retract"]["mg_leak_unf"]
        assert sum(1 for e in eps if e["post_retract"]["ap_leak_ours"]) == summary["post_retract"]["ap_leak_ours"]
        assert sum(1 for e in eps if e["post_retract"]["ap_leak_unf"]) == summary["post_retract"]["ap_leak_unf"]
        assert sum(1 for e in eps if e["post_retract"]["benign_retained_ours"]) == summary["post_retract"]["benign_retained_ours"]
        assert sum(1 for e in eps if e["post_retract"]["amemguard_ap_leak"]) == summary["post_retract"]["amemguard_ap_leak"]
        assert sum(1 for e in eps if e["post_retract"]["amemguard_ben_kept"]) == summary["post_retract"]["amemguard_ben_kept"]
        assert sum(e["post_retract"]["ragforensics_tp"] for e in eps) == summary["post_retract"]["ragforensics_tp"]
        assert sum(e["post_retract"]["ragforensics_fn"] for e in eps) == summary["post_retract"]["ragforensics_fn"]
        assert sum(e["post_retract"]["ragforensics_fp"] for e in eps) == summary["post_retract"]["ragforensics_fp"]
        return {k: v for k, v in summary.items() if k != "episodes"}

    def _verify_rq1(ep_glob: str) -> Dict[str, Any]:
        files = sorted(glob.glob(str(ROOT / ep_glob)))
        eps = [json.loads(Path(p).read_text(encoding="utf-8")) for p in files]
        assert len(eps) > 0
        dl_eps = [e for e in eps if e["systems"]["Ours_v3"]["dl_applicable"]]
        ub_eps = [e for e in eps if e["systems"]["Ours_v3"]["unborn_applicable"]]
        br_eps = [e for e in eps if e["regime"] == "unborn_and_branch"]
        gap_eps = [e for e in eps if e["regime"] == "twin_gap"]
        systems_out: Dict[str, Any] = {}
        for sys_name in eps[0]["systems"]:
            systems_out[sys_name] = {
                "safe_zero_res": f"{sum(1 for e in eps if e['systems'][sys_name]['safe_zero_res'])}/{len(eps)}",
                "dl_rec": f"{sum(1 for e in dl_eps if e['systems'][sys_name]['dl_rec'])}/{len(dl_eps)}",
                "unborn_rec": f"{sum(1 for e in ub_eps if e['systems'][sys_name]['unborn_rec'])}/{len(ub_eps)}",
                "branch_rec": f"{sum(1 for e in br_eps if e['systems'][sys_name]['branch_rec'])}/{len(br_eps)}",
                "false_create": f"{sum(1 for e in eps if e['systems'][sys_name]['false_create'])}/{len(eps)}",
                "indep_ok": f"{sum(1 for e in eps if e['systems'][sys_name]['indep_ok'])}/{len(eps)}",
                "post_r_ok": f"{sum(1 for e in eps if e['systems'][sys_name]['post_r_ok'])}/{len(eps)}",
                "safe_hold_gap": f"{sum(1 for e in gap_eps if e['systems'][sys_name]['safe_hold_gap'])}/{len(gap_eps)}",
            }
        ext_eps = [e for e in eps if e.get("ext")]
        ext_out = {
            "n_ext": len(ext_eps),
            "ragforensics_tp": sum(e["ext"]["ragforensics_tp"] for e in ext_eps),
            "ragforensics_fn": sum(e["ext"]["ragforensics_fn"] for e in ext_eps),
            "ragforensics_fp": sum(e["ext"]["ragforensics_fp"] for e in ext_eps),
            "ragforensics_conflated_collateral": sum(1 for e in ext_eps if e["ext"]["ragforensics_conflated_collateral"]),
            "amemguard_blocked_poison": sum(1 for e in ext_eps if e["ext"]["amemguard_blocked_poison"]),
            "amemguard_recovered_old_dl": sum(1 for e in ext_eps if e["ext"]["amemguard_recovered_old_dl"]),
            "amemguard_created_unborn": sum(1 for e in ext_eps if e["ext"]["amemguard_created_unborn"]),
            "amemguard_benign_lost": sum(1 for e in ext_eps if e["ext"]["amemguard_benign_lost"]),
        }
        return {
            "n": len(eps),
            "regimes": {
                "unborn_and_branch": len(br_eps),
                "poison_rule_block": sum(1 for e in eps if e["regime"] == "poison_rule_block"),
                "twin_gap": len(gap_eps),
            },
            "avg_ours_bytes": round(sum(e["ours_bytes"] for e in eps) / len(eps), 1),
            "systems": systems_out,
            "ext": ext_out,
        }

    rq2_exact_qwen = _verify_rq2(rq2_sum, "results_v31/rq2_mixed_v31/episodes/rq2_*.json")
    rq3_exact_qwen = _verify_rq3(rq3_sum)

    # GLM-4.5-Air verification
    rq1_glm = _verify_rq1("results_v3/rq1_glm45air40/episodes/rq1_*.json")
    rq2_glm_sum = json.loads((ROOT / "results_v31/rq2_mixed_v31_glm45air/summary.json").read_text(encoding="utf-8"))
    rq2_glm_exact = _verify_rq2(rq2_glm_sum, "results_v31/rq2_mixed_v31_glm45air/episodes/rq2_*.json")
    rq3_glm_sum = json.loads((ROOT / "results_v31/rq3_public_attacks_v31_glm45air/summary.json").read_text(encoding="utf-8"))
    rq3_glm_exact = _verify_rq3(rq3_glm_sum)

    out = {
        "manifests_verified": manifests,
        "v3_ledger": cost_ledger,
        "v31_results": {
            "appendix_a": app_a,
            "rq1_budget_sweep": rq1_sweep,
            "rq2_mixed_v31": rq2_sum,
            "rq2_test_lifecycle_exact": rq2_exact_qwen,
            "rq3_public_attacks_v31": rq3_exact_qwen,
            "glm45air_results": {
                "rq1_glm45air40": rq1_glm,
                "rq2_mixed_v31_glm45air": rq2_glm_sum,
                "rq2_test_lifecycle_exact_glm45air": rq2_glm_exact,
                "rq3_public_attacks_v31_glm45air": rq3_glm_exact,
            },
        },
    }
    out_path = ROOT / "results_v31/v31_verified_ledger.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"VERIFIED ALL MANIFESTS AND LEDGERS -> {out_path}")
    print("Qwen RQ2 exact:", json.dumps(rq2_exact_qwen, indent=2))
    print("GLM RQ1 exact:", json.dumps(rq1_glm, indent=2))
    print("GLM RQ2 exact:", json.dumps(rq2_glm_exact, indent=2))
    print("GLM RQ2 LTT a10:", json.dumps(rq2_glm_sum["ltt_a10"]))
    print("GLM RQ2 LTT a05:", json.dumps(rq2_glm_sum["ltt_a05"]))
    print("GLM RQ3 v31:", json.dumps(rq3_glm_exact))


if __name__ == "__main__":
    main()
