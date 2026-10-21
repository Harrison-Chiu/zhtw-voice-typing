"""Does padding a short segment with the surrounding pause do what merging does? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on 「<1 秒段只加前後留白、不併段」.
`short_merge.py` (item A) found that decoding a segment under 1 s together with its neighbour
removes most hallucinations and keeps the content, at the cost of waiting for the neighbour. This
decodes, for the same cases, the short segment with up to PAD seconds more audio on each side,
taken only from the pause (clamped to the previous segment's end and the next one's start), and
compares it with the single-segment decode S and the merged extra of `short_merge.py`'s runs.

    CUDA_VISIBLE_DEVICES= uv run python experiments/short_pad.py --run
    uv run python experiments/short_pad.py          # report only
    CUDA_VISIBLE_DEVICES= uv run python experiments/short_pad.py --min-sec 1 --max-sec 3 --run

Texts go to `data/logs/review/short_merge/pad_runs.jsonl` (`pad_runs_1to3.jsonl` for 1–3 s; gitignored); output is counts only.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from short_content import CLASSES, classify, f  # noqa: E402
from short_merge import LISTENERS, cases, done_runs, extra_and_kept, flags, segment_rows  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import distance  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "short_merge" / "pad_runs.jsonl"
PAD = 0.5
SR = 16000


def padded(
    key: str, jobs: dict[str, list[tuple]], frames: int, pad: float = PAD
) -> tuple[int, int]:
    job, idx = key.rsplit(":", 1)
    segs = jobs[job]
    i = [s[0] for s in segs].index(int(idx))
    lo = segs[i - 1][2] if i > 0 else 0
    hi = segs[i + 1][1] if i + 1 < len(segs) else frames
    a, b = segs[i][1], segs[i][2]
    return max(lo, a - int(pad * SR)), min(hi, b + int(pad * SR))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-sec", type=float, default=0.0)
    ap.add_argument("--max-sec", type=float, default=1.0)
    ap.add_argument("--pad", type=float, default=PAD)
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    out = OUT
    if args.min_sec >= 1:
        out = OUT.with_name(f"pad_runs_{args.min_sec:g}to{args.max_sec:g}.jsonl")
    if args.pad != PAD:
        out = out.with_name(f"{out.stem}_p{args.pad:g}.jsonl")
    sources, meta = load_sources()
    keys = sorted(k for k in sources if args.min_sec <= meta[k]["sec"] < args.max_sec)
    random.Random(0).shuffle(keys)
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    jobs = segment_rows(con)
    cs, _ = cases(keys, jobs)
    paths = dict(con.execute("SELECT id, audio_path FROM jobs"))
    done = {}
    if out.exists():
        done = {
            json.loads(x)["key"]: json.loads(x)
            for x in out.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }
    todo = [c for c in cs if c["key"] not in done]
    if args.run and todo:
        from asr_input.asr.whisper_fw import WhisperFWEngine
        from asr_input.config import load_config

        c = load_config()["asr"]
        engine = WhisperFWEngine(
            model_id=c["model_id"],
            device="cpu",
            compute_type="int8",
            language=c.get("language"),
            initial_prompt=c.get("initial_prompt", ""),
            hotwords=c.get("hotwords"),
            beam_size=c.get("beam_size", 5),
        )
        engine.load()
        out.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        print(f"要跑 {len(todo)} 例", flush=True)
        for n, case in enumerate(todo, 1):
            path = ROOT / paths[case["key"].rsplit(":", 1)[0]]
            a, b = padded(case["key"], jobs, sf.info(path).frames, args.pad)
            audio, _ = sf.read(path, start=a, stop=b, dtype="float32", always_2d=False)
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            rec = {
                "key": case["key"],
                "pad_before": round((case["S"][0] - a) / SR, 3),
                "pad_after": round((b - case["S"][1]) / SR, 3),
                "P": engine.transcribe(np.asarray(audio, dtype=np.float32)),
            }
            with out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if n % 10 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)}（{(time.time() - t0) / 60:.1f} 分）", flush=True)
        done = {
            json.loads(x)["key"]: json.loads(x)
            for x in out.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }

    merged = done_runs()
    rows = [
        (done[c["key"]], merged[c["key"]]) for c in cs if c["key"] in done and c["key"] in merged
    ]
    if not rows:
        return 0
    pads = [p["pad_before"] + p["pad_after"] for p, _ in rows]
    print(
        f"案例 {len(rows)}；加的留白合計（中位）{statistics.median(pads):.2f} 秒，<0.2 秒的 {sum(x < 0.2 for x in pads)}"
    )
    by = defaultdict(list)
    for p, m in rows:
        src = sources[p["key"]]
        cls, _ = classify(src)
        s, pp = f(m["S"]), f(p["P"])
        extra, _ = extra_and_kept(f(m["M"]), f(m["N"]), m["side"])
        heard = [src[k] for k in LISTENERS if src.get(k) is not None]
        by[cls].append(
            {
                "s_has": bool(s),
                "p_has": bool(pp),
                "x_has": bool(extra),
                "same": s == pp,
                "d_s": min((distance(s, h, f) for h in heard), default=None),
                "d_p": min((distance(pp, h, f) for h in heard), default=None),
                "d_x": min((distance(extra, h, f) for h in heard), default=None),
                "p_flag": flags(p["P"]),
                "s_flag": flags(m["S"]),
            }
        )

    def med(xs):
        xs = [x for x in xs if x is not None]
        return f"{statistics.median(xs):.2f}" if xs else "—"

    print(
        "\n分類          案例  S 有字  P 有字  併段多出字  P＝S  S→聽者  P→聽者  多出→聽者（距離中位）  重複訊號 S/P"
    )
    for cls in CLASSES:
        vs = by.get(cls, [])
        if not vs:
            continue
        print(
            f"{cls:10} {len(vs):6d}  {sum(v['s_has'] for v in vs):6d}  {sum(v['p_has'] for v in vs):6d}"
            f"  {sum(v['x_has'] for v in vs):10d}  {sum(v['same'] for v in vs):4d}"
            f"  {med([v['d_s'] for v in vs]):>6}  {med([v['d_p'] for v in vs]):>6}  {med([v['d_x'] for v in vs]):>10}"
            f"  {sum(v['s_flag'] for v in vs)}/{sum(v['p_flag'] for v in vs)}"
        )
    for cls in CLASSES:
        vs = by.get(cls, [])
        if vs and all(v["d_s"] is not None for v in vs):
            better = sum(v["d_p"] < v["d_s"] for v in vs)
            worse = sum(v["d_p"] > v["d_s"] for v in vs)
            print(f"  {cls}：P 比 S 更接近聽者 {better}、更遠 {worse}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
