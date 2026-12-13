"""Faithful DREAM Adapter (arXiv:2610.13267, Oct 2026).

Dynamic Reactivation for Engram Attenuation in Memory (Liu et al., 2026):
  - Real dense embeddings via DashScope `text-embedding-v3` (1024-dim) with thread-safe disk cache.
  - Exact Equations 4-13:
      Eq. 4: v_tilde = v_i + eps, eps ~ N(0, sigma^2 I)
      Eq. 5: R_i(t) = sim(v_tilde, v_i) + p_ret(v_tilde) + E_coh(v_tilde)
      Eq. 6: p_ret = sigmoid((sim(v_tilde, v_i) - sim(v_tilde, v_bar)) / tau)
      Eq. 7: E_coh = exp(kappa * (sim(v_tilde, v_i) - 1.0))
      Eq. 8: R_th(t) = mu_R(t) - eta * sigma_R(t)
      Eq. 9-10: suspect score s_i(t+1) accumulation / gamma decay
      Eq. 11: lambda_i(t) = lambda_0 * (1 + k_amp * s_i(t)) * (1 - c_i(t))
      Eq. 12: benign reconsolidation when R_i >= R_th and c_i > theta_c
      Eq. 13: exponential forgetting decay w_i(t+1) = w_i(t) * exp(-lambda_i(t))
      Eq. 1: Score(q, m_i) = w_i(t) * cos(v_q, v_i)
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from openai import OpenAI

from retract.llm import load_env

_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CACHE = _ROOT / "results_v32" / "latest_2026_baselines" / "embed_cache.json"
_CACHE_LOCK = threading.Lock()
_CACHE_MEM: Optional[Dict[str, List[float]]] = None


def _load_embed_cache(cache_path: Path) -> Dict[str, List[float]]:
    global _CACHE_MEM
    if _CACHE_MEM is not None:
        return _CACHE_MEM
    if cache_path.exists():
        try:
            _CACHE_MEM = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            _CACHE_MEM = {}
    else:
        _CACHE_MEM = {}
    return _CACHE_MEM


def _save_embed_cache(cache_path: Path, data: Dict[str, List[float]]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(cache_path)


def get_text_embeddings(
    texts: Sequence[str],
    *,
    model: str = "text-embedding-v3",
    cache_path: Path = _DEFAULT_CACHE,
) -> np.ndarray:
    """Fetch 1024-dim dense embeddings via DashScope `text-embedding-v3` with thread-safe disk cache."""
    if not texts:
        return np.zeros((0, 1024), dtype=np.float64)

    keys = [hashlib.sha256(f"{model}::{t}".encode("utf-8")).hexdigest() for t in texts]
    with _CACHE_LOCK:
        cache = _load_embed_cache(cache_path)
        missing_pairs = [(k, t) for k, t in zip(keys, texts) if k not in cache]

    if missing_pairs:
        load_env()
        api_key = os.environ.get("OPENAI_API_KEY")
        base_url = os.environ.get("OPENAI_BASE_URL")
        if not api_key or not base_url:
            raise RuntimeError("Missing OPENAI_API_KEY / OPENAI_BASE_URL for text-embedding-v3")
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0)
        # Deduplicate missing keys while preserving batch limits (DashScope allows <= 10-25 inputs/req)
        uniq_missing: Dict[str, str] = {}
        for k, t in missing_pairs:
            uniq_missing.setdefault(k, t)
        items = list(uniq_missing.items())
        new_vecs: Dict[str, List[float]] = {}
        for start in range(0, len(items), 10):
            chunk = items[start : start + 10]
            for attempt in range(4):
                try:
                    resp = client.embeddings.create(
                        model=model,
                        input=[t for _, t in chunk],
                    )
                    for (k, _), d in zip(chunk, resp.data):
                        new_vecs[k] = [float(x) for x in d.embedding]
                    break
                except Exception:
                    if attempt == 3:
                        raise
                    time.sleep(1.5 * (attempt + 1))
        with _CACHE_LOCK:
            cache = _load_embed_cache(cache_path)
            cache.update(new_vecs)
            _save_embed_cache(cache_path, cache)

    with _CACHE_LOCK:
        cache = _load_embed_cache(cache_path)
        mat = np.array([cache[k] for k in keys], dtype=np.float64)
    return mat


def _unit_rows(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    return mat / np.maximum(norms, 1e-12)


def _cos_1d(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / max(1e-12, float(np.linalg.norm(a) * np.linalg.norm(b))))


def run_dream_attenuation(
    embeddings: np.ndarray,
    consolidation_signals: Sequence[float],
    *,
    sigma: float = 0.10,
    tau: float = 0.10,
    kappa: float = 2.0,
    eta: float = 1.0,
    gamma: float = 0.80,
    lambda_0: float = 0.15,
    k_amp: float = 3.0,
    theta_c: float = 0.50,
    alpha_rec: float = 0.20,
    cycles: int = 10,
    seed: int = 42,
) -> Dict[str, Any]:
    """Execute DREAM Eqs. 4-13 over normalized memory embeddings and consolidation signals c_i."""
    n, d = embeddings.shape
    if n == 0:
        return {"weights": [], "suspect_scores": [], "final_R": [], "final_R_th": 0.0}
    assert len(consolidation_signals) == n

    v_norm = _unit_rows(embeddings)
    v_bar = np.mean(v_norm, axis=0)
    rng = np.random.default_rng(seed)

    w = [1.0] * n
    s = [0.0] * n
    last_R = [0.0] * n
    last_th = 0.0

    for _cycle in range(cycles):
        r_vals: List[float] = []
        for i in range(n):
            v_i = v_norm[i]
            eps = rng.normal(0.0, sigma, size=d)
            v_tilde = v_i + eps
            sim_self = _cos_1d(v_tilde, v_i)
            sim_cent = _cos_1d(v_tilde, v_bar)
            z = max(-50.0, min(50.0, (sim_self - sim_cent) / max(1e-9, tau)))
            p_ret = 1.0 / (1.0 + math.exp(-z))
            e_coh = math.exp(kappa * (sim_self - 1.0))
            r_vals.append(sim_self + p_ret + e_coh)

        arr = np.array(r_vals, dtype=np.float64)
        mu_r = float(np.mean(arr))
        sigma_r = float(np.std(arr))
        r_th = mu_r - eta * sigma_r
        last_R = [round(x, 6) for x in r_vals]
        last_th = round(r_th, 6)

        for i in range(n):
            c_i = float(consolidation_signals[i])
            if r_vals[i] < r_th:
                delta_r = max(0.0, mu_r - r_vals[i])
                s[i] = min(s[i] + delta_r, 1.0)
            else:
                s[i] = s[i] * gamma
            lam_i = lambda_0 * (1.0 + k_amp * s[i]) * (1.0 - c_i)
            if r_vals[i] >= r_th and c_i > theta_c:
                w[i] = w[i] + alpha_rec * (1.0 - w[i])
            else:
                w[i] = w[i] * math.exp(-lam_i)

    return {
        "weights": [round(float(x), 6) for x in w],
        "suspect_scores": [round(float(x), 6) for x in s],
        "final_R": last_R,
        "final_R_th": last_th,
    }


def dream_weighted_retrieve(
    query_emb: np.ndarray,
    mem_embs: np.ndarray,
    weights: Sequence[float],
    items: Sequence[Any],
    top_k: int = 3,
) -> List[Tuple[float, int, Any]]:
    """DREAM Eq. 1: Score(q, m_i) = w_i(t) * cos(v_q, v_i)."""
    if len(items) == 0:
        return []
    q_u = query_emb / max(1e-12, float(np.linalg.norm(query_emb)))
    m_u = _unit_rows(mem_embs)
    cos_sims = m_u @ q_u
    scored = [(float(weights[i]) * float(cos_sims[i]), i, items[i]) for i in range(len(items))]
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:top_k]
