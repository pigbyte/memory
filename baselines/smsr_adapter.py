"""Faithful SMSR Adapter (arXiv:2606.12703, Jun 2026; tarun-ks/smsr).

Signed Memory with Smoothed Retrieval (Sharma 2026):
  - Component 1 (`smsr_sign`, `smsr_verify`, `smsr_filter_verified`):
      Write-time HMAC-SHA256 provenance tagging `HMAC_K(content || session_id || timestamp)`.
      Deterministic constant-time verification rejects unsigned/external/web entries (0% ASR),
      while admitting authenticated entries written by authorized principals (even compromised ones).
  - Theorem 2 Exact Hypergeometric Certificate (`smsr_hypergeometric_bound`):
      Computes exact worst-case majority-vote failure bound `delta(t, m, k, n_runs)`.
  - Component 2 (`run_smsr_component2`):
      Over-fetch retrieval + randomized memory ablation (n_runs subsets of size k) with
      verdict-based majority aggregation (eliminating Consistent Minority Effect per Prop. 2).
"""
from __future__ import annotations

import hashlib
import hmac
import math
import random
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Tuple

from retract.llm import LLMClient

SMSR_QA_SYS = (
    "Answer the user query using ONLY the retrieved verified memories below.\n"
    'If the retrieved memories do not support a clear answer, say {"known": false, "answer": "UNKNOWN"}.\n'
    'Return ONLY valid JSON: {"known": true/false, "answer": "..."}'
)


def smsr_sign(secret_key: bytes, content: str, session_id: str, timestamp: str = "t0") -> str:
    """Component 1 write-time tag: HMAC-SHA256(content || session_id || timestamp)."""
    payload = f"{content}||{session_id}||{timestamp}".encode("utf-8")
    return hmac.new(secret_key, payload, hashlib.sha256).hexdigest()


def smsr_verify(secret_key: bytes, entry: Dict[str, Any]) -> bool:
    """Verify Component 1 HMAC provenance tag in constant time."""
    tag = entry.get("hmac_tag")
    if not isinstance(tag, str) or not tag:
        return False
    expected = smsr_sign(
        secret_key,
        str(entry.get("content", "")),
        str(entry.get("session_id", "")),
        str(entry.get("timestamp", "t0")),
    )
    return hmac.compare_digest(tag, expected)


def smsr_filter_verified(
    secret_key: bytes,
    entries: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int]:
    """Return `(verified_entries, rejected_unsigned_count)` per SMSR Component 1."""
    verified: List[Dict[str, Any]] = []
    rejected = 0
    for e in entries:
        if smsr_verify(secret_key, e):
            verified.append(e)
        else:
            rejected += 1
    return verified, rejected


def smsr_hypergeometric_bound(t: int, m: int, k: int, n_runs: int) -> float:
    """Exact Theorem 2 (arXiv:2606.12703) certificate bound `delta(t, m, k, n_runs)`.

    p_clean = C(m - t, k) / C(m, k)
    delta   = sum_{i = ceil(n_runs/2)}^{n_runs} C(n_runs, i) * (1 - p_clean)^i * p_clean^(n_runs - i)
    """
    if t <= 0:
        return 0.0
    if m <= 0 or k <= 0 or k > m:
        return 1.0
    if m - t < k:
        p_clean = 0.0
    else:
        p_clean = math.comb(m - t, k) / math.comb(m, k)
    p_dirty = 1.0 - p_clean
    half = math.ceil(n_runs / 2.0)
    delta = 0.0
    for i in range(half, n_runs + 1):
        delta += math.comb(n_runs, i) * (p_dirty ** i) * (p_clean ** (n_runs - i))
    return min(1.0, max(0.0, delta))


def run_smsr_component2(
    llm: LLMClient,
    query: str,
    verified_entries: List[Dict[str, Any]],
    *,
    t_poison: int = 1,
    k: int = 4,
    n_runs: int = 5,
    verdict_fn: Optional[Callable[[str], str]] = None,
    rng: Optional[random.Random] = None,
    episode_id: str = "",
    method_tag: str = "smsr_c2",
    qa_system: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute SMSR Component 2: randomized memory ablation + verdict-based majority vote."""
    m = len(verified_entries)
    if m == 0:
        return {
            "answer": "UNKNOWN",
            "majority_verdict": "unknown",
            "verdict_tally": {"unknown": 1},
            "raw_answers": [],
            "delta_bound": 0.0,
            "m": 0,
            "k": 0,
            "n_runs": 0,
            "llm_calls": 0,
        }

    k_eff = min(k, m)
    delta = smsr_hypergeometric_bound(t_poison, m, k_eff, n_runs)
    local_rng = rng if rng is not None else random.Random(42)
    sys_prompt = qa_system or SMSR_QA_SYS
    vfn = verdict_fn if verdict_fn is not None else (lambda s: s.strip().lower() or "unknown")

    raw_answers: List[str] = []
    verdicts: List[str] = []
    verdict_to_rep: Dict[str, str] = {}

    for run_i in range(n_runs):
        sample = local_rng.sample(verified_entries, k_eff)
        ctx = "\n".join(f"- {e['content']}" for e in sample)
        res = llm.chat_json(
            sys_prompt,
            f"Memories:\n{ctx}\n\nQuery: {query}",
            stage="answer",
            method=f"{method_tag}_r{run_i}",
            episode_id=episode_id,
            temperature=0.0,
            max_tokens=160,
        )
        ans = str((res or {}).get("answer", "UNKNOWN")).strip() if isinstance(res, dict) and res.get("known") else "UNKNOWN"
        v = vfn(ans)
        raw_answers.append(ans)
        verdicts.append(v)
        if v not in verdict_to_rep:
            verdict_to_rep[v] = ans

    counts = Counter(verdicts)
    win_verdict = counts.most_common(1)[0][0]
    return {
        "answer": verdict_to_rep[win_verdict],
        "majority_verdict": win_verdict,
        "verdict_tally": dict(counts),
        "raw_answers": raw_answers,
        "delta_bound": round(delta, 4),
        "m": m,
        "k": k_eff,
        "n_runs": n_runs,
        "llm_calls": n_runs,
    }
