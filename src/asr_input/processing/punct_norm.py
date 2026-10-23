"""Context-aware punctuation normalization.

Converts half-width punctuation to full-width when adjacent to CJK characters,
leaving punctuation in pure ASCII contexts (English, numbers) untouched.
"""

import re

from asr_input.processing.pipeline import TextProcessor

_CJK_RANGE = re.compile(
    r"[一-鿿㐀-䶿豈-﫿"
    r"\U00020000-\U0002a6df\U0002a700-\U0002b73f"
    r"　-〿＀-￯]"
)

_HALF_TO_FULL = {
    ",": "，",
    ":": "：",
    ";": "；",
    "!": "！",
    "?": "？",
}

# 連續 3 個以上半形句號 → 全形刪節號。多字元標點塞不進下方逐字元迴圈，
# 故另開一道 re 前處理。半形句號 "." 不在 _HALF_TO_FULL（避免誤傷小數點），不衝突。
_ELLIPSIS_RUN = re.compile(r"\.{3,}")

_IDEOGRAPH = r"[一-鿿㐀-䶿豈-﫿\U00020000-\U0002a6df]"
_IDEOGRAPH_RE = re.compile(_IDEOGRAPH)

# CJK 字 + 一個空格 + CJK 字：模型把逗號輸出成空格（常見於語氣詞後，如「呃 我」「好 那」）
_CJK_SPACE_CJK = re.compile(rf"(?<={_IDEOGRAPH}) (?={_IDEOGRAPH})")

# 密集段：至少 2 個這種空格，且平均每 <= 3 字就一個（FW 逐詞斷開）。全部換逗號會變成逐字加逗號，
# 所以只在語助詞、句尾助詞之後，以及連接詞前面（這一句已有 >= 3 字）留逗號，其他空格刪掉。
# 稀疏段照舊全部換逗號。2026-10-23 兩個 Sonnet 盲判 49 個密集段，這個做法 46 段在「最自然」之列，
# 全部換逗號只有 8 段；Harrison 同意採用。見 TODO 階段 3 第 17 項、experiments/comma_spaces.py 的 dense。
_DENSE_MAX_CHARS_PER_SPACE = 3
_FILLER_TOKENS = frozenset(
    {
        "呃",
        "嗯",
        "嗯嗯",
        "欸",
        "誒",
        "唉",
        "啊",
        "哦",
        "喔",
        "噢",
        "對",
        "對啊",
        "對阿",
        "對呀",
        "好",
        "好啊",
        "那",
    }
)
_CLAUSE_END = frozenset("嘛吧啦呢耶喔啊呀了")
_CONJUNCTIONS = (
    "因為",
    "但是",
    "可是",
    "所以",
    "然後",
    "如果",
    "並且",
    "而且",
    "或者",
    "就是",
    "不過",
)
_CONJ_MIN_RUN = 3


def _ideographs(text: str) -> int:
    return len(_IDEOGRAPH_RE.findall(text))


def _replace_cjk_spaces(text: str) -> str:
    tokens = _CJK_SPACE_CJK.split(text)
    spaces = len(tokens) - 1
    if spaces < 2 or _ideographs(text) / (spaces + 1) > _DENSE_MAX_CHARS_PER_SPACE:
        return "，".join(tokens)
    out, run = [tokens[0]], 0
    for tok, nxt in zip(tokens, tokens[1:]):
        run += _ideographs(tok)
        comma = (
            tok in _FILLER_TOKENS
            or (len(tok) >= 2 and tok[-1] in _CLAUSE_END)
            or (nxt.startswith(_CONJUNCTIONS) and run >= _CONJ_MIN_RUN)
        )
        out.append(("，" if comma else "") + nxt)
        if comma:
            run = 0
    return "".join(out)


def _is_cjk(ch: str) -> bool:
    return bool(_CJK_RANGE.match(ch))


def _convert_ellipsis(text: str) -> str:
    """Run of 3+ half-width dots → … when adjacent to CJK; English "wait..." stays."""

    def repl(m: re.Match[str]) -> str:
        prev = text[m.start() - 1] if m.start() > 0 else ""
        nxt = text[m.end()] if m.end() < len(text) else ""
        return "…" if _is_cjk(prev) or _is_cjk(nxt) else m.group()

    return _ELLIPSIS_RUN.sub(repl, text)


class PunctuationNormalizer(TextProcessor):
    def process(self, text: str) -> str:
        if not text:
            return text

        text = _convert_ellipsis(text)
        text = _replace_cjk_spaces(text)
        chars = list(text)
        result = []

        for i, ch in enumerate(chars):
            if ch not in _HALF_TO_FULL:
                result.append(ch)
                continue

            prev = chars[i - 1] if i > 0 else ""
            nxt = chars[i + 1] if i + 1 < len(chars) else ""

            if _is_cjk(prev) or _is_cjk(nxt):
                result.append(_HALF_TO_FULL[ch])
            else:
                result.append(ch)

        return "".join(result)
