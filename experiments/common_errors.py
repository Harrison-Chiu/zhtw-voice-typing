"""Word pairs faster-whisper commonly gets wrong (2026-10-22 nightly, E8; error-labels-plan section 5 step 4).

Where Qwen3-ASR and AssemblyAI agree with each other and FW differs, the difference is a
character-level error label. FW is aligned against each listener (normalised with
`eval.normalize`); a replaced span of FW counts when both listeners replace exactly the same FW
characters with the same text. Pairs are counted as「FW wrote → listeners wrote」.

    uv run python experiments/common_errors.py

The pair list goes to data/logs/review/common_errors/pairs.json (gitignored: pairs come from
transcripts); the printout is counts by kind only.
"""

from __future__ import annotations

import difflib
import json
import sys
from collections import Counter
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
from source_styles import load_sources  # noqa: E402

from asr_input.eval.normalize import normalize  # noqa: E402

S2T = opencc.OpenCC("s2t").convert
OUT = ROOT / "data" / "logs" / "review" / "common_errors"


def replaced(a: str, b: str) -> dict[tuple[int, int], str]:
    """(start, end) span of `a` → the text `b` has there, for every non-equal opcode."""
    out = {}
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            out[(i1, i2)] = b[j1:j2]
    return out


def main() -> int:
    sources, _ = load_sources()
    pairs: Counter = Counter()
    segs = 0
    for s in sources.values():
        fw, qw, aa = (normalize(s.get(k) or "", S2T) for k in ("fw", "qw", "aa"))
        if not (fw and qw and aa):
            continue
        segs += 1
        rq, ra = replaced(fw, qw), replaced(fw, aa)
        for span, t in rq.items():
            if ra.get(span) == t:
                pairs[(fw[span[0]:span[1]], t)] += 1
    kinds = Counter()
    for (w, t), n in pairs.items():
        kind = "FW 多寫" if not t else "FW 漏寫" if not w else "同長替換" if len(w) == len(t) else "不同長替換"
        kinds[kind] += n
    print(f"三家都有文字的段 {segs}；兩個聽者一致、FW 不同的位置 {sum(pairs.values())} 處，{len(pairs)} 種詞對")
    print("種類：", dict(kinds))
    print("出現次數分布：", dict(Counter(min(n, 5) for n in pairs.values())), "（5 = ≥5）")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pairs.json").write_text(json.dumps([{"fw": w, "listeners": t, "n": n} for (w, t), n in
                                                pairs.most_common()], ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
