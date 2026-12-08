"""Local trial of Cohere Transcribe 2 and Transcribe 2 Nano on the gold segments (2026-12-08).

Cohere Transcribe 2 (2B) and Nano (450M) are conformer encoder-decoder ASR models, Apache 2.0
(HF `CohereLabs/cohere-transcribe-2.0`, `-nano`). They need transformers from git main while the
project locks 4.57.6, so they run in their own venv `.venv-cohere` (torch cu128, transformers main,
accelerate, librosa, soundfile).

- `run` (.venv-cohere): transcribes the gold wavs that `lfm3_audio.py export` wrote to
  `experiments/results/lfm3_audio/` (gitignored, Harrison's voice) with the model card's settings
  (bf16, greedy, language zh) and appends rows to `experiments/results/breeze_asr25/<engine>.jsonl`,
  so `breeze_asr25.py report` compares them with fw and the cloud runs
- `speed` (either venv): latency of one call on clips cut to fixed lengths from the gold wavs,
  median of several runs, for Cohere (.venv-cohere) or the production fw (project venv), so both
  are timed on the same audio on this GPU. Writes `experiments/results/cohere_local/speed.jsonl`

Each segment goes straight to the model: no OpenCC, no punctuation step, no rejection rules
(report converts to Traditional before CER, so Simplified output is not counted wrong).

    uv run python experiments/lfm3_audio.py export          # only if the wavs are missing
    .venv-cohere\\Scripts\\python.exe experiments/cohere_local.py run --engine cohere2_local
    .venv-cohere\\Scripts\\python.exe experiments/cohere_local.py run --engine cohere2_nano_local
    .venv-cohere\\Scripts\\python.exe experiments/cohere_local.py speed --engine cohere2_nano_local
    uv run python experiments/cohere_local.py speed --engine fw
    uv run python experiments/breeze_asr25.py report
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

# The model config asks transformers to fetch optimized layers from the HF kernels-community repos
# at load time; on this machine they fail (no triton on Windows) and they are extra downloaded code,
# so they stay off. Timings are therefore plain PyTorch, not the best case.
os.environ.setdefault("USE_HUB_KERNELS", "NO")

ROOT = Path(__file__).resolve().parents[1]
AUDIO_DIR = ROOT / "experiments" / "results" / "lfm3_audio"
OUT_DIR = ROOT / "experiments" / "results" / "breeze_asr25"
SPEED_OUT = ROOT / "experiments" / "results" / "cohere_local" / "speed.jsonl"
# engine -> (HF repo, transcript_mode)
ENGINES = {
    "cohere2_local": ("CohereLabs/cohere-transcribe-2.0", "verbatim"),
    "cohere2_nano_local": ("CohereLabs/cohere-transcribe-2.0-nano", "verbatim"),
    "cohere2_clean_local": ("CohereLabs/cohere-transcribe-2.0", "clean"),
}
CLIP_SEC = (1, 2, 3, 5, 8, 12, 20)


def wav_name(key: str) -> str:
    return key.replace(":", "_") + ".wav"


def gpu_mib() -> int | None:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return int(r.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def read_wav(path: Path) -> np.ndarray:
    import soundfile as sf

    audio, sr = sf.read(path, dtype="float32")
    if sr != 16000:
        raise SystemExit(f"unexpected sample rate {sr}")
    return audio


def cohere(engine: str):
    """Load a Cohere model; return (transcribe(audio)->str, meta)."""
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    repo, mode = ENGINES[engine]
    before = gpu_mib()
    t0 = time.perf_counter()
    processor = AutoProcessor.from_pretrained(repo)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        repo, dtype=torch.bfloat16, device_map="cuda"
    ).eval()
    load_sec = time.perf_counter() - t0

    def transcribe(audio: np.ndarray) -> str:
        inputs = processor.apply_transcription_request(audio, language="zh", transcript_mode=mode)
        inputs = inputs.to(model.device, dtype=model.dtype)
        with torch.no_grad():
            out = model.generate(**inputs)
        return processor.decode(
            out, skip_special_tokens=True, audio_chunk_index=inputs["audio_chunk_index"]
        )[0].strip()

    # first call pays CUDA kernel setup; keep it out of the timings
    transcribe(np.zeros(16000, dtype=np.float32))
    after = gpu_mib()
    meta = {
        "model": repo,
        "transcript_mode": mode,
        "language": "zh",
        "load_sec": round(load_sec, 2),
        "vram_mib": after - before if before is not None and after is not None else None,
        "peak_alloc_mib": round(torch.cuda.max_memory_allocated() / 2**20),
        "torch": torch.__version__,
        "hub_kernels": os.environ["USE_HUB_KERNELS"],
    }
    return transcribe, meta


def fw():
    """The production engine with config.yaml's prompt and hotwords (same as breeze_asr25 'fw')."""
    sys.path.insert(0, str(ROOT / "experiments"))
    sys.path.insert(0, str(ROOT / "scripts"))
    from breeze_asr25 import build_engine

    before = gpu_mib()
    engine = build_engine("fw")
    engine.load()
    engine.transcribe(np.zeros(16000, dtype=np.float32))
    after = gpu_mib()
    vram = after - before if before is not None and after is not None else None
    return engine.transcribe, {"model": "fw (config.yaml)", "vram_mib": vram}


def run(args: argparse.Namespace) -> None:
    index = json.loads((AUDIO_DIR / "index.json").read_text("utf-8"))
    path = OUT_DIR / f"{args.engine}.jsonl"
    done = set()
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            r = json.loads(line)
            if "text" in r:
                done.add(r["key"])
    pending = [it for it in index if it["key"] not in done]
    if not pending:
        print("nothing to do")
        return
    transcribe, meta = cohere(args.engine)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"meta": meta, "at": time.strftime("%Y-%m-%d %H:%M")}) + "\n")
        for n, it in enumerate(pending, 1):
            audio = read_wav(AUDIO_DIR / wav_name(it["key"]))
            t1 = time.perf_counter()
            text = transcribe(audio)
            rec = {
                "key": it["key"],
                "audio_sec": it["audio_sec"],
                "text": text,
                "transcribe_sec": round(time.perf_counter() - t1, 3),
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{args.engine} {n}/{len(pending)} {rec['transcribe_sec']}s", flush=True)
    print(json.dumps(meta))


def speed(args: argparse.Namespace) -> None:
    index = json.loads((AUDIO_DIR / "index.json").read_text("utf-8"))
    longest = max(index, key=lambda it: it["audio_sec"])
    source = read_wav(AUDIO_DIR / wav_name(longest["key"]))
    transcribe, meta = fw() if args.engine == "fw" else cohere(args.engine)
    rows = []
    for sec in CLIP_SEC:
        if sec * 16000 > len(source):
            continue
        clip = source[: sec * 16000]
        times = []
        for _ in range(args.repeat):
            t0 = time.perf_counter()
            transcribe(clip)
            times.append(time.perf_counter() - t0)
        rows.append(
            {
                "clip_sec": sec,
                "median_sec": round(statistics.median(times), 3),
                "min_sec": round(min(times), 3),
                "max_sec": round(max(times), 3),
            }
        )
        print(f"{args.engine} {sec:>2}s clip: median {rows[-1]['median_sec']}s", flush=True)
    SPEED_OUT.parent.mkdir(parents=True, exist_ok=True)
    with SPEED_OUT.open("a", encoding="utf-8") as f:
        rec = {
            "engine": args.engine,
            "meta": meta,
            "repeat": args.repeat,
            "rows": rows,
            "at": time.strftime("%Y-%m-%d %H:%M"),
        }
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(meta))


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--engine", choices=sorted(ENGINES), default="cohere2_local")
    p = sub.add_parser("speed")
    p.add_argument("--engine", choices=sorted(ENGINES) + ["fw"], default="cohere2_nano_local")
    p.add_argument("--repeat", type=int, default=5)
    args = ap.parse_args()
    {"run": run, "speed": speed}[args.cmd](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
