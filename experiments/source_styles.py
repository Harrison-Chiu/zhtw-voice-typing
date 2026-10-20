"""Inventory of the differences between every pair of transcript sources (2026-10-20).

docs/nightly/2026-10-20_正規化/plan.md item 1. Sources per segment: faster-whisper as the tray
wrote it (fw), faster-whisper rerun with the same config (fr, `fw_confidence.py`), Qwen (qw),
AssemblyAI (aa), fish-audio (f3). Any source missing for a segment is skipped, so a new
listener only needs another column in `load_sources`.

Texts are compared after the light fold only (NFKC, spaces, punctuation, OpenCC s2t); every
non-equal piece of the character alignment gets one class, checked in this order:
case, glyph (`processing.tw_glyphs`), variant (`metrics.LOOSE_FOLD` minus pronouns), pronoun
(他／她／它／祂), numeral (same once digits map to Chinese numerals, or digits on one side and
Chinese numerals on the other), filler, particle, de (的／得／地), repeat (stutter up to 4
characters), homophone, near-sound, script (latin against han), other.

Prints per class: pairs that have it, characters, and which side has more characters; per
source: fillers and particles per 100 characters, digit style. Counts only; nothing with
transcript text is written.

    uv run --with pypinyin python experiments/source_styles.py
"""

from __future__ import annotations

import difflib
import itertools
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from second_listener import _s2t  # noqa: E402

from asr_input.eval.diagnose import _DE, _PARTICLES, MAX_REPEAT  # noqa: E402
from asr_input.eval.harmless import NEAR, is_filler  # noqa: E402
from asr_input.eval.metrics import LOOSE_FOLD, normalize_text, strip_punctuation  # noqa: E402
from asr_input.processing.tw_glyphs import TW_GLYPHS  # noqa: E402

REVIEW = ROOT / "data" / "logs" / "review"
RERUN = ROOT / "experiments" / "results" / "fw_confidence" / "results.jsonl"
SOURCES = ("fw", "fr", "qw", "aa", "f3")
_GLYPH = str.maketrans(TW_GLYPHS)
_PRONOUN = str.maketrans({"她": "他", "它": "他", "祂": "他"})
_VARIANT = str.maketrans(
    {k: v for k, v in LOOSE_FOLD.items() if chr(k) not in "0123456789她它祂"}
)
_DIGIT = str.maketrans("0123456789", "〇一二三四五六七八九")
_CN_NUM = set("〇零一二三四五六七八九十百千萬万億亿兩两")
_HAN = re.compile(r"[㐀-鿿]")
_LATIN = re.compile(r"[A-Za-z]")


def light(text: str | None) -> str:
    return strip_punctuation(normalize_text(text or "", _s2t))


def load_sources() -> tuple[dict[str, dict[str, str]], dict[str, dict]]:
    rows = json.loads(sorted(REVIEW.glob("diagnosis_*.json"))[-1].read_text(encoding="utf-8"))
    rerun = {}
    for line in RERUN.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            rerun[r["key"]] = r["text"]  # the last run of a key wins
    out, meta = {}, {}
    for r in rows:
        src = {k: r[k] for k in ("fw", "qw", "aa", "f3") if r.get(k) is not None}
        if r["key"] in rerun:
            src["fr"] = rerun[r["key"]]
        out[r["key"]] = src
        meta[r["key"]] = {"tier": r["tier"], "sec": r["sec"]}
    return out, meta


def classify(x: str, y: str, a: str, b: str, i1: int, j1: int, pinyin) -> str:
    if x.lower() == y.lower() and x:
        return "case"
    if x.translate(_GLYPH) == y.translate(_GLYPH) and x:
        return "glyph"
    if x.translate(_VARIANT) == y.translate(_VARIANT) and x:
        return "variant"
    if x.translate(_PRONOUN) == y.translate(_PRONOUN) and x:
        return "pronoun"
    if x and y and x.translate(_DIGIT) == y.translate(_DIGIT):
        return "numeral"
    if (re.search(r"\d", x) and set(y) <= _CN_NUM and y) or (
        re.search(r"\d", y) and set(x) <= _CN_NUM and x
    ):
        return "numeral"
    if is_filler(x) and is_filler(y):
        return "filler"
    if set(x + y) <= _PARTICLES:
        return "particle"
    if x and len(x) == len(y) and all(p == q or {p, q} <= _DE for p, q in zip(x, y, strict=True)):
        return "de"
    if not x or not y:
        piece, ctx, at = (y, a, i1) if not x else (x, b, j1)
        own, start = (b, j1) if not x else (a, i1)
        n = len(piece)
        if n <= MAX_REPEAT and (
            ctx[max(0, at - n) : at] == piece
            or ctx[at : at + n] == piece
            or own[max(0, start - n) : start] == piece
            or own[start + n : start + 2 * n] == piece
        ):
            return "repeat"
    if pinyin is not None and x and len(x) == len(y) and _HAN.search(x) and _HAN.search(y):
        px, py = pinyin(x), pinyin(y)
        if len(px) == len(py):
            if px == py:
                return "homophone"
            if [_near(p) for p in px] == [_near(p) for p in py]:
                return "near-sound"
    if x and y and (_LATIN.search(x) and _HAN.search(y) or _HAN.search(x) and _LATIN.search(y)):
        return "script"
    return "other"


def _near(p: str) -> str:
    for a, b in NEAR:
        p = p.replace(a, b)
    return p


def make_pinyin():
    try:
        from pypinyin import lazy_pinyin
    except ImportError:
        print("（沒有 pypinyin，同音、近音併入 other）")
        return None
    return lambda s: lazy_pinyin(s, errors="ignore")


def main() -> int:
    sources, meta = load_sources()
    pinyin = make_pinyin()
    pairs_with = defaultdict(Counter)  # (s, t) -> class -> pairs
    chars = defaultdict(Counter)  # (s, t) -> class -> chars
    more = defaultdict(Counter)  # (s, t) -> class -> side with more characters
    n_pairs = Counter()
    equal = Counter()
    style = defaultdict(Counter)
    for key, src in sources.items():
        texts = {k: light(v) for k, v in src.items()}
        for k, t in texts.items():
            style[k]["chars"] += len(t)
            style[k]["filler"] += len(t) - len(re.sub(r"[呃嗯啊哦喔哎欸誒诶唉呀耶]", "", t))
            style[k]["digit"] += len(re.findall(r"\d", t))
            style[k]["cn_num"] += sum(ch in _CN_NUM for ch in t)
            style[k]["latin"] += len(_LATIN.findall(t))
        for s, t in itertools.combinations([k for k in SOURCES if k in texts], 2):
            a, b = texts[s], texts[t]
            n_pairs[(s, t)] += 1
            if a == b:
                equal[(s, t)] += 1
                continue
            seen = set()
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes():
                if tag == "equal":
                    continue
                x, y = a[i1:i2], b[j1:j2]
                c = classify(x, y, a, b, i1, j1, pinyin)
                chars[(s, t)][c] += max(len(x), len(y))
                if len(x) != len(y):
                    more[(s, t)][(c, s if len(x) > len(y) else t)] += 1
                seen.add(c)
            for c in seen:
                pairs_with[(s, t)][c] += 1

    classes = (
        "case glyph variant pronoun numeral filler particle de repeat "
        "homophone near-sound script other"
    ).split()
    print("每對來源：對數、輕度正規化後就相同的對數、各類出現在幾對（括號是哪一邊字比較多的次數）\n")
    for st in sorted(n_pairs, key=lambda p: (SOURCES.index(p[0]), SOURCES.index(p[1]))):
        s, t = st
        print(f"== {s}–{t}：{n_pairs[st]} 對，相同 {equal[st]}")
        for c in classes:
            if pairs_with[st][c]:
                side = f"{s} 多 {more[st][(c, s)]}、{t} 多 {more[st][(c, t)]}"
                print(f"  {c:11} {pairs_with[st][c]:4} 對  {chars[st][c]:5} 字  （{side}）")
    print("\n各來源的寫法習性（每 100 字）")
    for k in SOURCES:
        st = style[k]
        if st["chars"]:
            per = 100 / st["chars"]
            print(
                f"  {k}: {st['chars']} 字；語助詞 {st['filler'] * per:.2f}、阿拉伯數字 {st['digit'] * per:.2f}、"
                f"中文數字字 {st['cn_num'] * per:.2f}、拉丁字母 {st['latin'] * per:.2f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
