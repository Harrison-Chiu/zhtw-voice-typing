"""When FW and Qwen write a different sentence-final particle, do they still agree on question vs not? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, B1: most FW particles that Qwen did not
match were written as another particle at the same place (嗎→嘛 246, 啦→了 59, ...). Harrison asked
whether particles carry meaning. 嗎 marks a yes/no question and 嘛 does not, so a swap could be a
meaning change or only a spelling habit. Both models also write punctuation from what they heard,
so the mark each one put after the particle is a second, independent hint of the intonation.

For every one-to-one swap at the end of a clause (same alignment as `particle_agreement.py`), this
counts whether each side ended that clause with a question mark. Counts only.

    uv run python experiments/particle_question.py
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from long_segment_qwen import S2T, baseline, load_new  # noqa: E402
from particle_agreement import KEEP, PARTICLES, TARGET  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.normalize import normalize  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
_PIECE = re.compile(r"([^，。！？、；：,.!?;:…\s]+)([，。！？、；：,.!?;:…\s]*)")
QUESTION = set("？?")
TOP = 12


def clause_marks(text: str) -> tuple[str, list[bool], list[bool]]:
    """Normalised text and, per character, (is clause-final, clause ends with a question mark)."""
    out, final, ques = [], [], []
    for raw, delim in _PIECE.findall(text or ""):
        c = normalize(raw, S2T, KEEP)
        q = any(ch in QUESTION for ch in delim)
        out.append(c)
        final += [i == len(c) - 1 for i in range(len(c))]
        ques += [q] * len(c)
    return "".join(out), final, ques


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

    swaps: Counter = Counter()  # (fw char, qw char, fw ?, qw ?)
    same: Counter = Counter()  # matching particle: (char, fw ?, qw ?)
    for key in keys:
        a, af, aq = clause_marks(recs[key]["processed_text"])
        b, bf, bq = clause_marks(qw[key])
        for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "equal":
                for i, j in zip(range(i1, i2), range(j1, j2), strict=True):
                    if a[i] in PARTICLES and af[i] and bf[j]:
                        same[(a[i], aq[i], bq[j])] += 1
            elif op == "replace" and i2 - i1 == 1 and j2 - j1 == 1:
                if (a[i1] in TARGET or b[j1] in TARGET) and af[i1] and bf[j1]:
                    swaps[(a[i1], b[j1], aq[i1], bq[j1])] += 1

    def row(label: str, c: Counter, n: int) -> None:
        both = c["both"]
        print(
            f"  {label:10} {n:5d}  兩邊都問號 {both:4d}  只有 FW {c['fw']:4d}"
            f"  只有 Qwen {c['qw']:4d}  都不是 {c['none']:4d}  一致 {100 * (both + c['none']) / n:5.1f}%"
        )

    def kind(fq: bool, qq: bool) -> str:
        return "both" if fq and qq else "fw" if fq else "qw" if qq else "none"

    print(f"有本機 Qwen 文字的段 {len(keys)}；只看句末（標點前或段尾）的字")
    print("\n同一個語助詞（兩邊寫同字），句末是不是問號")
    per: dict[str, Counter] = {}
    for (ch, fq, qq), n in same.items():
        per.setdefault(ch, Counter())[kind(fq, qq)] += n
    for ch, c in sorted(per.items(), key=lambda x: -sum(x[1].values()))[:TOP]:
        row(ch, c, sum(c.values()))

    print(f"\n一字換一字（FW→Qwen，前 {TOP}），句末是不是問號")
    pair: dict[str, Counter] = {}
    for (x, y, fq, qq), n in swaps.items():
        pair.setdefault(f"{x}→{y}", Counter())[kind(fq, qq)] += n
    for p, c in sorted(pair.items(), key=lambda x: -sum(x[1].values()))[:TOP]:
        row(p, c, sum(c.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
