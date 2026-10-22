"""Control items with a known answer for the audio judge (2026-10-22 nightly, plan item A1).

Segments where faster-whisper and Qwen agree (light fold, ratio >= 0.95) are kept as they are
(N) or altered by fixed rules: P1 one character swapped for a homophone, P2 two or three
consecutive characters swapped for homophones, P3 4-8 characters from another segment inserted,
P4 4-8 characters deleted, P5 the whole text replaced by another segment's text. What the model
is asked about is whether the given text was altered and where, which the script knows; the
original text itself is not guaranteed correct (it is not gold).

Also: M4 speech / no-speech clips (gaps of >= 1 s between consecutive segments of a job, where the
VAD found no speech), M4 X-or-Y questions on the P1 items, and M3 items (two texts of one segment,
each with one P1/P2 error) for the dev split only.

Models without zero data retention may only receive segments a subagent cleared of personal
information (scripts/prompts/pii-filter.md), so controls are drawn only from cleared segments and
every model sits the same items.

    uv run python experiments/audio_judge_controls.py candidates   # list for the PII subagent
    uv run python experiments/audio_judge_controls.py build        # needs controls/pii_ok.json
    uv run python experiments/audio_judge_controls.py baseline     # ASR listeners on the same items
    uv run python experiments/audio_judge_controls.py build-val    # fresh "val" split, appended to items.json

The "val" split (2026-10-23) is a second test set for judge combinations that were picked after looking
at the test split: same rules, a new seed, only cleared segments that no dev/test/M3 item uses.

Everything written lives in data/logs/review/audio_judge/controls/ (gitignored, has transcripts);
the printout is counts only.
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
from source_styles import light, load_sources  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "audio_judge" / "controls"
SEED = 20261022
HAN = re.compile(r"[㐀-鿿]")
CLASSES = ("N", "P1", "P2", "P3", "P4", "P5")
DEV, TEST = 6, 40
SPEECH_DEV, SPEECH_TEST = 6, 30


LONG_QWEN = ROOT / "experiments" / "results" / "long_segment_qwen" / "qwen.jsonl"


def all_sources() -> tuple[dict[str, dict], dict[str, dict]]:
    """Diagnosis sources (short segments, several listeners) plus the Qwen reruns of
    long_segment_qwen.py (>= 3 s, Qwen only), with FW text and length from the database."""
    sources, meta = load_sources()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    for line in LONG_QWEN.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["key"] in sources:
            continue
        job, idx = r["key"].rsplit(":", 1)
        row = con.execute("SELECT processed_text, audio_sec FROM segments WHERE job_id = ? AND segment_index = ?",
                          (job, int(idx))).fetchone()
        if row and row[0]:
            sources[r["key"]] = {"fw": row[0], "qw": r["text"]}
            meta[r["key"]] = {"sec": row[1]}
    return sources, meta


def agreeing(min_ratio: float = 0.95) -> dict[str, dict]:
    """Segments 1-20 s with >= 6 Han characters where FW agrees with Qwen."""
    sources, meta = all_sources()
    out = {}
    for k, src in sources.items():
        fw, qw = src.get("fw"), src.get("qw")
        sec = meta[k]["sec"]
        if not fw or not qw or not 1 <= sec <= 20 or len(HAN.findall(fw)) < 6:
            continue
        if difflib.SequenceMatcher(None, light(fw), light(qw)).ratio() >= min_ratio:
            out[k] = {"text": fw, "sec": sec, "src": src}
    return out


def candidates() -> None:
    pool = agreeing()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pii_candidates.json").write_text(
        json.dumps([{"key": k, "text": v["text"]} for k, v in sorted(pool.items())],
                   ensure_ascii=False, indent=1), encoding="utf-8")
    bins = Counter("<3" if v["sec"] < 3 else "3-10" if v["sec"] < 10 else ">=10" for v in pool.values())
    print(f"候選 {len(pool)} 段：{dict(bins)}")


def homophones(texts) -> tuple[dict[str, list[str]], callable]:
    from pypinyin import lazy_pinyin

    def py(c: str) -> str:
        return lazy_pinyin(c)[0]

    chars = Counter(c for t in texts for c in HAN.findall(t))
    groups = defaultdict(list)
    for c, n in chars.items():
        if n >= 2:  # common enough to look like a plausible ASR choice
            groups[py(c)].append(c)
    return groups, py


def swap(text: str, positions: list[int], groups, py, rng) -> str | None:
    s = list(text)
    for p in positions:
        alts = [c for c in groups.get(py(s[p]), []) if c != s[p]]
        if not alts:
            return None
        s[p] = rng.choice(alts)
    return "".join(s)


def han_run(text: str, rng, lo: int, hi: int) -> tuple[int, int] | None:
    """A random run of lo..hi consecutive Han characters: (start, end) in text."""
    n = rng.randint(lo, hi)
    starts = [i for i in range(len(text) - n + 1) if all(HAN.match(c) for c in text[i:i + n])]
    if not starts:
        return None
    i = rng.choice(starts)
    return i, i + n


def make(cls: str, key: str, text: str, others: list[str], groups, py, rng) -> dict | None:
    """Return {text, span} with span = (start, end) of the change in the altered text."""
    han_pos = [i for i, c in enumerate(text) if HAN.match(c)]
    if cls == "N":
        return {"text": text, "span": None}
    if cls == "P1":
        for p in rng.sample(han_pos, len(han_pos)):
            t = swap(text, [p], groups, py, rng)
            if t:
                return {"text": t, "span": (p, p + 1), "x": text[p], "y": t[p]}
        return None
    if cls == "P2":
        for _ in range(20):
            run = han_run(text, rng, 2, 3)
            if run is None:
                return None
            t = swap(text, list(range(*run)), groups, py, rng)
            if t:
                return {"text": t, "span": run}
        return None
    if cls == "P3":
        donor = rng.choice(others)
        run = han_run(donor, rng, 4, 8)
        if run is None or len(han_pos) < 2:
            return None
        piece = donor[run[0]:run[1]]
        at = rng.choice(han_pos[1:])
        return {"text": text[:at] + piece + text[at:], "span": (at, at + len(piece))}
    if cls == "P4":
        if len(han_pos) < 12:
            return None
        run = han_run(text, rng, 4, 8)
        if run is None:
            return None
        # the span of a deletion is the join point, widened by one character each side in scoring
        return {"text": text[:run[0]] + text[run[1]:], "span": (run[0], run[0]),
                "deleted": text[run[0]:run[1]]}
    if cls == "P5":
        n = len(light(text))
        near = [o for o in others if 0.6 <= len(light(o)) / max(n, 1) <= 1.6] or others
        return {"text": rng.choice(near), "span": (0, None)}
    raise ValueError(cls)


def silent_gaps(con, cleared: set[str], rng, n: int) -> list[dict]:
    """Gaps >= 1 s between two consecutive cleared segments of a job; middle up to 3 s."""
    rows = con.execute(
        "SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, j.audio_path "
        "FROM segments s JOIN jobs j ON j.id = s.job_id "
        "WHERE j.audio_path IS NOT NULL AND s.start_sample IS NOT NULL ORDER BY s.job_id, s.segment_index"
    ).fetchall()
    gaps, prev = [], None
    for job, idx, a, b, path in rows:
        if prev and prev[0] == job and a - prev[3] >= 16000:
            if f"{job}:{prev[1]}" in cleared and f"{job}:{idx}" in cleared:
                mid, half = (prev[3] + a) // 2, min(24000, (a - prev[3]) // 2 - 1600)
                gaps.append({"job": job, "a": mid - half, "b": mid + half, "path": path})
        prev = (job, idx, a, b)
    rng.shuffle(gaps)
    return gaps[:n]


def build(min_ratio: float) -> None:
    import numpy as np
    import soundfile as sf

    rng = random.Random(SEED)
    cleared = set(json.loads((OUT / "pii_ok.json").read_text(encoding="utf-8")))
    pool = {k: v for k, v in agreeing(min_ratio).items() if k in cleared}
    keys = sorted(pool)
    rng.shuffle(keys)
    texts = [pool[k]["text"] for k in keys]
    groups, py = homophones(v["text"] for v in agreeing(0).values())
    need = DEV + TEST
    items, used = [], set()
    # round-robin over classes so every class gets a mix of lengths; each segment used once
    want = {c: need for c in CLASSES}
    for k in keys:
        open_classes = [c for c in CLASSES if want[c] > 0]
        if not open_classes:
            break
        for cls in sorted(open_classes, key=lambda c: -want[c]):
            others = [t for t in texts if t != pool[k]["text"]]
            alt = make(cls, k, pool[k]["text"], others, groups, py, rng)
            if alt:
                n_done = need - want[cls]
                items.append({"id": f"{cls}-{n_done:02d}", "cls": cls, "key": k,
                              "split": "dev" if n_done < DEV else "test",
                              "orig": pool[k]["text"], "sec": pool[k]["sec"], **alt})
                want[cls] -= 1
                used.add(k)
                break
    # M4 X-or-Y on the P1 items (answer is the original character x)
    for it in items:
        if it["cls"] == "P1":
            it["choice"] = rng.sample([it["x"], it["y"]], 2)
    # M3: dev only, two texts with one P1/P2 error each, on segments not used above
    m3 = []
    for k in keys:
        if len(m3) >= DEV or k in used:
            continue
        t = pool[k]["text"]
        a = make("P1", k, t, [], groups, py, rng)
        b = make(rng.choice(["P1", "P2"]), k, t, [], groups, py, rng)
        if a and b and a["span"][0] != b["span"][0]:
            m3.append({"id": f"M3-{len(m3):02d}", "key": k, "orig": t, "texts": [a["text"], b["text"]],
                       "spans": [a["span"], b["span"]], "split": "dev"})
            used.add(k)
    # M4 speech / no speech
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    gaps = silent_gaps(con, cleared, rng, SPEECH_DEV + SPEECH_TEST)
    clipdir = OUT / "silence"
    clipdir.mkdir(parents=True, exist_ok=True)
    silence = []
    for i, g in enumerate(gaps):
        audio, sr = sf.read(ROOT / g["path"], start=g["a"], stop=g["b"], dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        wav = clipdir / f"S{i:02d}.wav"
        sf.write(wav, np.asarray(audio, dtype=np.float32), sr)
        silence.append({"id": f"S-{i:02d}", "wav": str(wav.relative_to(ROOT)), "sec": round(len(audio) / sr, 2),
                        "split": "dev" if i < SPEECH_DEV else "test"})
    speech = [it for it in items if it["cls"] == "N"]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "items.json").write_text(json.dumps({"seed": SEED, "min_ratio": min_ratio, "items": items,
                                                "m3": m3, "silence": silence},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    c = Counter((it["cls"], it["split"]) for it in items)
    bins = Counter(("<3" if it["sec"] < 3 else "3-10" if it["sec"] < 10 else ">=10") for it in items)
    print(f"放行可用 {len(pool)} 段；對照 {len(items)} 題：{dict(sorted(c.items()))}")
    print(f"長度分布 {dict(bins)}；M3 {len(m3)} 題；沒有說話 {len(silence)} 段（有說話用 N 的 {len(speech)} 段）")


VAL_SEED, VAL = 20261023, 40


def build_val(min_ratio: float = 0.95) -> None:
    """Append VAL items per class (split "val") drawn from cleared, agreeing segments not used yet."""
    path = OUT / "items.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if any(it["split"] == "val" for it in data["items"]):
        raise SystemExit("items.json 已經有 val")
    used = {it["key"] for it in data["items"]} | {m["key"] for m in data["m3"]}
    rng = random.Random(VAL_SEED)
    cleared = set(json.loads((OUT / "pii_ok.json").read_text(encoding="utf-8")))
    pool = {k: v for k, v in agreeing(min_ratio).items() if k in cleared and k not in used}
    keys = sorted(pool)
    rng.shuffle(keys)
    texts = [pool[k]["text"] for k in keys]
    groups, py = homophones(v["text"] for v in agreeing(0).values())
    want = {c: VAL for c in CLASSES}
    items = []
    for k in keys:
        open_classes = [c for c in CLASSES if want[c] > 0]
        if not open_classes:
            break
        for cls in sorted(open_classes, key=lambda c: -want[c]):
            others = [t for t in texts if t != pool[k]["text"]]
            alt = make(cls, k, pool[k]["text"], others, groups, py, rng)
            if alt:
                items.append({"id": f"V{cls}-{VAL - want[cls]:02d}", "cls": cls, "key": k, "split": "val",
                              "orig": pool[k]["text"], "sec": pool[k]["sec"], **alt})
                want[cls] -= 1
                break
    data["items"] += items
    data["val_seed"] = VAL_SEED
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    c = Counter(it["cls"] for it in items)
    bins = Counter(("<3" if it["sec"] < 3 else "3-10" if it["sec"] < 10 else ">=10") for it in items)
    print(f"未用過的放行段 {len(pool)}；val {len(items)} 題：{dict(sorted(c.items()))}；長度分布 {dict(bins)}")


def caught(listener: str, item: dict) -> bool:
    """A listener (or M1 dictation) catches a positive item if its text differs from the altered
    text within one character of the change (light fold on both sides)."""
    alt, span = item["text"], item["span"]
    la, ll = light(alt), light(listener)
    if item["cls"] == "P5":
        return difflib.SequenceMatcher(None, la, ll).ratio() < 0.5
    lo = len(light(alt[:span[0]]))
    hi = len(light(alt[:span[1]]))
    lo, hi = max(0, lo - 1), hi + 1
    for op, i1, i2, _, _ in difflib.SequenceMatcher(None, la, ll, autojunk=False).get_opcodes():
        if op != "equal" and i1 < hi and max(i2, i1 + 1) > lo:
            return True
    return False


def baseline() -> None:
    data = json.loads((OUT / "items.json").read_text(encoding="utf-8"))
    sources, _ = all_sources()
    names = {"qw": "Qwen", "aa": "AssemblyAI", "f3": "fish-audio"}
    stat = defaultdict(lambda: [0, 0])
    for it in data["items"]:
        if it["cls"] == "N":
            continue
        src = sources[it["key"]]
        hits = {}
        for s, name in names.items():
            if src.get(s) is not None:
                hits[name] = caught(src[s], it)
                stat[(name, it["cls"])][0] += hits[name]
                stat[(name, it["cls"])][1] += 1
        stat[("任一聽者", it["cls"])][0] += any(hits.values())
        stat[("任一聽者", it["cls"])][1] += 1
    for (name, cls), (h, n) in sorted(stat.items()):
        print(f"{name:<12} {cls}  {h}/{n}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("candidates")
    b = sub.add_parser("build")
    b.add_argument("--min-ratio", type=float, default=0.95)
    sub.add_parser("baseline")
    sub.add_parser("build-val")
    a = ap.parse_args()
    {"candidates": candidates, "baseline": baseline, "build-val": build_val}.get(a.cmd, lambda: build(a.min_ratio))()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
