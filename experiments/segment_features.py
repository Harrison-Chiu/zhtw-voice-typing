"""Per-segment feature table for the labelled short segments (2026-10-20).

Feeds `experiments/feature_vs_labels.py`. Plan: docs/nightly/2026-10-20_特徵蒐集/plan.md items 3–4.

Two passes, both resumable:
1. `--rerun` (GPU): faster-whisper with the config.yaml settings plus `word_timestamps=True`,
   keeping the decode summary (`asr_input.asr.whisper_fw.decode_summary`) and word
   probabilities. The rerun is not the tray's decode: fallback samples (D22) and
   word_timestamps changed the text of 1 in 47 greedy segments (`feature_cost.py`), so the
   row records whether the rerun text matches what the tray stored, not the text itself.
2. Features (CPU): audio features (`asr_input.audio.features`), what the DB already has
   (RMS, VAD probabilities of the emitted segment, position and gaps in the job, RMS relative
   to the job median, entry point), text shape features of `outlier_detection.py`, and
   ratios that compare text length with the audio (characters per estimated syllable,
   characters per voiced second).

Keys: the validation set of `second_listener.py` (gold left out) plus the first `--limit`
scanned segments. Output goes under `data/logs/features/` (gitignored); rows carry no text.

Usage:
    python experiments/segment_features.py --limit 50 --rerun
    python experiments/segment_features.py --limit 747
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from outlier_detection import text_features  # noqa: E402
from scan_short_segments import population  # noqa: E402
from second_listener import DB, audio_spec, build_set, norm, read_audio  # noqa: E402

from asr_input.audio import features as af  # noqa: E402

OUT_DIR = ROOT / "data" / "logs" / "features"
RERUN = OUT_DIR / "fw_rerun_2026-10-20.jsonl"
TABLE = OUT_DIR / "segment_features_2026-10-20.jsonl"


def keys_and_text(conn: sqlite3.Connection, limit: int) -> dict[str, str]:
    """Key -> the text the tray stored, for the validation set and the first `limit` scanned."""
    out = {it["key"]: it["local"] for it in build_set(conn) if it["group"] != "gold"}
    out.update({it["key"]: it["local"] for it in population(conn)[:limit]})
    return out


def text_hash(text: str) -> str:
    return hashlib.sha256(norm(text).encode("utf-8")).hexdigest()[:16]


def load(path: Path) -> dict[str, dict]:
    done: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["key"]] = r
    return done


def rerun(conn: sqlite3.Connection, keys: dict[str, str]) -> None:
    from asr_input.asr import build_engine
    from asr_input.asr.whisper_fw import decode_summary
    from asr_input.config import load_config

    engine = build_engine(load_config()["asr"])
    engine.load()
    kw = dict(
        language=engine.language,
        beam_size=engine.beam_size,
        temperature=engine.temperature,
        initial_prompt=engine.initial_prompt or None,
        hotwords=engine.hotwords or None,
        word_timestamps=True,
    )
    done = load(RERUN)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    todo = [k for k in keys if k not in done]
    for n, key in enumerate(todo, 1):
        spec = audio_spec(conn, key)
        if spec is None:
            continue
        audio, _sr = read_audio(spec[0])
        segs = list(engine._model.transcribe(audio.astype(np.float32), **kw)[0])
        text = "".join(s.text for s in segs).strip()
        probs = [w.probability for s in segs for w in (s.words or [])]
        rec = {
            "key": key,
            "same_as_tray": text_hash(text) == text_hash(keys[key]),
            "text_hash": text_hash(text),
            "decode": decode_summary(segs),
            "word_probs": [round(p, 4) for p in probs],
        }
        with RERUN.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        if n % 50 == 0:
            print(f"  rerun {n}/{len(todo)}", flush=True)


def db_features(conn: sqlite3.Connection, key: str) -> dict:
    job_id, seg = key.rsplit(":", 1)
    seg = int(seg)
    rows = conn.execute(
        "SELECT segment_index, start_sample, end_sample, metadata_json FROM segments "
        "WHERE job_id=? ORDER BY segment_index",
        (job_id,),
    ).fetchall()
    job_meta = json.loads(
        conn.execute("SELECT metadata_json FROM jobs WHERE id=?", (job_id,)).fetchone()[0] or "{}"
    )
    by_index = {r[0]: r for r in rows}
    me = by_index.get(seg)
    out: dict = {"n_segments": len(rows), "position": seg, "is_first": seg == 0}
    out["is_last"] = seg == max(by_index)
    out["entry_point"] = job_meta.get("entry_point", "legacy" if not job_meta else "tray")
    if me is None:
        return out
    meta = json.loads(me[3] or "{}")
    rms_all = [json.loads(r[3] or "{}").get("rms") for r in rows]
    rms_all = [x for x in rms_all if x]
    if meta.get("rms"):
        out["rms"] = meta["rms"]
        out["log_rms"] = math.log(meta["rms"])
        if len(rms_all) >= 3:
            out["rel_rms"] = meta["rms"] / statistics.median(rms_all)
    sr = 16000
    if me[1] is not None:
        prev = by_index.get(seg - 1)
        nxt = by_index.get(seg + 1)
        if prev and prev[2] is not None:
            out["gap_prev_sec"] = (me[1] - prev[2]) / sr
        if nxt and nxt[1] is not None:
            out["gap_next_sec"] = (nxt[1] - me[2]) / sr
        for ev in job_meta.get("vad_events", []):
            if ev.get("kind") == "emit" and ev.get("start_sample") == me[1]:
                for f in ("probability_min", "probability_max", "probability_mean"):
                    if ev.get(f) is not None:
                        out[f"vad_{f.split('_')[1]}"] = ev[f]
                out["vad_frames"] = ev.get("probability_count")
                break
    return out


def rerun_features(rec: dict | None, audio_sec: float) -> dict:
    if not rec or not rec["decode"]["segments"]:
        return {"rerun_empty": bool(rec)} if rec else {}
    segs = rec["decode"]["segments"]
    probs = rec["word_probs"]
    out = {
        "rerun_same_as_tray": rec["same_as_tray"],
        "min_avg_logprob": min(s["avg_logprob"] for s in segs),
        "max_temperature": max(s["temperature"] for s in segs),
        "max_compression_ratio": max(s["compression_ratio"] for s in segs),
        "n_decode_segments": len(segs),
        "tokens": sum(s["tokens"] for s in segs),
        "end_over_audio": max(s["end"] for s in segs) / audio_sec if audio_sec else 0.0,
        "first_start_sec": segs[0]["start"],
    }
    if probs:
        out["min_word_prob"] = min(probs)
        out["mean_word_prob"] = float(np.mean(probs))
        out["low_word_share"] = float(np.mean(np.array(probs) < 0.5))
    return out


def build_table(conn: sqlite3.Connection, keys: dict[str, str]) -> None:
    reruns = load(RERUN)
    done = load(TABLE)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, text in keys.items():
        if key in done:
            continue
        spec = audio_spec(conn, key)
        if spec is None:
            continue
        audio, sr = read_audio(spec[0])
        audio = audio.astype(np.float32)
        sec = len(audio) / sr
        row: dict = {"key": key, "audio_sec": sec, "tray_text_hash": text_hash(text)}
        row.update(af.basic_features(audio, sr))
        row.update(af.spectral_features(audio, sr))
        row.update(af.pitch_features(audio, sr))
        row.update(db_features(conn, key))
        tf = text_features(text, sec)
        row.update({k: v for k, v in tf.items()})
        chars = len(norm(text))
        row["chars"] = chars
        row["chars_per_syllable"] = chars / max(row["syllables"], 1)
        row["chars_per_voiced_sec"] = chars / max(row["voiced_sec"], 0.05)
        row["voiced_share"] = row["voiced_sec"] / sec if sec else 0.0
        row.update(rerun_features(reruns.get(key), sec))
        with TABLE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--limit", type=int, required=True)
    ap.add_argument("--rerun", action="store_true", help="run the GPU pass first")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    keys = keys_and_text(conn, args.limit)
    if args.rerun:
        rerun(conn, keys)
    build_table(conn, keys)
    conn.close()

    rows = list(load(TABLE).values())
    rows = [r for r in rows if r["key"] in keys]
    print(f"特徵表 {len(rows)} 段（目標 {len(keys)}）")
    numeric = sorted({k for r in rows for k, v in r.items() if isinstance(v, (int, float))})
    print(f"{'欄位':24} {'有值':>5} {'p10':>9} {'p50':>9} {'p90':>9} {'不同值':>6}")
    for k in numeric:
        vals = np.array([float(r[k]) for r in rows if isinstance(r.get(k), (int, float))])
        p10, p50, p90 = np.percentile(vals, [10, 50, 90])
        print(f"{k:24} {len(vals):5d} {p10:9.3f} {p50:9.3f} {p90:9.3f} {len(set(vals)):6d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
