"""Where Qwen wrote 呃 and faster-whisper wrote nothing, is there a voiced pause in the audio? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on after B2. Item B1
(`particle_agreement.py`) found Qwen3-ASR wrote 呃 1766 times against faster-whisper's 113, and
only 10 of the one-sided cases had a third model family to arbitrate. This uses the audio as the
third party: a hesitation 呃 is a sustained voiced sound, so if FW skipped a 呃 that was said,
the place where Qwen put it should hold one.

FW production text and the local Qwen text are aligned the way B1 does it. A "Qwen 呃" slot is
a pure insertion on Qwen's side made only of particles and fillers and containing 呃 (FW wrote
nothing there). Controls are the boundaries inside equal blocks of the same segments (both texts
run on unchanged across it). Each sampled segment is decoded on the CPU with the config.yaml
settings plus `word_timestamps=True` (the same run as `particle_words.py`), the FW production
characters are mapped onto the CPU words, and for the boundary between the two words:

- gap: seconds between the left word's end and the right word's start
- voiced, run: voiced seconds in the gap and the longest continuous voiced stretch (frames loud
  relative to the segment and with a clear 70–400 Hz periodicity)
- prev_dpc, next_dpc: seconds per character of the words on each side (a 呃 the decoder skipped
  may be absorbed into a neighbour's time span)
- prev_prob, next_prob: their word probabilities
- prev_vshare, next_vshare, next_run: voiced share of each neighbour word's span, and the longest
  voiced run in the right word (added after the first 12 segments showed the right word stretched:
  an absorbed 呃 keeps the stretched span voiced, absorbed silence does not)

Boundaries are split by whether FW put a clause break there, since pauses gather at clause
breaks. As a positive control, segments where FW and Qwen both wrote 呃 show what FW's own 呃
words look like under the same measure; if those show no voiced stretch either, the measure
cannot see a 呃 and the comparison says nothing.

    CUDA_VISIBLE_DEVICES= uv run python experiments/qwen_fillers_audio.py --run
    uv run python experiments/qwen_fillers_audio.py          # report from the saved run

Decoded words go to `data/logs/review/particles/qwen_fillers_words.jsonl` (gitignored); the
report prints counts, medians and AUCs only.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
import particle_words as pw  # noqa: E402
from long_segment_qwen import baseline, load_new  # noqa: E402
from particle_agreement import TARGET, clauses  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from short_no_hotwords import audio_spec  # noqa: E402
from source_styles import load_sources  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "particles" / "qwen_fillers_words.jsonl"
SR = 16000
HOP = 0.010
WIN = 0.040
SAMPLE = 80
POSITIVE = 30
RUN_MIN = 0.15
FEATURES = (
    "gap",
    "voiced",
    "run",
    "prev_dpc",
    "next_dpc",
    "prev_prob",
    "next_prob",
    "prev_vshare",
    "next_vshare",
    "next_run",
)


def qwen_texts() -> dict[str, str]:
    diag, _ = load_sources()
    qw = {k: v["qw"] for k, v in diag.items() if "qw" in v}
    qw.update(baseline())
    qw.update(load_new())
    return qw


def slots(fw: str, qw: str):
    """FW normalised text, its clause positions, boundaries [(i, kind)] and FW 呃 chars agreed by Qwen."""
    a, apos = clauses(fw)
    b, _ = clauses(qw)
    bounds, fw_er = [], []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        ins = b[j1:j2]
        if op == "insert" and "呃" in ins and all(c in TARGET for c in ins):
            bounds.append((i1, "qwen_er"))
        if op == "equal":
            bounds += [(i, "control") for i in range(i1 + 1, i2)]
            fw_er += [i for i in range(i1, i2) if a[i] == "呃"]
    return a, apos, bounds, fw_er


def voiced_mask(audio: np.ndarray) -> np.ndarray:
    """Per 10 ms frame (40 ms window): loud relative to the segment and clearly periodic."""
    n, hop = int(WIN * SR), int(HOP * SR)
    if len(audio) < n:
        return np.zeros(0, dtype=bool)
    count = 1 + (len(audio) - n) // hop
    frames = audio[np.arange(n)[None, :] + hop * np.arange(count)[:, None]].astype(np.float64)
    energy = 10 * np.log10(np.maximum(np.mean(frames**2, axis=1), 1e-12))
    loud = energy > max(float(np.percentile(energy, 95)) - 20, -50.0)
    frames = frames - frames.mean(axis=1, keepdims=True)
    ac = np.fft.irfft(np.abs(np.fft.rfft(frames, 2 * n, axis=1)) ** 2, axis=1)[:, :n]
    lo, hi = SR // 400, SR // 70
    norm = ac[:, lo:hi].max(axis=1) / np.maximum(ac[:, 0], 1e-12)
    return loud & (norm > 0.5)


def voiced_in(mask: np.ndarray, t0: float, t1: float) -> tuple[float, float]:
    """Voiced seconds and longest voiced run among frames centred in [t0, t1)."""
    centres = np.arange(len(mask)) * HOP + WIN / 2
    m = mask[(centres >= t0) & (centres < t1)]
    if not m.any():
        return 0.0, 0.0
    best = cur = 0
    for v in m:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return float(m.sum() * HOP), float(best * HOP)


def dpc(w: dict) -> float:
    return max(w["end"] - w["start"], 0.0) / max(len(w["word"].strip()), 1)


def collect(recs: dict, qw: dict, rows: list[dict]):
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    stats: Counter = Counter()
    items, er_words = [], []
    for rec in rows:
        key = rec["key"]
        words = rec["words"]
        a, apos, bounds, fw_er = slots(recs[key]["processed_text"], qw[key])
        norm, idx = pw.char_map(words)
        m = {}
        for op, i1, i2, j1, _ in SequenceMatcher(None, a, norm, autojunk=False).get_opcodes():
            if op == "equal":
                m.update({i1 + k: j1 + k for k in range(i2 - i1)})
        path, s0, s1 = audio_spec(con, key)
        audio, _ = sf.read(path, start=s0 or 0, stop=s1, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        mask = voiced_mask(audio)

        def word_of(i: int) -> int:
            j = m.get(i)
            return idx[j] if j is not None else -1

        for i in fw_er:
            wi = word_of(i)
            stats["FW 呃 全部"] += 1
            if wi < 0:
                continue
            w = words[wi]
            v, r = voiced_in(mask, w["start"], w["end"])
            er_words.append({"dur": w["end"] - w["start"], "voiced": v, "run": r})
        for i, kind in bounds:
            stats[f"{kind} 全部"] += 1
            left = word_of(i - 1) if i > 0 else None
            right = word_of(i) if i < len(a) else None
            if left == -1 or right == -1:
                stats[f"{kind} 對不上"] += 1
                continue
            if left is not None and right is not None and right != left + 1:
                stats[f"{kind} {'同一個 token' if left == right else '中間有別的字'}"] += 1
                continue
            t0 = words[left]["end"] if left is not None else 0.0
            t1 = words[right]["start"] if right is not None else rec["audio_sec"]
            v, r = voiced_in(mask, t0, t1)
            brk = i == 0 or i == len(a) or apos[i - 1][0] != apos[i][0]
            f = {
                "gap": max(t1 - t0, 0.0),
                "voiced": v,
                "run": r,
                "prev_dpc": dpc(words[left]) if left is not None else None,
                "next_dpc": dpc(words[right]) if right is not None else None,
                "prev_prob": words[left]["prob"] if left is not None else None,
                "next_prob": words[right]["prob"] if right is not None else None,
                "prev_vshare": None,
                "next_vshare": None,
                "next_run": None,
            }
            for side, wi in (("prev", left), ("next", right)):
                if wi is None:
                    continue
                w = words[wi]
                d = w["end"] - w["start"]
                if d >= WIN:
                    wv, wr = voiced_in(mask, w["start"], w["end"])
                    f[f"{side}_vshare"] = wv / d
                    if side == "next":
                        f["next_run"] = wr
            items.append((key, kind, "斷句" if brk else "句中", f))
    return stats, items, er_words


def report(recs: dict, qw: dict) -> None:
    rows = [json.loads(x) for x in OUT.read_text(encoding="utf-8").splitlines() if x.strip()]
    stats, items, er_words = collect(recs, qw, rows)
    print(f"段 {len(rows)}")
    for kind in ("qwen_er", "control"):
        print(
            f"  {kind}：{stats[f'{kind} 全部']} 個；CPU 對不上 {stats[f'{kind} 對不上']}、"
            f"同一個 token {stats[f'{kind} 同一個 token']}、中間有別的字 {stats[f'{kind} 中間有別的字']}；"
            f"可用 {sum(x[1] == kind for x in items)}"
        )
    if er_words:
        d = np.array([[w["dur"], w["voiced"], w["run"]] for w in er_words])
        print(
            f"\n正對照：FW 寫、Qwen 也寫的呃 {stats['FW 呃 全部']} 個，可用 {len(er_words)}；"
            f"字長中位 {np.median(d[:, 0]):.2f} 秒、有聲 {np.median(d[:, 1]):.2f} 秒、"
            f"最長連續有聲 {np.median(d[:, 2]):.2f} 秒；≥{RUN_MIN} 秒的 {np.mean(d[:, 2] >= RUN_MIN):.0%}"
        )
    rng = random.Random(20261021)
    for scope in ("斷句", "句中"):
        sub = [x for x in items if x[2] == scope]
        npos = sum(x[1] == "qwen_er" for x in sub)
        if npos < 5:
            print(f"\n{scope}：Qwen 呃 {npos} 個，不算")
            continue
        keys = sorted({x[0] for x in sub})
        pos_run = [x[3]["run"] >= RUN_MIN for x in sub if x[1] == "qwen_er"]
        neg_run = [x[3]["run"] >= RUN_MIN for x in sub if x[1] == "control"]
        print(
            f"\n{scope}（Qwen 呃 {npos}、對照 {len(sub) - npos}）；最長連續有聲 ≥{RUN_MIN} 秒："
            f"Qwen 呃 {np.mean(pos_run):.0%}、對照 {np.mean(neg_run):.0%}"
        )
        print("  特徵        Qwen 呃(中位)  對照(中位)   AUC   95% 區間")
        for name in FEATURES:
            pos = [x[3][name] for x in sub if x[1] == "qwen_er" and x[3][name] is not None]
            neg = [x[3][name] for x in sub if x[1] == "control" and x[3][name] is not None]
            if len(pos) < 5 or len(neg) < 5:
                continue
            boots = []
            for _ in range(500):
                cnt = Counter(rng.choice(keys) for _ in keys)
                bp = [
                    x[3][name]
                    for x in sub
                    if x[1] == "qwen_er" and x[3][name] is not None
                    for _ in range(cnt[x[0]])
                ]
                bn = [
                    x[3][name]
                    for x in sub
                    if x[1] == "control" and x[3][name] is not None
                    for _ in range(cnt[x[0]])
                ]
                if bp and bn:
                    boots.append(pw.auc(bp, bn))
            lo, hi = np.percentile(boots, [2.5, 97.5])
            print(
                f"  {name:10} {np.median(pos):12.3f}  {np.median(neg):10.3f}  "
                f"{pw.auc(pos, neg):5.2f}  {lo:.2f}–{hi:.2f}"
            )

    # A stretched right word holds time FW wrote nothing for; is that time voiced more often at a
    # Qwen 呃 than at a control boundary with an equally stretched right word?
    print("\n右邊字被拉長（每字秒數）時，右邊字裡的有聲量（斷句與句中合併）")
    for kind in ("qwen_er", "control"):
        v = [x[3] for x in items if x[1] == kind and x[3]["next_dpc"] is not None]
        print(
            f"  {kind}：每字 ≥0.4 秒 {np.mean([f['next_dpc'] >= 0.4 for f in v]):.0%}、"
            f"≥0.6 秒 {np.mean([f['next_dpc'] >= 0.6 for f in v]):.0%}（{len(v)} 個）"
        )
    for lo, hi in ((0.4, 0.8), (0.8, float("inf"))):
        for kind in ("qwen_er", "control"):
            v = [
                x[3]
                for x in items
                if x[1] == kind and x[3]["next_run"] is not None and lo <= x[3]["next_dpc"] < hi
            ]
            if not v:
                continue
            run = np.array([f["next_run"] for f in v])
            share = np.array([f["next_vshare"] for f in v])
            print(
                f"  每字 {lo}–{hi} 秒 {kind}：{len(v)} 個；最長連續有聲中位 {np.median(run):.3f} 秒、"
                f"≥{RUN_MIN} 秒 {np.mean(run >= RUN_MIN):.0%}；有聲比例中位 {np.median(share):.2f}"
            )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    recs = {
        f"{r['job_id']}:{r['segment_index']}": r
        for r in load_segments(DB)
        if r["processed_text"].strip()
    }
    qw = qwen_texts()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    with_er, with_fw_er = [], []
    for key in sorted(k for k in recs if k in qw):
        _, _, bounds, fw_er = slots(recs[key]["processed_text"], qw[key])
        if audio_spec(con, key) is None:
            continue
        if any(kind == "qwen_er" for _, kind in bounds):
            with_er.append(key)
        elif fw_er:
            with_fw_er.append(key)
    rng = random.Random(20261021)
    keys = sorted(rng.sample(with_er, min(SAMPLE, len(with_er))))
    keys += sorted(rng.sample(with_fw_er, min(POSITIVE, len(with_fw_er))))
    print(
        f"有 Qwen 呃插入位置的段 {len(with_er)}（抽 {min(SAMPLE, len(with_er))}）；"
        f"只有 FW、Qwen 都寫呃的段 {len(with_fw_er)}（抽 {min(POSITIVE, len(with_fw_er))}）",
        flush=True,
    )
    if args.run:
        pw.OUT = OUT  # same decode as B2, written to this item's own file
        pw.run(keys, recs)
    if OUT.exists():
        report(recs, qw)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
