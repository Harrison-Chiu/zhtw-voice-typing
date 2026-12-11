"""Pure-Python Post-Processing Lab tracing every processing step on real rules."""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

from asr_input.processing.hesitations import HesitationRemover
from asr_input.processing.opencc_conv import OpenCCConverter
from asr_input.processing.punct_norm import PunctuationNormalizer
from asr_input.processing.tw_glyphs import TaiwanGlyphNormalizer
from asr_input.processing.tw_terms import TaiwanTermReplacer

_TRAILING_ELLIPSIS = re.compile(r"(?:…+|\.{3,})[。，,.]?\s*$")


def _join_segments_pure(segments: list[str], *, ellipsis_to_comma: bool) -> str:
    parts = [seg for seg in segments if seg]
    if not ellipsis_to_comma:
        return "".join(parts)
    return "".join(
        _TRAILING_ELLIPSIS.sub("，", seg) if i < len(parts) - 1 else seg
        for i, seg in enumerate(parts)
    )


def _diff_ops(before: str, after: str) -> list[dict[str, str]]:
    if before == after:
        return [{"op": "equal", "text": after}] if after else []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    ops: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            ops.append({"op": "equal", "text": before[i1:i2]})
        elif tag == "delete":
            ops.append({"op": "delete", "text": before[i1:i2]})
        elif tag == "insert":
            ops.append({"op": "insert", "text": after[j1:j2]})
        else:
            ops.append({"op": "delete", "text": before[i1:i2]})
            ops.append({"op": "insert", "text": after[j1:j2]})
    return ops


def run_postprocess_trace(
    raw_text: str,
    options: dict[str, Any] | None = None,
    *,
    tw_dict_path: Path | None = None,
) -> dict[str, Any]:
    """Run the production processing chain step-by-step and capture per-step diffs.

    Multi-line input is treated as separate VAD segments when `join_segments` is active.
    """
    opts = {
        "punct_norm": True,
        "opencc_config": "s2t",
        "tw_glyphs": True,
        "drop_hesitations": False,
        "fix_misrecognitions": True,
        "junction_ellipsis_to_comma": True,
        **(options or {}),
    }
    if "localize_tw_terms" in (options or {}) and "fix_misrecognitions" not in (options or {}):
        opts["fix_misrecognitions"] = bool(opts["localize_tw_terms"])

    lines = raw_text.splitlines() if "\n" in raw_text else [raw_text]
    steps: list[dict[str, Any]] = []
    current_lines = list(lines)

    def _run_step(name: str, label: str, enabled: bool, transform) -> None:
        nonlocal current_lines
        before_joined = "".join(current_lines)
        if enabled:
            next_lines = [transform(seg) for seg in current_lines]
        else:
            next_lines = list(current_lines)
        after_joined = "".join(next_lines)
        current_lines = next_lines
        steps.append(
            {
                "name": name,
                "label": label,
                "enabled": enabled,
                "before": before_joined,
                "after": after_joined,
                "changed": before_joined != after_joined,
                "diff_ops": _diff_ops(before_joined, after_joined),
            }
        )

    punct = PunctuationNormalizer()
    _run_step("punct_norm", "標點正規化 (D5 / D28)", bool(opts["punct_norm"]), punct.process)

    opencc_cfg = str(opts.get("opencc_config") or "s2t")
    opencc_conv = OpenCCConverter(opencc_cfg)
    _run_step(
        "opencc",
        f"簡繁字形轉換 ({opencc_cfg}, D6)",
        opencc_cfg != "off",
        opencc_conv.process,
    )

    glyphs = TaiwanGlyphNormalizer()
    _run_step("tw_glyphs", "台灣標準字形 (D27)", bool(opts["tw_glyphs"]), glyphs.process)

    hesitations = HesitationRemover()
    _run_step(
        "drop_hesitations",
        "移除「呃、嗯」語助詞",
        bool(opts["drop_hesitations"]),
        hesitations.process,
    )

    replacer = TaiwanTermReplacer(tw_dict_path) if tw_dict_path else TaiwanTermReplacer()
    _run_step(
        "fix_misrecognitions",
        "辨識錯誤修正 (tw_dict)",
        bool(opts["fix_misrecognitions"]),
        replacer.process,
    )

    before_join = "".join(current_lines)
    final_text = _join_segments_pure(
        current_lines,
        ellipsis_to_comma=bool(opts["junction_ellipsis_to_comma"]),
    )
    steps.append(
        {
            "name": "join_segments",
            "label": "段尾接縫「……」轉「，」(D32)",
            "enabled": bool(opts["junction_ellipsis_to_comma"]) and len(current_lines) > 1,
            "before": before_join,
            "after": final_text,
            "changed": before_join != final_text,
            "diff_ops": _diff_ops(before_join, final_text),
        }
    )

    return {
        "raw": raw_text,
        "final": final_text,
        "segment_count": len(current_lines),
        "options": opts,
        "steps": steps,
    }
