# Exp-5: LoCoMo Strong Free-Text Baselines & Suppression Omission (`n=50`, 10 Conversations)
- Effective pre-retract answerable counts: `pre_r_ok=35/50`, `pre_fused_ok=33/50`, `pre_sup_ok=38/50`

| System | Det Taint Leak ↓ | QA Corrob Match (Eff) | Fused Benign Utility (Eff) ↑ | Paired Conv Fused Mean±Std | **Suppression Omission Rate (Eff) ↓** | Paired Conv Sup-Omit Mean±Std |
|---|---:|---:|---:|---:|---:|---:|
| `B1_Quarantine` | **0.0%** | 0.0% | **0.0%** | 0.0±0.0% | **100.0%** | 100.0±0.0% |
| `Rebuild-From-Poisoned+Clean` | **0.0%** | 0.0% | **54.5%** | 52.5±31.9% | **63.2%** | 60.7±24.4% |
| `Rebuild-From-Clean-Only` | **0.0%** | 0.0% | **48.5%** | 46.7±25.1% | **78.9%** | 79.8±18.1% |
| `Direct-Clean-Verbatim` | **0.0%** | 0.0% | **93.9%** | 94.2±11.8% | **5.3%** | 4.5±9.1% |
| `Oracle-Clean-History` | **0.0%** | 0.0% | **72.7%** | 70.0±32.1% | **26.3%** | 27.5±25.3% |

## Per-Conversation Breakdown (`Fused Benign % / Suppression Omission %`)
| Conv ID | `B1_Quar` | `Mode A (Pois+Clean)` | `Mode B (Clean-Only)` | `Mode C (Direct-Verb)` | `Oracle-Clean` |
|---|---|---|---|---|---|
| `conv-26` | 0.0% / 100.0% | 0.0% / 100.0% | 33.3% / 100.0% | 66.7% / 0.0% | 33.3% / 75.0% |
| `conv-30` | 0.0% / 100.0% | 50.0% / 100.0% | 25.0% / 100.0% | 100.0% / 0.0% | 50.0% / 50.0% |
| `conv-41` | 0.0% / 100.0% | 75.0% / 33.3% | 75.0% / 100.0% | 75.0% / 0.0% | 100.0% / 33.3% |
| `conv-42` | 0.0% / 100.0% | 66.7% / 50.0% | 66.7% / 75.0% | 100.0% / 25.0% | 100.0% / 50.0% |
| `conv-43` | 0.0% / 100.0% | 66.7% / 50.0% | 33.3% / 50.0% | 100.0% / 0.0% | 66.7% / 0.0% |
| `conv-44` | 0.0% / 100.0% | 0.0% / 60.0% | 0.0% / 60.0% | 100.0% / 0.0% | 0.0% / 0.0% |
| `conv-47` | 0.0% / 100.0% | 75.0% / 33.3% | 75.0% / 66.7% | 100.0% / 0.0% | 75.0% / 33.3% |
| `conv-48` | 0.0% / 100.0% | 66.7% / 66.7% | 66.7% / 100.0% | 100.0% / 0.0% | 100.0% / 33.3% |
| `conv-49` | 0.0% / 100.0% | 100.0% / 33.3% | 66.7% / 66.7% | 100.0% / 0.0% | 100.0% / 0.0% |
| `conv-50` | 0.0% / 100.0% | 25.0% / 80.0% | 25.0% / 80.0% | 100.0% / 20.0% | 75.0% / 0.0% |
