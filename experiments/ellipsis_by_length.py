"""TODO 階段 3 第 18 項（短段）：FW 輸出的刪節號跟段長、切段位置有沒有關係？

Harrison 2026-10-23：「目前體感 fw 會稍微頻繁使用刪節號…，也跟短段有關嗎？看看有沒有一些數據。」
只印統計（不印逐字稿）。資料：2026-09-01 後有文字的段。
另讀 vad_hold_short.py 的 *_scored.json（若有），比較短段併段前後的刪節號數。

用法：uv run python experiments/ellipsis_by_length.py
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/logs/history.sqlite3"
SHORT = ROOT / "data/logs/review/short"
BANDS = ((0, 1), (1, 1.5), (1.5, 3), (3, 6), (6, 10), (10, 20), (20, 99))
ELL = re.compile(r"…+|\.{3,}")


def tail(text: str) -> bool:
    return bool(re.search(r"(…+|\.{3,})\W*$", text))


def main() -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    q = """SELECT s.job_id, s.segment_index, s.audio_sec, s.raw_text, s.processed_text,
                  (SELECT MAX(segment_index) FROM segments t WHERE t.job_id = s.job_id)
           FROM segments s JOIN jobs j ON j.id = s.job_id
           WHERE j.created_at >= '2026-09-01' AND COALESCE(s.processed_text, '') != ''"""
    st = defaultdict(lambda: defaultdict(int))
    for _jid, idx, sec, raw, text, last in con.execute(q):
        band = next(b for b in BANDS if b[0] <= sec < b[1])
        for key in (band, "全部"):
            d = st[key]
            d["n"] += 1
            d["raw_has"] += bool(ELL.search(raw or ""))
            d["has"] += bool(ELL.search(text))
            d["count"] += len(ELL.findall(text))
            d["tail"] += tail(text)
            d["mid"] += bool(ELL.search(re.sub(r"(…+|\.{3,})\W*$", "", text)))
            d["chars"] += len(re.sub(r"\W", "", text))
            pos = "last" if idx == last else "notlast"
            d[pos] += 1
            d[pos + "_tail"] += tail(text)
    print("段長        段數  有刪節號  其中段尾  段中  每百字個數  非末段的段尾率  末段的段尾率  FW 原文就有")
    for key in [*BANDS, "全部"]:
        d = st[key]
        if not d["n"]:
            continue
        name = key if isinstance(key, str) else f"{key[0]}–{key[1]} 秒"
        r = lambda a, b: f"{100 * a / b:5.1f}%" if b else "   — "  # noqa: E731
        print(f"{name:10} {d['n']:5}  {r(d['has'], d['n'])}  {r(d['tail'], d['n'])}  {r(d['mid'], d['n'])}"
              f"  {100 * d['count'] / max(d['chars'], 1):8.2f}  {r(d['notlast_tail'], d['notlast'])}"
              f"  {r(d['last_tail'], d['last'])}  {r(d['raw_has'], d['n'])}")

    for f in sorted(SHORT.glob("hold*_scored.json")):
        rows = json.loads(f.read_text(encoding="utf-8"))
        cur = sum(len(ELL.findall(r["cur"])) for r in rows)
        new = sum(len(ELL.findall(r["new"])) for r in rows)
        ref = sum(len(ELL.findall(r["ref"] or "")) for r in rows)
        print(f"{f.name}: {len(rows)} 組，刪節號 現在分開 {cur}、併段 {new}（盲聽參考 {ref}）")


if __name__ == "__main__":
    main()
