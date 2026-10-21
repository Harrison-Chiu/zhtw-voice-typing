"""Stutter step against reduplicated words (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 10. The `repeat` step of
`asr_input.eval.normalize` writes a piece of 1–4 Han characters that comes twice or more in a
row once, which removes a stutter (我我 → 我) but also turns a reduplicated word into another
word (謝謝 → 謝, 媽媽 → 媽). Variants, all on top of the other six steps with s2t:

- R0: the current step
- R1: a single character only when it comes three times or more; pieces of 2–4 characters as now
- R2: the current step, except for the common reduplicated words in KEEP

Scored on the evaluation sets of `experiments/normalize_eval.py` (E1 synthetic, E2 judged real
pairs, E3 strong-error control) and by how many segment tiers move against R0
(QW＋AA＋F3, `families` from `eval.consensus`).

    uv run python experiments/normalize_eval.py synth   # once, if e1_synth.jsonl is missing
    uv run python experiments/reduplication.py
Counts only; the E1/E2 files under data/logs/review/normalize/ are read, nothing is written.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from correlated_sources import BASELINE, LISTENERS  # noqa: E402
from normalize_eval import CONTENT, OUT, WRITING  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import families, tier  # noqa: E402
from asr_input.eval.normalize import STEPS, normalize  # noqa: E402

S2T = opencc.OpenCC("s2t").convert
REST = tuple(s for s in STEPS if s != "repeat")
_PIECE = re.compile(r"([㐀-鿿]{2,4}?)\1+")
_SINGLE3 = re.compile(r"([㐀-鿿])\1{2,}")
_REPEAT = re.compile(r"([㐀-鿿]{1,4}?)\1+")
KEEP = set(
    "謝謝 媽媽 爸爸 哥哥 姐姐 姊姊 弟弟 妹妹 寶寶 爺爺 奶奶 叔叔 阿姨 伯伯 舅舅 公公 婆婆 "
    "剛剛 常常 慢慢 漸漸 偷偷 好好 輕輕 早早 天天 個個 人人 往往 明明 星星 "
    "看看 試試 想想 聽聽 等等 走走 談談 問問 說說".split()
)


def r0(t: str | None) -> str:
    return _REPEAT.sub(r"\1", normalize(t, S2T, REST))


def r1(t: str | None) -> str:
    return _SINGLE3.sub(r"\1", _PIECE.sub(r"\1", normalize(t, S2T, REST)))


def r2(t: str | None) -> str:
    def sub(m: re.Match) -> str:
        whole = m.group()
        return whole if whole in KEEP else m.group(1)

    return _REPEAT.sub(sub, normalize(t, S2T, REST))


VARIANTS = {"R0 現行": r0, "R1 單字連 3 次才收": r1, "R2 保留疊字詞": r2}


def main() -> int:
    assert all(r0(t) == normalize(t, S2T) for t in ("我我我想", "謝謝", "看看看看"))
    e1 = [json.loads(x) for x in (OUT / "e1_synth.jsonl").read_text(encoding="utf-8").splitlines()]
    e2 = json.loads((OUT / "e2_answers.json").read_text(encoding="utf-8"))
    for it in e2:
        it["label"] = {"只差寫法": "等價"}.get(it["label"], it["label"])  # renamed 2026-10-22
    sources, meta = load_sources()
    strong = [
        (s["fw"], s[k])
        for key, s in sources.items()
        if meta[key]["tier"] == "strong"
        for k in LISTENERS
        if k in s and "fw" in s
    ]
    fam = families(sources.values(), LISTENERS, BASELINE)
    tiers = {}
    print("變體".ljust(16) + "  E1 寫法  E1 口吃  E1 內容  E2 等價  E2 誤合併  E3")
    for name, f in VARIANTS.items():
        by = defaultdict(list)
        for it in e1:
            by[it["kind"]].append(f(it["a"]) == f(it["b"]))
        w = sum(sum(by[k]) for k in WRITING) / sum(len(by[k]) for k in WRITING)
        st = sum(by["stutter"]) / len(by["stutter"])
        c = sum(sum(by[k]) for k in CONTENT if k != "sub_homophone") / sum(
            len(by[k]) for k in CONTENT if k != "sub_homophone"
        )
        got = Counter(it["label"] for it in e2 if f(it["a"]) == f(it["b"]))
        total = Counter(it["label"] for it in e2)
        wrong = sum(v for k, v in got.items() if k != "等價")
        e3 = sum(f(a) == f(b) for a, b in strong)
        print(
            f"{name:16}  {100 * w:6.1f}%  {100 * st:6.1f}%  {100 * c:6.1f}%"
            f"  {got['等價']:4d}／{total['等價']}  {wrong:8d}  {e3}／{len(strong)}"
        )
        tiers[name] = {
            key: tier(s.get("fw"), {k: s.get(k) for k in LISTENERS}, f, required="qw", families=fam)
            for key, s in sources.items()
        }

    base = tiers["R0 現行"]
    for name in list(VARIANTS)[1:]:
        moves = Counter(f"{base[k]}→{t}" for k, t in tiers[name].items() if t != base[k])
        print(
            f"{name} 對 R0 換層級 {sum(moves.values())} 段："
            + ("、".join(f"{k} {v}" for k, v in moves.most_common()) or "無")
        )

    hits = Counter()
    for s in sources.values():
        for v in s.values():
            for m in _REPEAT.finditer(normalize(v, S2T, REST)):
                hits[
                    "疊字詞"
                    if m.group() in KEEP
                    else ("單字兩次" if len(m.group()) == 2 else "其他")
                ] += 1
    print(f"747 段所有來源裡 repeat 會收的地方：{dict(hits)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
