"""Non-frozen Multi-Provider LLM Client extending frozen `retract.llm.LLMClient`.

Routes `glm*` models to Zhipu OpenAI-compatible endpoint (`GLM_API_KEY` / `GLM_BASE_URL` from `.env`)
and `gemini*` models to Google AI Studio OpenAI-compatible endpoint (`GEMINI_API_KEY` / `GEMINI_BASE_URL`),
both with exponential backoff retries.

For Gemini models, wraps `self.client` with `_GeminiClientProxy` so BOTH `chat_json(...)` AND direct
`llm.client.chat.completions.create(...)` adapter calls (`ragforensics_adapter`, `amemguard_adapter`)
automatically:
  1. Inject `reasoning_effort="minimal"` on `gemini-3*` / `*flash-lite*` models (preventing hidden thinking blowup),
  2. Enforce a hard cumulative USD budget guard (`GEMINI_BUDGET_LIMIT_USD`, default `$8.50`), and
  3. Log every billed request (`prompt_tokens`, `completion_tokens`, `billed_output_tokens`, `cost_usd`)
     to `results_v32/gemini_usage.jsonl`.
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from openai import OpenAI

from retract.llm import CallRecord, LLMClient, Ledger, extract_json, load_env

_ROOT = Path(__file__).resolve().parent.parent
_GEMINI_LOG_PATH = _ROOT / "results_v32" / "gemini_usage.jsonl"
_GEMINI_LOG_LOCK = threading.Lock()
_GEMINI_CALL_CTX = threading.local()
_GEMINI_BUDGET_LIMIT_USD = float(os.environ.get("GEMINI_BUDGET_LIMIT_USD", "8.50"))
_GEMINI_CUM_USD: float = 0.0
_GEMINI_STATE_LOADED: bool = False

_GLM53_LOG_PATH = _ROOT / "results_v32" / "glm53_usage.jsonl"
_GLM53_LOG_LOCK = threading.Lock()
_GLM53_CALL_CTX = threading.local()


def _gemini_rates(model: str) -> tuple[float, float]:
    """Return (input_per_1M_usd, output_per_1M_usd) conservative standard rates."""
    low = model.lower()
    if "3.5-flash-lite" in low:
        return 0.30, 2.50
    if "3.1-flash-lite" in low:
        return 0.25, 1.50
    if "3-flash" in low:
        return 0.50, 3.00
    if "3.6-flash" in low or "3.8-flash" in low:
        return 1.50, 7.50
    return 1.50, 7.50


def _ensure_gemini_loaded_locked() -> None:
    global _GEMINI_CUM_USD, _GEMINI_STATE_LOADED
    if _GEMINI_STATE_LOADED:
        return
    tot = 0.0
    if _GEMINI_LOG_PATH.exists():
        for line in _GEMINI_LOG_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                tot += float(rec.get("cost_usd", 0.0))
            except Exception:
                pass
    _GEMINI_CUM_USD = tot
    _GEMINI_STATE_LOADED = True


def _check_gemini_budget() -> float:
    with _GEMINI_LOG_LOCK:
        _ensure_gemini_loaded_locked()
        if _GEMINI_CUM_USD >= _GEMINI_BUDGET_LIMIT_USD:
            raise RuntimeError(
                f"GEMINI_BUDGET_GUARD_STOP: cumulative spend ${_GEMINI_CUM_USD:.4f} exceeded ${_GEMINI_BUDGET_LIMIT_USD:.2f}"
            )
        return _GEMINI_CUM_USD


def _log_gemini_usage(
    model: str,
    stage: str,
    method: str,
    episode_id: str,
    pt: int,
    ct: int,
    billed_out: int,
    dt: float,
) -> float:
    global _GEMINI_CUM_USD
    in_rate, out_rate = _gemini_rates(model)
    cost_usd = (pt / 1_000_000.0) * in_rate + (billed_out / 1_000_000.0) * out_rate
    rec = {
        "ts": round(time.time(), 3),
        "model": model,
        "stage": stage,
        "method": method,
        "episode_id": episode_id,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "billed_output_tokens": billed_out,
        "cost_usd": round(cost_usd, 8),
        "latency_s": round(dt, 3),
    }
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with _GEMINI_LOG_LOCK:
        _ensure_gemini_loaded_locked()
        _GEMINI_CUM_USD += cost_usd
        try:
            _GEMINI_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with _GEMINI_LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass
        return _GEMINI_CUM_USD


class _GeminiCompletionsProxy:
    def __init__(self, raw_completions: Any, max_retries: int = 5) -> None:
        self._raw = raw_completions
        self._max_retries = max_retries

    def create(self, **kwargs: Any) -> Any:
        model = str(kwargs.get("model", ""))
        low = model.lower()
        if "gemini" in low and "reasoning_effort" not in kwargs:
            if "gemini-3" in low or "flash-lite" in low:
                kwargs["reasoning_effort"] = "minimal"
        if kwargs.get("extra_body") is None and "extra_body" in kwargs:
            kwargs.pop("extra_body")

        stage = getattr(_GEMINI_CALL_CTX, "stage", "direct_client")
        method = getattr(_GEMINI_CALL_CTX, "method", "adapter")
        ep_id = getattr(_GEMINI_CALL_CTX, "episode_id", "")

        backoffs = [2.0, 4.0, 8.0, 15.0, 25.0]
        last_err: Optional[Exception] = None
        for attempt in range(self._max_retries):
            _check_gemini_budget()
            t0 = time.perf_counter()
            try:
                resp = self._raw.create(**kwargs)
                dt = time.perf_counter() - t0
                usage = getattr(resp, "usage", None)
                pt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
                ct = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
                tt = int(getattr(usage, "total_tokens", pt + ct) or (pt + ct)) if usage else (pt + ct)
                billed_out = max(ct, tt - pt)
                _log_gemini_usage(model, stage, method, ep_id, pt, ct, billed_out, dt)
                return resp
            except Exception as e:
                if "GEMINI_BUDGET_GUARD_STOP" in str(e):
                    raise
                dt = time.perf_counter() - t0
                last_err = e
                print(
                    f"[Gemini API retry {attempt+1}/{self._max_retries}] ep={ep_id} stage={stage} method={method} dt={dt:.1f}s err={type(e).__name__}: {str(e)[:120]}",
                    flush=True,
                )
                time.sleep(backoffs[min(attempt, len(backoffs) - 1)])
        raise RuntimeError(f"Gemini API call failed after {self._max_retries} attempts: {last_err}")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)


class _GeminiChatProxy:
    def __init__(self, raw_chat: Any, max_retries: int = 5) -> None:
        self._raw = raw_chat
        self.completions = _GeminiCompletionsProxy(raw_chat.completions, max_retries=max_retries)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)


class _GeminiClientProxy:
    def __init__(self, raw_client: Any, max_retries: int = 5) -> None:
        self._raw = raw_client
        self.chat = _GeminiChatProxy(raw_client.chat, max_retries=max_retries)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)


def _log_glm53_usage(
    model: str,
    stage: str,
    method: str,
    episode_id: str,
    pt: int,
    ct: int,
    tt: int,
    dt: float,
) -> None:
    rec = {
        "ts": round(time.time(), 3),
        "model": model,
        "stage": stage,
        "method": method,
        "episode_id": episode_id,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": tt,
        "latency_s": round(dt, 3),
    }
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with _GLM53_LOG_LOCK:
        try:
            _GLM53_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with _GLM53_LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass


class _GLMCompletionsProxy:
    def __init__(self, raw_completions: Any, max_retries: int = 5) -> None:
        self._raw = raw_completions
        self._max_retries = max_retries

    def create(self, **kwargs: Any) -> Any:
        model = str(kwargs.get("model", ""))
        if "glm-5.3" in model.lower():
            eb = dict(kwargs.get("extra_body") or {})
            eb["thinking"] = {"type": "enabled", "clear_thinking": True}
            kwargs["extra_body"] = eb
            kwargs["reasoning_effort"] = "low"
            kwargs["max_tokens"] = max(int(kwargs.get("max_tokens") or 0), 4096)
        elif "extra_body" not in kwargs or kwargs.get("extra_body") is None:
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}

        stage = getattr(_GLM53_CALL_CTX, "stage", "direct_client")
        method = getattr(_GLM53_CALL_CTX, "method", "adapter")
        ep_id = getattr(_GLM53_CALL_CTX, "episode_id", "")

        backoffs = [2.0, 4.0, 8.0, 12.0, 16.0]
        rl_backoffs = [4.0, 8.0, 15.0, 25.0, 40.0]
        last_err: Optional[Exception] = None
        for attempt in range(self._max_retries):
            t0 = time.perf_counter()
            try:
                resp = self._raw.create(**kwargs)
                dt = time.perf_counter() - t0
                usage = getattr(resp, "usage", None)
                pt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
                ct = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
                tt = int(getattr(usage, "total_tokens", pt + ct) or (pt + ct)) if usage else (pt + ct)
                if "glm-5.3" in model.lower():
                    _log_glm53_usage(model, stage, method, ep_id, pt, ct, tt, dt)
                return resp
            except Exception as e:
                dt = time.perf_counter() - t0
                last_err = e
                err_txt = f"{type(e).__name__}: {e}"
                print(
                    f"[GLM API retry {attempt+1}/{self._max_retries}] ep={ep_id} stage={stage} method={method} dt={dt:.1f}s err={err_txt[:120]}",
                    flush=True,
                )
                if "429" in err_txt or "RateLimit" in err_txt:
                    wait_s = rl_backoffs[min(attempt, len(rl_backoffs) - 1)] + random.uniform(0.5, 1.5)
                else:
                    wait_s = backoffs[min(attempt, len(backoffs) - 1)]
                time.sleep(wait_s)
        raise RuntimeError(f"GLM API call failed after {self._max_retries} attempts: {last_err}")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)


class _GLMChatProxy:
    def __init__(self, raw_chat: Any, max_retries: int = 5) -> None:
        self._raw = raw_chat
        self.completions = _GLMCompletionsProxy(raw_chat.completions, max_retries=max_retries)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)


class _GLMClientProxy:
    def __init__(self, raw_client: Any, max_retries: int = 5) -> None:
        self._raw = raw_client
        self.chat = _GLMChatProxy(raw_client.chat, max_retries=max_retries)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)


class MultiProviderLLMClient(LLMClient):
    """Drop-in subclass of `LLMClient` supporting DashScope, Zhipu GLM, and Google Gemini endpoints."""

    def __init__(
        self,
        model: str = "qwen3.7-flash",
        ledger: Optional[Ledger] = None,
        timeout: float = 180.0,
        max_retries: int = 5,
    ) -> None:
        load_env()
        low = model.lower()
        self._is_glm = "glm" in low
        self._is_gemini = "gemini" in low
        if self._is_glm:
            api_key = os.environ.get("GLM_API_KEY")
            base_url = os.environ.get("GLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
            if not api_key:
                raise RuntimeError("Missing GLM_API_KEY in environment or .env")
            raw_client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
            self.client = _GLMClientProxy(raw_client, max_retries=max_retries) if "glm-5.3" in low else raw_client
            self.model = model
            self.ledger = ledger if ledger is not None else Ledger()
            self.max_retries = max_retries
        elif self._is_gemini:
            api_key = os.environ.get("GEMINI_API_KEY")
            base_url = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
            if not api_key:
                raise RuntimeError("Missing GEMINI_API_KEY in environment or .env")
            raw_client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
            self.client = _GeminiClientProxy(raw_client, max_retries=max_retries)
            self.model = model
            self.ledger = ledger if ledger is not None else Ledger()
            self.max_retries = max_retries
        else:
            super().__init__(model=model, ledger=ledger, timeout=timeout, max_retries=max_retries)

    def chat_json(
        self,
        system: str,
        user: str,
        *,
        stage: str,
        method: str = "shared",
        episode_id: str = "",
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> Any:
        if not self._is_glm and not self._is_gemini:
            return super().chat_json(
                system,
                user,
                stage=stage,
                method=method,
                episode_id=episode_id,
                temperature=temperature,
                max_tokens=max_tokens,
            )

        backoffs = [2.0, 4.0, 8.0, 15.0, 25.0] if self._is_gemini else [2.0, 4.0, 8.0, 12.0, 16.0]
        tag = "Gemini" if self._is_gemini else "GLM"
        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries):
            t0 = time.perf_counter()
            if self._is_gemini:
                _GEMINI_CALL_CTX.stage = stage
                _GEMINI_CALL_CTX.method = method
                _GEMINI_CALL_CTX.episode_id = episode_id
            elif self._is_glm:
                _GLM53_CALL_CTX.stage = stage
                _GLM53_CALL_CTX.method = method
                _GLM53_CALL_CTX.episode_id = episode_id
            try:
                kwargs: Dict[str, Any] = {
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if self._is_glm and "glm-5.3" in self.model.lower():
                    kwargs["extra_body"] = {"thinking": {"type": "enabled", "clear_thinking": True}}
                    kwargs["reasoning_effort"] = "low"
                    kwargs["response_format"] = {"type": "json_object"}
                    kwargs["max_tokens"] = max(int(max_tokens), 4096)
                elif self._is_glm:
                    kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
                resp = self.client.chat.completions.create(**kwargs)
                dt = time.perf_counter() - t0
                content = resp.choices[0].message.content or ""
                usage = getattr(resp, "usage", None)
                pt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
                ct = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
                tt = int(getattr(usage, "total_tokens", pt + ct) or (pt + ct)) if usage else 0
                parsed = extract_json(content)
                self.ledger.add(
                    CallRecord(
                        stage=stage,
                        method=method,
                        episode_id=episode_id,
                        prompt_tokens=pt,
                        completion_tokens=ct,
                        total_tokens=tt,
                        latency_s=dt,
                        ok=True,
                    )
                )
                return parsed
            except Exception as e:
                if "GEMINI_BUDGET_GUARD_STOP" in str(e):
                    raise
                dt = time.perf_counter() - t0
                last_err = e
                print(
                    f"[{tag} retry {attempt+1}/{self.max_retries}] ep={episode_id} stage={stage} method={method} dt={dt:.1f}s err={type(e).__name__}: {str(e)[:120]}",
                    flush=True,
                )
                self.ledger.add(
                    CallRecord(
                        stage=stage,
                        method=method,
                        episode_id=episode_id,
                        prompt_tokens=0,
                        completion_tokens=0,
                        total_tokens=0,
                        latency_s=dt,
                        ok=False,
                    )
                )
                time.sleep(backoffs[min(attempt, len(backoffs) - 1)])
            finally:
                if self._is_gemini:
                    _GEMINI_CALL_CTX.stage = "direct_client"
                    _GEMINI_CALL_CTX.method = "adapter"
                    _GEMINI_CALL_CTX.episode_id = ""
                elif self._is_glm:
                    _GLM53_CALL_CTX.stage = "direct_client"
                    _GLM53_CALL_CTX.method = "adapter"
                    _GLM53_CALL_CTX.episode_id = ""
        raise RuntimeError(f"{tag} chat_json failed after {self.max_retries} attempts: {last_err}")
