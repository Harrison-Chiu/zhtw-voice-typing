"""Correction extraction, ambiguity risk assessment, and tw_dict.yaml management."""

from __future__ import annotations

import difflib
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

_PUNCT_CHARS = set("，。！？、；：「」『』（）—…,.!?;:()[]\"' ")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@dataclass(frozen=True)
class CorrectionSpan:
    original_text: str
    replacement_text: str
    context_text: str
    kind: str  # "term" | "punctuation"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def extract_correction_spans(
    before: str,
    after: str,
    *,
    context_radius: int = 12,
) -> list[CorrectionSpan]:
    """Extract minimal non-whitespace diff spans between original and edited text."""
    if before == after:
        return []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    spans: list[CorrectionSpan] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        orig = before[i1:i2]
        repl = after[j1:j2]
        if not orig.strip() and not repl.strip():
            continue
        ctx_start = max(0, j1 - context_radius)
        ctx_end = min(len(after), j2 + context_radius)
        context = after[ctx_start:ctx_end]
        is_punct = all(ch in _PUNCT_CHARS for ch in (orig + repl))
        spans.append(
            CorrectionSpan(
                original_text=orig,
                replacement_text=repl,
                context_text=context,
                kind="punctuation" if is_punct else "term",
            )
        )
    return spans


def assess_term_risk(original: str, replacement: str) -> dict[str, Any]:
    """Evaluate ambiguity risk of adding a global replacement rule to tw_dict.yaml."""
    orig = original.strip()
    repl = replacement.strip()
    cjk_len = len(_CJK_RE.findall(orig))
    if not orig or not repl:
        return {
            "level": "high",
            "reason": "來源詞與替換詞皆不可為空。",
            "recommend_phrase": True,
        }
    if orig == repl:
        return {
            "level": "high",
            "reason": "來源詞與替換詞相同，規則無效。",
            "recommend_phrase": False,
        }
    if cjk_len <= 1 and len(orig) <= 2:
        return {
            "level": "high",
            "reason": "單字全域替換極易誤傷同音異義詞，建議改為完整詞組並先檢查影響預覽。",
            "recommend_phrase": True,
        }
    if cjk_len == 2 and len(orig) == 2:
        return {
            "level": "medium",
            "reason": "雙字詞仍有跨語境同音歧義風險，請確認下方全庫回歸預覽沒有誤傷正常句子。",
            "recommend_phrase": True,
        }
    return {
        "level": "low",
        "reason": "完整詞組（3 字以上）誤傷風險較低，仍建議先看影響預覽。",
        "recommend_phrase": False,
    }


def load_tw_dict(path: Path) -> list[dict[str, str]]:
    """Read `tw_dict.yaml` preserving order and section comments as best-effort metadata."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    loaded = yaml.safe_load(text) or {}
    if not isinstance(loaded, dict):
        return []
    comments: dict[str, str] = {}
    last_comment = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            last_comment = stripped.lstrip("# ").strip()
            continue
        if ":" in stripped:
            key_part = stripped.split(":", 1)[0].strip().strip('"').strip("'")
            if key_part and last_comment:
                comments[key_part] = last_comment
    return [
        {
            "source": str(src),
            "target": str(tgt),
            "note": comments.get(str(src), ""),
            "risk": assess_term_risk(str(src), str(tgt))["level"],
        }
        for src, tgt in loaded.items()
    ]


def add_tw_dict_rule(path: Path, source: str, target: str) -> bool:
    """Append or update one rule in `tw_dict.yaml` atomically, preserving existing comments."""
    src = source.strip()
    tgt = target.strip()
    if not src or not tgt or src == tgt:
        raise ValueError("來源詞與替換詞不可為空或相同")

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raw_text = path.read_text(encoding="utf-8")
        existing = yaml.safe_load(raw_text) or {}
    else:
        raw_text = "# 台灣用語替換詞表\n"
        existing = {}

    if not isinstance(existing, dict):
        raise ValueError("tw_dict.yaml 格式不是鍵值對")

    if existing.get(src) == tgt:
        return False

    entry_line = f"{_yaml_quote(src)}: {_yaml_quote(tgt)}"
    lines = raw_text.splitlines()
    if src in existing:
        updated_lines = []
        replaced = False
        for line in lines:
            stripped = line.strip()
            if not replaced and stripped and not stripped.startswith("#") and ":" in stripped:
                key_part = stripped.split(":", 1)[0].strip().strip('"').strip("'")
                if key_part == src:
                    updated_lines.append(entry_line)
                    replaced = True
                    continue
            updated_lines.append(line)
        new_text = "\n".join(updated_lines) + "\n"
    else:
        if lines and lines[-1].strip() != "":
            lines.append("")
        if "# --- 工作台新增修正規則 ---" not in lines:
            lines.append("# --- 工作台新增修正規則 ---")
        lines.append(entry_line)
        new_text = "\n".join(lines) + "\n"

    parsed = yaml.safe_load(new_text)
    if not isinstance(parsed, dict) or parsed.get(src) != tgt:
        raise RuntimeError("tw_dict.yaml YAML 驗證失敗，未寫入")

    _atomic_write_utf8(path, new_text)
    return True


def remove_tw_dict_rule(path: Path, source: str) -> bool:
    """Remove a rule from `tw_dict.yaml` atomically while preserving unrelated comments."""
    if not path.exists():
        return False
    raw_text = path.read_text(encoding="utf-8")
    existing = yaml.safe_load(raw_text) or {}
    if not isinstance(existing, dict) or source not in existing:
        return False

    kept_lines = []
    removed = False
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not removed and stripped and not stripped.startswith("#") and ":" in stripped:
            key_part = stripped.split(":", 1)[0].strip().strip('"').strip("'")
            if key_part == source:
                removed = True
                continue
        kept_lines.append(line)
    if not removed:
        return False
    new_text = "\n".join(kept_lines).rstrip() + "\n"
    _atomic_write_utf8(path, new_text)
    return True


def _yaml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _atomic_write_utf8(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)
