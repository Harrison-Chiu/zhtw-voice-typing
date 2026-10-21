"""Do short segments stop echoing the hotwords if faster-whisper gets none? (2026-10-21)

docs/error-labels-plan.md 第 6 節「短段不給 hotwords」: the hotword echo (FW writes a config.yaml
hotword that no listener heard) was 14 of the 91 error segments, audio median 0.7 s, and
docs/nightly/2026-10-21_短段併段與語助詞/progress.md found that both phrase loops in the 1–3 s
merge cases were a hotword repeated five times. Before proposing "no hotwords on short segments",
this reruns the < 3 s segments of the 2026-10-20 tiers on the CPU twice, with the config.yaml
hotwords (H) and without (X), in three groups:

- echo: FW production text has a hotword that none of the listeners (Qwen／AA／F3) wrote
- said: FW and at least one listener both wrote the hotword (the person probably said it;
  dropping the hotwords is a risk here)
- control: clean tier, no hotword in FW (seeded random sample)
- short: < 1 s, any other tier, FW wrote something without a hotword (clean < 1 s segments are
  few, so this adds short segments where FW and the listeners may disagree for other reasons)

Expected: in echo the hotword disappears under X and X is closer to the listeners than H; in
said and control, X is about as close to the listeners as H. Wrong-way signal: H run twice
differs as often as H differs from X (noise hides the effect).

    CUDA_VISIBLE_DEVICES= uv run python experiments/short_no_hotwords.py --run
    uv run python experiments/short_no_hotwords.py          # report from the saved runs

Transcripts go to `data/logs/review/short_no_hotwords/runs.jsonl` (gitignored); the report
prints counts only.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from short_content import f  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import distance  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "short_no_hotwords" / "runs.jsonl"
LISTENERS = ("qw", "aa", "f3")
CONTROL = 60
SHORT = 40
NOISE = 20
BANDS = ((1.0, "<1 秒"), (3.0, "1–3 秒"))


def hotwords() -> list[str]:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["asr"]
    return [f(w) for w in (cfg.get("hotwords") or "").split() if f(w)]


def has_hot(text: str, words: list[str]) -> bool:
    t = f(text)
    return any(w in t for w in words)


def groups(sources: dict, meta: dict, words: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"echo": [], "said": [], "control": [], "short": []}
    clean, short = [], []
    for key, src in sorted(sources.items()):
        fw = src.get("fw", "")
        heard = [src[k] for k in LISTENERS if src.get(k) is not None]
        if not heard:
            continue
        if has_hot(fw, words):
            hit = [w for w in words if w in f(fw)]
            said = any(any(w in f(h) for w in hit) for h in heard)
            out["said" if said else "echo"].append(key)
        elif meta[key]["tier"] == "clean" and f(fw):
            clean.append(key)
        elif meta[key]["sec"] < 1.0 and f(fw):
            short.append(key)
    rng = random.Random(20261021)
    out["control"] = sorted(rng.sample(clean, min(CONTROL, len(clean))))
    out["short"] = sorted(rng.sample(short, min(SHORT, len(short))))
    return out


def audio_spec(con: sqlite3.Connection, key: str) -> tuple[Path, int | None, int | None] | None:
    job_id, seg = key.rsplit(":", 1)
    row = con.execute(
        "SELECT s.start_sample, s.end_sample, s.metadata_json, j.audio_path "
        "FROM segments s JOIN jobs j ON j.id=s.job_id WHERE s.job_id=? AND s.segment_index=?",
        (job_id, int(seg)),
    ).fetchone()
    if row is None:
        return None
    start, end, meta, path = row
    if path and start is not None:
        return ROOT / path, start, end
    legacy = json.loads(meta or "{}").get("legacy_audio_path")
    return (ROOT / legacy, None, None) if legacy else None


def done_runs() -> dict[str, dict]:
    done = {}
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["key"]] = r
    return done


def run(con: sqlite3.Connection, todo: list[tuple[str, str]], noise: set[str]) -> None:
    from asr_input.asr.whisper_fw import WhisperFWEngine
    from asr_input.config import load_config

    c = load_config()["asr"]
    engines = {}
    for name, hot in (("H", c.get("hotwords")), ("X", None)):
        engines[name] = WhisperFWEngine(
            model_id=c["model_id"],
            device="cpu",
            compute_type="int8",
            language=c.get("language"),
            initial_prompt=c.get("initial_prompt", ""),
            hotwords=hot,
            beam_size=c.get("beam_size", 5),
        )
    engines["H"].load()
    engines["X"]._model = engines["H"]._model  # same weights; only the hotwords differ
    OUT.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for n, (key, group) in enumerate(todo, 1):
        spec = audio_spec(con, key)
        if spec is None:
            continue
        path, a, b = spec
        audio, _ = sf.read(path, start=a or 0, stop=b, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        audio = np.asarray(audio, dtype=np.float32)
        rec = {"key": key, "group": group}
        for part in ["H", "X"] + (["H2"] if key in noise else []):
            eng = engines[part[0]]
            t = time.time()
            rec[part] = eng.transcribe(audio)
            rec[f"{part}_cpu_sec"] = round(time.time() - t, 2)
            rec[f"{part}_decode"] = eng.last_decode
        with OUT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 10 == 0 or n == len(todo):
            print(f"  {n}/{len(todo)}（{(time.time() - t0) / 60:.1f} 分）", flush=True)


def report(rows: list[dict], sources: dict, meta: dict, words: list[str]) -> None:
    noise = [f(r["H"]) == f(r["H2"]) for r in rows if "H2" in r]
    if noise:
        print(f"雜訊底：有 hotwords 重跑兩次相同 {sum(noise)}／{len(noise)}")
    prod = sum(f(r["H"]) == f(sources[r["key"]].get("fw", "")) for r in rows)
    print(f"CPU 有 hotwords 跟 production 正規化後相同 {prod}／{len(rows)}")
    print(
        "\n組別       段長     段數  H 有熱詞  X 有熱詞  H≠X  X 空白"
        "  H→聽者(中位)  X→聽者(中位)  X 較近  X 較遠"
    )
    for group in ("echo", "said", "control", "short"):
        for top, label in BANDS + ((float("inf"), "全部"),):
            low = 0.0 if label in ("<1 秒", "全部") else 1.0
            vs = [r for r in rows if r["group"] == group and low <= meta[r["key"]]["sec"] < top]
            if not vs:
                continue
            c: Counter = Counter()
            dh, dx = [], []
            for r in vs:
                src = sources[r["key"]]
                heard = [src[k] for k in LISTENERS if src.get(k) is not None]
                h, x = f(r["H"]), f(r["X"])
                a = min(distance(h, y, f) for y in heard)
                b = min(distance(x, y, f) for y in heard)
                dh.append(a)
                dx.append(b)
                c["h_hot"] += has_hot(r["H"], words)
                c["x_hot"] += has_hot(r["X"], words)
                c["diff"] += h != x
                c["x_empty"] += not x
                c["closer"] += b < a
                c["further"] += b > a
            print(
                f"{group:9} {label:6} {len(vs):6d}  {c['h_hot']:8d}  {c['x_hot']:8d}  {c['diff']:4d}"
                f"  {c['x_empty']:6d}  {statistics.median(dh):12.2f}  {statistics.median(dx):12.2f}"
                f"  {c['closer']:6d}  {c['further']:6d}"
            )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    sources, meta = load_sources()
    words = hotwords()
    g = groups(sources, meta, words)
    print(
        "hotwords " + str(len(words)) + " 個；" + "、".join(f"{k} {len(v)}" for k, v in g.items())
    )
    for k, v in g.items():
        print(
            f"  {k}：<1 秒 {sum(meta[x]['sec'] < 1 for x in v)}、1–3 秒 {sum(meta[x]['sec'] >= 1 for x in v)}"
        )
    if args.run:
        con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
        done = done_runs()
        todo = [(k, name) for name, keys in g.items() for k in keys if k not in done]
        rng = random.Random(7)
        noise = set(rng.sample(g["control"], min(NOISE, len(g["control"]))))
        print(
            f"要跑 {len(todo)} 段（每段 CPU 2–3 次，約 {len(todo) * 11 / 60:.0f} 分）", flush=True
        )
        run(con, todo, noise)
    rows = list(done_runs().values())
    if rows:
        report(rows, sources, meta, words)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
