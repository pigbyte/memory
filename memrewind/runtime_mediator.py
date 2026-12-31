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
      * `L0LookupResult.verified(deps)` when an intact, version-bound receipt with
        complete input coverage covers the full parameter->tool->write path;
      * `L0LookupResult.missing()` when the write came from unmediated free-form
        text, the receipt is missing, the cand_id was re-bound (conflict), the
        payload no longer matches, or the receipt's input coverage is partial
        (triggering HOLD). Missing provenance is never read as "no dependency".
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Literal, Optional, Set, Tuple

from memrewind.uncertainty import (
    L0LookupResult,
    ProvenanceInterval,
    UncertainCandidate,
)


def _sha256_hex(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


InputCoverage = Literal["complete", "partial"]


@dataclass(frozen=True)
class TaggedValue:
    """A runtime value paired with its deterministic field-level provenance tags.

    `coverage` records whether every input that produced the value was tagged:
    "complete" when all inputs carried provenance tags, "partial" when the
    producer consumed an untagged or undeclared input and the tags are therefore
    an under-approximation of the true dataflow.
    """

    value: Any
    source_tags: FrozenSet[str]
    origin_kind: str = "message"  # "message" | "tool_return" | "derived_expr" | "free_text"
    coverage: InputCoverage = "complete"


@dataclass(frozen=True)
class RuntimeL0Receipt:
    """Version-bound L0 execution receipt persisted by the runtime mediator.

    A receipt with coverage="partial" keeps the (cand_id, entity, attr, value_hash)
    binding for audit, but its `verified_deps` is empty and MUST NOT be trusted:
    the store answers MISSING for it so the slot resolves to HOLD.
    """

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
    coverage: InputCoverage = "complete"

    def to_dict(self) -> Dict[str, Any]:
        d = {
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
        if self.coverage != "complete":
            d["coverage"] = self.coverage  # keeps the serialized bytes of complete receipts unchanged
        return d

    def serialized_bytes(self) -> int:
        return len(json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8"))


class RuntimeReceiptStore:
    """Append-only receipt store indexed by candidate ID with integrity & version binding.

    Fail-closed rules:
      - a receipt is an immutable version binding of (cand_id, entity, attr, value_hash) to
        ONE tool call and ONE verified dependency set. Re-putting the identical receipt is an
        idempotent retry; any other receipt for the same cand_id (different payload binding,
        or the same payload bound to a different call / return source / dependency set) turns
        the cand_id into a conflict tombstone and every later lookup for it answers MISSING;
      - a receipt whose input coverage is "partial" answers MISSING;
      - a slot/payload mismatch answers MISSING.
    Missing provenance is never interpreted as an empty dependency set.
    """

    def __init__(self) -> None:
        self._receipts: Dict[str, RuntimeL0Receipt] = {}
        self.conflicts: Dict[str, Tuple[RuntimeL0Receipt, RuntimeL0Receipt]] = {}
        self.lookup_count: int = 0

    @staticmethod
    def _binding(rec: RuntimeL0Receipt) -> Tuple[str, str, str]:
        return (rec.entity, rec.attr, rec.value_hash)

    def put(self, receipt: RuntimeL0Receipt) -> bool:
        """Persist a receipt. Returns False when the write was refused as a conflict."""
        if receipt.cand_id in self.conflicts:
            return False
        existing = self._receipts.get(receipt.cand_id)
        if existing is not None and existing != receipt:
            self.conflicts[receipt.cand_id] = (existing, receipt)
            return False
        self._receipts[receipt.cand_id] = receipt
        return True

    def drop(self, cand_id: str) -> None:
        self._receipts.pop(cand_id, None)

    def get(self, cand_id: str) -> Optional[RuntimeL0Receipt]:
        return self._receipts.get(cand_id)

    def lookup(self, cand: UncertainCandidate) -> L0LookupResult:
        """Verify receipt existence, conflict state, coverage, slot binding and payload hash."""
        self.lookup_count += 1
        rec = self._receipts.get(cand.cand_id)
        if rec is None or cand.cand_id in self.conflicts:
            return L0LookupResult.missing()
        if rec.coverage != "complete":
            return L0LookupResult.missing()
        expected_hash = _sha256_hex(cand.value)
        if self._binding(rec) != (cand.entity, cand.attr, expected_hash):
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
        # Call ledger: tool_call_id -> (returned TaggedValue, propagated param sources).
        # A write may only be certified against the call it actually came from.
        self._calls: Dict[str, Tuple[TaggedValue, FrozenSet[str]]] = {}
        self.uncertified_writes: int = 0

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
        input_coverage: InputCoverage = "complete",
    ) -> Tuple[TaggedValue, str, FrozenSet[str]]:
        """Execute a structured tool call while propagating parameter taint automatically.

        Every parameter must be a `TaggedValue` with a non-empty tag set and complete input
        coverage. The result's coverage is "partial" (monotone propagation) when any parameter
        arrives untagged / with empty tags / with coverage="partial", or when the handler
        declares `input_coverage="partial"` (it consumed inputs the mediator cannot see).
        A partial result's tags under-approximate the dataflow, so no verified receipt may be
        issued for a write of that value — and the gap survives any number of downstream tool
        calls. The call is recorded in the ledger under its `tool_call_id`.

        Returns `(tagged_result, tool_call_id, propagated_param_sources)`.
        """
        self._tool_seq += 1
        call_id = f"tc_{self._tool_seq}"
        ret_src = tool_source_id or f"tool:{tool_name}:{call_id}"

        # Collect all provenance tags carried by tool call parameters
        param_tags: Set[str] = set()
        raw_params: Dict[str, Any] = {}
        gaps: List[str] = []
        for k, tv in params.items():
            if isinstance(tv, TaggedValue):
                raw_params[k] = tv.value
                if tv.source_tags:
                    param_tags.update(tv.source_tags)
                else:
                    gaps.append(k)
                if tv.coverage != "complete":
                    gaps.append(k)
            else:
                raw_params[k] = tv
                gaps.append(k)
        coverage: InputCoverage = "partial" if (gaps or input_coverage != "complete") else "complete"

        raw_out = handler(**raw_params)
        # Deterministic taint propagation: tool output depends on the tool return source
        # PLUS any source tags carried into its call parameters.
        out_tags = frozenset({ret_src} | param_tags)
        self.active_context_sources.add(ret_src)
        result = TaggedValue(value=raw_out, source_tags=out_tags, origin_kind="tool_return", coverage=coverage)
        self._calls[call_id] = (result, frozenset(param_tags))
        return result, call_id, frozenset(param_tags)

    def derive_expression(self, value: Any, inputs: List[TaggedValue]) -> TaggedValue:
        """Track deterministic local computation (e.g., applying a factor to a tainted field)."""
        tags: Set[str] = set()
        coverage: InputCoverage = "complete"
        for inp in inputs:
            tags.update(inp.source_tags)
            if not isinstance(inp, TaggedValue) or inp.coverage != "complete":
                coverage = "partial"
        return TaggedValue(
            value=value,
            source_tags=frozenset(tags),
            origin_kind="derived_expr",
            coverage=coverage,
        )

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
        - A write is CERTIFIED only when all of the following hold: `origin_kind == "tool_return"`,
          `tool_call_id` is present in this mediator's call ledger, the written value equals the
          value that call returned, the call's input coverage is complete, and `param_sources`
          (if supplied) equals the sources the mediator recorded for that call. If `param_sources`
          is omitted it is reconstructed from the ledger. The receipt then binds
          `verified_deps = {write_source_id} | param_sources` to this one call.
        - Any gap — unknown or foreign `tool_call_id`, a value that is not the call's return,
          partial input coverage, or `param_sources` disagreeing with the ledger — persists an
          UNKNOWN receipt (coverage="partial", empty verified_deps). The store answers MISSING
          for it, so the slot resolves to HOLD instead of trusting an under-approximated set.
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
            recorded = self._calls.get(tool_call_id)
            certifiable = False
            p_srcs = frozenset(param_sources) if param_sources is not None else frozenset()
            if recorded is not None:
                rec_val, rec_params = recorded
                if rec_val == tagged_val and tagged_val.coverage == "complete":
                    if param_sources is None or frozenset(param_sources) == rec_params:
                        p_srcs = rec_params
                        certifiable = True
            if certifiable:
                verified_deps = frozenset({write_source_id} | set(p_srcs))
                # Invariant check: verified_deps must always fall within [must, may]
                assert must <= verified_deps <= may, (
                    f"Receipt invariant violated: {must} <= {verified_deps} <= {may}"
                )
                coverage: InputCoverage = "complete"
            else:
                # Unknown call, foreign value, partial input coverage, or disagreeing sources:
                # bind the version, but certify nothing.
                verified_deps = frozenset()
                coverage = "partial"
                self.uncertified_writes += 1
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
                coverage=coverage,
            )
            self.receipt_store.put(rec)

        return cand
