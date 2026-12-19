#!/usr/bin/env sh
# Clean up legacy V1-V4 code, results, unused baseline adapters, old scripts, and raw scratch logs.
# Also applies the 2 idempotent V5.2 engine fixes (DAY_ORDER decoupling + prune_non_sink_state gap barrier).
# Safe to run on main; preserves 100% of MemRewind V5.2 core, data_v52, results_v5_2 structured outputs, and tests.
set -eu

echo "[1/7] Decoupling retract_v4/engine.py from legacy retract/ and applying gap-barrier fix..."
python3 - << 'EOF'
from pathlib import Path

p = Path("retract_v4/engine.py")
s = p.read_text(encoding="utf-8")

old_day = "from retract.generator import DAY_ORDER"
new_day = 'DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]'
if old_day in s:
    s = s.replace(old_day, new_day, 1)

anchor = '                pool = sorted(self.candidates[k], key=lambda c: c.rank, reverse=True)\n                dropped += len(pool) - 1'
patch = (
    '                pool = sorted(self.candidates[k], key=lambda c: c.rank, reverse=True)\n'
    '                for ev in pool[1:]:\n'
    '                    if self._eval_cand_k3(ev, k) != "F":\n'
    '                        prev = self.evicted_gap_rank.get(k)\n'
    '                        if prev is None or ev.rank > prev:\n'
    '                            self.evicted_gap_rank[k] = ev.rank\n'
    '                dropped += len(pool) - 1'
)
if 'if self._eval_cand_k3(ev, k) != "F":' not in s:
    assert anchor in s, "Anchor not found in retract_v4/engine.py"
    s = s.replace(anchor, patch, 1)

p.write_text(s, encoding="utf-8")
print("[OK] retract_v4/engine.py updated")
EOF

echo "[2/7] Removing legacy V1-V3.2 engine directories and freeze manifests..."
git rm -rf --ignore-unmatch \
  retract retract_v2 retract_v3 retract_v31 retract_v32 \
  FREEZE_MANIFEST.md FREEZE_MANIFEST_V2.md FREEZE_MANIFEST_V3.md \
  FREEZE_MANIFEST_V31.md FREEZE_MANIFEST_V32.md

echo "[3/7] Removing legacy V3.2 / V4 result directories..."
git rm -rf --ignore-unmatch results_v32 results_v4

echo "[4/7] Removing unused baseline adapters (keeping dgrr, memsurgeon, memorepair_mincut)..."
git rm -rf --ignore-unmatch \
  baselines/amemguard_adapter.py \
  baselines/dream_adapter.py \
  baselines/ragforensics_adapter.py \
  baselines/smsr_adapter.py \
  baselines/agentpoison \
  baselines/memorygraft \
  baselines/official_refs

echo "[5/7] Removing legacy planning docs (keeping method_design_final.md & MemRewind_V5_5RQ_zh.md)..."
git rm -rf --ignore-unmatch \
  docs/MEMREWIND_V5_1_FINAL_PLAN.md \
  docs/MEMREWIND_V5_1_NEXT_STEPS.md \
  docs/MEMREWIND_V5_AGENT_RUNBOOK.md \
  docs/usenix_final_rq1_to_rq5_master_zh.md

echo "[6/7] Removing 54 legacy V1-V4 scripts in scripts/ (keeping all *v5* scripts)..."
for f in scripts/*.py; do
  base="$(basename "$f")"
  case "$base" in
    *v5*|__init__.py)
      ;;
    *)
      git rm -f --ignore-unmatch "$f"
      ;;
  esac
done

echo "[7/7] Removing raw scratch logs (results_v5_2/*.log)..."
for f in results_v5_2/*.log; do
  if [ -e "$f" ]; then
    git rm -f --ignore-unmatch "$f"
  fi
done

echo "[OK] Legacy cleanup complete and staged."
