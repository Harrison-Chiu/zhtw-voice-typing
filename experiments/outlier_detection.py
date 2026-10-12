"""離群偵測 vs 既有錯誤訊號（2026-10-13 夜間任務 B6）。

問題：kNN 距離與 isolation forest 挑出的離群段，跟 `scan_error_candidates.py` 的候選、
絕對轉錄秒數（> 1.5 s）重疊多少，有沒有挑到既有訊號漏掉的段。

跑之前寫下的預期：
- 離群段應該大量落在既有訊號已標的段（候選率遠高於全庫基準 6.4%）
- 若幾乎不重疊，代表特徵在抓別的東西（例如講話方式），要讀實際輸出才能判斷
- 離群不等於錯誤；是不是錯誤由 B7 判斷，本腳本只回答「挑到什麼、跟誰重疊」

特徵只用每段都有的欄位與文字統計（DB 沒有 avg_logprob／no_speech_prob）：
log 音訊長度、log 轉錄秒數、每秒字數、zlib 壓縮比、相異字比例、標點密度、英數字比例。
不放「轉錄秒數÷音訊長度」，理由見 `docs/decisions.md` D14。

輸出含 job_id 與訊號名稱，不含逐字稿，寫到 `experiments/results/`（gitignore）。
用法：
    python experiments/outlier_detection.py --scan data/logs/review/scan_2026-10-13.json
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import unicodedata
import zlib
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import NearestNeighbors

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ["log_audio", "log_dt", "cps", "zlib_ratio", "uniq_ratio", "punct_density", "ascii_ratio"]


def text_features(text: str, audio_sec: float) -> dict[str, float]:
    chars = [c for c in text if not c.isspace()]
    n = len(chars)
    punct = sum(1 for c in chars if unicodedata.category(c).startswith("P"))
    content = n - punct
    ascii_n = sum(1 for c in chars if c.isascii() and c.isalnum())
    b = text.encode("utf-8")
    return {
        "cps": content / audio_sec if audio_sec > 0 else 0.0,
        "zlib_ratio": len(b) / len(zlib.compress(b)) if b else 0.0,
        "uniq_ratio": len(set(chars)) / n if n else 0.0,
        "punct_density": punct / n if n else 0.0,
        "ascii_ratio": ascii_n / content if content else 0.0,
    }


def robust_z(x: np.ndarray) -> np.ndarray:
    med = np.median(x, axis=0)
    iqr = np.percentile(x, 75, axis=0) - np.percentile(x, 25, axis=0)
    iqr[iqr == 0] = 1.0
    return (x - med) / iqr


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data/logs/history.sqlite3"))
    ap.add_argument("--scan", required=True)
    ap.add_argument("--top", type=float, default=0.05, help="各方法取前幾成當離群（預設 5%%）")
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20261013)
    ap.add_argument("--out", default=str(ROOT / "experiments/results/outlier_detection_2026-10-13.json"))
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT job_id, segment_index, audio_sec, transcribe_sec, COALESCE(processed_text, raw_text, '') "
        "FROM segments WHERE audio_sec > 0"
    ).fetchall()
    keys, feats = [], []
    for job, idx, a, dt, text in rows:
        f = text_features(text, a)
        f["log_audio"] = math.log(a)
        f["log_dt"] = math.log(max(dt or 0.0, 0.01))
        keys.append(f"{job}:{idx}")
        feats.append([f[k] for k in FEATURES])
    X = robust_z(np.array(feats))
    n = len(keys)
    top_n = int(round(n * args.top))

    iso = IsolationForest(n_estimators=300, random_state=args.seed).fit(X)
    iso_score = -iso.score_samples(X)  # 越大越離群
    nn = NearestNeighbors(n_neighbors=args.k + 1).fit(X)
    dist, _ = nn.kneighbors(X)
    knn_score = dist[:, 1:].mean(axis=1)

    scan = json.loads(Path(args.scan).read_text(encoding="utf-8"))
    sig: dict[str, list[str]] = {}
    for e in scan["entries"]:
        if e["group"] == "candidate":
            sig[f"{e['job_id']}:{e['segment_index']}"] = [s["name"] for s in e["signals"]]
    dt_arr = np.array([math.exp(r[1]) for r in feats])
    slow = {keys[i] for i in range(n) if dt_arr[i] > 1.5}
    cand = set(sig)
    base = len(cand) / n

    report = {"segments": n, "top_n": top_n, "candidates": len(cand), "base_rate": base, "methods": {}}
    picked = {}
    for name, score in [("isolation_forest", iso_score), ("knn_mean_dist", knn_score)]:
        order = np.argsort(-score)[:top_n]
        top = [keys[i] for i in order]
        picked[name] = set(top)
        in_cand = [k for k in top if k in cand]
        by_sig: dict[str, int] = {}
        for k in in_cand:
            for s in sig[k]:
                by_sig[s] = by_sig.get(s, 0) + 1
        sig_total: dict[str, int] = {}
        for ss in sig.values():
            for s in ss:
                sig_total[s] = sig_total.get(s, 0) + 1
        # 沒被既有訊號標到的離群段：記主要是哪個特徵讓它離群
        drivers: dict[str, int] = {}
        missed = []
        for i in order:
            if keys[i] in cand:
                continue
            j = int(np.argmax(np.abs(X[i])))
            d = f"{FEATURES[j]}{'+' if X[i, j] > 0 else '-'}"
            drivers[d] = drivers.get(d, 0) + 1
            missed.append({"key": keys[i], "driver": d, "audio_sec": round(math.exp(feats[i][0]), 2)})
        report["methods"][name] = {
            "in_candidates": len(in_cand),
            "candidate_rate": len(in_cand) / top_n,
            "enrichment": (len(in_cand) / top_n) / base,
            "in_slow_gt_1.5s": sum(1 for k in top if k in slow),
            "signal_recall": {s: f"{by_sig.get(s, 0)}/{t}" for s, t in sorted(sig_total.items(), key=lambda x: -x[1])},
            "not_in_candidates": len(missed),
            "not_in_candidates_driver": dict(sorted(drivers.items(), key=lambda x: -x[1])),
            "not_in_candidates_list": missed,
        }
    both = picked["isolation_forest"] & picked["knn_mean_dist"]
    report["overlap_iso_knn"] = len(both)
    report["slow_total"] = len(slow)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, m in report["methods"].items():
        print(f"== {name}: top {top_n}/{n}")
        for k, v in m.items():
            if k != "not_in_candidates_list":
                print(f"  {k}: {v}")
    print(f"兩法重疊 {len(both)}/{top_n}；全庫候選 {len(cand)}（{base:.1%}），轉錄 >1.5s {len(slow)}")
    print(f"寫出 {args.out}")


if __name__ == "__main__":
    main()
