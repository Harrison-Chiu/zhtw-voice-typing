"""How much time do the low-cost features add per segment, relative to transcription? (2026-10-20)

Rule for adding a feature to the tray log: its per-segment time stays at or under 10% of that
segment's transcription time (Harrison 2026-10-20 「嗯好，10%以下就加」). Compares median and p90
of the ratio over random history segments, so the sample follows the real length mix.

Also checks on the real model what the unit tests check on a fake one: `engine.last_decode`
has sane values (avg_logprob < 0, end <= audio length, tokens > 0).

Candidates:
- `asr_input.audio.features`: basic (energy, voiced seconds, syllable estimate, SNR, clipping),
  spectral (flatness, high band), pitch (autocorrelation)
- faster-whisper `word_timestamps=True` (word-level probabilities): one extra transcribe with
  the same settings, timed against the plain one

Writes timings only (no text) to `experiments/results/feature_cost/`. Needs the GPU.

Usage:
    python experiments/feature_cost.py --n 50
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from second_listener import DB, audio_spec, read_audio  # noqa: E402

from asr_input.asr import build_engine  # noqa: E402
from asr_input.audio import features  # noqa: E402
from asr_input.config import load_config  # noqa: E402

OUT = ROOT / "experiments" / "results" / "feature_cost" / "timings.jsonl"
FEATURES = {
    "basic": features.basic_features,
    "spectral": features.spectral_features,
    "pitch": features.pitch_features,
}


def timed(fn, *args, repeat: int = 1, **kwargs):
    best = None
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn(*args, **kwargs)
        dt = time.perf_counter() - t
        best = dt if best is None else min(best, dt)
    return out, best


def check_decode(decode: dict | None, audio_sec: float) -> list[str]:
    problems = []
    if decode is None:
        return ["last_decode is None"]
    for s in decode["segments"]:
        if not s["avg_logprob"] < 0:
            problems.append(f"avg_logprob {s['avg_logprob']}")
        if s["end"] > audio_sec + 0.5:
            problems.append(f"end {s['end']} > audio {audio_sec:.2f}")
        if s["tokens"] <= 0:
            problems.append("tokens 0")
        if not isinstance(s["temperature"], (int, float)):
            problems.append(f"temperature {s['temperature']!r}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    keys = [
        f"{j}:{s}"
        for j, s in conn.execute(
            "SELECT job_id, segment_index FROM segments WHERE coalesce(processed_text,'') <> ''"
        )
    ]
    random.Random(args.seed).shuffle(keys)

    cfg = load_config()
    engine = build_engine(cfg["asr"])
    engine.load()
    model = engine._model
    kw = dict(
        language=engine.language,
        beam_size=engine.beam_size,
        temperature=engine.temperature,
        initial_prompt=engine.initial_prompt or None,
        hotwords=engine.hotwords or None,
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows, empty_decode = [], 0
    warm = False
    for key in keys:
        if len(rows) >= args.n:
            break
        spec = audio_spec(conn, key)
        if spec is None:
            continue
        audio, sr = read_audio(spec[0])
        audio = audio.astype(np.float32)
        if not warm:
            engine.transcribe(audio)
            warm = True
        sec = len(audio) / sr
        _text, t_asr = timed(engine.transcribe, audio)
        decode = engine.last_decode
        if not decode or not decode["segments"]:
            empty_decode += 1
        # end > audio length is not a logging bug: FW placed text past the audio's end,
        # which is itself a candidate hallucination signal (end_over_audio below).
        problems = check_decode(decode, sec) if decode and decode["segments"] else []

        def words():
            segs = list(model.transcribe(audio, word_timestamps=True, **kw)[0])
            return "".join(s.text for s in segs).strip(), max(s.temperature for s in segs or [0])

        (w_text, w_temp), t_words = timed(words)
        row = {"key": key, "audio_sec": round(sec, 3), "asr_sec": t_asr, "words_sec": t_words}
        # Does word_timestamps change the text? Only comparable when neither run sampled.
        plain_temp = max((s["temperature"] for s in decode["segments"]), default=0)
        row["words_same_text"] = w_text == _text
        row["greedy_both"] = plain_temp == 0 and w_temp == 0
        row["end_over_audio"] = max((s["end"] for s in decode["segments"]), default=0) / sec
        for name, fn in FEATURES.items():
            _, row[f"{name}_sec"] = timed(fn, audio, sr, repeat=3)
        row["problems"] = problems
        rows.append(row)
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    conn.close()

    print(f"段數 {len(rows)}，解碼沒有 segment 的 {empty_decode} 段")
    bad = [r for r in rows if r["problems"]]
    print(f"decode 欄位有問題的 {len(bad)} 段：{[r['problems'] for r in bad][:5]}")
    secs = np.array([r["audio_sec"] for r in rows])
    asr = np.array([r["asr_sec"] for r in rows])
    print(f"音訊秒數 中位 {np.median(secs):.2f}、p90 {np.percentile(secs, 90):.2f}")
    print(f"轉錄秒數 中位 {np.median(asr):.3f}、p90 {np.percentile(asr, 90):.3f}")
    greedy = [r for r in rows if r["greedy_both"]]
    print(
        f"word_timestamps 文字相同：全部 {sum(r['words_same_text'] for r in rows)}/{len(rows)}，"
        f"兩次都沒退回取樣的 {sum(r['words_same_text'] for r in greedy)}/{len(greedy)}"
    )
    total = sum(np.array([r[f"{n}_sec"] for r in rows]) for n in FEATURES) / asr
    print(f"三組音訊特徵合計 ÷ 轉錄時間：中位 {np.median(total):.2%}、p90 {np.percentile(total, 90):.2%}")
    print("每段增加時間 ÷ 轉錄時間（中位／p90），絕對毫秒（中位／p90）：")
    for name in [*FEATURES, "words"]:
        if name == "words":
            extra = np.array([r["words_sec"] for r in rows]) - asr
        else:
            extra = np.array([r[f"{name}_sec"] for r in rows])
        ratio = extra / asr
        print(
            f"  {name:9} {np.median(ratio):7.2%} / {np.percentile(ratio, 90):7.2%}   "
            f"{np.median(extra) * 1000:8.2f} / {np.percentile(extra, 90) * 1000:8.2f} ms"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
