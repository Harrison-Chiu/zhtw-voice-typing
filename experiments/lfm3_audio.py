"""Small trial of LiquidAI LFM3-Audio-2B on the gold segments (2026-11-11).

LFM3-Audio-2B (2026-10-27) is a 2B end-to-end audio LM; transcription is the system prompt
`Perform ASR in <language>.`. It needs transformers>=5.20.2 while the project locks 4.57.6, so it
runs in its own venv `.venv-lfm3` (torch cu128, transformers, accelerate, librosa, soundfile).
The two halves run in different venvs:

- `export` (project venv): writes the frozen items of `breeze_asr25.py` (default: group gold) as
  16 kHz wav to `experiments/results/lfm3_audio/` (gitignored, Harrison's voice)
- `run` (.venv-lfm3): transcribes those wavs with the model card's ASR settings (bf16, greedy,
  text only) and appends rows to `experiments/results/breeze_asr25/<engine>.jsonl`, the same format
  as the other engines, so `breeze_asr25.py report` compares it with fw

Each segment goes straight to the model: no OpenCC, no punctuation step, no D14/D16/D29/D30
rejection (report converts to Traditional before CER, so Simplified output is not counted wrong).

    uv run python experiments/lfm3_audio.py export
    .venv-lfm3\\Scripts\\python.exe experiments/lfm3_audio.py run --limit 1
    .venv-lfm3\\Scripts\\python.exe experiments/lfm3_audio.py run
    uv run python experiments/breeze_asr25.py report
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ITEMS = ROOT / "experiments" / "results" / "breeze_asr25" / "items.json"
OUT_DIR = ROOT / "experiments" / "results" / "breeze_asr25"
AUDIO_DIR = ROOT / "experiments" / "results" / "lfm3_audio"
MODEL_ID = "LiquidAI/LFM3-Audio-2B"
PROMPTS = {
    "lfm3": "Perform ASR in Chinese.",
    "lfm3_auto": "Perform ASR.",
    # off-template language names (the card only promises English names of its 18 languages),
    # tried 2026-11-11 to see whether the LM side follows a script request
    "lfm3_trad": "Perform ASR in Traditional Chinese.",
    "lfm3_zhtw": "Perform ASR in zh-TW.",
    "lfm3_tw": "Perform ASR in Taiwanese Mandarin.",
}


def wav_name(key: str) -> str:
    return key.replace(":", "_") + ".wav"


def export(args: argparse.Namespace) -> None:
    import sqlite3

    import soundfile as sf

    sys.path.insert(0, str(ROOT / "experiments"))
    sys.path.insert(0, str(ROOT / "scripts"))
    from second_listener import DB, audio_spec, read_audio

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    todo = [it for it in json.loads(ITEMS.read_text("utf-8")) if it["group"] in args.groups]
    index = []
    for it in todo:
        spec = audio_spec(conn, it["key"])
        if spec is None:
            continue
        audio, sr = read_audio(spec[0])
        if sr != 16000:
            raise SystemExit(f"unexpected sample rate {sr}")
        sf.write(AUDIO_DIR / wav_name(it["key"]), audio, sr)
        index.append({"key": it["key"], "audio_sec": round(len(audio) / sr, 3)})
    (AUDIO_DIR / "index.json").write_text(json.dumps(index, indent=1), "utf-8")
    print(f"exported {len(index)} segments")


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


def run(args: argparse.Namespace) -> None:
    import torch
    from transformers import AutoModelForMultimodalLM, AutoProcessor

    index = json.loads((AUDIO_DIR / "index.json").read_text("utf-8"))
    path = OUT_DIR / f"{args.engine}.jsonl"
    done = set()
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            r = json.loads(line)
            if "text" in r:
                done.add(r["key"])
    pending = [it for it in index if it["key"] not in done][: args.limit]
    if not pending:
        print("nothing to do")
        return

    before = gpu_mib()
    t0 = time.perf_counter()
    # trust_remote_code: the official LiquidAI repo's model/processor code, as in the model card
    model = AutoModelForMultimodalLM.from_pretrained(
        MODEL_ID, dtype=torch.bfloat16, device_map="cuda", trust_remote_code=True
    ).eval()
    processor = AutoProcessor.from_pretrained(MODEL_ID, trust_remote_code=True)
    load_sec = time.perf_counter() - t0

    def transcribe(wav: Path) -> str:
        conversation = [
            {"role": "system", "content": PROMPTS[args.engine]},
            {"role": "user", "content": [{"type": "audio", "audio": str(wav)}]},
        ]
        inputs = processor.apply_chat_template(
            conversation,
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
        ).to("cuda")
        with torch.no_grad():
            out = model.generate(
                **inputs,
                max_new_tokens=args.max_new_tokens,
                suppress_mixed=True,
                suppress_audio_out=True,
                return_dict_in_generate=True,
            )
        return processor.decode(
            out.sequences[0, inputs["input_ids"].shape[1] :], skip_special_tokens=True
        ).strip()

    # first call pays CUDA kernel setup; keep it out of the per-segment timings
    transcribe(AUDIO_DIR / wav_name(pending[0]["key"]))
    after = gpu_mib()
    meta = {
        "model": MODEL_ID,
        "prompt": PROMPTS[args.engine],
        "load_sec": round(load_sec, 2),
        "vram_mib": after - before if before is not None and after is not None else None,
        "peak_alloc_mib": round(torch.cuda.max_memory_allocated() / 2**20),
        "torch": torch.__version__,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"meta": meta, "at": time.strftime("%Y-%m-%d %H:%M")}) + "\n")
        for n, it in enumerate(pending, 1):
            t1 = time.perf_counter()
            text = transcribe(AUDIO_DIR / wav_name(it["key"]))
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


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export")
    p.add_argument("--groups", nargs="+", default=["gold"])
    p = sub.add_parser("run")
    p.add_argument("--engine", choices=sorted(PROMPTS), default="lfm3")
    p.add_argument("--limit", type=int)
    p.add_argument("--max-new-tokens", type=int, default=256)
    args = ap.parse_args()
    {"export": export, "run": run}[args.cmd](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
