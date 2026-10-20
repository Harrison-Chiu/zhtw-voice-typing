"""kNN distance and faster-whisper's own confidence together (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 6. Separately, the mean kNN distance
of `outlier_vs_listener.outlier_scores` and the rerun min_avg_logprob of `fw_confidence.py` each
catch close to 60 of the errors in their top N. If they catch different segments, both together
could flag more errors locally, without a second listener.

Labels: strong errors (and strong＋split) against clean segments, under the frozen 9.2 tiers and
under the proposed tiers of `proposed_tiers.py`. Scores:
- each alone; overlap of their top N (N = number of errors)
- rank average of the two (no fitting)
- logistic regression on both (standardised), leave-one-out
Reported: ROC AUC and how many errors fall in the top N. Fill-time item 7 adds the kNN distance
recomputed without the transcription time feature (`log_dt`, the delay that D14 already checks),
and each other feature left out in turn.

    uv run python experiments/knn_plus_confidence.py
Counts only; nothing with transcript text is written.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.neighbors import NearestNeighbors
from sklearn.model_selection import LeaveOneOut, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outlier_detection import FEATURES  # noqa: E402
from outlier_vs_listener import outlier_scores  # noqa: E402
from proposed_tiers import proposed_tiers  # noqa: E402
from second_listener import DB  # noqa: E402
from source_styles import RERUN, load_sources  # noqa: E402


def top_hits(y: np.ndarray, s: np.ndarray) -> tuple[int, set[int]]:
    n = int(y.sum())
    top = set(np.argsort(-s, kind="stable")[:n].tolist())
    return sum(int(y[i]) for i in top), top


def main() -> int:
    _, meta = load_sources()
    conf = {}
    for line in RERUN.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        conf[r["key"]] = r.get("min_avg_logprob")  # the last run of a key wins
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    keys, _, X, _, knn = outlier_scores(conn)
    knn_of = dict(zip(keys, knn, strict=True))
    without = {}
    for i, name in enumerate(FEATURES):
        Xi = np.delete(X, i, axis=1)
        dist, _ = NearestNeighbors(n_neighbors=11).fit(Xi).kneighbors(Xi)
        without[name] = dict(zip(keys, dist[:, 1:].mean(axis=1), strict=True))
    tiers = {"凍結": {k: m["tier"] for k, m in meta.items()}, "建議": proposed_tiers()}
    for name, t in tiers.items():
        for label, err in (("強錯", {"strong"}), ("強錯＋答案未定", {"strong", "split"})):
            ks = [
                k
                for k in t
                if (t[k] in err or t[k] == "clean")
                and k in conf
                and k in knn_of
                and conf[k] is not None
            ]
            y = np.array([t[k] in err for k in ks], dtype=int)
            a = np.array([knn_of[k] for k in ks])
            b = np.array([-conf[k] for k in ks])
            x = np.column_stack([a, b])
            rank = (rankdata(a) + rankdata(b)) / 2
            lr = cross_val_predict(
                make_pipeline(StandardScaler(), LogisticRegression()),
                x,
                y,
                cv=LeaveOneOut(),
                method="predict_proba",
            )[:, 1]
            ha, ta = top_hits(y, a)
            hb, tb = top_hits(y, b)
            both = len({i for i in ta & tb if y[i]})
            print(f"{name}，{label} {y.sum()} 對乾淨 {len(y) - y.sum()}")
            print(f"  kNN 距離     AUC {roc_auc_score(y, a):.3f}  前 {y.sum()} 抓到 {ha}")
            print(
                f"  avg_logprob  AUC {roc_auc_score(y, b):.3f}  前 {y.sum()} 抓到 {hb}（兩者都抓到 {both}）"
            )
            for sname, s in (("排名平均", rank), ("邏輯迴歸留一", lr)):
                h, _ = top_hits(y, s)
                print(f"  {sname:10} AUC {roc_auc_score(y, s):.3f}  前 {y.sum()} 抓到 {h}")
            parts = []
            for fname, d in without.items():
                s = np.array([d[k] for k in ks])
                h, top = top_hits(y, s)
                over = len({i for i in top & tb if y[i]})
                parts.append(
                    f"{fname} {roc_auc_score(y, s):.3f}／{h}（跟 avg_logprob 重疊 {over}）"
                )
            print("  kNN 拿掉一個特徵（AUC／前 N 抓到）：" + "、".join(parts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
