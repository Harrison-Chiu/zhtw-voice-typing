"""Do outlier scores find the errors that two second listeners agree on? (2026-10-20)

Labels come from `scan_short_segments.py`, nobody listened:
- error: Qwen and AssemblyAI both disagree with faster-whisper by >= 0.5
- clean: Qwen disagrees by < 0.5 (and AssemblyAI too, where it was asked)
- everything else (only one listener disagrees) is left out

On the 2026-10-20 checks, two listeners agreeing against faster-whisper looked like real
faster-whisper errors whenever the outputs were read; that is the assumption these labels
rest on.

Scores compared on the labelled segments, by ROC AUC (0.5 = no better than chance):
- unsupervised: isolation forest and mean kNN distance, fitted on every segment in the DB,
  with the features of `outlier_detection.py` (2026-10-13)
- each feature alone, as the baseline an outlier method has to beat
- supervised kNN, leave-one-out: share of error labels among the k nearest labelled segments

Prints counts and AUCs only, no transcripts.

Usage:
    python experiments/outlier_vs_listener.py --limit 200
"""

from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score
from sklearn.neighbors import NearestNeighbors

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from outlier_detection import FEATURES, robust_z, text_features  # noqa: E402
from scan_short_segments import (  # noqa: E402
    DB,
    OUT_DIR,
    disagreement,
    has_text,
    load_results,
    population,
)

FIRST = "qwen__qwen3-asr-1.7b+pre-qwen.jsonl"
SECOND = "assemblyai__universal-3-6-pro+pre-none.jsonl"


def labels(conn: sqlite3.Connection, limit: int) -> dict[str, int]:
    first = load_results(OUT_DIR / FIRST)
    second = load_results(OUT_DIR / SECOND)
    out: dict[str, int] = {}
    for it in population(conn)[:limit]:
        k = it["key"]
        if not has_text(first, k):
            continue
        d1 = disagreement(it["local"], first[k]["text"])
        d2 = disagreement(it["local"], second[k]["text"]) if has_text(second, k) else None
        if d1 < 0.5 and (d2 is None or d2 < 0.5):
            out[k] = 0
        elif d1 >= 0.5 and d2 is not None and d2 >= 0.5:
            out[k] = 1
    return out


def auc(y: np.ndarray, s: np.ndarray) -> float:
    return float(roc_auc_score(y, s)) if 0 < y.sum() < len(y) else float("nan")


def outlier_scores(conn: sqlite3.Connection, k: int = 10, seed: int = 20261013):
    """Features and unsupervised scores for every segment in the DB, in one key order."""
    rows = conn.execute(
        "SELECT job_id, segment_index, audio_sec, transcribe_sec, "
        "COALESCE(processed_text, raw_text, '') FROM segments WHERE audio_sec > 0"
    ).fetchall()
    keys, feats = [], []
    for job, idx, a, dt, text in rows:
        f = text_features(text, a)
        f["log_audio"] = math.log(a)
        f["log_dt"] = math.log(max(dt or 0.0, 0.01))
        keys.append(f"{job}:{idx}")
        feats.append([f[name] for name in FEATURES])
    raw = np.array(feats)
    X = robust_z(raw)
    iso = -IsolationForest(n_estimators=300, random_state=seed).fit(X).score_samples(X)
    dist, _ = NearestNeighbors(n_neighbors=k + 1).fit(X).kneighbors(X)
    return keys, raw, X, iso, dist[:, 1:].mean(axis=1)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--limit", type=int, required=True, help="跟 scan_short_segments.py 同一個 --limit"
    )
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20261013)
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    lab = labels(conn, args.limit)
    keys, raw, X, iso, knn_dist = outlier_scores(conn, args.k, args.seed)
    conn.close()
    pos = {k: i for i, k in enumerate(keys)}

    idx = np.array([pos[k] for k in lab if k in pos])
    y = np.array([lab[k] for k in lab if k in pos])
    print(
        f"全庫 {len(keys)} 段；有標籤 {len(y)} 段（錯 {int(y.sum())}、乾淨 {int(len(y) - y.sum())}）"
    )
    if y.sum() < 5:
        print("錯誤標籤少於 5 段，AUC 沒有意義，停止")
        return 0

    print("\n非監督（全庫擬合，只在有標籤的段上算 AUC）：")
    print(f"  isolation forest  {auc(y, iso[idx]):.3f}")
    print(f"  kNN 平均距離      {auc(y, knn_dist[idx]):.3f}")
    print("\n單一特徵（AUC < 0.5 表示反向，例如越小越可能錯）：")
    for j, name in enumerate(FEATURES):
        print(f"  {name:14} {auc(y, raw[idx, j]):.3f}")

    # Short audio alone already separates well; compare at equal numbers flagged.
    n_err = int(y.sum())
    print(f"\n各取前 {n_err} 段（= 錯誤數）時抓到的錯：")
    for name, s in (
        ("最短音訊", -raw[idx, FEATURES.index("log_audio")]),
        ("isolation forest", iso[idx]),
        ("kNN 平均距離", knn_dist[idx]),
    ):
        print(f"  {name:16} {int(y[np.argsort(-s)[:n_err]].sum())}")

    Xl = X[idx]
    _, nb = NearestNeighbors(n_neighbors=args.k + 1).fit(Xl).kneighbors(Xl)
    loo = np.array([y[row[1:]].mean() for row in nb])
    print(f"\n監督式 kNN（k={args.k}，留一）：{auc(y, loo):.3f}")
    order = np.argsort(-loo)
    top = order[: max(1, len(y) // 10)]
    print(f"  分數前 10%（{len(top)} 段）裡是錯的：{int(y[top].sum())}；全體錯誤率 {y.mean():.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
