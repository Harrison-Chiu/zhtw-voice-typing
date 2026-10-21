"""Word-by-word commas: which spaces in the raw faster-whisper output are pauses (2026-10-22 nightly, D).

`processing/punct_norm.py` turns every CJK-space-CJK into a comma. Some FW outputs put a space
between every word, which then reads as a comma after every word. Step 1 (this file, `classify`)
only reads the database: how dense the spaces are per segment and since when the dense pattern
shows up. See docs/nightly/2026-10-22_音訊裁判層級逗號/D_逗號.md.

    uv run python experiments/comma_spaces.py classify
    uv run python experiments/comma_spaces.py rerun     # GPU: FW with word timestamps, +/- hotwords

Step 2 (`rerun`) reruns faster-whisper with the tray's settings and `word_timestamps=True`, once
with the config hotwords and once without, and once more with hotwords but without word
timestamps to time what word timestamps cost. For every CJK space in the rerun's own output it
records the silence between the words on either side (next word start - previous word end).

Writes the segment list to data/logs/review/comma/ (gitignored); prints counts only.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "comma"
HAN = r"[㐀-鿿]"
CJK_SPACE = re.compile(rf"(?<={HAN}) +(?={HAN})")


def rows(con) -> list[dict]:
    out = []
    q = ("SELECT s.job_id, s.segment_index, s.raw_text, s.audio_sec, j.created_at "
         "FROM segments s JOIN jobs j ON j.id = s.job_id WHERE s.raw_text IS NOT NULL")
    for job, idx, raw, sec, created in con.execute(q):
        n_space = len(CJK_SPACE.findall(raw))
        n_han = len(re.findall(HAN, raw))
        out.append({"key": f"{job}:{idx}", "raw": raw, "sec": sec, "created": created or "",
                    "spaces": n_space, "han": n_han})
    return out


def kind(r: dict) -> str:
    """dense: on average a space every <= 3 Han characters (word by word);
    sparse: >= 2 spaces but fewer than that; none / one: fewer than 2."""
    if r["spaces"] < 2:
        return "0-1"
    return "dense" if r["han"] / (r["spaces"] + 1) <= 3 else "sparse"


def classify() -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    rs = rows(con)
    by_month = Counter((r["created"][:7], kind(r)) for r in rs)
    months = sorted({m for m, _ in by_month})
    print(f"共 {len(rs)} 段；≥2 個空格 {sum(kind(r) != '0-1' for r in rs)} 段")
    print("月份 | 段數 | 稀疏 | 密集（平均 ≤3 字一個空格）")
    for m in months:
        tot = sum(v for (mm, _), v in by_month.items() if mm == m)
        print(f"{m} | {tot} | {by_month[(m, 'sparse')]} | {by_month[(m, 'dense')]}")
    OUT.mkdir(parents=True, exist_ok=True)
    picked = [dict(r, kind=kind(r)) for r in rs if kind(r) != "0-1"]
    (OUT / "segments.json").write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")


def rerun(limit: int | None, cfgs: list[str]) -> None:
    import time

    import numpy as np
    import soundfile as sf
    import yaml
    from faster_whisper import WhisperModel

    sys.path.insert(0, str(ROOT / "experiments"))
    from build_audit_page import seg_info

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["asr"]
    segs = json.loads((OUT / "segments.json").read_text(encoding="utf-8"))[:limit]
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    model = WhisperModel(cfg["model_id"], device="cuda", compute_type=cfg["compute_type"])
    out = OUT / "rerun.jsonl"
    done = set()
    if out.exists():
        rows_done = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x]
        done = {(x["key"], x["cfg"]) for x in rows_done}
    hot = cfg["hotwords"]
    runs = {"hot": (hot, True), "nohot": (None, True), "hot_nowt": (hot, False),
            # step 3: the same words without spaces between them
            "hot_dun": (hot.replace(" ", "、"), True), "hot_comma": (hot.replace(" ", "，"), True),
            "hot_nospace": (hot.replace(" ", ""), True)}
    runs = {k: v for k, v in runs.items() if k in cfgs}
    with out.open("a", encoding="utf-8") as f:
        for r in segs:
            info = seg_info(con, r["key"])
            if info is None:
                continue
            try:
                if info["path"] and info["a"] is not None:
                    audio, _ = sf.read(ROOT / info["path"], start=info["a"], stop=info["b"], dtype="float32")
                elif info["legacy"]:
                    audio, _ = sf.read(ROOT / info["legacy"], dtype="float32")
                else:
                    continue
            except (OSError, RuntimeError):
                continue
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            audio = np.asarray(audio, dtype=np.float32)
            for name, (hot, wt) in runs.items():
                if (r["key"], name) in done:
                    continue
                t0 = time.perf_counter()
                segments, _ = model.transcribe(audio, language=cfg["language"], beam_size=cfg["beam_size"],
                                               initial_prompt=cfg["initial_prompt"], hotwords=hot,
                                               word_timestamps=wt)
                segments = list(segments)
                sec = time.perf_counter() - t0
                text = "".join(s.text for s in segments).strip()
                gaps = []
                if wt:
                    words = [w for s in segments for w in (s.words or [])]
                    for prev, w in zip(words, words[1:]):
                        if w.word.startswith(" ") and re.search(HAN + "$", prev.word) \
                                and re.match(" *" + HAN, w.word):
                            gaps.append(round(w.start - prev.end, 3))
                f.write(json.dumps({"key": r["key"], "cfg": name, "text": text, "sec": round(sec, 3),
                                    "spaces": len(CJK_SPACE.findall(text)), "gaps": gaps},
                                   ensure_ascii=False) + "\n")
                f.flush()


PARTICLES = set("呃嗯啊哦喔欸誒唉呀耶嘛吧啦了呢喔齁啦對")
PUNCT = set("，。？！、；：,.?!")


def _boundaries(text: str) -> list[tuple[int, str, str]]:
    """Each CJK space as (number of Han characters before it, char before, char after)."""
    out = []
    for m in CJK_SPACE.finditer(text):
        before = text[: m.start()]
        out.append((len(re.findall(HAN, before)), before[-1], text[m.end()]))
    return out


def _punct_after(text: str) -> set[int]:
    """Han-character counts after which `text` has a punctuation mark."""
    out, n = set(), 0
    for ch in text:
        if re.match(HAN, ch):
            n += 1
        elif ch in PUNCT:
            out.add(n)
    return out


def analyze() -> None:
    """Step 3: candidates against two targets, per space in the rerun with hotwords.

    gap: silence between the words on either side (word_timestamps) >= 0.3 s.
    nohot: the rerun without hotwords has a punctuation mark at the same place (Han
    characters aligned with difflib; only spaces whose surrounding characters line up count)."""
    import difflib

    rows = [json.loads(x) for x in (OUT / "rerun.jsonl").read_text(encoding="utf-8").splitlines() if x]
    by: dict[str, dict] = {}
    for r in rows:
        by.setdefault(r["key"], {})[r["cfg"]] = r
    items = []
    for k, v in by.items():
        if "hot" not in v or "nohot" not in v:
            continue
        hot, nohot = v["hot"]["text"], v["nohot"]["text"]
        ha, na = "".join(re.findall(HAN, hot)), "".join(re.findall(HAN, nohot))
        pos = {}
        for a, b, size in difflib.SequenceMatcher(None, ha, na, autojunk=False).get_matching_blocks():
            for i in range(size + 1):
                pos[a + i] = b + i
        np_ = _punct_after(nohot)
        n_han = len(ha)
        n_sp = v["hot"]["spaces"]
        dense = n_sp >= 2 and n_han / (n_sp + 1) <= 3
        for (i, prev, nxt), gap in zip(_boundaries(hot), v["hot"]["gaps"]):
            # aligned only when the characters on both sides line up in the nohot text
            aligned = i in pos and (i - 1) in pos and (i + 1) in pos and pos[i] - pos[i - 1] == 1 \
                and pos[i + 1] - pos[i] == 1
            items.append({"gap": gap, "nohot": (pos[i] in np_) if aligned else None,
                          "particle": prev in PARTICLES, "dense": dense})
    al = [x for x in items if x["nohot"] is not None]
    print(f"空格 {len(items)} 個；能對齊到不給 hotwords 版本的 {len(al)} 個，其中那邊有標點 {sum(x['nohot'] for x in al)}")
    print("詞間隔 × 不給 hotwords 有標點：")
    for lo, hi in ((0, 0.001), (0.001, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.6), (0.6, 99)):
        xs = [x for x in al if lo <= x["gap"] < hi]
        if xs:
            print(f"  [{lo}, {hi}) 秒：{sum(x['nohot'] for x in xs)}/{len(xs)}")
    rules = {
        "現行：全部換逗號": lambda x: True,
        "全部刪掉": lambda x: False,
        "A：密集段刪、其他換逗號": lambda x: not x["dense"],
        "B：只有語助詞後換逗號": lambda x: x["particle"],
        "C：間隔 ≥0.1 秒換逗號": lambda x: x["gap"] >= 0.1,
        "C：間隔 ≥0.2 秒換逗號": lambda x: x["gap"] >= 0.2,
        "C：間隔 ≥0.3 秒換逗號": lambda x: x["gap"] >= 0.3,
    }
    print("\n做法 | 目標＝不給 hotwords 有標點：保留/目標 誤加/非目標 | 目標＝間隔 ≥0.3 秒：保留/目標 誤加/非目標")
    for name, f in rules.items():
        p1 = [x for x in al if x["nohot"]]
        n1 = [x for x in al if not x["nohot"]]
        p2 = [x for x in items if x["gap"] >= 0.3]
        n2 = [x for x in items if x["gap"] < 0.3]
        print(f"{name} | {sum(map(f, p1))}/{len(p1)} {sum(map(f, n1))}/{len(n1)} | "
              f"{sum(map(f, p2))}/{len(p2)} {sum(map(f, n2))}/{len(n2)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("classify")
    sub.add_parser("analyze")
    r = sub.add_parser("rerun")
    r.add_argument("--limit", type=int)
    r.add_argument("--cfgs", nargs="+", default=["hot", "nohot", "hot_nowt"])
    a = ap.parse_args()
    if a.cmd == "classify":
        classify()
    elif a.cmd == "analyze":
        analyze()
    else:
        rerun(a.limit, a.cfgs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
