"""Which per-segment features separate the listener labels? (2026-10-20)

Input: the feature table of `segment_features.py` (`data/logs/features/`), labels from the
scan results of `scan_short_segments.py` (Qwen and AssemblyAI against faster-whisper).
Plan: docs/nightly/2026-10-20_特徵蒐集/plan.md item 4.

Labels, two views:
- base: error = both listeners >= 0.5, clean = Qwen < 0.5 (and AssemblyAI too, where asked);
  the same as `outlier_vs_listener.labels`, so the numbers compare with the 2026-10-20
  baselines (avg_logprob 56/91, kNN distance 58/91 in the top 91)
- tiers of docs/error-labels-plan.md 9.2; the hard comparison is strong error against clean

Per feature: ROC AUC (< 0.5 means smaller values are the errors; the "best direction" column
flips those), and how many errors land in the top N where N = number of errors. Then a
logistic regression with 5-fold cross-validation, avg_logprob alone against all features,
both judged by the same top-N count over the out-of-fold scores. The labels came from
listeners only, none of these features took part, so this is not circular.

Prints counts and AUCs only, no transcripts.

Usage:
    python experiments/feature_vs_labels.py --limit 747
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from disagreement_patterns import classify, prompt_words  # noqa: E402
from label_tiers import tiers  # noqa: E402
from outlier_vs_listener import FIRST, SECOND, labels  # noqa: E402
from scan_short_segments import OUT_DIR, load_results, population  # noqa: E402
from second_listener import DB  # noqa: E402
from segment_features import TABLE, load  # noqa: E402

SKIP = {"key", "tray_text_hash", "entry_point", "rerun_same_as_tray", "rerun_empty"}


def all_tiers(limit: int) -> dict[str, str]:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[:limit]
    conn.close()
    return tiers(items, load_results(OUT_DIR / FIRST), load_results(OUT_DIR / SECOND))


def top_hits(y: np.ndarray, s: np.ndarray) -> int:
    n = int(y.sum())
    return int(y[np.argsort(-s, kind="stable")[:n]].sum())


def matrix(rows: list[dict], names: list[str]) -> np.ndarray:
    """Feature matrix; missing values become the column median plus a missing flag."""
    cols = []
    for n in names:
        v = np.array([float(r[n]) if isinstance(r.get(n), (int, float)) else np.nan for r in rows])
        if np.isnan(v).any():
            cols.append(np.isnan(v).astype(float))
            v = np.where(np.isnan(v), np.nanmedian(v), v)
        cols.append(v)
    return np.column_stack(cols)


def cv_scores(X: np.ndarray, y: np.ndarray, seed: int = 0) -> np.ndarray:
    out = np.zeros(len(y))
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(X, y):
        model = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000))
        model.fit(X[tr], y[tr])
        out[te] = model.predict_proba(X[te])[:, 1]
    return out


def ranked(sel: list[dict], y: np.ndarray, names: list[str]) -> list[tuple]:
    res = []
    for n in names:
        v = np.array([float(r[n]) if isinstance(r.get(n), (int, float)) else np.nan for r in sel])
        ok = ~np.isnan(v)
        if ok.sum() < 20 or not 0 < y[ok].sum() < ok.sum() or len(set(v[ok])) < 2:
            continue
        a = float(roc_auc_score(y[ok], v[ok]))
        sign = 1 if a >= 0.5 else -1
        filled = np.where(ok, v, np.nanmedian(v)) * sign
        res.append((max(a, 1 - a), n, int(ok.sum()), a, top_hits(y, filled), sign, filled))
    return sorted(res, key=lambda t: -t[0])


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--limit", type=int, required=True)
    args = ap.parse_args()

    tier = all_tiers(args.limit)
    print("層級：" + "、".join(f"{k} {v}" for k, v in Counter(tier.values()).most_common()))
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    base = labels(conn, args.limit)
    local = {it["key"]: it["local"] for it in population(conn)[: args.limit]}
    conn.close()
    first = load_results(OUT_DIR / FIRST)
    table = load(TABLE)
    rows = [dict(table[k], tier=t, base=base.get(k)) for k, t in tier.items() if k in table]
    print(f"有特徵的段 {len(rows)}／{len(tier)}")
    names = sorted(
        {
            k
            for r in rows
            for k, v in r.items()
            if k not in SKIP | {"tier", "base"}
            and isinstance(v, (int, float))
            and not isinstance(v, bool)
        }
    )
    names += ["is_first", "is_last"]
    audio = [n for n in names if n not in TEXT_ONLY | DECODER | WORDS]
    words = prompt_words()

    views = {
        "基準（錯 vs 乾淨，outlier_vs_listener.labels）": (
            [r for r in rows if r["base"] is not None],
            lambda r: r["base"],
        ),
        "強錯 vs 乾淨（9.2 層級）": (
            [r for r in rows if r["tier"] in ("strong", "clean")],
            lambda r: int(r["tier"] == "strong"),
        ),
    }
    for title, (sel, lab) in views.items():
        y = np.array([lab(r) for r in sel])
        n_err = int(y.sum())
        print(f"\n== {title}：錯 {n_err}、乾淨 {len(y) - n_err} ==")
        print(f"  {'特徵':24} {'有值':>5} {'AUC':>6} {'較佳方向':>8} 前 {n_err} 段抓到")
        res = ranked(sel, y, names)
        for _best, n, cnt, a, hits, sign, _f in res[:25]:
            print(f"  {n:24} {cnt:5d} {a:6.3f} {('大' if sign > 0 else '小') + '＝錯':>8} {hits}")

        print(f"  邏輯迴歸 5 折（5 個切法平均），前 {n_err} 段抓到／AUC：")
        combos = [
            ("avg_logprob 單一", ["min_avg_logprob"]),
            ("解碼摘要（tray 已存）", sorted(DECODER)),
            ("解碼＋音訊／DB", sorted(DECODER) + audio),
            ("解碼＋音訊＋文字（tray 之後都有）", sorted(DECODER) + audio + sorted(TEXT_ONLY)),
            ("再加字詞機率（要 word_timestamps）", names),
            ("只有音訊／DB（不看轉錄）", audio),
        ]
        for name, cols in combos:
            X = matrix(sel, [c for c in cols if c in names or c == "min_avg_logprob"])
            hits, aucs = [], []
            for seed in range(5):
                sc = cv_scores(X, y, seed)
                hits.append(top_hits(y, sc))
                aucs.append(roc_auc_score(y, sc))
            print(
                f"    {name:34} {np.mean(hits):5.1f}（{min(hits)}–{max(hits)}）  {np.mean(aucs):.3f}"
            )

        print("  AUC 前三的特徵，各自排最前面 5 段的層級／類型（disagreement_patterns.classify）：")
        for _best, n, *_rest, filled in res[:3]:
            top = np.argsort(-filled, kind="stable")[:5]
            kinds = []
            for i in top:
                r = sel[i]
                if r["tier"] in ("clean", "boundary_other", "one", "none"):
                    kinds.append(r["tier"])
                else:
                    kinds.append(classify(local[r["key"]], first[r["key"]]["text"], words))
            print(f"    {n}: " + "、".join(kinds))

        print("  依來源分開（entry_point），AUC 接近 0.5 的音訊特徵：")
        for n in ("snr_db", "pitched_ratio", "flatness", "crest"):
            parts = []
            for ep in sorted({r.get("entry_point") for r in sel}):
                sub = [(lab(r), r[n]) for r in sel if r.get("entry_point") == ep and n in r]
                ys = np.array([a for a, _ in sub])
                if 3 <= ys.sum() < len(ys):
                    parts.append(
                        f"{ep} {roc_auc_score(ys, [b for _, b in sub]):.2f}（錯 {int(ys.sum())}）"
                    )
            print(f"    {n}: " + "、".join(parts))
    return 0


# Groups: what the tray logs from the decoder, what needs word_timestamps, what needs the text.
DECODER = {
    "min_avg_logprob",
    "max_temperature",
    "max_compression_ratio",
    "n_decode_segments",
    "tokens",
    "end_over_audio",
    "first_start_sec",
}
WORDS = {"min_word_prob", "mean_word_prob", "low_word_share"}
# Features that need the transcript (the rest come from audio, the DB or the decoder).
TEXT_ONLY = {
    "chars",
    "chars_per_syllable",
    "chars_per_voiced_sec",
    "cps",
    "zlib_ratio",
    "uniq_ratio",
    "punct_density",
    "ascii_ratio",
}

if __name__ == "__main__":
    raise SystemExit(main())
