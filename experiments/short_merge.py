"""If VAD had not cut a short segment off, would faster-whisper still hallucinate on it? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/plan.md item A. Segments under 1 s carry most of the
hallucination signals (docs/nightly/2026-10-20_正規化/report.md), and almost all of them have a
neighbour in the same recording. For each short segment this transcribes, on the CPU with the
config.yaml settings, three pieces of the recording's audio: the short segment alone (S), its
neighbour alone (N) and both together with the pause between them (M; the previous segment when
there is one, otherwise the next). The part of M that N does not account for is what the merged
decode wrote for the short segment ("extra"); it is compared with what S wrote, and both with the
other listeners of that segment (Qwen, AssemblyAI, fish-audio, from `source_styles.load_sources`).

Classes of `short_content.classify` split the cases: where every listener is empty, a good merge
leaves extra empty; where the listeners agree with FW, a good merge keeps the content. N kept is the
share of N's characters M still has, so a merge that damages the neighbour shows up too.

The tool is not the tray: CPU int8 instead of GPU float16, no tray retries, and temperature
fallback samples (D22). So both S and M are rerun here; the first NOISE cases also get S a second
time, as the floor of rerun-to-rerun difference, and the report prints how often the CPU S equals
the stored production text. Timing on the CPU says nothing about the GPU, so only text signals
are used.

    CUDA_VISIBLE_DEVICES= uv run python experiments/short_merge.py --run              # < 1 s
    CUDA_VISIBLE_DEVICES= uv run python experiments/short_merge.py --run --min-sec 1 --max-sec 3
    uv run python experiments/short_merge.py --min-sec 0 --max-sec 3                 # report only

Cases run in a fixed random order (seed 0), so a partial run is a random sample. Texts go to
`data/logs/review/short_merge/runs.jsonl` (gitignored, they hold transcripts); printed output is
counts only.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import sys
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from short_content import CLASSES, classify, f  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import distance  # noqa: E402
from asr_input.eval.signals import detect_phrase_repeat, dominant_char_ratio  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "short_merge" / "runs.jsonl"
NOISE = 30
LISTENERS = ("qw", "aa", "f3")


def segment_rows(con: sqlite3.Connection) -> dict[str, list[tuple]]:
    """job_id -> [(segment_index, start_sample, end_sample, audio_sec)], recordings with a full file."""
    jobs: dict[str, list[tuple]] = defaultdict(list)
    q = (
        "SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, s.audio_sec "
        "FROM segments s JOIN jobs j ON j.id = s.job_id "
        "WHERE j.audio_path IS NOT NULL AND j.audio_path != '' AND s.start_sample IS NOT NULL"
    )
    for job, idx, a, b, sec in con.execute(q):
        jobs[job].append((idx, a, b, sec))
    for v in jobs.values():
        v.sort()
    return jobs


def cases(keys: list[str], jobs: dict[str, list[tuple]]) -> tuple[list[dict], Counter]:
    out, skipped = [], Counter()
    for key in keys:
        job, idx = key.rsplit(":", 1)
        segs = jobs.get(job)
        if not segs:
            skipped["沒有整段音訊（2026-08-12 前）"] += 1
            continue
        pos = [s[0] for s in segs]
        if int(idx) not in pos:
            skipped["找不到段"] += 1
            continue
        i = pos.index(int(idx))
        if len(segs) == 1:
            skipped["單獨成段"] += 1
            continue
        j, side = (i - 1, "prev") if i > 0 else (i + 1, "next")
        s, n = segs[i], segs[j]
        lo, hi = (n, s) if side == "prev" else (s, n)
        out.append(
            {
                "key": key,
                "neighbour": f"{job}:{n[0]}",
                "side": side,
                "S": (s[1], s[2]),
                "N": (n[1], n[2]),
                "M": (lo[1], hi[2]),
                "sec": s[3],
            }
        )
    return out, skipped


def done_runs() -> dict[str, dict]:
    done = {}
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["key"]] = r
    return done


def run(con: sqlite3.Connection, todo: list[dict], noise_keys: set[str]) -> None:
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
    paths = dict(con.execute("SELECT id, audio_path FROM jobs"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for n, case in enumerate(todo, 1):
        path = ROOT / paths[case["key"].rsplit(":", 1)[0]]
        rec = {"key": case["key"], "neighbour": case["neighbour"], "side": case["side"]}
        parts = ["S", "N", "M"] + (["S2"] if case["key"] in noise_keys else [])
        for part in parts:
            a, b = case["S" if part == "S2" else part]
            audio, _ = sf.read(path, start=a, stop=b, dtype="float32", always_2d=False)
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            t = time.time()
            rec[part] = engine.transcribe(np.asarray(audio, dtype=np.float32))
            rec[f"{part}_cpu_sec"] = round(time.time() - t, 2)
            rec[f"{part}_decode"] = engine.last_decode
        with OUT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 10 == 0 or n == len(todo):
            print(f"  {n}/{len(todo)}（{(time.time() - t0) / 60:.1f} 分）", flush=True)


def extra_and_kept(m: str, n: str, side: str) -> tuple[str, float]:
    """What M wrote on the short segment's side beyond the span N accounts for, and N kept.

    Differences inside the span N covers are N being rewritten, which counts against N kept, not
    as text for the short segment.
    """
    sm = SequenceMatcher(None, n, m, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    matched = sum(b.size for b in blocks)
    if not blocks:
        return m, (0.0 if n else 1.0)
    extra = m[blocks[-1].b + blocks[-1].size :] if side == "prev" else m[: blocks[0].b]
    return extra, (matched / len(n) if n else 1.0)


def flags(text: str) -> bool:
    return bool(detect_phrase_repeat(text)) or dominant_char_ratio(text)[1] > 0.25


def report(rows: list[dict], sources: dict, meta: dict) -> None:
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        src = sources[r["key"]]
        cls, _ = classify(src)
        s, m, n = f(r["S"]), f(r["M"]), f(r["N"])
        extra, kept = extra_and_kept(m, n, r["side"])
        heard = [src[k] for k in LISTENERS if src.get(k) is not None]
        by[cls].append(
            {
                "s_has": bool(s),
                "x_has": bool(extra),
                "s_len": len(s),
                "x_len": len(extra),
                "d_s": min((distance(s, h, f) for h in heard), default=None),
                "d_x": min((distance(extra, h, f) for h in heard), default=None),
                "kept": kept,
                "s_flag": flags(r["S"]),
                "m_flag": flags(r["M"]),
                "n_flag": flags(r["N"]),
                "prod_same": s == f(src.get("fw", "")),
                "noise_same": (s == f(r["S2"])) if "S2" in r else None,
            }
        )
    allv = [v for vs in by.values() for v in vs]
    noise = [v["noise_same"] for v in allv if v["noise_same"] is not None]
    print(
        f"\n案例 {len(allv)}；CPU 單段 S 正規化後跟 production 相同 {sum(v['prod_same'] for v in allv)}"
    )
    if noise:
        print(f"雜訊底：S 重跑兩次相同 {sum(noise)}／{len(noise)}")

    def med(xs):
        xs = [x for x in xs if x is not None]
        return f"{statistics.median(xs):.2f}" if xs else "—"

    print(
        "\n分類          案例  S 有字  併段多出字  S 字數(中位)  多出字數(中位)  S→聽者距離  多出→聽者距離  N 保留(平均)  重複訊號 S/M/N"
    )
    for cls in CLASSES:
        vs = by.get(cls, [])
        if not vs:
            continue
        print(
            f"{cls:10} {len(vs):6d}  {sum(v['s_has'] for v in vs):6d}  {sum(v['x_has'] for v in vs):10d}"
            f"  {med([v['s_len'] for v in vs]):>12}  {med([v['x_len'] for v in vs]):>14}"
            f"  {med([v['d_s'] for v in vs]):>10}  {med([v['d_x'] for v in vs]):>13}"
            f"  {statistics.mean(v['kept'] for v in vs):12.2f}"
            f"  {sum(v['s_flag'] for v in vs)}/{sum(v['m_flag'] for v in vs)}/{sum(v['n_flag'] for v in vs)}"
        )
    worse = sum(v["kept"] < 0.8 for v in allv)
    print(f"\nN 保留 < 80% 的案例（併段弄壞相鄰段的候選）{worse}／{len(allv)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-sec", type=float, default=0.0)
    ap.add_argument("--max-sec", type=float, default=1.0)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    sources, meta = load_sources()
    keys = sorted(k for k in sources if args.min_sec <= meta[k]["sec"] < args.max_sec)
    random.Random(0).shuffle(keys)
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    cs, skipped = cases(keys, segment_rows(con))
    print(
        f"{args.min_sec:g}–{args.max_sec:g} 秒：{len(keys)} 段，可併 {len(cs)}；略過 "
        + ("、".join(f"{k} {v}" for k, v in skipped.items()) or "0")
    )
    print("併前一段 {prev}、併下一段 {next}".format_map(Counter(c["side"] for c in cs)))
    done = done_runs()
    todo = [c for c in cs if c["key"] not in done]
    if args.limit:
        todo = todo[: args.limit]
    if args.run and todo:
        noise_keys = {c["key"] for c in cs[:NOISE]}
        print(
            f"要跑 {len(todo)} 例（CPU 每次約 5 秒，約 {len(todo) * 3 * 5 / 60:.0f} 分）",
            flush=True,
        )
        run(con, todo, noise_keys)
        done = done_runs()
    rows = [done[c["key"]] for c in cs if c["key"] in done]
    if rows:
        report(rows, sources, meta)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
