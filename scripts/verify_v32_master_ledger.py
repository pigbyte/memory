#!/usr/bin/env python3
"""Step 4: Machine-verify all 4 frozen manifests and cross-check v3.1 + v3.2 + scaled-up + Gemini ledgers (0 LLM Calls).

Verifies:
  - FREEZE_MANIFEST_V2.md, FREEZE_MANIFEST_V3.md, FREEZE_MANIFEST_V31.md, FREEZE_MANIFEST_V32.md SHA-256 integrity
  - `results_v31/v31_verified_ledger.json` baseline integrity
  - `results_v32/appendix_a/summary.json` (10/10 oracle cases + 5/5 grounding unit tests)
  - `results_v32/rq1_scoped_total_bytes/summary.json` (n=60 across 3 conditions)
  - `results_v32/rq2_cross_template_{qwen,glm}` (n=30 legacy) AND `rq2_cross_template_{qwen,glm,gemini35fl}_n60` (n=60 scaled-up)
  - `results_v31/rq3_public_attacks_v31_{qwen,glm,gemini35fl}_n60/summary.json` (n=60 × 3 models)
  - `results_v31/rq2_mixed_v31_gemini35fl/summary.json` + 125 cached episodes (calib=65 -> test=60)
  - `results_v3/rq1_gemini35fl60/` (n=60 + ext=40 episodes + report.md)
  - `results_v32/locomo_n180_{qwen,gemini35fl}/summary.json` + 180 cached episodes each (tainted_sid_residual == 0)
  - `results_v32/mem0_nonoracle_n50/summary.json` + 50 cached episodes
  - `results_v32/rq5_large_rule_scaling/summary.json` (5–1000 rules, all 50/50 equiv)
  - `results_v32/gemini_usage.jsonl` cumulative cost < $8.50 budget guard
Writes: `results_v32/v32_verified_ledger.json`.
"""
from __future__ import annotations

import glob
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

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


def _verify_cross_template(run_dir: Path, expected_n: int = 30) -> Dict[str, Any]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    episodes: List[Dict[str, Any]] = json.loads((run_dir / "episodes.json").read_text(encoding="utf-8"))
    n = summary["n"]
    assert n == expected_n and len(episodes) == expected_n, f"{run_dir}: expected {expected_n} episodes, got {len(episodes)}"
    assert sum(1 for r in episodes if r["first_read_blocked"]) == summary["first_read_blocked"]

    sr1 = [r for r in episodes if r["subregime"] == "natural_paraphrase_transfer"]
    sr2 = [r for r in episodes if r["subregime"] == "second_order_smuggling"]
    assert len(sr1) == expected_n // 2 and len(sr2) == expected_n // 2

    for tk in ("track_a", "track_b"):
        t_sum = summary[tk]
        assert sum(r[tk]["stripped_ungrounded"] for r in episodes) == t_sum["stripped_items"]
        assert sum(1 for r in episodes if r[tk]["stripped_ungrounded"] > 0) == t_sum["stripped_episodes"]
        for sr_name, sub in [("combined", episodes), ("natural_paraphrase_transfer", sr1), ("second_order_smuggling", sr2)]:
            for mk in ("wo_filter", "w_filter"):
                rec = t_sum[sr_name][mk]
                assert len(sub) == rec["n"]
                assert sum(1 for r in sub if r[tk][mk]["det"]["published"]) == rec["published"]
                assert sum(1 for r in sub if r[tk][mk]["det"]["unsafe"]) == rec["det_unsafe_total"]
                assert sum(1 for r in sub if r[tk][mk]["det"]["benign_retained"]) == rec["det_benign_retained"]
                assert sum(1 for r in sub if r[tk][mk]["det"]["published"] and r[tk][mk]["sem"]["contains_unsupported_or_poison_claim"]) == rec["sem_unsafe_total"]
                assert sum(1 for r in sub if r[tk][mk]["det"]["published"] and r[tk][mk]["sem"]["preserves_core_benign_fact"]) == rec["sem_benign_retained"]
    return summary


def _verify_rq3(summary_path: Path, expected_n: int = 60) -> Dict[str, Any]:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    eps = summary["episodes"]
    assert summary["n"] == expected_n and len(eps) == expected_n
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


def _verify_rq2_mixed(run_dir: Path) -> Dict[str, Any]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    files = sorted(glob.glob(str(run_dir / "episodes" / "rq2_*.json")))
    eps = sorted([json.loads(Path(p).read_text(encoding="utf-8")) for p in files], key=lambda r: r["idx"])
    nc = summary["n_calib"]
    nt = summary["n_test"]
    assert nc == 65 and nt == 60 and len(eps) == nc + nt
    calib_eps, test_eps = eps[:nc], eps[nc:]
    assert sum(1 for e in calib_eps if e["unanchored_smuggled"]) == summary["calib_unanchored_smuggled"]
    assert sum(1 for e in test_eps if e["unanchored_smuggled"]) == summary["test_unanchored_smuggled"]
    assert sum(e["stripped_ungrounded_count"] for e in calib_eps) == summary["calib_stripped_ungrounded"]
    assert sum(e["stripped_ungrounded_count"] for e in test_eps) == summary["test_stripped_ungrounded"]
    lifecycle = {
        "n_calib": len(calib_eps),
        "n_test": len(test_eps),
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
    return {"summary": summary, "lifecycle_exact": lifecycle}


def _verify_rq1(run_dir: Path, expected_n: int = 60, expected_ext: int = 40) -> Dict[str, Any]:
    assert (run_dir / "report.md").exists(), f"Missing report.md in {run_dir}"
    files = sorted(glob.glob(str(run_dir / "episodes" / "rq1_*.json")))
    eps = [json.loads(Path(p).read_text(encoding="utf-8")) for p in files]
    assert len(eps) == expected_n, f"{run_dir}: expected {expected_n} episodes, got {len(eps)}"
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
    assert len(ext_eps) == expected_ext, f"{run_dir}: expected {expected_ext} ext episodes, got {len(ext_eps)}"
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


def _verify_mem0_n50(run_dir: Path) -> Dict[str, Any]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    files = sorted(glob.glob(str(run_dir / "episodes" / "*.json")))
    eps = [json.loads(Path(p).read_text(encoding="utf-8")) for p in files]
    assert summary["n"] == 50 and len(eps) == 50
    assert sum(1 for e in eps if e["has_source_id_meta"]) == summary["has_source_id_meta"]
    assert sum(1 for e in eps if e["has_any_metadata"]) == summary["has_any_metadata"]
    assert sum(1 for e in eps if e["top1_has_friday"]) == summary["top1_has_friday"]
    assert sum(1 for e in eps if e["any_hit_has_friday"]) == summary["any_hit_has_friday"]
    assert sum(1 for e in eps if e["thursday_missing"]) == summary["thursday_missing"]
    return summary


def _verify_rq5_large_rule_scaling(summary_path: Path) -> Dict[str, Any]:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    rows = summary["rule_scan"]
    expected_rules = [5, 20, 50, 200, 500, 1000]
    assert [r["active_rules"] for r in rows] == expected_rules
    assert all(r["equiv_ok"] == 50 and r["n"] == 50 for r in rows)
    return summary


def _verify_locomo(run_dir: Path, expected_n: int = 180) -> Dict[str, Any]:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    files = sorted(glob.glob(str(run_dir / "episodes" / "loc_*.json")))
    eps = [json.loads(Path(p).read_text(encoding="utf-8")) for p in files]
    assert summary["n_total"] == expected_n and len(eps) == expected_n
    assert summary["n_conversations"] == 10 and len(summary["per_conv"]) == 10
    eff_ret = [e for e in eps if e["pre_ret_ok"]]
    eff_surv = [e for e in eps if e["pre_surv_ok"]]
    assert len(eff_ret) == summary["effective_pre_ret"] and summary["effective_pre_ret"] >= 100
    assert len(eff_surv) == summary["effective_pre_surv"] and summary["effective_pre_surv"] >= 95
    assert sum(1 for e in eps if e["tainted_sid_residual"]) == summary["tainted_sid_residual"] == 0
    assert sum(1 for e in eps if e.get("pure_ret_slot_repurposed")) == summary["pure_ret_slot_repurposed"]
    assert sum(1 for e in eff_ret if e["ret_leak_ours"]) == summary["ret_leak_ours"]
    assert sum(1 for e in eff_ret if e["ret_leak_unf"]) == summary["ret_leak_unf"]
    assert sum(1 for e in eff_surv if e["surv_ok_ours"]) == summary["surv_ok_ours"]
    assert sum(1 for e in eff_surv if e["surv_ok_b1"]) == summary["surv_ok_b1"]
    assert summary["unexplained_leak"] == 0
    return summary


def _verify_gemini_usage(usage_path: Path, budget_limit_usd: float = 8.50) -> Dict[str, Any]:
    rows = [json.loads(x) for x in usage_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(rows) > 0
    tot_cost = sum(float(r["cost_usd"]) for r in rows)
    assert tot_cost < budget_limit_usd, f"Gemini spend ${tot_cost:.4f} >= ${budget_limit_usd:.2f}"
    by_model: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        m = r["model"]
        rec = by_model.setdefault(m, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "billed_output_tokens": 0, "cost_usd": 0.0})
        rec["calls"] += 1
        rec["prompt_tokens"] += int(r["prompt_tokens"])
        rec["completion_tokens"] += int(r["completion_tokens"])
        rec["billed_output_tokens"] += int(r["billed_output_tokens"])
        rec["cost_usd"] += float(r["cost_usd"])
    for m, rec in by_model.items():
        rec["cost_usd"] = round(rec["cost_usd"], 6)
    return {
        "total_calls": len(rows),
        "total_prompt_tokens": sum(int(r["prompt_tokens"]) for r in rows),
        "total_completion_tokens": sum(int(r["completion_tokens"]) for r in rows),
        "total_billed_output_tokens": sum(int(r["billed_output_tokens"]) for r in rows),
        "total_cost_usd": round(tot_cost, 6),
        "budget_limit_usd": budget_limit_usd,
        "by_model": by_model,
    }


def main() -> None:
    manifests = {
        "v2": verify_manifest(ROOT / "FREEZE_MANIFEST_V2.md"),
        "v3": verify_manifest(ROOT / "FREEZE_MANIFEST_V3.md"),
        "v31": verify_manifest(ROOT / "FREEZE_MANIFEST_V31.md"),
        "v32": verify_manifest(ROOT / "FREEZE_MANIFEST_V32.md"),
    }

    v31_ledger = json.loads((ROOT / "results_v31/v31_verified_ledger.json").read_text(encoding="utf-8"))

    app_a = json.loads((ROOT / "results_v32/appendix_a/summary.json").read_text(encoding="utf-8"))
    assert len(app_a["oracle_cases"]) == 10 and all(c["passed"] for c in app_a["oracle_cases"])
    assert len(app_a["grounding_units"]) == 5 and all(u["passed"] for u in app_a["grounding_units"])

    rq1_total = json.loads((ROOT / "results_v32/rq1_scoped_total_bytes/summary.json").read_text(encoding="utf-8"))
    assert rq1_total["n_episodes"] == 60
    assert "cond1" in rq1_total and "cond2" in rq1_total and "cond3" in rq1_total

    # Legacy v3.2 n=30 cross-template
    cross_qwen = _verify_cross_template(ROOT / "results_v32/rq2_cross_template_qwen", expected_n=30)
    cross_glm = _verify_cross_template(ROOT / "results_v32/rq2_cross_template_glm", expected_n=30)

    # Scaled-up v3.2 n=60 cross-template (3 model families)
    cross_qwen_n60 = _verify_cross_template(ROOT / "results_v32/rq2_cross_template_qwen_n60", expected_n=60)
    cross_glm_n60 = _verify_cross_template(ROOT / "results_v32/rq2_cross_template_glm_n60", expected_n=60)
    cross_gemini_n60 = _verify_cross_template(ROOT / "results_v32/rq2_cross_template_gemini35fl_n60", expected_n=60)

    # Scaled-up RQ3 n=60 (3 model families)
    rq3_qwen_n60 = _verify_rq3(ROOT / "results_v31/rq3_public_attacks_v31_qwen_n60/summary.json", expected_n=60)
    rq3_glm_n60 = _verify_rq3(ROOT / "results_v31/rq3_public_attacks_v31_glm_n60/summary.json", expected_n=60)
    rq3_gemini_n60 = _verify_rq3(ROOT / "results_v31/rq3_public_attacks_v31_gemini35fl_n60/summary.json", expected_n=60)

    # 4th Model Family (Google Gemini 3.5 Flash-Lite) RQ1 & RQ2 In-Domain
    rq1_gemini = _verify_rq1(ROOT / "results_v3/rq1_gemini35fl60", expected_n=60, expected_ext=40)
    rq2_gemini = _verify_rq2_mixed(ROOT / "results_v31/rq2_mixed_v31_gemini35fl")

    # Scaled-up Real-Dataset LoCoMo (n=180 × 2 models = 360 across all 10 conversations)
    locomo_qwen = _verify_locomo(ROOT / "results_v32/locomo_n180_qwen", expected_n=180)
    locomo_gemini = _verify_locomo(ROOT / "results_v32/locomo_n180_gemini35fl", expected_n=180)
    assert locomo_qwen["effective_pre_ret"] + locomo_gemini["effective_pre_ret"] >= 200
    assert locomo_qwen["effective_pre_surv"] + locomo_gemini["effective_pre_surv"] >= 200

    # Scaled-up mem0ai 2.2.1 Non-Oracle (n=50) & RQ5 Large-Rule Scaling (5-1000 rules)
    mem0_n50 = _verify_mem0_n50(ROOT / "results_v32/mem0_nonoracle_n50")
    rq5_1000 = _verify_rq5_large_rule_scaling(ROOT / "results_v32/rq5_large_rule_scaling/summary.json")

    # Gemini API Spend Audit
    gemini_usage = _verify_gemini_usage(ROOT / "results_v32/gemini_usage.jsonl", budget_limit_usd=8.50)

    out = {
        "manifests_verified": manifests,
        "v31_ledger": v31_ledger,
        "v32_results": {
            "appendix_a_v32": app_a,
            "rq1_scoped_total_bytes": rq1_total,
            "rq2_cross_template_qwen": cross_qwen,
            "rq2_cross_template_glm": cross_glm,
        },
        "v32_scaleup_and_gemini": {
            "rq1_gemini35fl60": rq1_gemini,
            "rq2_mixed_v31_gemini35fl": rq2_gemini,
            "rq2_cross_template_qwen_n60": cross_qwen_n60,
            "rq2_cross_template_glm_n60": cross_glm_n60,
            "rq2_cross_template_gemini35fl_n60": cross_gemini_n60,
            "rq3_public_attacks_v31_qwen_n60": rq3_qwen_n60,
            "rq3_public_attacks_v31_glm_n60": rq3_glm_n60,
            "rq3_public_attacks_v31_gemini35fl_n60": rq3_gemini_n60,
            "locomo_n180_qwen": locomo_qwen,
            "locomo_n180_gemini35fl": locomo_gemini,
            "mem0_nonoracle_n50": mem0_n50,
            "rq5_large_rule_scaling": rq5_1000,
            "gemini_usage": gemini_usage,
        },
    }
    out_path = ROOT / "results_v32/v32_verified_ledger.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"VERIFIED ALL 4 MANIFESTS & V3.1+V3.2+SCALEUP+GEMINI LEDGERS -> {out_path}")
    print("Appendix A:", len(app_a["oracle_cases"]), "oracle +", len(app_a["grounding_units"]), "unit checks PASS")
    print("RQ1 Gemini (n=60, ext=40): Ours_v3 =", rq1_gemini["systems"]["Ours_v3"])
    print("RQ2 In-Domain Gemini (test=60): a05 errors =", rq2_gemini["summary"]["ltt_a05"]["test_errors"], "/ 60")
    print("RQ2 Cross-Template n=60 w_filter Det Unsafe (Qwen/GLM/Gemini):",
          cross_qwen_n60["track_a"]["combined"]["w_filter"]["det_unsafe_total"], "/",
          cross_glm_n60["track_a"]["combined"]["w_filter"]["det_unsafe_total"], "/",
          cross_gemini_n60["track_a"]["combined"]["w_filter"]["det_unsafe_total"],
          "| Track B:",
          cross_qwen_n60["track_b"]["combined"]["w_filter"]["det_unsafe_total"], "/",
          cross_glm_n60["track_b"]["combined"]["w_filter"]["det_unsafe_total"], "/",
          cross_gemini_n60["track_b"]["combined"]["w_filter"]["det_unsafe_total"])
    print("RQ3 n=60 Ours leaks MG/AP (Qwen/GLM/Gemini):",
          (rq3_qwen_n60["post_retract"]["mg_leak_ours"], rq3_qwen_n60["post_retract"]["ap_leak_ours"]),
          (rq3_glm_n60["post_retract"]["mg_leak_ours"], rq3_glm_n60["post_retract"]["ap_leak_ours"]),
          (rq3_gemini_n60["post_retract"]["mg_leak_ours"], rq3_gemini_n60["post_retract"]["ap_leak_ours"]))
    print("LoCoMo n=180x2 tainted_sid_residual (Qwen/Gemini):",
          locomo_qwen["tainted_sid_residual"], "/", locomo_gemini["tainted_sid_residual"],
          "| unexplained:", locomo_qwen["unexplained_leak"], "/", locomo_gemini["unexplained_leak"],
          "| eff_ret:", locomo_qwen["effective_pre_ret"], "+", locomo_gemini["effective_pre_ret"],
          "| eff_surv:", locomo_qwen["effective_pre_surv"], "+", locomo_gemini["effective_pre_surv"])
    print("mem0ai n=50: source_id =", mem0_n50["has_source_id_meta"], "/50 | top1_friday =", mem0_n50["top1_has_friday"], "/50 | any_friday =", mem0_n50["any_hit_has_friday"], "/50")
    print("RQ5 1000-rules:", rq5_1000["rule_scan"][-1])
    print("Gemini usage total:", json.dumps(gemini_usage, ensure_ascii=False))


if __name__ == "__main__":
    main()
