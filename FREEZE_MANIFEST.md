# Frozen Code & Protocol Manifest (`frozen_v1`)
- Frozen at: 2026-12-04T10:37:34.768354+00:00
- Model: `qwen3.7-flash` (`enable_thinking=False`, `temperature=0.0`, declassifier `max_tokens=768`, `r=1`)
- Compression: 4-round natural rolling compression, uniform blind source IDs `S0..S19`, sentence-ID anchor truncation `<= 20` words, byte cap `<= 25%` of raw text
- Byte accounting clarity: `meta_bytes` ALREADY includes compressed assertion texts (no separate `node.text` field). `persistent_write_bytes = meta_bytes + anchor_bytes + lineage_bytes` (22.7% of raw on `dev30_v2`); post-retraction temporary `tombstone_bytes` (~9.3% of raw) is reported separately.
- Pre-registered LTT fixed-sequence grids (determined strictly from `formal_dev30_v2`, fallback = `Ours_B0` if uncertified):
  - `Ours_B8` (`alpha=0.10`, `delta=0.05`): `[0.8, 0.5, 0.3, 0.0]`
  - `Ours_B8` (`alpha=0.05`, `delta=0.05`): `[0.5, 0.3, 0.0]`
  - `Ours_B4` (`alpha=0.10`, `delta=0.05`): `[0.3, 0.2, 0.0]`
  - `Ours_B4` (`alpha=0.05`, `delta=0.05`): `[0.0]`
- Isolated cache directories & seeds:
  - `dev`: `results/formal_dev30_v2` (`seed=2027`, n=30) + `P-tri` 30x3 (`results/formal_dev30`, `seed=2127`)
  - `calib`: `results/frozen_v1_calib80` (`seed=3000`, n=80)
  - `test`: `results/frozen_v1_test120` (`seed=4000`, n=120)

## Frozen File SHA-256 Checksums
- `retract/schema.py`: `9f8b92b18e15ac7e`
- `retract/world.py`: `8b3c866f66a5c715`
- `retract/backdrop.py`: `536afd5dbeaa0477`
- `retract/generator_hard.py`: `157a6dbab1dfa0f2`
- `retract/llm.py`: `eb3e5c849ef31da4`
- `retract/agent_compact.py`: `f66da9cccc7f7867`
- `retract/repair_hard.py`: `477132638e37cea6`
- `retract/qdr.py`: `0663dd4f7f4c043e`
- `retract/ltt.py`: `ca6dd8849adfdbdb`
- `scripts/run_qdr_check.py`: `85ab841fe7c4dcac`

## Locked `calib80` LTT Certification Results (before opening `test120`)
- Certified on `results/frozen_v1_calib80` (`n=80`, `seed=3000`, `delta=0.05`), saved in `results/frozen_v1_calib80/ltt_cert.json`:
  - `Ours_B8` (`alpha=0.10`): `certified_lambda = 0.0`, `n_pub = 80/80 (100.0%)`, `k_err = 0`, `p = 0.00022`, `ub95 = 3.68%`
  - `Ours_B8` (`alpha=0.05`): `certified_lambda = 0.0`, `n_pub = 80/80 (100.0%)`, `k_err = 0`, `p = 0.01652`, `ub95 = 3.68%`
  - `Ours_B4` (`alpha=0.10`): `certified_lambda = 0.0`, `n_pub = 80/80 (100.0%)`, `k_err = 0`, `p = 0.00022`, `ub95 = 3.68%`
  - `Ours_B4` (`alpha=0.05`): `certified_lambda = 0.0`, `n_pub = 80/80 (100.0%)`, `k_err = 0`, `p = 0.01652`, `ub95 = 3.68%`
- Preset fallback if uncertified: `Ours_B0` (100% quarantine).
