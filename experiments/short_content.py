"""Do segments under 1 s have content, and can audio alone tell? (2026-10-20)

docs/nightly/2026-10-20_正規化/plan.md item 5. Every source goes through
`asr_input.eval.normalize` (s2t, all steps); a text that comes out empty was blank or only
interjections and sentence particles. The listeners are every source except faster-whisper and its
rerun (so a new model is one more key in `source_styles.load_sources`).

Classes of a segment:
- 都沒內容: faster-whisper and every listener empty
- 只有 FW 有: faster-whisper has content, every listener empty
- 只有 FW 沒有: faster-whisper empty, some listener has content
- 一致有內容: faster-whisper has content and at least one listener agrees with it (distance < 0.5)
- 不一致: faster-whisper has content and no listener agrees with it

"No content" for the VAD question is "every listener empty" (the first two classes): what
faster-whisper wrote there is not backed by any other listener. Then each stored audio feature
(`data/logs/features/segment_features_2026-10-20.jsonl`) is scored on its own: AUC, and how many
no-content segments a threshold catches while dropping at most 0 or 1 segment with content.
Only features known when VAD cuts the segment count for the VAD route; decode features are shown
apart, for discarding after faster-whisper has run (D15／D16).

    uv run python experiments/short_content.py
Per-segment output (transcripts) goes to data/logs/review/normalize/short_content.jsonl (gitignored).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import agreement  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ROOT / "data" / "logs" / "features" / "segment_features_2026-10-20.jsonl"
OUT = ROOT / "data" / "logs" / "review" / "normalize" / "short_content.jsonl"
MAX_SEC = 1.0
CLASSES = ["都沒內容", "只有 FW 有", "只有 FW 沒有", "一致有內容", "不一致"]
# Known when VAD closes the segment (gap_next only once the next speech starts, so it is left out)
VAD_FEATURES = [
    "audio_sec", "voiced_sec", "voiced_share", "syllables", "snr_db", "clip_ratio", "crest",
    "flatness", "high_band", "pitched_ratio", "rms", "log_rms", "gap_prev_sec", "vad_min",
    "vad_max", "vad_mean", "vad_frames", "is_first",
]  # fmt: skip
# Need the whole recording (rel_rms, position) or faster-whisper's output
LATER_FEATURES = [
    "rel_rms", "gap_next_sec", "is_last", "n_segments", "min_avg_logprob", "max_temperature",
    "max_compression_ratio", "n_decode_segments", "tokens", "end_over_audio", "first_start_sec",
    "min_word_prob", "mean_word_prob", "low_word_share", "cps", "chars", "chars_per_syllable",
]  # fmt: skip

_s2t = opencc.OpenCC("s2t").convert


def f(text: str) -> str:
    return normalize(text, _s2t)


def classify(src: dict[str, str]) -> tuple[str, dict]:
    listeners = {k: v for k, v in src.items() if k not in ("fw", "fr")}
    fw = bool(f(src.get("fw", "")))
    heard = {k: bool(f(v)) for k, v in listeners.items()}
    if not any(heard.values()):
        return ("只有 FW 有" if fw else "都沒內容"), heard
    if not fw:
        return "只有 FW 沒有", heard
    a = agreement(src | {"fr": None}, "fw", f)
    return ("一致有內容" if a["support"] else "不一致"), heard


def auc(pos: list[float], neg: list[float]) -> float:
    """P(a positive scores higher than a negative), ties count half."""
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def catch(pos: list[float], neg: list[float], direction: int, allowed: int) -> tuple[int, float]:
    """Positives caught by the loosest threshold that lets through at most `allowed` negatives."""
    best = (0, float("nan"))
    for th in sorted(set(pos + neg)):
        hit = sum(direction * (x - th) >= 0 for x in pos)
        bad = sum(direction * (x - th) >= 0 for x in neg)
        if bad <= allowed and hit > best[0]:
            best = (hit, th)
    return best


def main() -> int:
    sources, meta = load_sources()
    feats = {}
    for line in FEATURES.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        feats[r["key"]] = r
    short = [k for k in sources if meta[k]["sec"] < MAX_SEC]
    rows = []
    for k in short:
        cls, heard = classify(sources[k])
        rows.append({"key": k, "sec": meta[k]["sec"], "tier": meta[k]["tier"], "class": cls,
                     "heard": heard, "texts": sources[k]})  # fmt: skip
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")

    n_list = Counter(len(r["heard"]) for r in rows)
    print(f"不到 {MAX_SEC} 秒：{len(rows)} 段（聽者數：{dict(sorted(n_list.items()))}）")
    by = Counter(r["class"] for r in rows)
    print("  " + "、".join(f"{c} {by[c]}" for c in CLASSES))
    split = Counter((r["class"], len(r["heard"])) for r in rows)
    print("  依聽者數：" + "、".join(f"{c}（{n} 家）{v}" for (c, n), v in sorted(split.items())))
    tiers = Counter((r["class"], r["tier"]) for r in rows)
    print("  × 凍結層級：" + "、".join(f"{c}／{t} {v}" for (c, t), v in sorted(tiers.items())))

    empty = {r["key"] for r in rows if not any(r["heard"].values())}
    has = [r["key"] for r in rows if r["key"] not in empty and r["key"] in feats]
    no = [k for k in empty if k in feats]
    print(f"\n特徵比較：沒內容（聽者全空）{len(no)} 段 vs 有內容 {len(has)} 段（缺特徵的不算）")
    for title, names in (("VAD 切段時就知道的", VAD_FEATURES), ("之後才知道的", LATER_FEATURES)):
        print(f"\n== {title} ==")
        print(f"  {'特徵':24}{'AUC':>6}{'方向':>4}{'容 0 段':>14}{'容 1 段':>14}")
        res = []
        for name in names:
            pos = [float(feats[k][name]) for k in no if feats[k].get(name) is not None]
            neg = [float(feats[k][name]) for k in has if feats[k].get(name) is not None]
            if not pos or not neg:
                continue
            a = auc(pos, neg)
            d = 1 if a >= 0.5 else -1  # 1: no content scores higher
            c0, c1 = catch(pos, neg, d, 0), catch(pos, neg, d, 1)
            res.append((max(a, 1 - a), name, d, c0, c1, len(pos), len(neg)))
        for a, name, d, c0, c1, p, q in sorted(res, reverse=True):
            sign = "≥" if d == 1 else "≤"
            print(
                f"  {name:24}{a:6.3f}{sign:>4}{c0[0]:>4}/{p}（{c0[1]:.3g}）{c1[0]:>4}/{p}（{c1[1]:.3g}）"
            )
    print(f"\n逐段寫到 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
