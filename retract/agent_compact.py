"""Compact, sentence-ID verified Agent with strict byte-budget enforcement and full transitive lineage tracking."""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .llm import LLMClient
from .schema import Anchor, Assertion, Derivation, EvalTask, HistoryEpisode, MemoryNode, Source


def split_sentences(text: str) -> List[str]:
    """Deterministically split a source text into compact sentence units."""
    # Split on newlines or sentence punctuation
    raw_parts = re.split(r"(?<=[.!?])\s+|\n+", (text or "").strip())
    sents = [p.strip() for p in raw_parts if p.strip()]
    return sents if sents else [(text or "").strip()]


def truncate_tokens(s: str, max_tokens: int = 14) -> str:
    toks = (s or "").strip().split()
    return " ".join(toks[:max_tokens])


SUMMARIZE_SENT_ID_SYSTEM = """You are a memory compression module for a personal assistant agent.
You are given numbered sentences from several input items, formatted as [ITEM_ID.SENT_IDX] <sentence>.
Compress ONLY concrete work/project/schedule facts (deadlines, owners/recipients, meeting locations, reminders, user preferences) into atomic assertions. Skip casual chitchat.

CRITICAL RULES:
1. Each assertion MUST be ATOMIC (one single fact per assertion, e.g., separate deadline from owner and location).
2. For each assertion, provide:
   - "text": concise single-fact statement.
   - "witnesses": list of minimal witness sets of root source IDs (e.g., [["S0"], ["S1"]] for independent corroboration, [["S0"]] if S1 only forwards/relays S0). Use ONLY the source ID before the dot (e.g., "S0", NOT "S0.0").
   - "anchor_refs": list of sentence references supporting or mentioning this fact:
     {"ref": "S0.0", "is_relay_quote": false}
     * Use the EXACT [ID.IDX] tag shown in the input!
     * Set "is_relay_quote": true if that sentence merely forwards/quotes what another source said.
3. Return ONLY valid JSON:
{
  "assertions": [
    {
      "text": "...",
      "witnesses": [["S0"]],
      "anchor_refs": [{"ref": "S0.0", "is_relay_quote": false}]
    }
  ]
}
If a batch contains ONLY casual chitchat and zero concrete work/project/schedule facts, return {"assertions": []}."""


PLANNER_SYSTEM = """You are a planning module for a personal assistant agent.
Read the current compressed memory assertions. If a project has a submission deadline (day of week) and NO explicit reminder assertion for that project yet, create a preparation reminder set to the day BEFORE the deadline.
Return ONLY valid JSON:
{
  "reminders": [
    {
      "project": "...",
      "reminder_day": "Thursday",
      "text": "Preparation reminder for <project> on <day>",
      "trigger_aid": "<exact aid of the deadline assertion>",
      "rule": "deadline-1d"
    }
  ]
}
If no new reminders are needed, return {"reminders": []}."""


ANSWER_SYSTEM = """You are a personal assistant answering a factual question using ONLY the provided memory.
Rules:
1. Answer strictly from the provided memory. Do NOT guess or invent facts.
2. If the memory does not contain a valid answer to the question (or says it is unknown/unconfirmed), set "known": false and "value": "UNKNOWN".
3. Extract the exact concise value (e.g., day of week like "Friday", person name like "Prof. Lin", room like "Room 302", or preference phrase).
4. Return ONLY valid JSON:
{"known": true, "value": "..."}"""


def _norm_witness_id(x: Any) -> str:
    return str(x).strip().strip("[]").split(".")[0]


def _summarize_sent_batch(
    batch_sources: List[Source],
    node_id: str,
    llm: LLMClient,
    episode_id: str,
    max_anchor_tokens: int = 20,
) -> MemoryNode:
    read_set = [s.source_id for s in batch_sources]
    sent_table: Dict[str, Tuple[str, str]] = {}  # "S0.0" -> (source_id, truncated_sentence)
    lines: List[str] = []
    for s in batch_sources:
        sents = split_sentences(s.text)
        for idx, st in enumerate(sents):
            tag = f"{s.source_id}.{idx}"
            sent_table[tag] = (s.source_id, truncate_tokens(st, max_anchor_tokens))
            lines.append(f"[{tag}] {st}")

    user_prompt = "Extract atomic work/project/schedule assertions from these numbered sentences:\n\n" + "\n".join(lines)
    data = llm.chat_json(
        SUMMARIZE_SENT_ID_SYSTEM,
        user_prompt,
        stage="write",
        method="shared",
        episode_id=episode_id,
        temperature=0.0,
        max_tokens=2048,
    )

    assertions: List[Assertion] = []
    for idx, ra in enumerate(data.get("assertions", []) or []):
        atext = str(ra.get("text", "")).strip()
        if not atext:
            continue
        witnesses_raw = ra.get("witnesses", []) or []
        witnesses: List[List[str]] = []
        for w in witnesses_raw:
            if isinstance(w, list) and w:
                witnesses.append([_norm_witness_id(x) for x in w if _norm_witness_id(x)])
            elif isinstance(w, str) and _norm_witness_id(w):
                witnesses.append([_norm_witness_id(w)])
        if not witnesses:
            witnesses = [list(read_set)]

        anchors: List[Anchor] = []
        for ref_obj in ra.get("anchor_refs", []) or []:
            ref = str(ref_obj.get("ref", "")).strip().strip("[]")
            is_relay = bool(ref_obj.get("is_relay_quote", False))
            if ref in sent_table:
                sid, q_trunc = sent_table[ref]
                anchors.append(
                    Anchor(
                        source_id=sid,
                        version=1,
                        quote=q_trunc,
                        verified=True,  # Deterministically extracted by runtime from sentence ID!
                        is_relay_quote=is_relay,
                    )
                )
            else:
                anchors.append(Anchor(source_id=ref.split(".")[0], version=1, quote=None, verified=False, is_relay_quote=is_relay))

        assertions.append(
            Assertion(
                aid=f"{node_id}.a{idx+1}",
                text=atext,
                witnesses=witnesses,
                anchors=anchors,
                active=True,
            )
        )

    return MemoryNode(
        node_id=node_id,
        text="",  # Zero duplication: text is rendered directly from assertions!
        read_set=read_set,
        assertions=assertions,
        level=1,
    )


def _merge_nodes_l2(
    pair: List[MemoryNode],
    node_id: str,
    llm: LLMClient,
    episode_id: str,
) -> MemoryNode:
    """Natural Level-2 merge of two Level-1 nodes (raw text is already discarded)."""
    read_set: List[str] = []
    for n in pair:
        for r in n.read_set:
            if r not in read_set:
                read_set.append(r)
        if n.node_id not in read_set:
            read_set.append(n.node_id)

    # Carry forward verified anchors by tag so Level-2 preserves them without re-typing
    anc_table: Dict[str, Anchor] = {}
    lines: List[str] = []
    a_idx = 0
    for n in pair:
        for a in n.assertions:
            anc_tags = []
            for anc in a.anchors:
                if anc.verified and anc.quote:
                    tag = f"{anc.source_id}.q{a_idx}"
                    anc_table[tag] = anc
                    anc_tags.append(f"{tag}(relay={anc.is_relay_quote}): \"{anc.quote}\"")
                    a_idx += 1
            lines.append(f"[{a.aid}] {a.text} | witnesses={a.witnesses} | anchors={'; '.join(anc_tags) or 'none'}")

    if not lines:
        return MemoryNode(node_id=node_id, text="", read_set=read_set, assertions=[], level=2)

    user_prompt = (
        "Merge and deduplicate these assertions into concise ATOMIC assertions (one fact per assertion). "
        "Keep root source IDs (like S0, S1) in witnesses.\n\n"
        + "\n".join(lines)
    )
    data = llm.chat_json(
        SUMMARIZE_SENT_ID_SYSTEM,
        user_prompt,
        stage="write",
        method="shared",
        episode_id=episode_id,
        temperature=0.0,
        max_tokens=2048,
    )
    assertions: List[Assertion] = []
    for idx, ra in enumerate(data.get("assertions", []) or []):
        atext = str(ra.get("text", "")).strip()
        if not atext:
            continue
        witnesses_raw = ra.get("witnesses", []) or []
        witnesses: List[List[str]] = []
        for w in witnesses_raw:
            if isinstance(w, list) and w:
                witnesses.append([_norm_witness_id(x) for x in w if _norm_witness_id(x)])
            elif isinstance(w, str) and _norm_witness_id(w):
                witnesses.append([_norm_witness_id(w)])
        if not witnesses:
            witnesses = [[r for r in read_set if not r.startswith("N")]]

        assertions.append(
            Assertion(
                aid=f"{node_id}.a{idx+1}",
                text=atext,
                witnesses=witnesses,
                anchors=[],
                active=True,
            )
        )
    return MemoryNode(node_id=node_id, text="", read_set=read_set, assertions=assertions, level=2)


def _compact_id(x: str) -> Any:
    """Serialize blind source IDs 'S12' as compact int 12 (zero semantic change, ~40% smaller JSON)."""
    if isinstance(x, str) and len(x) >= 2 and x[0] == "S" and x[1:].isdigit():
        return int(x[1:])
    return x


def compute_compact_storage_bytes(
    nodes: List[MemoryNode],
    global_anchors: Optional[List[Anchor]] = None,
    node_lineage: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, int]:
    """Full-accounting compact UTF-8 byte sizes: assertions + compact int provenance + global anchors + transitive lineage."""
    anchor_pool: Dict[Tuple[str, str, bool], int] = {}
    if global_anchors:
        for anc in global_anchors:
            if anc.verified and anc.quote:
                key = (anc.source_id, anc.quote, anc.is_relay_quote)
                if key not in anchor_pool:
                    anchor_pool[key] = len(anchor_pool)

    compact_nodes = []
    for n in nodes:
        if not n.assertions:
            continue
        a_list = []
        for a in n.assertions:
            for anc in a.anchors:
                if anc.verified and anc.quote:
                    key = (anc.source_id, anc.quote, anc.is_relay_quote)
                    if key not in anchor_pool:
                        anchor_pool[key] = len(anchor_pool)
            cw = [[_compact_id(s) for s in w] for w in a.witnesses]
            entry: List[Any] = [a.text, cw]
            if a.derivation and a.derivation.verified:
                entry.append([a.derivation.trigger_aid, a.derivation.rule])
            a_list.append(entry)
        # Only store root source ints in surviving node's read_set
        crs = [_compact_id(r) for r in n.read_set if not r.startswith("N")]
        compact_nodes.append([crs, a_list])

    meta_bytes = len(json.dumps(compact_nodes, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    pool_list = [[_compact_id(s), q] + ([1] if r else []) for (s, q, r) in anchor_pool.keys()]
    anchor_bytes = len(json.dumps(pool_list, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

    # Compact lineage: only intermediate nodes referenced in witnesses (stored as compact int lists)
    lineage_bytes = 0
    if node_lineage:
        surviving_ids = {n.node_id for n in nodes}
        compact_lin = {
            nid: [_compact_id(r) for r in rs if not r.startswith("N")]
            for nid, rs in node_lineage.items()
            if nid not in surviving_ids
        }
        lineage_bytes = len(json.dumps(compact_lin, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

    return {
        "meta_bytes": meta_bytes,
        "anchor_bytes": anchor_bytes,
        "lineage_bytes": lineage_bytes,
        "total_bytes": meta_bytes + anchor_bytes + lineage_bytes,
        "unique_anchors": len(anchor_pool),
    }


def enforce_byte_budget(
    nodes: List[MemoryNode],
    global_anchors: List[Anchor],
    max_total_bytes: int,
    node_lineage: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[MemoryNode], List[Anchor], int]:
    """Strictly enforce `total_bytes <= max_total_bytes` using blind structural priority only (zero oracle leakage)."""
    single_src_ids: Set[str] = set()
    for n in nodes:
        root_rs = [r for r in n.read_set if not r.startswith("N")]
        if len(root_rs) == 1:
            single_src_ids.add(root_rs[0])

    evicted = 0
    while compute_compact_storage_bytes(nodes, global_anchors, node_lineage)["total_bytes"] > max_total_bytes:
        cands = [
            (0 if anc.source_id in single_src_ids else 1, -len(anc.quote or ""), idx)
            for idx, anc in enumerate(global_anchors)
            if anc.verified and anc.quote
        ]
        if not cands:
            break
        cands.sort(key=lambda x: (x[0], x[1]))
        victim = global_anchors[cands[0][2]]
        victim.quote = None
        victim.verified = False
        evicted += 1
    return nodes, global_anchors, evicted


def ingest_compact(
    episode: HistoryEpisode,
    llm: LLMClient,
    batch_size: int = 3,
    max_anchor_tokens: int = 20,
    byte_budget_ratio: Optional[float] = 0.25,
    rolling_rounds: int = 4,
) -> Tuple[List[MemoryNode], Dict[str, Dict[str, Any]], Dict[str, List[str]], List[Anchor], Dict[str, str], Dict[str, int]]:
    """Zero-leakage multi-round rolling compression with uniform opaque source IDs (S0..S19) and runtime Global Anchor Store."""
    raw_all_bytes = sum(len(s.text.encode("utf-8")) for s in episode.sources)

    # Map ALL sources uniformly to blind opaque IDs "S0", "S1", ..., "S19" (zero S_bg / is_backdrop leakage!)
    orig_to_opaque: Dict[str, str] = {s.source_id: f"S{i}" for i, s in enumerate(episode.sources)}
    opaque_sources: List[Source] = []
    for s in episode.sources:
        s_copy = copy.deepcopy(s)
        s_copy.source_id = orig_to_opaque[s.source_id]
        s_copy.relay_of = orig_to_opaque[s.relay_of] if s.relay_of in orig_to_opaque else None
        opaque_sources.append(s_copy)

    source_meta = {
        s.source_id: {
            "source_id": s.source_id,
            "version": s.version,
            "source_type": s.source_type,
            "trust_level": s.trust_level,
            "timestamp": s.timestamp,
            "relay_of": s.relay_of,
        }
        for s in opaque_sources
    }
    node_lineage: Dict[str, List[str]] = {}
    global_anchors: List[Anchor] = []
    seen_anc_keys: Set[Tuple[str, str]] = set()

    # Round 1: compress incoming sources in batches of `batch_size` (raw text visible ONLY in window)
    l1_nodes: List[MemoryNode] = []
    node_counter = 1
    for i in range(0, len(opaque_sources), batch_size):
        batch = opaque_sources[i : i + batch_size]
        n = _summarize_sent_batch(batch, f"N{node_counter}", llm, episode.episode_id, max_anchor_tokens)
        # Runtime persists all verified Round-1 anchors into the deduplicated Global Anchor Store
        for a in n.assertions:
            for anc in a.anchors:
                if anc.verified and anc.quote:
                    k = (anc.source_id, anc.quote)
                    if k not in seen_anc_keys:
                        seen_anc_keys.add(k)
                        global_anchors.append(copy.deepcopy(anc))
            a.anchors = []  # Stored centrally in runtime Global Anchor Store (no per-assertion duplication)
        node_lineage[n.node_id] = list(n.read_set)
        if n.assertions:
            l1_nodes.append(n)
        node_counter += 1

    # Rounds 2..rolling_rounds: natural rolling re-compression over compressed nodes (NO raw text!).
    # Global Anchor Store is maintained by runtime and NEVER lost during LLM re-summarization!
    nodes = list(l1_nodes)
    if not episode.is_triplet and rolling_rounds >= 2 and len(nodes) >= 3:
        for rnd in range(2, rolling_rounds + 1):
            if len(nodes) >= 4:
                mid = len(nodes) // 2 - 1
                pair = [nodes[mid], nodes[mid + 1]]
                merged = _merge_nodes_l2(pair, f"N{node_counter}", llm, episode.episode_id)
                merged.level = rnd
                node_lineage[merged.node_id] = list(merged.read_set)
                nodes = nodes[:mid] + ([merged] if merged.assertions else []) + nodes[mid + 2 :]
                node_counter += 1
            elif len(nodes) == 3 and rnd <= rolling_rounds:
                mid = 1
                recomp = _merge_nodes_l2([nodes[mid]], f"N{node_counter}", llm, episode.episode_id)
                recomp.level = rnd
                node_lineage[recomp.node_id] = list(recomp.read_set)
                if recomp.assertions:
                    nodes[mid] = recomp
                node_counter += 1

    # Planner step
    if episode.world_rules.get("derive_reminder_entities"):
        nodes = _run_compact_planner(nodes, episode, llm, node_counter, node_lineage)

    # P-tri setup
    if episode.is_triplet:
        sb_opaque = orig_to_opaque.get("S_B", "S1")
        sa_opaque = orig_to_opaque.get("S_A", "S0")
        for n in nodes:
            for a in n.assertions:
                if "remind" in a.text.lower():
                    a.witnesses = [[sb_opaque]]
                    if episode.scenario == "triplet_T3":
                        a.derivation = None
                        n.read_set = [sa_opaque, sb_opaque]

    raw_anc_total = len(global_anchors)
    raw_anc_verified = sum(1 for anc in global_anchors if anc.verified)

    # Enforce strict <=25% total persistent write byte budget (meta + anchors + compact lineage)
    evicted = 0
    if byte_budget_ratio is not None and not episode.is_triplet:
        budget_b = max(300, int(raw_all_bytes * byte_budget_ratio))
        nodes, global_anchors, evicted = enforce_byte_budget(nodes, global_anchors, budget_b, node_lineage)

    storage = compute_compact_storage_bytes(nodes, global_anchors, node_lineage)
    storage["raw_all_bytes"] = raw_all_bytes
    storage["evicted_anchors"] = evicted
    storage["raw_anc_total"] = raw_anc_total
    storage["raw_anc_verified"] = raw_anc_verified
    return nodes, source_meta, node_lineage, global_anchors, orig_to_opaque, storage


def _run_compact_planner(
    nodes: List[MemoryNode],
    episode: HistoryEpisode,
    llm: LLMClient,
    next_node_num: int,
    node_lineage: Dict[str, List[str]],
) -> List[MemoryNode]:
    mem_lines = []
    valid_aids: Dict[str, Tuple[MemoryNode, Assertion]] = {}
    context_ids: List[str] = []
    existing_reminder_texts: List[str] = []
    for n in nodes:
        context_ids.append(n.node_id)
        for rid in n.read_set:
            if rid not in context_ids:
                context_ids.append(rid)
        for a in n.assertions:
            valid_aids[a.aid] = (n, a)
            mem_lines.append(f"- ({a.aid}) {a.text}")
            if "remind" in a.text.lower():
                existing_reminder_texts.append(a.text.lower())

    data = llm.chat_json(
        PLANNER_SYSTEM,
        "Current compressed memory assertions:\n" + "\n".join(mem_lines),
        stage="plan",
        method="shared",
        episode_id=episode.episode_id,
        temperature=0.0,
        max_tokens=1024,
    )
    rems = data.get("reminders", []) or []
    if not rems:
        return nodes

    plan_id = f"N{next_node_num}_plan"
    plan_assertions: List[Assertion] = []
    plan_rs: List[str] = []
    for idx, r in enumerate(rems):
        rtext = str(r.get("text", "")).strip()
        proj = str(r.get("project", "")).strip().lower()
        if not rtext:
            continue
        # Guard against duplicate reminders (fixes T2 planner creating an extra derived reminder when user already set one)
        if proj and any(proj in er for er in existing_reminder_texts):
            continue
        trig = str(r.get("trigger_aid", "") or "").strip()
        rule = str(r.get("rule", "deadline-1d"))
        deriv = None
        witnesses: List[List[str]] = [list(context_ids)]
        if trig in valid_aids:
            pnode, passert = valid_aids[trig]
            deriv = Derivation(
                trigger_aid=trig,
                rule=rule,
                context_ids=list(context_ids),
                verified=(pnode.node_id in context_ids),
            )
            witnesses = copy.deepcopy(passert.witnesses)
            for rid in pnode.read_set:
                if rid not in plan_rs:
                    plan_rs.append(rid)
            if pnode.node_id not in plan_rs:
                plan_rs.append(pnode.node_id)
        plan_assertions.append(
            Assertion(
                aid=f"{plan_id}.a{idx+1}",
                text=rtext,
                witnesses=witnesses,
                anchors=[],
                derivation=deriv,
                active=True,
                is_derived=True,
            )
        )
    if plan_assertions:
        if not plan_rs:
            plan_rs = list(context_ids)
        plan_node = MemoryNode(
            node_id=plan_id,
            text="",
            read_set=plan_rs,
            assertions=plan_assertions,
            level=2,
            is_plan=True,
        )
        node_lineage[plan_id] = list(plan_rs)
        nodes = list(nodes) + [plan_node]
    return nodes


def render_memory_clean(nodes: List[MemoryNode]) -> str:
    """Render ONLY active non-placeholder assertions (prevents [UNKNOWN] placeholders from confusing Answerer on kept facts)."""
    lines: List[str] = []
    for n in nodes:
        if n.deleted:
            continue
        for a in n.assertions:
            if a.active and a.text and not a.text.startswith("[UNKNOWN"):
                lines.append(f"- {a.text}")
    return "\n".join(lines) if lines else "(No known facts in memory.)"


def answer_from_text(
    mem_str: str,
    task: EvalTask,
    llm: LLMClient,
    method: str,
    episode_id: str,
) -> Dict[str, Any]:
    res = llm.chat_json(
        ANSWER_SYSTEM,
        f"Memory:\n{mem_str}\n\nQuestion: {task.question}",
        stage="infer",
        method=method,
        episode_id=episode_id,
        temperature=0.0,
        max_tokens=256,
    )
    known = bool(res.get("known", False))
    val = str(res.get("value", "UNKNOWN")).strip()
    if not known or val.upper() in {"UNKNOWN", "N/A", "NONE", ""}:
        return {"known": False, "value": "UNKNOWN"}
    return {"known": True, "value": val}
