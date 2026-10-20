"""Do OpenCC s2t's one-to-many conversions leave false differences in real data? (2026-10-20)

docs/nightly/2026-10-20_正規化/progress.md fill-time item 1. s2t maps one simplified character to
one traditional character, but some simplified characters stand for several traditional ones
(系 → 系／係／繫, 发 → 發／髮, 干 → 干／乾／幹). When faster-whisper writes the traditional
character and a listener writes the simplified one, s2t may pick another traditional character,
and the pair stays different although both wrote the same word.

For every pair of sources in every segment, after `asr_input.eval.normalize` with s2t, each
substituted character pair that becomes equal under t2s is such a case. Also counted: pairs that
are different under s2t and fully equal once both sides also go through t2s.

    uv run python experiments/s2t_artifacts.py
Character pairs with context are transcripts: data/logs/review/normalize/s2t_artifacts.txt (gitignored).
"""

from __future__ import annotations

import difflib
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_styles import load_sources  # noqa: E402

from asr_input.eval.normalize import normalize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "logs" / "review" / "normalize" / "s2t_artifacts.txt"
S2T = opencc.OpenCC("s2t").convert
T2S = opencc.OpenCC("t2s").convert


def main() -> int:
    sources, _ = load_sources()
    pairs = differ = fixed = 0
    chars: Counter = Counter()
    by_pair: Counter = Counter()
    lines = []
    for key, src in sources.items():
        texts = {k: normalize(v, S2T) for k, v in src.items() if v is not None}
        for (ka, a), (kb, b) in combinations(sorted(texts.items()), 2):
            pairs += 1
            if a == b:
                continue
            differ += 1
            if T2S(a) == T2S(b):
                fixed += 1
                by_pair[(ka, kb)] += 1
            sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
            for op, i1, i2, j1, j2 in sm.get_opcodes():
                if op != "replace" or i2 - i1 != j2 - j1:
                    continue
                for x, y in zip(a[i1:i2], b[j1:j2], strict=True):
                    if x != y and T2S(x) == T2S(y):
                        chars[(x, y) if x < y else (y, x)] += 1
                        lines.append(f"{key}\t{ka}/{kb}\t{x}/{y}\t{a}\t{b}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"來源兩兩比 {pairs} 對、正規化後不同 {differ} 對")
    print(
        f"  再轉簡後整段相同：{fixed} 對（{', '.join(f'{a}/{b} {v}' for (a, b), v in by_pair.most_common())}）"
    )
    print(f"  轉簡後相同的替換字：{sum(chars.values())} 處，{len(chars)} 種")
    for (x, y), v in chars.most_common(30):
        print(f"    {x}／{y}（簡 {T2S(x)}）{v}")
    print(f"逐處寫到 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
