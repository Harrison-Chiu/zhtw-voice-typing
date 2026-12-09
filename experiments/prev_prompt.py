"""Lighthouse 2: previous segment's text as prompt (2026-12-09 nightly, task pool 17).

Each VAD segment is transcribed alone; Whisper's own long-form decoding feeds the previous
window's text as the prompt. Here: initial_prompt = base prompt + tail of the previous
segment's output in the same recording, against the base prompt alone.

Segments: audio-judge segments (tier_validate/judge.json, 錯 and 乾淨) that have a previous,
non-empty segment in the same job. Reference: the judge's heard text (M1), compared with
audio_judge_run.light on both sides. Also counts prompt echo (D29 rule) per variant.
CPU int8, 4 threads; time ratio is a proxy (CPU shared).

    uv run python experiments/prev_prompt.py run --n 80
    uv run python experiments/prev_prompt.py score

Output experiments/results/prev_prompt/run.jsonl (gitignored). Stdout: counts.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))

from nbest_candidates import HOTWORDS, JUDGE, PROMPT, heard_texts, lev  # noqa: E402

OUT = ROOT / "experiments" / "results" / "prev_prompt"
TAIL = 40


def prev_text(con, key: str) -> str:
    job, idx = key.split(":")
    r = con.execute(
        "SELECT processed_text FROM segments WHERE job_id = ? AND segment_index = ?",
        (job, int(idx) - 1),
    ).fetchone()
    return (r[0] or "").strip() if r else ""


def run(n: int) -> None:
    import soundfile as sf
    from audio_judge import DB, clip_for
    from faster_whisper import WhisperModel
    from opencc import OpenCC

    judge = json.loads(JUDGE.read_text("utf-8"))
    heard = heard_texts()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    pool = [k for k, v in judge.items() if v[0] in ("錯", "乾淨") and k in heard and prev_text(con, k)]
    err = [k for k in pool if judge[k][0] == "錯"]
    clean = [k for k in pool if judge[k][0] == "乾淨"]
    rng = random.Random(1209)
    keys = rng.sample(err, min(n // 2, len(err))) + rng.sample(clean, min(n - min(n // 2, len(err)), len(clean)))
    rng.shuffle(keys)
    print(f"pool {len(pool)} (錯 {len(err)}, 乾淨 {len(clean)}), running {len(keys)}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "run.jsonl"
    done = set()
    if path.exists():
        done = {json.loads(x)["key"] for x in path.read_text("utf-8").splitlines() if x.strip()}
    model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=4)
    cc = OpenCC("s2t")
    with path.open("a", encoding="utf-8") as f:
        for i, k in enumerate(keys):
            if k in done:
                continue
            wav = clip_for(con, k)[0]
            if wav is None:
                continue
            audio, sr = sf.read(wav, dtype="float32")
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            prev = prev_text(con, k)[-TAIL:]
            rec = {"key": k, "label": judge[k][0], "sec": round(len(audio) / sr, 2), "heard": heard[k]}
            for name, prompt in (("base", PROMPT), ("prev", PROMPT + prev)):
                t0 = time.perf_counter()
                segs, _ = model.transcribe(audio, language="zh", beam_size=5, initial_prompt=prompt, hotwords=HOTWORDS)
                segs = list(segs)
                rec[name] = cc.convert("".join(s.text for s in segs).strip())
                rec[f"dt_{name}"] = round(time.perf_counter() - t0, 3)
                rec[f"fb_{name}"] = any(s.temperature > 0 for s in segs)
            rec["prompt"] = PROMPT + prev
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{i + 1}/{len(keys)} {rec['label']} {rec['sec']}s", flush=True)


def score() -> None:
    import audio_judge_run as ajr

    from asr_input.eval.signals import prompt_echo

    rows = [json.loads(x) for x in (OUT / "run.jsonl").read_text("utf-8").splitlines() if x.strip()]
    print(f"segments {len(rows)}")
    for lab in ("錯", "乾淨", None):
        rs = [r for r in rows if lab is None or r["label"] == lab]
        if not rs:
            continue
        better = worse = same_text = 0
        eb = ep = 0
        for r in rs:
            ref = ajr.light(r["heard"])
            db, dp = lev(ajr.light(r["base"]), ref), lev(ajr.light(r["prev"]), ref)
            better += dp < db
            worse += dp > db
            same_text += r["base"] == r["prev"]
            eb += db
            ep += dp
        echo = sum(bool(prompt_echo(r["prev"], HOTWORDS, r["prompt"])) for r in rs)
        echo_b = sum(bool(prompt_echo(r["base"], HOTWORDS, PROMPT)) for r in rs)
        fb = (sum(r["fb_base"] for r in rs), sum(r["fb_prev"] for r in rs))
        print(f"{lab or '全部'}: {len(rs)} segs, same text {same_text}, prev better {better} / worse {worse}, "
              f"edits to heard base {eb} → prev {ep}; echo base {echo_b} prev {echo}; fallback base {fb[0]} prev {fb[1]}")
    t = (sum(r["dt_base"] for r in rows), sum(r["dt_prev"] for r in rows))
    print(f"CPU time base {t[0]:.0f}s prev {t[1]:.0f}s (ratio {t[1] / t[0]:.3f})")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("--n", type=int, default=80)
    sub.add_parser("score")
    a = ap.parse_args()
    run(a.n) if a.cmd == "run" else score()
    return 0


if __name__ == "__main__":
    sys.exit(main())
