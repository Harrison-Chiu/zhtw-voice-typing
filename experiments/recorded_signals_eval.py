"""Which signals already recorded in history.sqlite3 separate wrong segments? (2026-12-09, B3 step 2)

Plan: docs/nightly/2026-12-09_gold改版與全log偵測/plan.md B3. Unlike experiments/fw_confidence.py
(which re-ran FW), this only reads what the tray recorded at the time, so it is what an app-time
check would see: decode values (2026-10-21 on), audio_features, timing, window count.

Labels: the audio judge on tier segments (data/logs/review/tier_validate/judge.json, made by
experiments/tier_validate.py): 錯 = both judge modes heard >= 2 different Han chars, 乾淨 = neither.
分歧 is left out. The judge is an AI listener, not ground truth (error-labels-plan §9).

For each signal, segments are ranked by it and the top 10% / 20% are flagged; the report gives how
many of the 錯 segments fall in the flagged set (capture) and how many flagged are 乾淨 (false
flags). The denominator is the wrong segments, per CLAUDE.md (target errors, not all segments).
Statistics only on stdout.

    uv run python experiments/recorded_signals_eval.py
    uv run python experiments/recorded_signals_eval.py data/logs/review/daily_judge/judge.json  # after 10-21
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
JUDGE = ROOT / "data" / "logs" / "review" / "tier_validate" / "judge.json"


def windows(segs: list[dict]) -> int:
    n = 1 if segs else 0
    for a, b in zip(segs, segs[1:], strict=False):
        if (a["avg_logprob"], a["temperature"], a["compression_ratio"]) != (
            b["avg_logprob"],
            b["temperature"],
            b["compression_ratio"],
        ):
            n += 1
    return n


def features(seg_meta: dict, attempt_meta: dict, audio_sec: float, ts: float, text: str) -> dict:
    d = (attempt_meta.get("decode") or {}).get("segments") or []
    af = seg_meta.get("audio_features") or {}
    f: dict[str, float] = {}
    if d:
        f["neg_min_logprob"] = -min(s["avg_logprob"] for s in d)
        f["max_temperature"] = max(s["temperature"] for s in d)
        f["max_compression"] = max(s["compression_ratio"] for s in d)
        f["max_no_speech"] = max(s["no_speech_prob"] for s in d)
        f["windows"] = windows(d)
        f["tail_gap_sec"] = audio_sec - d[-1]["end"]
        f["tokens_per_sec"] = sum(s["tokens"] for s in d) / max(audio_sec, 0.1)
    for k in ("snr_db", "clip_ratio", "flatness", "high_band", "pitched_ratio", "crest"):
        if k in af:
            f[k if k != "snr_db" else "neg_snr_db"] = -af[k] if k == "snr_db" else af[k]
    if "syllables" in af and text:
        f["chars_minus_syllables_abs"] = abs(len(text) - af["syllables"]) / max(af["syllables"], 1)
    f["transcribe_sec"] = ts
    f["chars_per_sec"] = len(text) / max(audio_sec, 0.1)
    f["short_audio"] = -audio_sec
    return f


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else JUDGE
    judge = json.loads(path.read_text("utf-8"))
    labels = {k: v[0] for k, v in judge.items() if v[0] in ("錯", "乾淨")}
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = []
    for key, lab in labels.items():
        job, idx = key.split(":")
        r = con.execute(
            "SELECT s.metadata_json, s.audio_sec, s.transcribe_sec, s.processed_text, a.metadata_json "
            "FROM segments s LEFT JOIN asr_attempts a ON a.job_id = s.job_id "
            "AND a.segment_index = s.segment_index AND a.adopted = 1 "
            "WHERE s.job_id = ? AND s.segment_index = ?",
            (job, int(idx)),
        ).fetchone()
        if not r:
            continue
        sm, au, ts, text, am = r
        f = features(json.loads(sm or "{}"), json.loads(am or "{}"), au or 0, ts or 0, text or "")
        rows.append((lab, f))
    n_err = sum(lab == "錯" for lab, _ in rows)
    print(f"judged segments found: {len(rows)} (錯 {n_err}, 乾淨 {len(rows) - n_err})")
    names = sorted({k for _, f in rows for k in f})
    print(f"{'signal':26s} {'have':>5s} {'err':>4s}  top10%: catch/false   top20%: catch/false")
    for name in names:
        have = [(lab, f[name]) for lab, f in rows if name in f]
        errs = sum(lab == "錯" for lab, _ in have)
        if errs < 5 or len(have) < 20:
            continue
        have.sort(key=lambda x: -x[1])
        out = []
        for share in (0.1, 0.2):
            top = have[: max(1, int(len(have) * share))]
            catch = sum(lab == "錯" for lab, _ in top)
            out.append(f"{catch:3d}/{errs:<3d}={catch / errs:4.0%} {len(top) - catch:4d}")
        print(f"{name:26s} {len(have):5d} {errs:4d}  {out[0]}   {out[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
