"""Uncertain spans and their candidates, from the beam's other hypotheses (B9, 2026-12-09).

The engine returns the other finished beams as whole alternative texts; each goes through
the same processing pipeline as the adopted text, and this module diffs them against it.
A span is where some alternative differs in letters (not only spaces or punctuation); its
options are what the alternatives wrote there. Spans are in the processed segment's
character offsets; the overlay re-anchors them in the joined text by their own text.
"""

from __future__ import annotations

import difflib
import re

_WORD = re.compile(r"[\w\u3400-\u9fff]")
_TAIL_PUNCT = "…，。、！？；：,.!?;: "


def _wordy(s: str) -> bool:
    return bool(_WORD.search(s))


def build_candidates(best: str, alternatives: list[str], max_options: int = 3) -> list[dict]:
    """Spans of `best` that alternatives disagree on, each with up to `max_options` options.

    Alternatives come best-first. An insertion is widened to the preceding character so the
    span is never empty; an option of "" means "delete this". Overlapping spans keep the one
    from the higher-ranked alternative.
    """
    spans: list[dict] = []
    for alt in alternatives:
        if not alt or alt == best:
            continue
        sm = difflib.SequenceMatcher(None, best, alt, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op == "equal":
                continue
            a, b = best[i1:i2], alt[j1:j2]
            if not (_wordy(a) or _wordy(b)):
                continue
            if i1 == i2:  # insertion: attach to the previous character
                if i1 == 0:
                    if i2 >= len(best):
                        continue
                    i2, a, b = 1, best[0], b + best[0]
                else:
                    i1, a, b = i1 - 1, best[i1 - 1], best[i1 - 1] + b
            same = next((s for s in spans if s["start"] == i1 and s["end"] == i2), None)
            if same is not None:
                if b not in same["options"] and len(same["options"]) < max_options:
                    same["options"].append(b)
                continue
            if any(s["start"] < i2 and i1 < s["end"] for s in spans):
                continue
            spans.append({"start": i1, "end": i2, "text": a, "options": [b]})
    return sorted(spans, key=lambda s: s["start"])


def locate(text: str, segment_texts: list[str], segment_spans: list[list[dict]]) -> list[dict]:
    """Place per-segment spans in the joined (and possibly edited) `text`.

    Segments are searched in order from where the previous one ended; a span is kept only
    when the characters at its mapped position still equal its own text, so joining rules
    (D32) or the user's edits never put a candidate on the wrong characters.
    """
    out: list[dict] = []
    cursor = 0
    for seg, spans in zip(segment_texts, segment_spans, strict=False):
        if not seg:
            continue
        pos = text.find(seg, cursor)
        if pos < 0:
            # Joining may rewrite the segment's trailing punctuation (D32); match without it.
            core = seg.rstrip(_TAIL_PUNCT)
            pos = text.find(core, cursor) if core else -1
            if pos < 0:
                continue
        for s in spans:
            a, b = pos + s["start"], pos + s["end"]
            if text[a:b] == s["text"]:
                out.append({**s, "start": a, "end": b})
        cursor = pos + max(1, len(seg) - 1)
    return out
