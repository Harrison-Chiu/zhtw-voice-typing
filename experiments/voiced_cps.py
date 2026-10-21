"""Characters per voiced second as a hallucination check on short segments (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on 「字數對有聲秒數」. The worst single
hallucinations since 2026-09-01 are on segments under 3 s, where `cps-high` does not run
(`CPS_MIN_AUDIO_SEC = 2.0`) and the segment length includes the padding VAD keeps around speech.
This divides the production FW character count by the seconds the voiced-frame mask of
`qwen_fillers_audio.py` marks as speech instead, and compares the tiers of the 2026-10-20 <3 s
segments (not formally frozen yet, roadmap E). No model runs; reads audio and history read-only.

Strong-error segments mix FW writing too much (hallucination) and too little (omission), so they
are also split by FW length against the longest other listener's text.

    uv run python experiments/voiced_cps.py

Prints counts, medians, AUCs and threshold counts only (no text).
"""

from __future__ import annotations

import random
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
import particle_words as pw  # noqa: E402
from particle_agreement import clauses  # noqa: E402
from qwen_fillers_audio import HOP, SR, WIN, qwen_texts, voiced_mask  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from severe_rank import repeat_extra  # noqa: E402
from short_no_hotwords import audio_spec  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.signals import scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
SLOW = {"slow-transcription", "short-audio-slow"}
TIERS = ("strong", "boundary_error", "split", "boundary_other", "clean")


def loud_mask(audio: np.ndarray) -> np.ndarray:
    """The energy half of `voiced_mask` alone (no periodicity), to see if the pitch test is
    what makes the voiced seconds come out short."""
    n, hop = int(WIN * SR), int(HOP * SR)
    if len(audio) < n:
        return np.zeros(0, dtype=bool)
    count = 1 + (len(audio) - n) // hop
    frames = audio[np.arange(n)[None, :] + hop * np.arange(count)[:, None]].astype(np.float64)
    energy = 10 * np.log10(np.maximum(np.mean(frames**2, axis=1), 1e-12))
    return energy > max(float(np.percentile(energy, 95)) - 20, -50.0)


def main() -> int:
    diag, meta = load_sources()
    recs = {f"{r['job_id']}:{r['segment_index']}": r for r in load_segments(DB)}
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    rows = []
    miss = Counter()
    for key in sorted(meta):
        rec = recs.get(key)
        spec = audio_spec(con, key) if rec else None
        if rec is None or spec is None or not (ROOT / spec[0]).exists():
            miss["沒有紀錄或音訊"] += 1
            continue
        text = rec["processed_text"] or ""
        n = len(clauses(text)[0])
        if n == 0:
            miss["FW 空白"] += 1
            continue
        path, s0, s1 = spec
        audio, sr = sf.read(path, start=s0 or 0, stop=s1, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        sec = len(audio) / sr
        voiced = float(voiced_mask(audio).sum() * HOP)
        loud = float(loud_mask(audio).sum() * HOP)
        others = [len(clauses(v)[0]) for k, v in diag[key].items() if k in ("qw", "aa", "f3")]
        tier = meta[key]["tier"]
        if tier == "strong" and others:
            tier = "strong 多寫" if n > max(others) else "strong 少寫或等長"
        rows.append(
            {
                "key": key,
                "tier": tier,
                "base": meta[key]["tier"],
                "n": n,
                "sec": sec,
                "voiced": voiced,
                "cps": n / sec,
                "vcps": n / max(voiced, 0.1),
                "share": voiced / sec,
                "lcps": n / max(loud, 0.1),
                "loop": repeat_extra(text) >= 5,
            }
        )
    print(f"層級段 {len(meta)}，可用 {len(rows)}；略過 {dict(miss)}")

    groups = (
        "strong 多寫",
        "strong 少寫或等長",
        "boundary_error",
        "split",
        "boundary_other",
        "clean",
    )
    print(
        "\n  層級                  段數  段長(中位)  有聲秒(中位)  有聲 0 秒  字/段長(中位)  字/有聲秒(中位)"
    )
    for g in groups:
        v = [r for r in rows if r["tier"] == g]
        if not v:
            continue
        print(
            f"  {g:18} {len(v):6d}  {np.median([r['sec'] for r in v]):10.2f}"
            f"  {np.median([r['voiced'] for r in v]):12.2f}  {sum(r['voiced'] == 0 for r in v):9d}"
            f"  {np.median([r['cps'] for r in v]):13.2f}  {np.median([r['vcps'] for r in v]):15.2f}"
        )

    clean = [r for r in rows if r["tier"] == "clean"]
    rng = random.Random(20261021)
    print("\nAUC（跟乾淨比，值越高越像錯；括號是以段 bootstrap 500 的 95% 區間）")
    print(
        "  比較組                 段數   字/段長            字/有聲秒          有聲比例（越低越像錯）"
    )
    for name, pos in (
        ("strong 多寫", [r for r in rows if r["tier"] == "strong 多寫"]),
        ("strong 全部", [r for r in rows if r["base"] == "strong"]),
        ("strong 裡重複迴圈", [r for r in rows if r["base"] == "strong" and r["loop"]]),
    ):
        if len(pos) < 3:
            continue
        cells = []
        for feat, sign in (("cps", 1), ("vcps", 1), ("share", -1), ("lcps", 1)):
            p = [sign * r[feat] for r in pos]
            q = [sign * r[feat] for r in clean]
            boots = []
            for _ in range(500):
                bp = [rng.choice(p) for _ in p]
                bq = [rng.choice(q) for _ in q]
                boots.append(pw.auc(bp, bq))
            lo, hi = np.percentile(boots, [2.5, 97.5])
            cells.append(f"{pw.auc(p, q):.2f}（{lo:.2f}–{hi:.2f}）")
        print(f"  {name:18} {len(pos):6d}   " + "   ".join(cells))

    print("\n門檻：各層級被標到的段數（字/有聲秒 ≥ t；括號是同時段長 <2 秒、現行 cps-high 不算的）")
    print("  門檻   " + "".join(f"{g:>20}" for g in groups))
    for t in (8, 10, 12, 15, 20):
        cells = []
        for g in groups:
            v = [r for r in rows if r["tier"] == g]
            hit = [r for r in v if r["vcps"] >= t]
            short = sum(r["sec"] < 2 for r in hit)
            cells.append(f"{len(hit)}（{short}）／{len(v)}")
        print(f"  ≥{t:<4d} " + "".join(f"{c:>20}" for c in cells))
    print("\n門檻：字/段長 ≥ t（不限段長；括號是段長 <2 秒的）")
    print("  門檻   " + "".join(f"{g:>20}" for g in groups))
    for t in (6, 8, 10, 12):
        cells = []
        for g in groups:
            v = [r for r in rows if r["tier"] == g]
            hit = [r for r in v if r["cps"] >= t]
            cells.append(f"{len(hit)}（{sum(r['sec'] < 2 for r in hit)}）／{len(v)}")
        print(f"  ≥{t:<4d} " + "".join(f"{c:>20}" for c in cells))
    print(
        "  夠響秒佔段長（中位）："
        + "  ".join(
            f"{g}:{np.median([r['n'] / r['lcps'] / r['sec'] for r in rows if r['tier'] == g]):.2f}"
            for g in groups
        )
    )
    for t in (8, 10):
        hit = [r for r in rows if r["tier"] == "strong 多寫" and r["cps"] >= t]
        print(
            f"  字/段長 ≥{t} 標到的 strong 多寫 {len(hit)} 段裡，重複迴圈（多 ≥5 字）"
            f" {sum(r['loop'] for r in hit)}"
        )
    # Queue burden on the whole history: <2 s segments with FW text, by date (segment length here
    # is history's audio_sec, as `_cps` uses).
    qw = qwen_texts()
    allshort = [
        {**r, "key": k}
        for k, r in recs.items()
        if (r["audio_sec"] or 0) > 0 and r["audio_sec"] < 2 and (r["processed_text"] or "").strip()
    ]
    print(f"\n全部歷史 <2 秒、FW 有文字的段 {len(allshort)}：")
    for t in (8, 10, 12):
        hit = [r for r in allshort if len(clauses(r["processed_text"])[0]) / r["audio_sec"] >= t]
        late = sum((r["created_at"] or "") >= "2026-09-01" for r in hit)
        loop = sum(repeat_extra(r["processed_text"]) >= 5 for r in hit)
        slow = sum(bool({h.name for h in scan_segment(r["_segment"])} & SLOW) for r in hit)
        withq = [r for r in hit if r["key"] in qw]
        qfast = sum(len(clauses(qw[r["key"]])[0]) / r["audio_sec"] >= t / 2 for r in withq)
        print(
            f"  字/段長 ≥{t}：{len(hit)} 段（09-01 後 {late}；重複迴圈 {loop}；轉錄偏慢、D15／D16 會處理 {slow}；"
            f"有 Qwen 的 {len(withq)} 段裡 Qwen 也 ≥{t / 2:g} 字/秒 {qfast}）"
        )
    print("\n對照：現行 cps-high（段長 ≥2 秒且字/段長 >8）")
    print(
        "  "
        + "".join(
            f"{g}:{sum(r['sec'] >= 2 and r['cps'] > 8 for r in rows if r['tier'] == g)}  "
            for g in groups
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
