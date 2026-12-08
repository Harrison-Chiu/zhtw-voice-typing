"""Small trial of Breeze-ASR-25 against the production faster-whisper model (2026-10-27).

Breeze-ASR-25 (MediaTek Research) is Whisper large-v2 fine-tuned for Taiwanese Mandarin and
Mandarin-English code-switching. The official fp16 safetensors were converted to CTranslate2
float16 (same precision as production) with:

    ct2-transformers-converter --model <hf dir> --output_dir <ct2 dir> --quantization float16 \
        --copy_files tokenizer.json preprocessor_config.json

and are loaded by the same `WhisperFWEngine` the tray uses. Each segment goes straight to
`engine.transcribe` with the production decoding settings: no RMS retry, no resegment fallback,
no D14/D16/D29/D30 rejection, so the raw model behaviour (speed, repetition, prompt echo) shows.

Engines:
- fw: production large-v3-turbo with the config.yaml initial_prompt and hotwords
- breeze: Breeze-ASR-25 without prompt or hotwords
- breeze_prompt: Breeze-ASR-25 with the same prompt and hotwords as fw
- v2 / v3 (and *_prompt): stock Whisper large-v2 (Breeze's base) and large-v3 (turbo's base), to
  tell whether Breeze not looping comes from the fine-tune or from the base model
- fw_noprompt: production turbo without prompt or hotwords, to tell the prompt's share in the loops
- fw_nohot / fw_hotonly: production turbo with only the initial_prompt / only the hotwords
- nemotron35 (2026-10-30): NVIDIA Nemotron 3.5 Transcribe (30B-A4B, BF16 on DeepInfra) through
  OpenRouter with ZDR, default request (no instruction, no language). transcribe_sec is network
  round trip, not model speed. `--groups gold` sends only Harrison's marked segments first
- cohere2 / cohere2_nano (2026-12-08): Cohere Transcribe 2 (2B) and its Nano (450M), conformer
  encoder-decoder ASR, Apache 2.0, through OpenRouter (default request). No ZDR endpoint exists, so
  they run on the gold group only (see NO_ZDR_GOLD_ONLY)
- gemini4h (2026-12-08): Gemini 4 Hydrogen blind dictation with audio_judge.BLIND_PROMPT (ZDR)

Sets, all reused from earlier experiments (nobody labels anything new):
- labelled: the 44-ish segments of `second_listener.build_set` (known hallucinations, normal
  short segments, and Harrison's marks; a mark with a note or verdict ok is the reference)
- mid / long: 3-10 s and >= 10 s segments that already have a local Qwen3-ASR text
  (`experiments/results/long_segment_qwen/qwen.jsonl`), fixed random sample
For segments without a mark the reference is Qwen3-ASR, which is another listener, not the truth.

`long-file` runs the whole `data/test_audio/隊伍簡報日_8分鐘.m4a` without VAD (faster-whisper's
own 30 s windows) to see whether a model collapses on long audio.

Outputs contain transcripts and go to `experiments/results/breeze_asr25/` (gitignored); the
terminal report prints counts only.

    uv run python experiments/breeze_asr25.py run --engines fw breeze breeze_prompt
    uv run python experiments/breeze_asr25.py long-file --engines fw breeze
    uv run python experiments/breeze_asr25.py run --engines fw_noprompt v2 v2_prompt v3 v3_prompt
    uv run python experiments/breeze_asr25.py omni     # needs llama-server with Qwen3-Omni
    uv run python experiments/breeze_asr25.py vad
    uv run python experiments/breeze_asr25.py report
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))

from long_segment_qwen import OUT as QWEN_OUT  # noqa: E402
from long_segment_qwen import S2T  # noqa: E402
from second_listener import DB, audio_spec, build_set, read_audio  # noqa: E402

from asr_input.asr.openrouter import OpenRouterASREngine  # noqa: E402
from asr_input.asr.whisper_fw import WhisperFWEngine  # noqa: E402
from asr_input.eval.metrics import error_rate  # noqa: E402
from asr_input.eval.normalize import STEPS, normalize  # noqa: E402
from asr_input.eval.signals import Segment, scan_segment  # noqa: E402

OUT_DIR = ROOT / "experiments" / "results" / "breeze_asr25"
BREEZE = r"D:\Harrison\Apps_saves\LLM\models\breeze\Breeze-ASR-25-ct2-float16"
# fw / fw_noprompt use config.yaml's model_id; the Systran repos are the official CT2 float16 builds
MODELS = {
    "breeze": BREEZE,
    "v2": "Systran/faster-whisper-large-v2",
    "v3": "Systran/faster-whisper-large-v3",
}
LONG_FILE = ROOT / "data" / "test_audio" / "隊伍簡報日_8分鐘.m4a"
LISTENER_FILE = (
    ROOT / "experiments" / "results" / "second_listener" / ("qwen__qwen3-asr-1.7b+pre-qwen.jsonl")
)
CLOUD = {
    "nemotron35": "nvidia/nemotron-3.5-transcribe",
    "cohere2": "cohere/transcribe-2",
    "cohere2_nano": "cohere/transcribe-2-nano",
}
# OpenRouter lists no zero-data-retention endpoint for Cohere Transcribe 2 (2026-12-08, only
# Cohere's own). Harrison agreed to send gold without ZDR ("Gold 內容我記得沒有敏感資訊對不對？要不然就同意放寬",
# 2026-12-08) after the assistant read the 7 references and found no personal information;
# run() refuses these engines on any other group.
NO_ZDR_GOLD_ONLY = {"cohere2", "cohere2_nano"}
# audio LMs through chat/completions with the blind-dictation prompt of experiments/audio_judge.py
CHAT = {"gemini4h": "google/gemini-4-hydrogen"}
OMNI = "local/qwen3-omni-30b-a3b-q4-nothink"
SAMPLE_N = 15
SEED = 0
# 'repeat' folds repetition loops, which is exactly what this trial looks for
CER_STEPS = tuple(s for s in STEPS if s != "repeat")
CRASH_SIGNALS = {
    "char-repeat",
    "phrase-repeat",
    "dominant-char",
    "prompt-echo",
    "cps-high",
    "cps-low",
    "empty-output",
    "simplified-residual",
}


def asr_cfg() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["asr"]


def build_engine(name: str) -> WhisperFWEngine:
    cfg = asr_cfg()
    base = name.removesuffix("_prompt")
    both = name == "fw" or name.endswith("_prompt")
    return WhisperFWEngine(
        model_id=MODELS.get(base, cfg["model_id"]),
        device="cuda",
        compute_type="float16",
        language=cfg.get("language", "zh"),
        initial_prompt=cfg.get("initial_prompt", "") if both or name == "fw_nohot" else "",
        hotwords=cfg.get("hotwords") if both or name == "fw_hotonly" else None,
        beam_size=cfg.get("beam_size", 5),
        temperature=cfg.get("temperature", [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]),
    )


def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def items(conn: sqlite3.Connection) -> list[dict]:
    listener = {r["key"]: r.get("text") or "" for r in jsonl(LISTENER_FILE)}
    out = []
    for it in build_set(conn):
        ref = it["ref"] if it["ref"] is not None else listener.get(it["key"])
        out.append(
            {
                "set": "labelled",
                "key": it["key"],
                "group": it["group"],
                "ref": ref,
                "ref_kind": "mark" if it["ref"] is not None else "qwen",
            }
        )
    qwen = {r["key"]: r["text"] for r in jsonl(QWEN_OUT) if r.get("text") is not None}
    secs = {}
    for job_id, seg, sec, proc in conn.execute(
        "SELECT job_id, segment_index, audio_sec, processed_text FROM segments"
    ):
        key = f"{job_id}:{seg}"
        if key in qwen and proc:
            secs[key] = sec
    for name, lo, hi in (("mid", 3.0, 10.0), ("long", 10.0, float("inf"))):
        keys = sorted(k for k, s in secs.items() if lo <= s < hi)
        random.Random(SEED).shuffle(keys)
        for key in keys[:SAMPLE_N]:
            out.append(
                {"set": name, "key": key, "group": name, "ref": qwen[key], "ref_kind": "qwen"}
            )
    return out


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


@dataclass
class ChatUsage:
    cost_usd: float | None


class ChatDictation:
    """Blind dictation by an audio LM (OpenRouter chat/completions, ZDR), engine-shaped for run()."""

    def __init__(self, model: str) -> None:
        self.model = model
        self.last_usage: ChatUsage | None = None

    def load(self) -> None:
        from audio_judge import api_key

        self.key = api_key()

    def transcribe(self, audio: np.ndarray) -> str:
        import tempfile

        import soundfile as sf
        from audio_judge import ask

        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "clip.wav"
            sf.write(wav, audio, 16000, subtype="PCM_16")
            r = ask(self.model, wav, None, self.key, timeout=120.0)
        self.last_usage = ChatUsage(r.get("cost"))
        if "error" in r:
            raise RuntimeError(r["error"])
        parsed = r.get("parsed") or {}
        if "heard" not in parsed:
            raise RuntimeError(f"no JSON 'heard' in reply: {r.get('raw', '')[:200]}")
        return parsed["heard"]

    def unload(self) -> None:
        pass


def load(name: str) -> tuple[WhisperFWEngine | OpenRouterASREngine | ChatDictation, dict]:
    if name in CLOUD:
        # no warm-up call: it would be billed and the latency is the network's anyway
        zdr = name not in NO_ZDR_GOLD_ONLY
        engine = OpenRouterASREngine(CLOUD[name], zdr=zdr)
        engine.load()
        return engine, {"model": CLOUD[name], "cloud": True, "zdr": zdr}
    if name in CHAT:
        engine = ChatDictation(CHAT[name])
        engine.load()
        return engine, {"model": CHAT[name], "cloud": True, "zdr": True, "prompt": "BLIND_PROMPT"}
    before = gpu_mib()
    engine = build_engine(name)
    t0 = time.perf_counter()
    engine.load()
    load_sec = time.perf_counter() - t0
    # first call pays CUDA kernel setup; keep it out of the per-segment timings
    engine.transcribe(np.zeros(16000, dtype=np.float32))
    after = gpu_mib()
    vram = after - before if before is not None and after is not None else None
    return engine, {"load_sec": round(load_sec, 2), "vram_mib": vram}


def run(args: argparse.Namespace) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    # keep the frozen set: new marks or Qwen rows since the first run would change the sample
    frozen = OUT_DIR / "items.json"
    if frozen.exists():
        todo = json.loads(frozen.read_text("utf-8"))
    else:
        todo = items(conn)
        frozen.write_text(json.dumps(todo, ensure_ascii=False, indent=1), "utf-8")
    for name in args.engines:
        if name in NO_ZDR_GOLD_ONLY and args.groups != ["gold"]:
            raise SystemExit(f"{name} has no ZDR endpoint: only --groups gold is cleared")
        path = OUT_DIR / f"{name}.jsonl"
        done = {r["key"] for r in jsonl(path) if "text" in r}
        pending = [
            it
            for it in todo
            if it["key"] not in done and (not args.groups or it["group"] in args.groups)
        ]
        if not pending:
            continue
        engine, info = load(name)
        spent = 0.0
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"meta": info, "at": time.strftime("%Y-%m-%d %H:%M")}) + "\n")
            for n, it in enumerate(pending, 1):
                if spent >= args.max_cost:
                    print(f"\ncost cap US${args.max_cost} reached")
                    break
                spec = audio_spec(conn, it["key"])
                if spec is None:
                    continue
                audio, sr = read_audio(spec[0])
                if sr != 16000:
                    raise SystemExit(f"unexpected sample rate {sr}")
                rec = {"key": it["key"], "audio_sec": round(len(audio) / sr, 3)}
                t0 = time.perf_counter()
                try:
                    rec["text"] = engine.transcribe(audio)
                except RuntimeError as exc:  # cloud only; errors are kept so a rerun retries them
                    rec["error"] = str(exc)[:300]
                rec["transcribe_sec"] = round(time.perf_counter() - t0, 3)
                rec["decode"] = getattr(engine, "last_decode", None)
                usage = getattr(engine, "last_usage", None)
                if usage is not None:
                    rec["usage"] = usage.__dict__
                    spent += usage.cost_usd or 0
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                print(f"\r{name} {n}/{len(pending)} US${spent:.4f}", end="", flush=True)
                if "error" in rec:
                    print(f"\n{it['key']} failed: {rec['error'][:160]}")
                    if any(code in rec["error"] for code in ("(401)", "(402)", "(403)")):
                        break
        print()
        engine.unload()


def decode_m4a(path: Path) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def long_file(args: argparse.Namespace) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    audio = decode_m4a(LONG_FILE)
    for name in args.engines:
        engine, info = load(name)
        t0 = time.perf_counter()
        text = engine.transcribe(audio)
        sec = time.perf_counter() - t0
        (OUT_DIR / f"long_file_{name}.json").write_text(
            json.dumps(
                {
                    "meta": info,
                    "audio_sec": round(len(audio) / 16000, 1),
                    "transcribe_sec": round(sec, 2),
                    "text": text,
                    "decode": engine.last_decode,
                },
                ensure_ascii=False,
                indent=1,
            ),
            "utf-8",
        )
        engine.unload()
        print(f"{name}: {sec:.1f} s")


def cer_parts(ref: str, hyp: str) -> tuple[int, int]:
    r = error_rate(normalize(ref, S2T, CER_STEPS), normalize(hyp, S2T, CER_STEPS))
    return r.substitutions + r.deletions + r.insertions, r.ref_length


def crash_hits(row: dict, engine: str) -> set[str]:
    cfg = asr_cfg()
    seg = Segment(
        audio_sec=row["audio_sec"],
        transcribe_sec=row["transcribe_sec"],
        raw_text=row["text"],
        processed_text=row["text"],  # raw on purpose: simplified-residual shows the model script
        hotwords=cfg.get("hotwords") or "",
        initial_prompt=cfg.get("initial_prompt") or "",
    )
    return {h.name for h in scan_segment(seg)} & CRASH_SIGNALS


def report(args: argparse.Namespace) -> None:
    todo = {it["key"]: it for it in json.loads((OUT_DIR / "items.json").read_text("utf-8"))}
    engines = [p.stem for p in sorted(OUT_DIR.glob("*.jsonl"))]
    rows = {e: {r["key"]: r for r in jsonl(OUT_DIR / f"{e}.jsonl") if "text" in r} for e in engines}
    metas = {e: [r["meta"] for r in jsonl(OUT_DIR / f"{e}.jsonl") if "meta" in r] for e in engines}
    groups = sorted({it["group"] for it in todo.values()})

    print("== speed ==")
    for e in engines:
        rs = list(rows[e].values())
        a = sum(r["audio_sec"] for r in rs)
        t = sum(r["transcribe_sec"] for r in rs)
        slow = sum(r["transcribe_sec"] > 1.5 for r in rs)
        m = metas[e][-1] if metas[e] else {}
        print(
            f"{e:14s} n={len(rs):3d} audio={a:7.1f}s transcribe={t:6.1f}s RTF={t / a:.3f} "
            f">1.5s={slow:3d} load={m.get('load_sec')}s vram={m.get('vram_mib')}MiB"
        )
        for lo, hi in ((0, 3), (3, 10), (10, 1e9)):
            sub = [r for r in rs if lo <= r["audio_sec"] < hi]
            if sub:
                ts = sorted(r["transcribe_sec"] for r in sub)
                print(
                    f"    {lo:>2}-{hi if hi < 1e9 else '':<3}s n={len(sub):3d} "
                    f"median={ts[len(ts) // 2]:.2f}s max={ts[-1]:.2f}s "
                    f">1.5s={sum(x > 1.5 for x in ts)}"
                )

    print("\n== error vs reference (errors / reference chars, no repeat folding) ==")
    print("group".ljust(18) + "".join(e.rjust(16) for e in engines))
    for g in groups:
        line = g.ljust(18)
        for e in engines:
            err = n = 0
            for key, it in todo.items():
                if it["group"] == g and key in rows[e] and it["ref"] is not None:
                    x, y = cer_parts(it["ref"], rows[e][key]["text"])
                    err, n = err + x, n + y
            line += (f"{err}/{n}={err / n:.1%}" if n else "-").rjust(16)
        print(line)

    heard = omni_heard()
    if any(v is not None for v in heard.values()):
        print("\n== error vs local Qwen3-Omni blind dictation (errors / its chars) ==")
        print("group".ljust(18) + "".join(e.rjust(16) for e in engines))
        for g in groups:
            line = g.ljust(18)
            for e in engines:
                err = n = 0
                for key, it in todo.items():
                    if it["group"] == g and key in rows[e] and heard.get(key) is not None:
                        x, y = cer_parts(heard[key], rows[e][key]["text"])
                        err, n = err + x, n + y
                line += (f"{err}/{n}" if n else "-").rjust(16)
            print(line)

    print("\n== crash signals (segments) ==")
    for e in engines:
        counts = defaultdict(int)
        for key, r in rows[e].items():
            for h in crash_hits(r, e):
                counts[h] += 1
        temp = sum(
            any(s["temperature"] > 0 for s in (r.get("decode") or {}).get("segments", []))
            for r in rows[e].values()
        )
        print(f"{e:14s} {dict(counts)} temperature_fallback={temp}")

    print("\n== per group: which engine is closer to the reference (segments) ==")
    if "fw" in rows:
        for e in engines:
            if e == "fw":
                continue
            for g in groups:
                better = worse = 0
                for key, it in todo.items():
                    if it["group"] != g or it["ref"] is None:
                        continue
                    if key in rows[e] and key in rows["fw"]:
                        a = cer_parts(it["ref"], rows["fw"][key]["text"])[0]
                        b = cer_parts(it["ref"], rows[e][key]["text"])[0]
                        better += b < a
                        worse += b > a
                print(f"{e:14s} {g:18s} better={better:2d} worse={worse:2d}")

    for p in sorted(OUT_DIR.glob("long_file_*.json")):
        d = json.loads(p.read_text("utf-8"))
        segs = (d["decode"] or {}).get("segments", [])
        hits = crash_hits(
            {"audio_sec": d["audio_sec"], "transcribe_sec": 0, "text": d["text"]}, p.stem
        )
        print(
            f"\n{p.stem}: audio={d['audio_sec']}s transcribe={d['transcribe_sec']}s "
            f"chars={len(d['text'])} windows={len(segs)} "
            f"temp>0={sum(s['temperature'] > 0 for s in segs)} "
            f"max_compression={max((s['compression_ratio'] for s in segs), default=0)} "
            f"signals={sorted(hits)}"
        )


def omni_heard() -> dict[str, str | None]:
    import audio_judge_run as ajr

    runs = ajr.load_runs()
    out = {}
    for key in json.loads((OUT_DIR / "items.json").read_text("utf-8")):
        r = runs.get(ajr._id(OMNI, "m1", key["key"], None)) or {}
        out[key["key"]] = (r.get("parsed") or {}).get("heard")
    return out


def omni(args: argparse.Namespace) -> None:
    """Blind dictation by local Qwen3-Omni (llama-server on :8080, see audio_judge.py) as a second
    reference; answers are cached in data/logs/review/audio_judge/runs.jsonl."""
    import audio_judge_run as ajr
    from audio_judge import clip_for

    conn = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    jobs = []
    for it in json.loads((OUT_DIR / "items.json").read_text("utf-8")):
        wav, _ = clip_for(conn, it["key"])
        if wav is not None:
            jobs.append((OMNI, "m1", it["key"], wav, None))
    ajr.run([OMNI], jobs, workers=1, deadline=3600, per_call=120)


def vad(args: argparse.Namespace) -> None:
    """Silero speech probability over each clip alone (cold state, 512-sample windows). The live
    stream saw the clip with its context, so this is only a rough 'is there speech' check."""
    from asr_input.audio.vad_backend import SileroOnnxVAD

    model = SileroOnnxVAD()
    conn = sqlite3.connect(DB)
    for it in json.loads((OUT_DIR / "items.json").read_text("utf-8")):
        if it["group"] not in ("halluc_case", "halluc_rejected", "normal"):
            continue
        audio, sr = read_audio(audio_spec(conn, it["key"])[0])
        model.reset_states()
        p = np.array([model(audio[i : i + 512], sr) for i in range(0, len(audio) - 511, 512)])
        print(
            f"{it['group']:16s} {len(audio) / sr:5.2f}s max={p.max():.2f} "
            f"mean={p.mean():.2f} >0.5={(p > 0.5).mean():.0%}"
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("run", "long-file"):
        p = sub.add_parser(cmd)
        p.add_argument("--engines", nargs="+", default=["fw", "breeze", "breeze_prompt"])
        p.add_argument("--groups", nargs="+", help="only these item groups (run only)")
        p.add_argument("--max-cost", type=float, default=0.1, help="US$ cap per cloud engine")
    for cmd in ("report", "omni", "vad"):
        sub.add_parser(cmd)
    args = ap.parse_args()
    {"run": run, "long-file": long_file, "report": report, "omni": omni, "vad": vad}[args.cmd](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
