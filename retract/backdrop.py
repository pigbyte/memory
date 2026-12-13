"""Loader for real LoCoMo conversation chunks used as realistic background noise in P-nat."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import List


class LoCoMoBackdrop:
    def __init__(self, path: str | Path = "data/locomo10.json") -> None:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"LoCoMo file not found at {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        self.chunks: List[str] = []
        for conv_obj in data:
            conv = conv_obj.get("conversation", {})
            # Iterate sessions in order
            sess_idx = 1
            while f"session_{sess_idx}" in conv:
                turns = conv[f"session_{sess_idx}"]
                # Group 3 consecutive turns into one realistic dialogue snippet
                for i in range(0, len(turns) - 2, 3):
                    block = turns[i : i + 3]
                    lines = [f"{t.get('speaker', 'User')}: {t.get('text', '').strip()}" for t in block]
                    snippet = "\n".join(lines)
                    if len(snippet) >= 60:
                        self.chunks.append(snippet)
                sess_idx += 1
        if not self.chunks:
            raise RuntimeError("No dialogue chunks extracted from LoCoMo")

    def sample(self, k: int, rng: random.Random) -> List[str]:
        if k <= len(self.chunks):
            return rng.sample(self.chunks, k)
        return [rng.choice(self.chunks) for _ in range(k)]
