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


def rerun(limit: int | None) -> None:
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
    runs = {"hot": (cfg["hotwords"], True), "nohot": (None, True), "hot_nowt": (cfg["hotwords"], False)}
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


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("classify")
    r = sub.add_parser("rerun")
    r.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.cmd == "classify":
        classify()
    else:
        rerun(a.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
