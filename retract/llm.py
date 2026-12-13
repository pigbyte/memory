"""LLM client and full-accounting Ledger (calls, tokens, latency, storage bytes)."""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from openai import OpenAI


def load_env(env_path: Optional[str] = None) -> None:
    path = Path(env_path) if env_path else Path(__file__).resolve().parent.parent / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


@dataclass
class CallRecord:
    stage: str  # "write" | "plan" | "infer" | "dr" | "adjudicate" | "probe"
    method: str  # "shared" | "B0" | "B1" | "DR" | "B2" | "V1" | "B5" | "U1" | "U2"
    episode_id: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_s: float
    ok: bool = True


@dataclass
class Ledger:
    records: List[CallRecord] = field(default_factory=list)

    def add(self, rec: CallRecord) -> None:
        self.records.append(rec)

    def summarize(self, method: Optional[str] = None) -> Dict[str, Any]:
        recs = [r for r in self.records if method is None or r.method == method]
        by_stage: Dict[str, Dict[str, Any]] = {}
        for r in recs:
            s = by_stage.setdefault(
                r.stage, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "latency_s": 0.0}
            )
            s["calls"] += 1
            s["prompt_tokens"] += r.prompt_tokens
            s["completion_tokens"] += r.completion_tokens
            s["total_tokens"] += r.total_tokens
            s["latency_s"] += r.latency_s
        return {
            "total_calls": len(recs),
            "prompt_tokens": sum(r.prompt_tokens for r in recs),
            "completion_tokens": sum(r.completion_tokens for r in recs),
            "total_tokens": sum(r.total_tokens for r in recs),
            "total_latency_s": round(sum(r.latency_s for r in recs), 3),
            "by_stage": by_stage,
        }


def extract_json(text: str) -> Any:
    """Robustly parse JSON from an LLM response (handles code fences or stray text)."""
    if not text:
        raise ValueError("Empty LLM response")
    cleaned = text.strip()
    # Strip markdown fences
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if m:
        cleaned = m.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try finding outermost {...} or [...]
        for open_c, close_c in [("{", "}"), ("[", "]")]:
            start = cleaned.find(open_c)
            end = cleaned.rfind(close_c)
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(cleaned[start : end + 1])
                except json.JSONDecodeError:
                    pass
        raise


class LLMClient:
    def __init__(
        self,
        model: str = "qwen3.7-flash",
        ledger: Optional[Ledger] = None,
        timeout: float = 180.0,
        max_retries: int = 3,
    ) -> None:
        load_env()
        api_key = os.environ.get("OPENAI_API_KEY")
        base_url = os.environ.get("OPENAI_BASE_URL")
        if not api_key or not base_url:
            raise RuntimeError("Missing OPENAI_API_KEY or OPENAI_BASE_URL in environment or .env")
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
        self.model = model
        self.ledger = ledger if ledger is not None else Ledger()
        self.max_retries = max_retries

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
        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries):
            t0 = time.perf_counter()
            try:
                stream = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=True,
                    stream_options={"include_usage": True},
                    extra_body={"enable_thinking": False},
                )
                chunks: List[str] = []
                pt = ct = tt = 0
                for event in stream:
                    if getattr(event, "usage", None):
                        u = event.usage
                        pt = int(getattr(u, "prompt_tokens", 0) or 0)
                        ct = int(getattr(u, "completion_tokens", 0) or 0)
                        tt = int(getattr(u, "total_tokens", pt + ct) or (pt + ct))
                    if getattr(event, "choices", None):
                        delta = event.choices[0].delta
                        if delta and getattr(delta, "content", None):
                            chunks.append(delta.content)
                dt = time.perf_counter() - t0
                content = "".join(chunks)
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
                dt = time.perf_counter() - t0
                last_err = e
                print(
                    f"[LLM retry {attempt+1}/{self.max_retries}] ep={episode_id} stage={stage} method={method} dt={dt:.1f}s err={type(e).__name__}: {str(e)[:120]}",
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
                time.sleep(min(2.0 * (attempt + 1), 6.0))
        raise RuntimeError(f"LLM chat_json failed after {self.max_retries} attempts: {last_err}")
