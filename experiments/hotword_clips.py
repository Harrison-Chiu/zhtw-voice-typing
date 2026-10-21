"""What do 1–3 s clips lose without hotwords when a hotword is really said? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on 「熱詞真的被說到時，1–3 秒片段拿掉
hotwords 的代價」. `short_no_hotwords.py` found no < 3 s segment where FW and a listener both wrote
a hotword, so the cost of dropping hotwords on short segments could not be measured. This cuts
such clips from longer segments instead: segments ≥ 3 s where the production FW text and Qwen
both contain the same config.yaml hotword. Each segment is decoded once on the CPU with the
hotwords and `word_timestamps` to find the hotword; the clip is [hotword start - 0.5 s, hotword
end + 0.5 s], widened to at least 1.2 s and kept inside the segment. The clip is then decoded
with (H) and without (X) the hotwords; the first NOISE clips get a second H as the noise floor.

Limitation: the clips start and end mid-speech, unlike VAD segments, which start and end at pauses.

    CUDA_VISIBLE_DEVICES= uv run python experiments/hotword_clips.py --run
    uv run python experiments/hotword_clips.py          # report from the saved runs

Texts go to `data/logs/review/short_no_hotwords/clips.jsonl` (gitignored); output is counts only.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
import particle_words as pw  # noqa: E402
from qwen_fillers_audio import qwen_texts  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from short_content import f  # noqa: E402
from short_no_hotwords import audio_spec, hotwords  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "short_no_hotwords" / "clips.jsonl"
SR = 16000
PAD = 0.5
MIN_SEC = 1.2
NOISE = 10


def population(words: list[str]) -> list[tuple[str, str]]:
    qw = qwen_texts()
    out = []
    for r in load_segments(DB):
        key = f"{r['job_id']}:{r['segment_index']}"
        if (r["audio_sec"] or 0) < 3 or key not in qw:
            continue
        a, b = f(r["processed_text"] or ""), f(qw[key])
        hit = [w for w in words if w in a and w in b]
        if hit:
            out.append((key, hit[0]))
    return sorted(out)


def clip_bounds(words: list[dict], hot: str, n: int) -> tuple[int, int] | None:
    norm, idx = pw.char_map(words)
    at = norm.find(hot)
    if at < 0 or idx[at] < 0 or idx[at + len(hot) - 1] < 0:
        return None
    t0, t1 = words[idx[at]]["start"] - PAD, words[idx[at + len(hot) - 1]]["end"] + PAD
    if t1 - t0 < MIN_SEC:
        grow = (MIN_SEC - (t1 - t0)) / 2
        t0, t1 = t0 - grow, t1 + grow
    a, b = max(0, int(t0 * SR)), min(n, int(t1 * SR))
    return a, b


def run(todo: list[tuple[str, str]]) -> None:
    from asr_input.asr.whisper_fw import WhisperFWEngine
    from asr_input.config import load_config

    c = load_config()["asr"]
    engines = {}
    for name, hot in (("H", c.get("hotwords")), ("X", None)):
        engines[name] = WhisperFWEngine(
            model_id=c["model_id"],
            device="cpu",
            compute_type="int8",
            language=c.get("language"),
            initial_prompt=c.get("initial_prompt", ""),
            hotwords=hot,
            beam_size=c.get("beam_size", 5),
        )
    engines["H"].load()
    engines["X"]._model = engines["H"]._model  # same weights; only the hotwords differ
    h = engines["H"]
    kw = dict(
        language=h.language,
        beam_size=h.beam_size,
        temperature=h.temperature,
        initial_prompt=h.initial_prompt or None,
        hotwords=h.hotwords or None,
        word_timestamps=True,
    )
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"要跑 {len(todo)} 段", flush=True)
    for n, (key, hot) in enumerate(todo, 1):
        spec = audio_spec(con, key)
        if spec is None:
            continue
        path, a, b = spec
        audio, sr = sf.read(path, start=a or 0, stop=b, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        audio = np.asarray(audio, dtype=np.float32)
        segs = list(h._model.transcribe(audio, **kw)[0])
        words = [
            {"word": w.word, "start": w.start, "end": w.end} for s in segs for w in s.words or []
        ]
        rec = {"key": key, "hot": hot, "full": "".join(w["word"] for w in words)}
        bounds = clip_bounds(words, hot, len(audio)) if sr == SR else None
        if bounds:
            clip = audio[bounds[0] : bounds[1]]
            rec["clip_sec"] = round(len(clip) / SR, 2)
            parts = ["H", "X"] + (["H2"] if n <= NOISE else [])
            for part in parts:
                rec[part] = engines[part[0]].transcribe(clip)
        with OUT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 5 == 0 or n == len(todo):
            print(f"  {n}/{len(todo)}（{(time.time() - t0) / 60:.1f} 分）", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    words = hotwords()
    pop = population(words)
    print(
        f"母體 {len(pop)} 段："
        + "、".join(f"{k} {v}" for k, v in Counter(h for _, h in pop).items())
    )
    done = {}
    if OUT.exists():
        done = {
            json.loads(x)["key"]: json.loads(x)
            for x in OUT.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }
    todo = [p for p in pop if p[0] not in done]
    if args.run and todo:
        run(todo)
        done = {
            json.loads(x)["key"]: json.loads(x)
            for x in OUT.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }
    rows = [done[k] for k, _ in pop if k in done]
    if not rows:
        return 0
    cut = [r for r in rows if "H" in r]
    secs = sorted(r["clip_sec"] for r in cut)
    print(
        f"跑完 {len(rows)} 段；整段 CPU 找到熱詞位置、切出片段 {len(cut)}"
        + (
            f"（片段 {secs[0]:.1f}–{secs[-1]:.1f} 秒，中位 {secs[len(secs) // 2]:.1f}）"
            if secs
            else ""
        )
    )
    h = sum(r["hot"] in f(r["H"]) for r in cut)
    x = sum(r["hot"] in f(r["X"]) for r in cut)
    both = sum(r["hot"] in f(r["H"]) and r["hot"] in f(r["X"]) for r in cut)
    print(f"片段含熱詞：有 hotwords {h}／{len(cut)}，沒有 {x}／{len(cut)}（兩邊都有 {both}）")
    noise = [r for r in cut if "H2" in r]
    if noise:
        print(
            f"雜訊底：H 重跑兩次正規化後相同 {sum(f(r['H']) == f(r['H2']) for r in noise)}／{len(noise)}，"
            f"含熱詞一致 {sum((r['hot'] in f(r['H'])) == (r['hot'] in f(r['H2'])) for r in noise)}／{len(noise)}"
        )
    print(f"H 與 X 正規化後相同 {sum(f(r['H']) == f(r['X']) for r in cut)}／{len(cut)}")
    by = Counter()
    for r in cut:
        by[(r["hot"], r["hot"] in f(r["H"]), r["hot"] in f(r["X"]))] += 1
    print(
        "各熱詞（H 有／X 有）："
        + "；".join(f"{k[0]} {k[1]:d}{k[2]:d}×{v}" for k, v in sorted(by.items()))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
