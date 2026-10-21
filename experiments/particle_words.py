"""Can per-word features tell faster-whisper's lone particles from the ones Qwen also heard? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/plan.md item B2. Item B1 (`particle_agreement.py`) gave
every particle or filler FW wrote a label against Qwen at the same place: 一致 (Qwen wrote the same
character) or 只有 (Qwen wrote nothing there). Only 63 characters, in 62 segments, are 只有, so a
random sample would hold too few of them (progress.md「B2 調整」). This reruns exactly those 62
segments and uses the 一致 particles inside the same segments as the comparison: same recording,
same decode, so the audio conditions and the model's state are matched for free.

Each segment is decoded once on the CPU with the config.yaml settings plus `word_timestamps=True`.
A labelled character is located in that decode by aligning the normalised CPU text to the
normalised production text (difflib, equal blocks only); characters that fall outside an equal
block are skipped and counted. For the word that holds the character:

- prob: faster-whisper's word probability
- dur, dur_per_char: the word's length in seconds, and per character
- gap_before, gap_after: silence to the previous / next word (to the audio edge at the ends)
- alone: the word is nothing but particles and fillers
- energy_db: the word's frame energy relative to the segment's median frame energy
- pitched: share of the word's loud frames with a clear 70–400 Hz periodicity
- seg_logprob, seg_no_speech: avg_logprob and no_speech_prob of the decode segment holding it

Each feature gets an AUC for "只有 vs 一致" (0.5 = no separation; below 0.5 means 只有 sits lower)
with a bootstrap 95% interval over segments. This only collects the effect, as Harrison asked;
it does not propose a rule.

    CUDA_VISIBLE_DEVICES= uv run python experiments/particle_words.py --run
    uv run python experiments/particle_words.py          # report from the saved run

Word data goes to `data/logs/review/particles/words.jsonl` (gitignored; it holds the decoded
words); the report prints counts and AUCs only.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from particle_agreement import FILLERS, TARGET, clauses  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from short_no_hotwords import audio_spec  # noqa: E402

from asr_input.audio.features import frame_energy_db, pitch_features  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
LABELS = ROOT / "data" / "logs" / "review" / "particles" / "labels.jsonl"
OUT = ROOT / "data" / "logs" / "review" / "particles" / "words.jsonl"
SR = 16000
FEATURES = (
    "prob",
    "dur",
    "dur_per_char",
    "gap_before",
    "gap_after",
    "alone",
    "energy_db",
    "pitched",
    "seg_logprob",
    "seg_no_speech",
)


def load_labels() -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for line in LABELS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            by[r["key"]].append(r)
    return by


def run(keys: list[str], recs: dict[str, dict]) -> None:
    from asr_input.asr import build_engine
    from asr_input.config import load_config

    cfg = load_config()["asr"]
    cfg = {**cfg, "device": "cpu", "compute_type": "int8"}
    engine = build_engine(cfg)
    engine.load()
    kw = dict(
        language=engine.language,
        beam_size=engine.beam_size,
        temperature=engine.temperature,
        initial_prompt=engine.initial_prompt or None,
        hotwords=engine.hotwords or None,
        word_timestamps=True,
    )
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    done = set()
    if OUT.exists():
        done = {json.loads(x)["key"] for x in OUT.read_text(encoding="utf-8").splitlines() if x}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    todo = [k for k in keys if k not in done]
    print(f"要跑 {len(todo)} 段", flush=True)
    for n, key in enumerate(todo, 1):
        spec = audio_spec(con, key)
        if spec is None:
            continue
        path, a, b = spec
        audio, sr = sf.read(path, start=a or 0, stop=b, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != SR:
            continue
        segs = list(engine._model.transcribe(audio.astype(np.float32), **kw)[0])
        words = []
        for si, s in enumerate(segs):
            for w in s.words or []:
                words.append(
                    {
                        "word": w.word,
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "prob": round(w.probability, 4),
                        "seg": si,
                    }
                )
        rec = {
            "key": key,
            "audio_sec": round(len(audio) / SR, 3),
            "words": words,
            "segs": [
                {
                    "avg_logprob": round(s.avg_logprob, 4),
                    "no_speech_prob": round(s.no_speech_prob, 4),
                    "temperature": s.temperature,
                }
                for s in segs
            ],
        }
        with OUT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 10 == 0 or n == len(todo):
            print(f"  {n}/{len(todo)}（{(time.time() - t0) / 60:.1f} 分）", flush=True)


def char_map(words: list[dict]) -> tuple[str, list[int]]:
    """Normalised CPU text and, per normalised character, the index of its word."""
    raw = "".join(w["word"] for w in words)
    owner = [i for i, w in enumerate(words) for _ in w["word"]]
    norm, _ = clauses(raw)
    # Map normalised characters back to raw ones (equal blocks after per-char s2t).
    from long_segment_qwen import S2T

    conv = "".join(S2T(ch) if len(S2T(ch)) == 1 else ch for ch in raw)
    idx: list[int] = [-1] * len(norm)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, norm, conv, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                idx[i1 + k] = owner[j1 + k]
    return norm, idx


def features(rec: dict, audio: np.ndarray | None, wi: int) -> dict:
    words = rec["words"]
    w = words[wi]
    text = w["word"].strip()
    dur = max(w["end"] - w["start"], 0.0)
    prev_end = words[wi - 1]["end"] if wi > 0 else 0.0
    next_start = words[wi + 1]["start"] if wi + 1 < len(words) else rec["audio_sec"]
    seg = rec["segs"][w["seg"]]
    out = {
        "prob": w["prob"],
        "dur": dur,
        "dur_per_char": dur / max(len(text), 1),
        "gap_before": max(w["start"] - prev_end, 0.0),
        "gap_after": max(next_start - w["end"], 0.0),
        "alone": float(bool(text) and all(ch in TARGET for ch in text)),
        "seg_logprob": seg["avg_logprob"],
        "seg_no_speech": seg["no_speech_prob"],
        "energy_db": None,
        "pitched": None,
    }
    if audio is not None and dur > 0:
        a, b = int(w["start"] * SR), int(w["end"] * SR)
        piece = audio[a:b]
        if len(piece) >= int(0.05 * SR):
            e_all = frame_energy_db(audio, SR)
            e = frame_energy_db(piece, SR)
            out["energy_db"] = float(np.median(e) - np.median(e_all))
            out["pitched"] = pitch_features(piece, SR)["pitched_ratio"]
    return out


def auc(pos: list[float], neg: list[float]) -> float:
    allv = np.array(pos + neg)
    ranks = allv.argsort().argsort().astype(float) + 1
    # average ties
    for v in set(allv.tolist()):
        m = allv == v
        ranks[m] = ranks[m].mean()
    rp = ranks[: len(pos)].sum()
    return (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def report(recs: dict[str, dict], labels: dict[str, list[dict]]) -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    rows = [json.loads(x) for x in OUT.read_text(encoding="utf-8").splitlines() if x.strip()]
    stats: Counter = Counter()
    items = []  # (key, label, kind, features)
    for rec in rows:
        key = rec["key"]
        prod, ppos = clauses(recs[key]["processed_text"])
        norm, idx = char_map(rec["words"])
        stats["segments"] += 1
        stats["same_text"] += norm == prod
        stats["sampled"] += any(s["temperature"] > 0 for s in rec["segs"])
        where = {(ci, off): i for i, (ci, off, _) in enumerate(ppos)}
        m = {}
        for op, i1, i2, j1, j2 in SequenceMatcher(None, prod, norm, autojunk=False).get_opcodes():
            if op == "equal":
                for k in range(i2 - i1):
                    m[i1 + k] = j1 + k
        spec = audio_spec(con, key)
        audio = None
        if spec:
            path, a, b = spec
            audio, _ = sf.read(path, start=a or 0, stop=b, dtype="float32", always_2d=False)
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
        for lab in labels[key]:
            if lab["label"] not in ("一致", "只有"):
                continue
            stats[f"{lab['label']} 全部"] += 1
            i = where.get((lab["clause"], lab["offset"]))
            j = m.get(i) if i is not None else None
            wi = idx[j] if j is not None else -1
            if wi < 0:
                stats[f"{lab['label']} 對不上"] += 1
                continue
            kind = "語氣詞" if lab["char"] in FILLERS else "語助詞"
            items.append((key, lab["label"], kind, features(rec, audio, wi)))

    print(
        f"段 {stats['segments']}；CPU 正規化後跟 production 相同 {stats['same_text']}、"
        f"有退回取樣 {stats['sampled']}"
    )
    for lab in ("只有", "一致"):
        print(
            f"  {lab}：{stats[f'{lab} 全部']} 個，CPU 解碼裡對不上 {stats[f'{lab} 對不上']}，"
            f"可用 {sum(x[1] == lab for x in items)}"
        )
    rng = random.Random(20261021)
    keys = sorted({x[0] for x in items})
    for scope in ("全部", "語助詞", "語氣詞"):
        sub = [x for x in items if scope == "全部" or x[2] == scope]
        npos = sum(x[1] == "只有" for x in sub)
        if npos < 5:
            print(f"\n{scope}：只有 {npos} 個，不算")
            continue
        print(f"\n{scope}（只有 {npos}、一致 {len(sub) - npos}）")
        print("  特徵            只有(中位)  一致(中位)   AUC   95% 區間")
        for name in FEATURES:
            pos = [x[3][name] for x in sub if x[1] == "只有" and x[3][name] is not None]
            neg = [x[3][name] for x in sub if x[1] == "一致" and x[3][name] is not None]
            if len(pos) < 5 or len(neg) < 5:
                continue
            a = auc(pos, neg)
            boots = []
            for _ in range(500):
                pick = [rng.choice(keys) for _ in keys]
                cnt = Counter(pick)
                bp = [
                    x[3][name]
                    for x in sub
                    if x[1] == "只有" and x[3][name] is not None
                    for _ in range(cnt[x[0]])
                ]
                bn = [
                    x[3][name]
                    for x in sub
                    if x[1] == "一致" and x[3][name] is not None
                    for _ in range(cnt[x[0]])
                ]
                if bp and bn:
                    boots.append(auc(bp, bn))
            lo, hi = np.percentile(boots, [2.5, 97.5])
            print(
                f"  {name:14} {np.median(pos):10.3f}  {np.median(neg):10.3f}  {a:5.2f}"
                f"  {lo:.2f}–{hi:.2f}"
            )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    labels = load_labels()
    keys = sorted(k for k, v in labels.items() if any(x["label"] == "只有" for x in v))
    recs = {f"{r['job_id']}:{r['segment_index']}": r for r in load_segments(DB)}
    inside = Counter(x["label"] for k in keys for x in labels[k])
    print(f"含「只有 FW」的段 {len(keys)}；段內標籤 {dict(inside)}")
    if args.run:
        run(keys, recs)
    if OUT.exists():
        report(recs, labels)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
