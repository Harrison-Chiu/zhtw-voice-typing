"""離線重播即時串流 VAD：把整段 job FLAC 依原本的參數餵進 StreamingVAD，取回切段與每窗機率。

TODO 階段 3 第 18 項（短段）用：先確認重播切出的段跟當時記錄的 `vad_events` 一致，
之後改參數（例如最短語音長度）重切，才能說差異來自參數而不是重播誤差。

用法：uv run python experiments/vad_replay.py   # 驗證 2026-09-01 後各 job 的重播一致度
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import soundfile as sf

from asr_input.audio.streaming_vad import StreamingVAD
from asr_input.audio.vad_backend import SileroOnnxVAD

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/logs/history.sqlite3"
CHUNK = 1600  # feed size; StreamingVAD re-chunks into 512-sample windows anyway

_MODEL: SileroOnnxVAD | None = None


def model() -> SileroOnnxVAD:
    global _MODEL
    if _MODEL is None:
        _MODEL = SileroOnnxVAD()
    return _MODEL


def params_from(meta: dict) -> dict:
    v, s = meta.get("vad_config", {}), meta.get("streaming_config", {})
    return {
        "threshold": v.get("threshold", 0.5),
        "min_speech_ms": v.get("min_speech_duration_ms", 250),
        "speech_pad_ms": v.get("speech_pad_ms", 100),
        "silence_trigger_ms": s.get("silence_trigger_ms", 1000),
        "silence_min_ms": s.get("silence_min_ms", 300),
        "ramp_start_sec": s.get("ramp_start_sec", 10.0),
        "ramp_end_sec": s.get("ramp_end_sec", 25.0),
        "max_segment_sec": s.get("max_segment_sec", 30.0),
        "min_energy": s.get("min_energy", 0.005),
    }


def replay(audio: np.ndarray, params: dict, vad_cls=StreamingVAD) -> list[dict]:
    """Emitted segments: {start, end, probs, audio_sec}."""
    out: list[dict] = []

    def on_event(ev):  # StreamingVAD reports the emit event right before handing over the audio
        if ev.kind == "emit":
            out.append({"start": ev.start_sample, "end": ev.end_sample, "probs": []})

    def on_seg(_audio, probs):
        out[-1]["probs"] = list(probs)

    vad = vad_cls(on_speech_segment=on_seg, on_decision_event=on_event, **params)
    vad.load(model())
    vad.reset()
    for i in range(0, len(audio), CHUNK):
        vad.feed(audio[i : i + CHUNK])
    vad.flush()
    for seg in out:
        seg["audio_sec"] = round((seg["end"] - seg["start"]) / 16000, 3)
    return out


def jobs(con: sqlite3.Connection, since: str = "2026-09-01"):
    q = "SELECT id, audio_path, metadata_json FROM jobs WHERE created_at >= ? AND audio_path IS NOT NULL ORDER BY created_at"
    for jid, path, meta in con.execute(q, (since,)):
        meta = json.loads(meta or "{}")
        p = Path(path)
        p = p if p.is_absolute() else ROOT / p
        if "vad_events" not in meta or not p.exists():
            continue
        audio, sr = sf.read(p, dtype="float32")
        if sr != 16000:
            continue
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        yield jid, audio, meta


def main() -> None:
    con = sqlite3.connect(DB)
    n_jobs = same_jobs = n_live = matched = 0
    for jid, audio, meta in jobs(con):
        live = [(e["start_sample"], e["end_sample"]) for e in meta["vad_events"] if e["kind"] == "emit"]
        got = [(s["start"], s["end"]) for s in replay(audio, params_from(meta))]
        n_jobs += 1
        n_live += len(live)
        hit = sum(1 for a, b in live if any(abs(a - x) <= 512 and abs(b - y) <= 512 for x, y in got))
        matched += hit
        same_jobs += hit == len(live) == len(got)
    print(f"jobs {n_jobs}，切段完全一致 {same_jobs}；即時段 {n_live}，重播找得到（起訖誤差 ≤1 窗）{matched}")


if __name__ == "__main__":
    main()
