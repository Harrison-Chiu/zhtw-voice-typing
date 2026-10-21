"""Did the other model family also hear faster-whisper's particles and fillers? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/plan.md item B1. Harrison is weighing whether sentence
particles and interjections in the output are worth keeping, and is not removing them yet. A
particle that Qwen3-ASR (a different model family) also wrote at the same place is more likely to
have been said; one only faster-whisper wrote is a candidate for a model habit or an invention.

Every segment with a production FW text and a local Qwen text (the preannotation files, the
3–10 s and >= 10 s runs of `long_segment_qwen.py`, and the diagnosis set) is normalised with every
step of `asr_input.eval.normalize` except filler, particle and repeat, so the characters under
study stay in place. Each text is split into clauses at its punctuation first; a character is
"alone" when its clause holds nothing but particles and fillers (「呃，」), otherwise "clause-final"
when it is the clause's last character and "mid" when not. The two normalised texts are aligned with difflib
and each FW particle or filler gets one label:

- 一致: inside a matching block (Qwen wrote the same character at the same place)
- 替換: inside a replace block (Qwen wrote something else there)
- 只有 FW: inside a delete block (Qwen wrote nothing there)

and the same from Qwen's side. The overall FW-to-Qwen count ratio per character is printed next
to it: a character one model writes far less often is a writing habit, so low agreement on it does
not by itself mean FW invented it (the habits per source: `experiments/source_styles.py`).
Where only one of the two wrote a character on a segment under 3 s that AssemblyAI or fish-audio
also heard (`source_styles.load_sources`), a third family arbitrates: that side's text is aligned
against the third listener the same way.
了 is also an aspect marker and part of words (了解), so its numbers mix particle and non-particle
uses; mid-clause 了 is mostly the latter.

    uv run python experiments/particle_agreement.py

Per-character labels go to `data/logs/review/particles/labels.jsonl` (keys, offsets and labels, no
text; the directory is gitignored with the rest of data/logs) for item B2. Printed output is
counts only.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from long_segment_qwen import S2T, baseline, load_new  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.normalize import STEPS, normalize  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "particles" / "labels.jsonl"
KEEP = tuple(s for s in STEPS if s not in ("filler", "particle", "repeat"))
FILLERS = "呃嗯啊哦喔哎欸誒唉呀耶哼嘿噢喂哈"
PARTICLES = "嗎嘛吧啦了呢囉咧嘞唷吶"
TARGET = set(FILLERS + PARTICLES)
BANDS = ((1.0, "<1 秒"), (3.0, "1–3 秒"), (10.0, "3–10 秒"), (float("inf"), "≥10 秒"))
_CLAUSE = re.compile(r"[，。！？、；：,.!?;:…\s]+")
LABELS = ("一致", "替換", "只有")


def band(sec: float) -> str:
    return next(label for top, label in BANDS if sec < top)


def clauses(text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """Normalised text and, per character, (clause index, offset in clause, position)."""
    out, pos = [], []
    for ci, raw in enumerate(p for p in _CLAUSE.split(text or "") if p):
        c = normalize(raw, S2T, KEEP)
        out.append(c)
        alone = all(ch in TARGET for ch in c)
        pos += [
            (ci, i, "獨立" if alone else "句末" if i == len(c) - 1 else "句中")
            for i in range(len(c))
        ]
    return "".join(out), pos


def label_chars(a: str, b: str, swaps: Counter | None = None):
    """Label of every character of a and of b against the other text.

    swaps, when given, counts one-character replacements (a's char, b's char) that involve a
    particle or filler.
    """
    la: list[str | None] = [None] * len(a)
    lb: list[str | None] = [None] * len(b)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        tag = {"equal": "一致", "replace": "替換"}.get(op, "只有")
        for i in range(i1, i2):
            la[i] = tag
        for j in range(j1, j2):
            lb[j] = tag
        if swaps is not None and op == "replace" and i2 - i1 == 1 and j2 - j1 == 1:
            if a[i1] in TARGET or b[j1] in TARGET:
                swaps[(a[i1], b[j1])] += 1
    return la, lb


def table(title: str, rows: dict[str, Counter], order: list[str], ratio=None) -> None:
    print(f"\n{title}")
    head = "  字          數量   一致%   替換%   只有%"
    print(head + ("   FW／Qwen 總數比" if ratio else ""))
    for k in order:
        c = rows.get(k)
        n = sum(c.values()) if c else 0
        if not n:
            continue
        pct = "".join(f"  {100 * c[x] / n:6.1f}" for x in LABELS)
        extra = f"   {ratio[k]}" if ratio else ""
        print(f"  {k:10} {n:6d}{pct}{extra}")


def main() -> int:
    recs = {
        f"{r['job_id']}:{r['segment_index']}": r
        for r in load_segments(DB)
        if r["processed_text"].strip()
    }
    diag, _ = load_sources()
    qw = {k: v["qw"] for k, v in diag.items() if "qw" in v}
    qw.update(baseline())
    qw.update(load_new())
    keys = sorted(k for k in recs if k in qw)
    print(f"FW 有文字的段 {len(recs)}；有本機 Qwen 文字 {len(keys)}")

    fw_by: dict[str, Counter] = defaultdict(Counter)  # FW side, per char
    qw_by: dict[str, Counter] = defaultdict(Counter)  # Qwen side, per char
    pos_by: dict[str, Counter] = defaultdict(Counter)  # FW side, per char x position
    band_by: dict[str, Counter] = defaultdict(Counter)  # FW side, per band (all targets)
    totals = {"fw": Counter(), "qw": Counter()}
    per_band_segs = Counter()
    swaps = Counter()
    third: dict[str, Counter] = defaultdict(Counter)  # "side, kind, listener" -> label
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for key in keys:
            sec = recs[key]["audio_sec"] or 0.0
            per_band_segs[band(sec)] += 1
            a, apos = clauses(recs[key]["processed_text"])
            b, _ = clauses(qw[key])
            la, lb = label_chars(a, b, swaps)
            src = diag.get(key, {})
            for lis in ("aa", "f3"):
                if src.get(lis) is None:
                    continue
                c, _ = clauses(src[lis])
                fa, _ = label_chars(a, c)
                qa, _ = label_chars(b, c)
                for side, text, own, other in (("FW", a, la, fa), ("Qwen", b, lb, qa)):
                    for i, ch in enumerate(text):
                        if ch in TARGET and own[i] == "只有":
                            kind = "語氣詞" if ch in FILLERS else "語助詞"
                            third[f"只有 {side} 寫的{kind}，{lis.upper()}"][other[i]] += 1
            totals["fw"].update(ch for ch in a if ch in TARGET)
            totals["qw"].update(ch for ch in b if ch in TARGET)
            for j, ch in enumerate(b):
                if ch in TARGET:
                    qw_by[ch][lb[j]] += 1
            for i, ch in enumerate(a):
                if ch not in TARGET:
                    continue
                ci, off, where = apos[i]
                fw_by[ch][la[i]] += 1
                pos_by[f"{ch} {where}"][la[i]] += 1
                band_by[f"{band(sec)} {'語氣詞' if ch in FILLERS else '語助詞'}"][la[i]] += 1
                rec = {
                    "key": key,
                    "char": ch,
                    "clause": ci,
                    "offset": off,
                    "position": where,
                    "label": la[i],
                    "sec": sec,
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    order = sorted(TARGET, key=lambda ch: -(totals["fw"][ch] + totals["qw"][ch]))
    ratio = {
        ch: f"{totals['fw'][ch]}／{totals['qw'][ch]}"
        for ch in order
        if totals["fw"][ch] or totals["qw"][ch]
    }
    print("各長度段數：" + "、".join(f"{lab} {per_band_segs[lab]}" for _, lab in BANDS))
    table("FW 寫的字，Qwen 在同位置", fw_by, order, ratio)
    table("Qwen 寫的字，FW 在同位置", qw_by, order)
    pos_order = [f"{ch} {w}" for ch in order for w in ("獨立", "句末", "句中")]
    table(
        "FW 寫的字，依位置（獨立＝標點之間只有語氣詞或語助詞；句末＝標點前或段尾）",
        pos_by,
        pos_order,
    )
    band_order = [f"{lab} {kind}" for _, lab in BANDS for kind in ("語氣詞", "語助詞")]
    table("FW 寫的字，依段長", band_by, band_order)
    print("\n只有一方寫的字、<3 秒段第三家族在同位置（一致＝第三家也寫了同一字）")
    for k in sorted(third):
        c = third[k]
        n = sum(c.values())
        print(f"  {k:24} {n:5d}  " + "  ".join(f"{x} {100 * c[x] / n:5.1f}%" for x in LABELS))
    print("\n一字換一字、至少一邊是語氣詞或語助詞（FW→Qwen，前 15）")
    for (x, y), n in swaps.most_common(15):
        print(f"  {x}→{y} {n}")
    print(f"\n標籤寫到 {OUT.relative_to(ROOT).as_posix()}（{sum(totals['fw'].values())} 筆）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
