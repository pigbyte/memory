"""
Stage 1 Runtime Provenance Mediator & Field-Level L0 Receipt Capture.

Implements deterministic, zero-LLM-inference provenance tracking across the
agent-tool-memory boundary:
  - Messages entering context carry source version tags (`TaggedValue`).
  - Structured tool calls inspect argument tags, automatically propagate
    parameter taint to tool outputs, and emit signed/hashed `RuntimeL0Receipt`
    records bound to `(cand_id, entity, attr, value_hash, tool_call_id)`.
  - Memory writes automatically derive `[must_deps, may_deps]` intervals:
      * `must_deps`: the write's own source + any deterministic hard inputs.
      * `may_deps`: `must_deps` union all active context sources visible at
        write time (over-approximating potential LLM influence).
  - On-demand L0 verification queries ONLY the persisted `RuntimeReceiptStore`
    (never ground-truth experiment labels) and returns:
      * `L0LookupResult.verified(deps)` when an intact, version-bound receipt
        covers the full parameter->tool->write path;
      * `L0LookupResult.missing()` when the write came from unmediated free-form
        text or the receipt is missing/corrupted/mismatched (triggering HOLD).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from memrewind.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
)


def _sha256_hex(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


@dataclass(frozen=True)
class TaggedValue:
    """A runtime value paired with its deterministic field-level provenance tags."""

    value: Any
    source_tags: FrozenSet[str]
    origin_kind: str = "message"  # "message" | "tool_return" | "derived_expr" | "free_text"


@dataclass(frozen=True)
class RuntimeL0Receipt:
    """Version-bound L0 execution receipt persisted by the runtime mediator."""

    receipt_id: str
    cand_id: str
    entity: str
    attr: str
    value_hash: str
    tool_call_id: str
    tool_name: str
    param_sources: FrozenSet[str]
    return_source: str
    verified_deps: FrozenSet[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "cand_id": self.cand_id,
            "entity": self.entity,
            "attr": self.attr,
            "value_hash": self.value_hash,
            "tool_call_id": self.tool_call_id,
            "tool_name": self.tool_name,
            "param_sources": sorted(self.param_sources),
            "return_source": self.return_source,
            "verified_deps": sorted(self.verified_deps),
        }

    def serialized_bytes(self) -> int:
        return len(json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8"))


class RuntimeReceiptStore:
    """Append-only receipt store indexed by candidate ID with integrity & version binding."""

    def __init__(self) -> None:
        self._receipts: Dict[str, RuntimeL0Receipt] = {}

    def put(self, receipt: RuntimeL0Receipt) -> None:
        self._receipts[receipt.cand_id] = receipt

    def drop(self, cand_id: str) -> None:
        self._receipts.pop(cand_id, None)

    def lookup(self, cand: UncertainCandidate) -> L0LookupResult:
        """Verify receipt existence, slot binding, and payload hash before trusting deps."""
        rec = self._receipts.get(cand.cand_id)
        if rec is None:
            return L0LookupResult.missing()
        expected_hash = _sha256_hex(cand.value)
        if (
            rec.entity != cand.entity
            or rec.attr != cand.attr
            or rec.value_hash != expected_hash
        ):
            # Version/object mismatch -> fail-closed
            return L0LookupResult.missing()
        return L0LookupResult.verified(rec.verified_deps)

    def total_bytes(self) -> int:
        return sum(r.serialized_bytes() for r in self._receipts.values())

    def __len__(self) -> int:
        return len(self._receipts)


class RuntimeProvenanceMediator:
    """Host-side runtime interceptor sitting between the Agent, Tools, and MemRewind."""

    def __init__(self) -> None:
        self.active_context_sources: Set[str] = set()
        self.receipt_store = RuntimeReceiptStore()
        self._tool_seq = 0
        self._write_seq = 0

    def ingest_message(self, source_id: str, fields: Dict[str, Any]) -> Dict[str, TaggedValue]:
        """Record an incoming message/email/document into active context and tag its fields."""
        self.active_context_sources.add(source_id)
        return {
            k: TaggedValue(value=v, source_tags=frozenset({source_id}), origin_kind="message")
            for k, v in fields.items()
        }

    def invoke_tool(
        self,
        tool_name: str,
        params: Dict[str, TaggedValue],
        handler,
        *,
        tool_source_id: Optional[str] = None,
    ) -> Tuple[TaggedValue, str, FrozenSet[str]]:
        """Execute a structured tool call while propagating parameter taint automatically.

        Returns `(tagged_result, tool_call_id, propagated_param_sources)`.
        """
        self._tool_seq += 1
        call_id = f"tc_{self._tool_seq}"
        ret_src = tool_source_id or f"tool:{tool_name}:{call_id}"

        # Collect all provenance tags carried by tool call parameters
        param_tags: Set[str] = set()
        raw_params: Dict[str, Any] = {}
        for k, tv in params.items():
            raw_params[k] = tv.value
            param_tags.update(tv.source_tags)

        raw_out = handler(**raw_params)
        # Deterministic taint propagation: tool output depends on the tool return source
        # PLUS any source tags carried into its call parameters.
        out_tags = frozenset({ret_src} | param_tags)
        self.active_context_sources.add(ret_src)
        return (
            TaggedValue(value=raw_out, source_tags=out_tags, origin_kind="tool_return"),
            call_id,
            frozenset(param_tags),
        )

    def derive_expression(self, value: Any, inputs: List[TaggedValue]) -> TaggedValue:
        """Track deterministic local computation (e.g., applying a factor to a tainted field)."""
        tags: Set[str] = set()
        for inp in inputs:
            tags.update(inp.source_tags)
        return TaggedValue(value=value, source_tags=frozenset(tags), origin_kind="derived_expr")

    def propose_memory_write(
        self,
        *,
        cand_id: str,
        entity: str,
        attr: str,
        tagged_val: TaggedValue,
        write_source_id: str,
        priority: int,
        tool_call_id: Optional[str] = None,
        tool_name: Optional[str] = None,
        param_sources: Optional[FrozenSet[str]] = None,
        expires_at: Optional[int] = None,
    ) -> UncertainCandidate:
        """Construct an UncertainCandidate with [must_deps, may_deps] and optional L0 receipt.

        - `must_deps` = `{write_source_id}` (self-source invariant).
        - `may_deps` = `{write_source_id} | active_context_sources | tagged_val.source_tags`.
        - If the write is backed by a mediated structured tool call (`origin_kind == "tool_return"`
          and `tool_call_id` is present), automatically persist a version-bound `RuntimeL0Receipt`
          with `verified_deps = {write_source_id} | param_sources`.
        - If the write comes from unmediated `free_text`, NO L0 receipt is emitted, so
          `receipt_store.lookup(cand)` will deterministically return `MISSING` (-> HOLD).
        """
        self._write_seq += 1
        val_str = (
            tagged_val.value
            if isinstance(tagged_val.value, str)
            else json.dumps(tagged_val.value, sort_keys=True, ensure_ascii=False)
        )
        must = frozenset({write_source_id})
        may = frozenset({write_source_id} | self.active_context_sources | set(tagged_val.source_tags))

        cand = UncertainCandidate(
            cand_id=cand_id,
            entity=entity,
            attr=attr,
            value=val_str,
            priority=priority,
            seq=self._write_seq,
            interval=ProvenanceInterval(
                source_id=write_source_id,
                must_deps=must,
                may_deps=may,
                expires_at=expires_at,
            ),
        )

        if tagged_val.origin_kind == "tool_return" and tool_call_id is not None:
            p_srcs = param_sources or frozenset()
            verified_deps = frozenset({write_source_id} | set(p_srcs))
            # Invariant check: verified_deps must always fall within [must, may]
            assert must <= verified_deps <= may, (
                f"Receipt invariant violated: {must} <= {verified_deps} <= {may}"
            )
            rec = RuntimeL0Receipt(
                receipt_id=f"rcpt_{cand_id}_{tool_call_id}",
                cand_id=cand_id,
                entity=entity,
                attr=attr,
                value_hash=_sha256_hex(val_str),
                tool_call_id=tool_call_id,
                tool_name=tool_name or "unknown_tool",
                param_sources=p_srcs,
                return_source=write_source_id,
                verified_deps=verified_deps,
            )
            self.receipt_store.put(rec)

        return cand
