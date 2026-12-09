"""What do the B9 candidate words cost per segment on the GPU? (2026-12-09 nightly)

Default-on rule for a new signal (Harrison 2026-12-09, soft): extra time <= 10% of the FW
transcription time at both p50 and p95 over 50 segments, VRAM <= +10%, text and
reject/fallback decisions unchanged, and a failure never breaks transcription.

One engine with `asr.candidates` from config.yaml; each segment is transcribed twice in
alternating order: plain (the N-best wrapper swapped out) and with candidates (wrapper in,
plus what streaming.py does after: post-processing each alternative and build_candidates).
Random history segments, so the length mix follows real use. Timings and booleans only
(no text) go to experiments/results/candidates_cost/. Needs the GPU (run via gpu-run).

    python experiments/candidates_cost.py --n 50
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from second_listener import DB, audio_spec, read_audio  # noqa: E402

from asr_input.asr import build_engine  # noqa: E402
from asr_input.config import load_config  # noqa: E402
from asr_input.main import build_pipeline  # noqa: E402
from asr_input.processing.candidates import build_candidates  # noqa: E402

OUT = ROOT / "experiments" / "results" / "candidates_cost" / "timings.jsonl"


def gpu_used_mib() -> int | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        return int(out.split()[0])
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=1209)
    ap.add_argument("--device", default="", help="override asr.device (cpu for a smoke test)")
    a = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    keys = [f"{j}:{s}" for j, s in conn.execute(
        "SELECT job_id, segment_index FROM segments WHERE coalesce(processed_text,'') <> ''")]
    random.Random(a.seed).shuffle(keys)

    cfg = load_config()
    asr_cfg = dict(cfg["asr"])
    asr_cfg.setdefault("candidates", 5)
    if int(asr_cfg["candidates"]) <= 1:
        asr_cfg["candidates"] = 5
    if a.device:
        asr_cfg["device"] = a.device
        asr_cfg["compute_type"] = "int8" if a.device == "cpu" else asr_cfg.get("compute_type")
    before_load = gpu_used_mib()
    engine = build_engine(asr_cfg)
    engine.load()
    after_load = gpu_used_mib()
    wrapper = engine._nbest
    if wrapper is None:
        print("N-best wrapper did not load; nothing to measure")
        return 1
    inner = wrapper._inner
    pipeline = build_pipeline(cfg, include_output=False)

    def plain(audio):
        engine._model.model, engine._nbest = inner, None
        t = time.perf_counter()
        text = engine.transcribe(audio)
        dt = time.perf_counter() - t
        temps = [s["temperature"] for s in (engine.last_decode or {}).get("segments", [])]
        return text, dt, temps

    def with_cands(audio):
        engine._model.model, engine._nbest = wrapper, wrapper
        t = time.perf_counter()
        text = engine.transcribe(audio)
        processed = pipeline.run(text)
        cands = build_candidates(processed, [pipeline.run(x) for x in engine.last_alternatives])
        dt = time.perf_counter() - t
        temps = [s["temperature"] for s in (engine.last_decode or {}).get("segments", [])]
        return text, dt, temps, len(cands)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    peak = after_load or 0
    warm = False
    for i, key in enumerate(keys):
        if len(rows) >= a.n:
            break
        spec = audio_spec(conn, key)
        if spec is None:
            continue
        audio, sr = read_audio(spec[0])
        audio = audio.astype(np.float32)
        if not warm:
            plain(audio)
            with_cands(audio)
            warm = True
        if i % 2:
            p = plain(audio)
            c = with_cands(audio)
        else:
            c = with_cands(audio)
            p = plain(audio)
        # plain timing excludes post-processing; add it so both sides do the same work
        t = time.perf_counter()
        pipeline.run(p[0])
        p_post = time.perf_counter() - t
        used = gpu_used_mib()
        if used:
            peak = max(peak, used)
        row = {
            "audio_sec": round(len(audio) / sr, 3),
            "plain_sec": p[1] + p_post,
            "cand_sec": c[1],
            "beam_both": all(x == 0 for x in p[2] + c[2]),
            "same_text": p[0] == c[0],
            "same_fallback": (max(p[2], default=0) > 0) == (max(c[2], default=0) > 0),
            "spans": c[3],
        }
        rows.append(row)
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    conn.close()

    plain_s = np.array([r["plain_sec"] for r in rows])
    extra = np.array([r["cand_sec"] for r in rows]) - plain_s
    ratio = extra / plain_s
    beam = [r for r in rows if r["beam_both"]]
    print(f"segments {len(rows)}; audio median {np.median([r['audio_sec'] for r in rows]):.2f}s")
    print(f"plain transcribe median {np.median(plain_s):.3f}s p95 {np.percentile(plain_s, 95):.3f}s")
    print(f"extra / plain: p50 {np.median(ratio):.2%}  p95 {np.percentile(ratio, 95):.2%}; "
          f"extra ms p50 {np.median(extra) * 1000:.1f} p95 {np.percentile(extra, 95) * 1000:.1f}")
    print(f"same text: beam-only {sum(r['same_text'] for r in beam)}/{len(beam)}, all {sum(r['same_text'] for r in rows)}/{len(rows)}")
    print(f"same fallback decision {sum(r['same_fallback'] for r in rows)}/{len(rows)}; "
          f"segments with spans {sum(r['spans'] > 0 for r in rows)}")
    print(f"GPU memory (whole card, shared): before load {before_load} MiB, after load {after_load}, peak during run {peak}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
