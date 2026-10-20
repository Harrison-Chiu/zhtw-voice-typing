"""Whether recognition got worse over time, from what the history already holds (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 18, for TODO 階段 3 item 5 (Harrison
2026-10-12: sometimes accuracy seems lower recently). Per month of `jobs.created_at` (Taiwan time),
from `data/logs/history.sqlite3` (read-only):

- the 747 labelled segments under 3 s: share in the frozen 9.2 strong tier and the proposed strong
  tier (`proposed_tiers.py`). The listeners were run once over all months, so their own errors do
  not drift with the month.
- all segments: share transcribed in 1.5 s or more (D14), fallback used, rejected (D15/D16), empty
  output; for segments of 3 s or more, which have no listener labels: median normalised characters
  per audio second, and share with a looping repeat (the same 4 characters 4 times in a row or more,
  the shape of a decoding loop).
- with `--audio N`: for N segments of 3 s or more per month (fixed seed), the audio features of
  `asr_input.audio.features.basic_features` read from the archived audio: voiced share of the
  segment, characters per voiced second and per estimated syllable. Fewer characters per syllable
  points at dropped words; a lower voiced share with the same characters per voiced second points
  at more pauses in the speech. Only segments cut from a job's whole recording (2026-08-12 on) are
  used: the older per-segment files are padded differently and their voiced share is not
  comparable. `voiced_sec` counts frames within 20 dB of the segment's loud frames, which is
  nearly every frame of a VAD-cut segment, so the silent share (frames more than 35 dB under, or
  under the -50 dB floor) is printed as well; the 35 dB was picked here, not tuned.

    uv run python experiments/accuracy_trend.py [--audio 150]
Counts only; no transcript text is printed or written.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proposed_tiers import proposed_tiers  # noqa: E402
from second_listener import audio_spec, read_audio  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.audio.features import ABS_FLOOR_DB, basic_features, frame_energy_db  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.paths import logs_dir  # noqa: E402

DB = logs_dir() / "history.sqlite3"
S2T = opencc.OpenCC("s2t").convert
SLOW = 1.5
LOOP = re.compile(r"(.{4})\1{3,}")


def month(ts: str) -> str:
    """Taiwan month; October is split at the 12th, the day Harrison raised it."""
    t = datetime.fromisoformat(ts) + timedelta(hours=8)
    m = t.strftime("%Y-%m")
    if m == "2026-10":
        m += " 上" if t.day < 12 else " 下"
    return m


def pct(a: int, n: int) -> str:
    return f"{a}（{100 * a / n:.1f}%）" if n else "-"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", type=int, default=0, help="segments per month for audio features")
    args = ap.parse_args()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    created = dict(con.execute("select id, created_at from jobs"))

    _, meta = load_sources()
    proposed = proposed_tiers()
    lab = defaultdict(Counter)
    for key, m in meta.items():
        b = lab[month(created[key.split(":")[0]])]
        b["n"] += 1
        b["凍結"] += m["tier"] == "strong"
        b["建議"] += proposed[key] == "strong"
    print("< 3 秒的 747 段：強錯的比例")
    print("月份       段數  凍結強錯       建議強錯")
    for mo in sorted(lab):
        b = lab[mo]
        print(f"{mo:10} {b['n']:4d}  {pct(b['凍結'], b['n']):13}  {pct(b['建議'], b['n'])}")

    agg = defaultdict(Counter)
    cps = defaultdict(list)
    longs = defaultdict(list)
    for job, idx, audio, sec, text, fb, md in con.execute(
        "select job_id, segment_index, audio_sec, transcribe_sec, processed_text, fallback,"
        " metadata_json from segments order by job_id, segment_index"
    ):
        g = agg[month(created[job])]
        audio = audio or 0.0
        g["n"] += 1
        g["slow"] += (sec or 0.0) >= SLOW
        g["fallback"] += bool(fb)
        g["rejected"] += bool(json.loads(md or "{}").get("rejected"))
        g["empty"] += not (text or "").strip()
        if audio >= 3.0:
            t = normalize(text or "", S2T)
            g["long"] += 1
            g["loop"] += bool(LOOP.search(t))
            cps[month(created[job])].append(len(t) / audio)
            longs[month(created[job])].append((f"{job}:{idx}", len(t)))
    print("\n全部紀錄")
    print("月份       段數  ≥1.5 秒        fallback  捨棄  空輸出  ≥3 秒段  字／秒中位數  迴圈")
    for mo in sorted(agg):
        g = agg[mo]
        med = f"{statistics.median(cps[mo]):.2f}" if cps[mo] else "-"
        print(
            f"{mo:10} {g['n']:5d}  {pct(g['slow'], g['n']):13}  {g['fallback']:5d}  {g['rejected']:4d}"
            f"  {g['empty']:5d}  {g['long']:6d}  {med:>10}  {g['loop']}"
        )
    if args.audio:
        print(f"\n≥ 3 秒段的音訊特徵（每月抽 {args.audio} 段，中位數）")
        print("月份       段數  有聲比例  靜音比例  字／有聲秒  字／音節  SNR dB")
        rng = random.Random(0)
        for mo in sorted(longs):
            rows = []
            for key, chars in rng.sample(longs[mo], min(args.audio, len(longs[mo]))):
                spec = audio_spec(con, key)
                if spec is None or spec[0]["start"] is None:
                    continue
                wav, sr = read_audio(spec[0])
                f = basic_features(wav, sr)
                energy = frame_energy_db(wav, sr)
                quiet = max(float(statistics.quantiles(energy, n=20)[-1]) - 35, ABS_FLOOR_DB)
                rows.append(
                    (
                        f["voiced_sec"] / (len(wav) / sr),
                        float((energy < quiet).mean()),
                        chars / max(f["voiced_sec"], 0.05),
                        chars / max(f["syllables"], 1),
                        f["snr_db"],
                    )
                )
            if rows:
                med = [statistics.median(r[i] for r in rows) for i in range(5)]
                print(
                    f"{mo:10} {len(rows):4d}  {med[0]:8.2f}  {med[1]:8.2f}  {med[2]:10.2f}"
                    f"  {med[3]:8.2f}  {med[4]:6.1f}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
