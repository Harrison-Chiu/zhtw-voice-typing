"""Does faster-whisper drop words on long segments lately? FW against local Qwen by month (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time items 18 and 19. Item 18 found that from
2026-10-12 on, segments of 3 s or more carry about a tenth fewer characters per second, and the
text and audio features cannot tell dropped words from slower speech. A second listener can: if
Qwen3-ASR 1.7B (run locally) writes as many characters as FW, the speech changed; if FW writes
fewer than Qwen only in the late-October bin, FW drops words.

Baseline: the local Qwen texts already in `data/logs/review/preannotation_*.json` (June to
2026-10-12; those segments were picked as review candidates, so they lean towards hard segments).
FW text is `segments.processed_text` from `data/logs/history.sqlite3` (read-only) for both.

    uv run python experiments/long_segment_qwen.py                # report only, no GPU
    uv run python experiments/long_segment_qwen.py --run          # transcribe what is missing

`--run` needs the GPU: close the tray first (FW in the tray and Qwen 1.7B together do not fit
in 8 GB). It transcribes every segment of 3 s or more in `--month` (default the late-October bin,
232 segments, 36 minutes of audio, about 6 minutes at the RTF 0.145 of
`experiments/results/qwen_size_benchmark_2026-08-18.md`) plus `--control` baseline segments, whose
new Qwen text is compared with the old one to check the run matches the baseline. Texts go to
`experiments/results/long_segment_qwen/qwen.jsonl` (gitignored, contains transcripts), one line
per segment, so an interrupted run resumes. Printed output is counts only.

Segments that went through fallback resegmentation are counted on their own line: their FW
text is the resegmented output, and in July and August they are where FW writes much less than
Qwen; mixed into the month they would hide the trend this is looking for.
"""

from __future__ import annotations

import argparse
import glob
import json
import random
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accuracy_trend import month  # noqa: E402
from second_listener import audio_spec, read_audio  # noqa: E402

from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.paths import logs_dir, project_root  # noqa: E402

DB = logs_dir() / "history.sqlite3"
REVIEW = logs_dir() / "review"
OUT = project_root() / "experiments" / "results" / "long_segment_qwen" / "qwen.jsonl"
S2T = opencc.OpenCC("s2t").convert
MODEL = "Qwen/Qwen3-ASR-1.7B"
LONG = 3.0
RTF = 0.145
DROP = 0.8


def chars(text: str | None) -> int:
    return len(normalize(text or "", S2T))


def baseline() -> dict[str, str]:
    """Local Qwen text per segment key from the preannotation files (later files win)."""
    out = {}
    for path in sorted(glob.glob(str(REVIEW / "preannotation_*.json"))):
        for r in json.loads(Path(path).read_text(encoding="utf-8"))["records"]:
            text = r["texts"].get("qwen")
            if text is not None:
                out[f"{r['job_id']}:{r['segment_index']}"] = text
    return out


def load_new() -> dict[str, str]:
    if not OUT.exists():
        return {}
    rows = (json.loads(line) for line in OUT.read_text(encoding="utf-8").splitlines() if line)
    return {r["key"]: r["text"] for r in rows}


def transcribe(con: sqlite3.Connection, keys: list[str]) -> None:
    from asr_input.asr.qwen import QwenASREngine

    OUT.parent.mkdir(parents=True, exist_ok=True)
    engine = QwenASREngine(model_id=MODEL, device="cuda", language="Chinese")
    engine.load()
    try:
        for i, key in enumerate(keys, start=1):
            spec = audio_spec(con, key)
            if spec is None:
                continue
            audio, sr = read_audio(spec[0])
            text = engine.transcribe(audio, sr)
            with OUT.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "model": MODEL, "text": text}, ensure_ascii=False))
                f.write("\n")
            if i % 20 == 0 or i == len(keys):
                print(f"  {i}/{len(keys)}", flush=True)
    finally:
        engine.unload()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true", help="transcribe missing segments (GPU)")
    ap.add_argument("--month", default="2026-10 下", help="bin label of accuracy_trend.month")
    ap.add_argument("--control", type=int, default=30, help="baseline segments to rerun")
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    created = dict(con.execute("select id, created_at from jobs"))
    segs = {
        f"{j}:{i}": (month(created[j]), a, t, bool(fb))
        for j, i, a, t, fb in con.execute(
            "select job_id, segment_index, audio_sec, processed_text, fallback from segments"
            " where audio_sec >= ?",
            (LONG,),
        )
    }
    old = {k: v for k, v in baseline().items() if k in segs}
    new = load_new()
    target = sorted(k for k, s in segs.items() if s[0] == args.month)
    control = random.Random(0).sample(sorted(old), min(args.control, len(old)))
    missing = [k for k in target + control if k not in new]
    minutes = sum(segs[k][1] for k in missing) / 60
    print(
        f"{args.month} 的 ≥ {LONG:g} 秒段 {len(target)}、對照 {len(control)}；還沒跑 {len(missing)} 段，"
        f"音訊 {minutes:.1f} 分，估計 {minutes * RTF + 0.5:.1f} 分鐘（含載入）"
    )
    if args.run and missing:
        transcribe(con, missing)
        new = load_new()

    by = defaultdict(list)
    for k, text in old.items():
        mo = "fallback 段（各月）" if segs[k][3] else segs[k][0]
        by[mo].append((chars(segs[k][2]), chars(text)))
    for k in target:
        if k in new:
            mo = "fallback 段（本次）" if segs[k][3] else f"{args.month}（本次）"
            by[mo].append((chars(segs[k][2]), chars(new[k])))
    print("\n月份             段數  FW／QW 總字數比  段比中位數  FW 少兩成以上")
    for mo in sorted(by):
        xs = by[mo]
        fw, qw = sum(x[0] for x in xs), sum(x[1] for x in xs)
        drop = sum(x[0] < DROP * x[1] for x in xs)
        med = statistics.median(x[0] / max(x[1], 1) for x in xs)
        print(f"{mo:16} {len(xs):4d}  {fw / max(qw, 1):14.3f}  {med:10.3f}  {drop}")

    pairs = [(chars(new[k]), chars(old[k])) for k in control if k in new]
    if pairs:
        same = sum(a == b for a, b in pairs)
        ratio = sum(a for a, _ in pairs) / max(sum(b for _, b in pairs), 1)
        print(
            f"\n對照 {len(pairs)} 段：本次 Qwen／舊 Qwen 總字數比 {ratio:.3f}，字數相同 {same} 段"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
