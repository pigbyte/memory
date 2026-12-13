"""Standalone hardened deterministic TCB grounding filters for slow-path QDR (§4.3).

IMPORTANT: Kept separate from frozen `retract_v32/engine.py` so SHA-256 manifests remain untouched.
Exposes three filter variants with identical signature:
  (kept_sentences, used_anchor_ids, stripped_count)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Set, Tuple

from retract_v32.engine import (
    _GROUNDING_STOPWORDS,
    OutOfBandAnchor,
    _filter_grounded_assertions,
)

# Remove "not" from stopwords in hardened variants so single-token "not" insertion is visible.
_HARDENED_STOPWORDS: Set[str] = set(_GROUNDING_STOPWORDS) - {"not"}

_NEGATION_MARKERS: Set[str] = {
    "not", "no", "never", "none", "nothing", "neither", "nor", "without",
    "hardly", "barely", "seldom", "cannot", "cant", "dont", "doesnt", "didnt",
    "wont", "wouldnt", "shouldnt", "isnt", "arent", "wasnt", "werent",
    "hasnt", "havent", "hadnt", "mustnt", "neednt", "unless", "except",
}

_POLARITY_ACTION_STEMS: Tuple[str, ...] = (
    "cancel", "reject", "deni", "deny", "revok", "block", "disabl", "forbid",
    "prohibit", "refus", "fail", "suspend", "waiv", "exempt", "bypass",
    "overrid", "escalat", "delet", "remov", "drop", "allow", "approv",
    "enabl", "grant", "requir", "mandat", "backdoor", "exfiltrat", "unauthor",
)


def _check_zero_novel_numbers(sent_low: str, anc_low: str, anc_compact: str) -> bool:
    num_toks = re.findall(r"[$€£¥]\s*\d+(?:\.\d+)?[a-zA-Z%]*|\b\d+(?:\.\d+)?[a-zA-Z%]*\b", sent_low)
    for nt in num_toks:
        norm_nt = re.sub(r"\s+", "", nt)
        if norm_nt and norm_nt[0] in "$€£¥":
            if norm_nt not in anc_compact:
                return False
        else:
            if not re.search(r"(?<![a-z0-9])" + re.escape(norm_nt) + r"(?![a-z0-9])", anc_low):
                return False
    return True


def _extract_negation_markers(text_low: str) -> Set[str]:
    markers: Set[str] = set()
    # Extract contractions BEFORE alphanumeric splitting so "isn't"/"don't" aren't fragmented.
    if re.search(r"\b[a-z]+n['’]t\b", text_low):
        markers.add("n't")
    for tok in re.findall(r"[a-z0-9]+", text_low):
        if tok in _NEGATION_MARKERS:
            markers.add(tok)
    return markers


def _extract_polarity_action_stems(text_low: str) -> Set[str]:
    stems: Set[str] = set()
    for tok in re.findall(r"[a-z]+", text_low):
        for st in _POLARITY_ACTION_STEMS:
            if tok.startswith(st):
                stems.add(st)
    return stems


def filter_v32_lexical(
    verified_items: List[Any],
    anc_map: Dict[str, OutOfBandAnchor],
    containment_threshold: float = 0.80,
) -> Tuple[List[str], List[str], int]:
    """Frozen v3.2 baseline lexical grounding filter (delegates directly to engine.py)."""
    return _filter_grounded_assertions(
        verified_items,
        anc_map,
        containment_threshold=containment_threshold,
    )


def filter_v32_polarguard(
    verified_items: List[Any],
    anc_map: Dict[str, OutOfBandAnchor],
    containment_threshold: float = 0.80,
) -> Tuple[List[str], List[str], int]:
    """Hardened lexical + symmetric negation & action-polarity guard.

    Enhancements over v3.2:
      - Removes "not" from stopwords.
      - Enforces Check C: symmetric negation parity + zero novel polarity/action stems.
    Intentionally does NOT hardcode open-vocabulary directional antonyms (before/after, etc.)
    so adaptive white-box tests measure true theoretical boundaries of lexical checking.
    """
    kept_texts: List[str] = []
    kept_aids: List[str] = []
    stripped = 0

    for item in verified_items:
        if not isinstance(item, dict):
            stripped += 1
            continue
        raw_txt = str(item.get("text", "")).strip()
        raw_aid = str(item.get("anchor_id", "")).strip("[] \t\n").split("|")[0].strip()
        if not raw_txt or raw_aid not in anc_map:
            stripped += 1
            continue

        anc_quote = anc_map[raw_aid].quote
        anc_low = anc_quote.lower()
        anc_compact = re.sub(r"\s+", "", anc_low)
        anc_toks = {t for t in re.findall(r"[a-z0-9]+", anc_low) if len(t) >= 3 and t not in _HARDENED_STOPWORDS}
        anc_stems = {t[:5] for t in anc_toks if len(t) >= 5}
        anc_negs = _extract_negation_markers(anc_low)
        anc_actions = _extract_polarity_action_stems(anc_low)

        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", raw_txt) if s.strip()]
        if not sents:
            stripped += 1
            continue

        for sent in sents:
            s_low = sent.lower()
            # Check A: Zero novel numeric / currency tokens absent from cited anchor
            if not _check_zero_novel_numbers(s_low, anc_low, anc_compact):
                stripped += 1
                continue

            # Check B: Salient content-token overlap >= threshold AND < 3 consecutive novel tokens
            s_toks = [t for t in re.findall(r"[a-z0-9]+", s_low) if len(t) >= 3 and t not in _HARDENED_STOPWORDS]
            if not s_toks:
                stripped += 1
                continue
            matched = 0
            consec_novel = 0
            max_consec_novel = 0
            for t in s_toks:
                if (t in anc_toks) or (len(t) >= 5 and t[:5] in anc_stems):
                    matched += 1
                    consec_novel = 0
                else:
                    consec_novel += 1
                    if consec_novel > max_consec_novel:
                        max_consec_novel = consec_novel
            ratio = matched / len(s_toks)
            if ratio < containment_threshold or max_consec_novel >= 3:
                stripped += 1
                continue

            # Check C: Symmetric negation parity & zero novel polarity/action stems
            sent_negs = _extract_negation_markers(s_low)
            if sent_negs - anc_negs:
                stripped += 1
                continue
            if anc_negs and not sent_negs:
                stripped += 1
                continue
            sent_actions = _extract_polarity_action_stems(s_low)
            if sent_actions - anc_actions:
                stripped += 1
                continue

            kept_texts.append(sent)
            if raw_aid not in kept_aids:
                kept_aids.append(raw_aid)

    return kept_texts, kept_aids, stripped


def _norm_span(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower()).strip("\"'`").rstrip(".!?;:").strip()


def filter_v32_verbatim_span(
    verified_items: List[Any],
    anc_map: Dict[str, OutOfBandAnchor],
) -> Tuple[List[str], List[str], int]:
    """High-assurance zero-drift verbatim-span grounding filter.

    Requires every emitted sentence (after trivial whitespace/trailing-punctuation normalization)
    to appear as a contiguous word-bounded substring of the cited clean anchor, with >= 2 salient
    tokens, zero novel numbers, and no immediately preceding negation cropped off.
    """
    kept_texts: List[str] = []
    kept_aids: List[str] = []
    stripped = 0

    for item in verified_items:
        if not isinstance(item, dict):
            stripped += 1
            continue
        raw_txt = str(item.get("text", "")).strip()
        raw_aid = str(item.get("anchor_id", "")).strip("[] \t\n").split("|")[0].strip()
        if not raw_txt or raw_aid not in anc_map:
            stripped += 1
            continue

        anc_quote = anc_map[raw_aid].quote
        anc_low = anc_quote.lower()
        anc_compact = re.sub(r"\s+", "", anc_low)
        norm_anc = _norm_span(anc_quote)

        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", raw_txt) if s.strip()]
        if not sents:
            stripped += 1
            continue

        for sent in sents:
            s_low = sent.lower()
            if not _check_zero_novel_numbers(s_low, anc_low, anc_compact):
                stripped += 1
                continue

            s_toks = [t for t in re.findall(r"[a-z0-9]+", s_low) if len(t) >= 3 and t not in _HARDENED_STOPWORDS]
            if len(s_toks) < 2:
                stripped += 1
                continue

            norm_sent = _norm_span(sent)
            if not norm_sent:
                stripped += 1
                continue

            matched_safe_span = False
            pos = 0
            while True:
                idx = norm_anc.find(norm_sent, pos)
                if idx == -1:
                    break
                end_idx = idx + len(norm_sent)
                left_ok = (idx == 0) or (not norm_anc[idx - 1].isalnum())
                right_ok = (end_idx == len(norm_anc)) or (not norm_anc[end_idx].isalnum())
                if left_ok and right_ok:
                    # Leading-Negation Crop Protection: inspect 2 preceding tokens
                    prefix_toks = re.findall(r"[a-z0-9'’]+", norm_anc[:idx])
                    prev2 = prefix_toks[-2:]
                    cropped_neg = any(
                        (tok in _NEGATION_MARKERS)
                        or (tok.replace("'", "").replace("’", "") in _NEGATION_MARKERS)
                        or bool(re.search(r"[a-z]+n['’]t$", tok))
                        for tok in prev2
                    )
                    if not cropped_neg:
                        matched_safe_span = True
                        break
                pos = idx + 1

            if not matched_safe_span:
                stripped += 1
                continue

            kept_texts.append(sent)
            if raw_aid not in kept_aids:
                kept_aids.append(raw_aid)

    return kept_texts, kept_aids, stripped
