"""Can faster-whisper's own confidence fields separate the listener-labelled errors? (2026-10-20)

If `avg_logprob`, `no_speech_prob` or `compression_ratio` already separate the segments two
second listeners flagged from the clean ones, the tray could check them locally with no
second listener. The DB does not store these fields, so this reruns faster-whisper on the
labelled segments with the settings in config.yaml (model, initial_prompt, hotwords,
beam size, default temperature fallback).

Labels:
- the 44 validation segments of `second_listener.py` (hallucination groups = error,
  normal = clean, gold left out)
- the scan labels of `outlier_vs_listener.py` for the first `--limit` scanned segments

The rerun is not the production output: temperature fallback samples, so the text can
differ from what the tray kept (D22); the rerun text is saved next to the fields.
Results (contain transcripts) go to `experiments/results/fw_confidence/`; the terminal
report prints AUCs only. Needs the GPU (about 2 GB for large-v3-turbo float16).

Usage:
    python experiments/fw_confidence.py --limit 200
    python experiments/fw_confidence.py --limit 200 --report-only
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from outlier_vs_listener import auc, labels  # noqa: E402
from scan_short_segments import population  # noqa: E402
from second_listener import DB, audio_spec, build_set, read_audio  # noqa: E402

OUT = ROOT / "experiments" / "results" / "fw_confidence" / "results.jsonl"
FIELDS = ["min_avg_logprob", "max_no_speech_prob", "max_compression_ratio", "max_temperature"]


def all_labels(conn: sqlite3.Connection, limit: int) -> dict[str, int]:
    lab = labels(conn, limit)
    for it in build_set(conn):
        if it["group"] in ("halluc_case", "halluc_rejected"):
            lab[it["key"]] = 1
        elif it["group"] == "normal":
            lab[it["key"]] = 0
    return lab


def run(conn: sqlite3.Connection, keys: list[str], done: dict[str, dict]) -> None:
    from faster_whisper import WhisperModel

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["asr"]
    model = WhisperModel(cfg["model_id"], device="cuda", compute_type=cfg["compute_type"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for n, key in enumerate(keys, 1):
        if key in done:
            continue
        spec = audio_spec(conn, key)
        if spec is None:
            continue
        audio, _sr = read_audio(spec[0])
        segs, _info = model.transcribe(
            audio.astype(np.float32),
            language=cfg.get("language"),
            beam_size=cfg.get("beam_size", 5),
            initial_prompt=cfg.get("initial_prompt") or None,
            hotwords=cfg.get("hotwords") or None,
        )
        segs = list(segs)
        rec = {"key": key, "text": "".join(s.text for s in segs).strip(), "n_segments": len(segs)}
        if segs:
            rec.update(
                min_avg_logprob=min(s.avg_logprob for s in segs),
                max_no_speech_prob=max(s.no_speech_prob for s in segs),
                max_compression_ratio=max(s.compression_ratio for s in segs),
                max_temperature=max(s.temperature for s in segs),
            )
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        done[key] = rec
        if n % 25 == 0:
            print(f"  {n}/{len(keys)}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--limit", type=int, required=True)
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    lab = all_labels(conn, args.limit)
    done: dict[str, dict] = {}
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["key"]] = r
    if not args.report_only:
        # Every scanned segment, not only the labelled ones: labels grow when AssemblyAI
        # confirms more, and the fields are already there.
        keys = [it["key"] for it in build_set(conn) if it["group"] != "gold"]
        keys += [it["key"] for it in population(conn)[: args.limit]]
        run(conn, keys, done)
    conn.close()

    rows = [(lab[k], done[k]) for k in lab if k in done and "min_avg_logprob" in done[k]]
    empty = sum(1 for k in lab if k in done and "min_avg_logprob" not in done[k])
    y = np.array([r[0] for r in rows])
    print(
        f"有欄位 {len(rows)} 段（錯 {int(y.sum())}、乾淨 {int(len(y) - y.sum())}），重跑後沒有輸出 {empty} 段"
    )
    print("AUC（< 0.5 表示越小越可能錯）：")
    for f in FIELDS:
        print(f"  {f:22} {auc(y, np.array([r[1][f] for r in rows])):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
