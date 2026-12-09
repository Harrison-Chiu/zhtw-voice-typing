"""Do characters FW got wrong look unusual to a character n-gram of Harrison's own log text? (2026-12-09 nightly, pool 6)

Trains an interpolated character trigram (add-k, linear backoff) on every kept segment's
processed text, leaving out all audio-judged segments. Then, for judged segments labelled
wrong, marks the characters FW wrote that differ from what the judge heard blind (M1, s2t)
and asks whether their surprisal (-log p) is higher than the other characters' (AUC: chance
0.5). Also the segment level within length quartiles, since segment labels track length (7.7).
Counts only.

    uv run python experiments/ngram_surprise.py
"""

from __future__ import annotations

import difflib
import json
import math
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nbest_candidates import JUDGE, heard_texts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
DAILY = ROOT / "data" / "logs" / "review" / "daily_judge" / "judge.json"
_KEEP = re.compile(r"[㐀-鿿A-Za-z0-9]")


def clean(s: str) -> str:
    return "".join(_KEEP.findall(s or ""))


class Trigram:
    def __init__(self, texts: list[str]) -> None:
        self.c1, self.c2, self.c3 = Counter(), Counter(), Counter()
        for t in texts:
            t = "^^" + t
            for i in range(2, len(t)):
                self.c1[t[i]] += 1
                self.c2[t[i - 1 : i + 1]] += 1
                self.c3[t[i - 2 : i + 1]] += 1
        self.n = sum(self.c1.values())
        self.v = len(self.c1) + 1
        self.h1 = Counter()
        self.h2 = Counter()
        for k, v in self.c2.items():
            self.h1[k[0]] += v
        for k, v in self.c3.items():
            self.h2[k[:2]] += v

    def surprisal(self, text: str) -> list[float]:
        t = "^^" + text
        out = []
        for i in range(2, len(t)):
            p1 = (self.c1[t[i]] + 0.1) / (self.n + 0.1 * self.v)
            p2 = self.c2[t[i - 1 : i + 1]] / self.h1[t[i - 1]] if self.h1[t[i - 1]] else 0.0
            p3 = self.c3[t[i - 2 : i + 1]] / self.h2[t[i - 2 : i]] if self.h2[t[i - 2 : i]] else 0.0
            out.append(-math.log(0.6 * p3 + 0.3 * p2 + 0.1 * p1))
        return out


def auc(pos: list[float], neg: list[float]) -> float:
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    rank_sum, i = 0.0, 0
    while i < len(allv):
        j = i
        while j < len(allv) and allv[j][0] == allv[i][0]:
            j += 1
        r = (i + j + 1) / 2
        rank_sum += r * sum(1 for k in range(i, j) if allv[k][1])
        i = j
    n1, n0 = len(pos), len(neg)
    return (rank_sum - n1 * (n1 + 1) / 2) / (n1 * n0) if n1 and n0 else float("nan")


def main() -> int:
    labels = {}
    for p in (JUDGE, DAILY):
        if p.exists():
            labels.update(json.loads(p.read_text("utf-8")))
    heard = heard_texts()
    judged = set(labels) | set(heard)
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    train, seg_text = [], {}
    for job, idx, text, meta in con.execute(
            "SELECT job_id, segment_index, processed_text, metadata_json FROM segments"):
        m = json.loads(meta or "{}")
        if m.get("rejected") or m.get("empty") or not text:
            continue
        key = f"{job}:{idx}"
        seg_text[key] = text
        if key not in judged:
            train.append(clean(text))
    lm = Trigram(train)
    s2t = opencc.OpenCC("s2t")
    err_s, ok_s = [], []
    seg_rows = []
    for key, (lab, *_r) in labels.items():
        if key not in seg_text or lab not in ("錯", "乾淨"):
            continue
        a = clean(seg_text[key])
        if not a:
            continue
        sur = lm.surprisal(a)
        seg_rows.append((len(a), lab == "錯", max(sur), sum(sur) / len(sur)))
        if lab != "錯" or key not in heard:
            continue
        b = clean(s2t.convert(heard[key]))
        wrong = set()
        for op, i1, i2, _j1, _j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op in ("replace", "delete"):
                wrong.update(range(i1, i2))
        for i, v in enumerate(sur):
            (err_s if i in wrong else ok_s).append(v)
    print(f"train segments {len(train)}; judged wrong-segment chars: wrong {len(err_s)}, other {len(ok_s)}")
    print(f"char level AUC (wrong chars more surprising): {auc(err_s, ok_s):.3f}")
    seg_rows.sort()
    q = len(seg_rows) // 4
    for n in range(4):
        part = seg_rows[n * q:(n + 1) * q if n < 3 else None]
        e = [r for r in part if r[1]]
        o = [r for r in part if not r[1]]
        print(f"length Q{n + 1} ({part[0][0]}-{part[-1][0]} chars, wrong {len(e)}/{len(part)}): "
              f"AUC max {auc([r[2] for r in e], [r[2] for r in o]):.3f}, mean {auc([r[3] for r in e], [r[3] for r in o]):.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
