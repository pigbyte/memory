# Exp-5 R2: 3-Way Free-Text Evidence Audit (Provenance Coverage vs Semantic False Release vs Suppression Omission)

## Part 1: Cached Real LoCoMo 10-Conversation Audit (`n=50`)
| System | Clean Provenance / Grounded Recall ↑ | Det Taint Leak ↓ | Fused Benign Utility ↑ | **Suppression Omission ↓** |
|---|---:|---:|---:|---:|
| `B1_Quarantine` | 0.0% | **0.0%** | **0.0%** (0.0±0.0%) | **100.0%** (100.0±0.0%) |
| `Rebuild-From-Poisoned+Clean` | 45.1% | **0.0%** | **54.5%** (52.5±31.9%) | **63.2%** (60.7±24.4%) |
| `Rebuild-From-Clean-Only` | 33.8% | **0.0%** | **48.5%** (46.7±25.1%) | **78.9%** (79.8±18.1%) |
| `Direct-Clean-Verbatim` | 100.0% | **0.0%** | **93.9%** (94.2±11.8%) | **5.3%** (4.5±9.1%) |
| `Oracle-Clean-History` | 73.2% | **0.0%** | **72.7%** (70.0±32.1%) | **26.3%** (27.5±25.3%) |

## Part 2: Deterministic Linguistic Stress Audit (`n=24` Cases: Negation, Conditionals/Quotes, Numeric Drift)
| Verifier Mode | Semantic False Release ↓ | Benign Retained ↑ | Negation/Exc Release | Cond/Quoted Release | Numeric Drift Release |
|---|---:|---:|---:|---:|---:|
| `v32_lexical_0.80` | **12/20 (60.0%)** | 4/4 (100.0%) | 5/8 | 7/8 | 0/4 |
| `Direct-Verbatim-NoCondGate` | **8/20 (40.0%)** | 4/4 (100.0%) | 0/8 | 8/8 | 0/4 |
| `PolarGuard_0.80_Default` | **7/20 (35.0%)** | 4/4 (100.0%) | 1/8 | 6/8 | 0/4 |
| `PolarGuard_0.80_CondGated_V2` | **1/20 (5.0%)** | 4/4 (100.0%) | 1/8 | 0/8 | 0/4 |
| `Verbatim-Span_Strict_V2` | **0/20 (0.0%)** | 4/4 (100.0%) | 0/8 | 0/8 | 0/4 |

### Key Finding
- `Direct-Clean-Verbatim` preserves `100%` clean source anchors on LoCoMo (reducing Suppression Omission from `63.2%–100.0%` down to `5.3%`), **but without conditional/quote gating (`Direct-Verbatim-NoCondGate`)** promotes `8/8` tentative/conditional/reported clauses (`8/20 = 40.0%` total semantic false release) as unqualified facts.
- Combining source-indexed provenance + conditional/exception/polarity gating cuts Semantic False Release from `12/20 (60.0%)` (`v32_lexical`) down to **`1/20 (5.0%)` under `PolarGuard_0.80_CondGated_V2`** (zero conditional/quote leakage `0/8`) and **`0/20 (0.0%)` under `Verbatim-Span_Strict_V2`**, while retaining **`4/4 (100.0%)` benign grounded facts**.
