"""把錯誤掃描候選、離群段、對照組併成 AI 主裁的母體（2026-10-13 夜間任務 B7）。

輸出與 `scan_error_candidates.py` 同格式（`entries`），可直接餵 `preannotate_review_queue.py --candidates`。
每筆多一個 `group`：candidate／outlier（只有離群偵測挑到、掃描沒標）／control（掃描的對照組）。

音訊：新版 job 用 `jobs.audio_path` 切 start/end；2026-08-12 以前匯入的舊段音訊在
`segments.metadata_json.legacy_audio_path`（一段一個 wav），改指向那個檔、整檔使用。兩者都沒有就丟掉並計數。

輸出含逐字稿，寫到 `data/logs/review/`（gitignore）。
用法：
    python experiments/build_review_pool.py --scan data/logs/review/scan_2026-10-13.json \
        --outliers experiments/results/outlier_detection_2026-10-13.json
"""

from __future__ import annotations

import argparse
import collections
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data/logs/history.sqlite3"))
    ap.add_argument("--scan", required=True)
    ap.add_argument("--outliers", required=True)
    ap.add_argument("--out", default=str(ROOT / "data/logs/review/candidates_pool_2026-10-13.json"))
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    scan = json.loads(Path(args.scan).read_text(encoding="utf-8"))
    outl = json.loads(Path(args.outliers).read_text(encoding="utf-8"))

    entries = {f"{e['job_id']}:{e['segment_index']}": dict(e) for e in scan["entries"]}
    methods: dict[str, list[str]] = collections.defaultdict(list)
    for name, m in outl["methods"].items():
        for x in m["not_in_candidates_list"]:
            methods[x["key"]].append(name)

    for key, ms in methods.items():
        if key in entries:  # 已是對照組
            entries[key]["outlier_methods"] = ms
            continue
        job_id, idx = key.split(":")
        r = con.execute(
            "SELECT s.*, j.created_at, j.audio_path, j.sample_rate FROM segments s JOIN jobs j "
            "ON j.id = s.job_id WHERE s.job_id = ? AND s.segment_index = ?",
            (job_id, int(idx)),
        ).fetchone()
        entries[key] = {
            "job_id": job_id,
            "segment_index": int(idx),
            "created_at": r["created_at"],
            "audio_path": r["audio_path"],
            "sample_rate": r["sample_rate"],
            "start_sample": r["start_sample"],
            "end_sample": r["end_sample"],
            "audio_sec": r["audio_sec"],
            "transcribe_sec": r["transcribe_sec"],
            "raw_text": r["raw_text"],
            "processed_text": r["processed_text"],
            "signals": [],
            "group": "outlier",
            "outlier_methods": ms,
        }

    kept, dropped = [], collections.Counter()
    for key, e in entries.items():
        p = e.get("audio_path")
        if not p or not (ROOT / p).exists():
            job_id, idx = key.split(":")
            (meta,) = con.execute(
                "SELECT metadata_json FROM segments WHERE job_id = ? AND segment_index = ?",
                (job_id, int(idx)),
            ).fetchone()
            legacy = json.loads(meta or "{}").get("legacy_audio_path")
            if legacy and (ROOT / legacy).exists():
                e["audio_path"] = legacy.replace("\\", "/")
                e["start_sample"], e["end_sample"] = 0, None
                e["sample_rate"] = e.get("sample_rate") or 16000
                e["audio_source"] = "legacy_segment_wav"
            else:
                dropped[e["group"]] += 1
                continue
        kept.append(e)

    out = {k: v for k, v in scan.items() if k != "entries"}
    out["entries"] = kept
    out["pool_sources"] = {"scan": args.scan, "outliers": args.outliers}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("保留", collections.Counter(e["group"] for e in kept))
    print("沒有音訊而丟掉", dict(dropped))
    print("舊段 wav", sum(1 for e in kept if e.get("audio_source") == "legacy_segment_wav"))
    print("音訊總長 %.0f 秒" % sum(e["audio_sec"] for e in kept))
    print("寫出", args.out)


if __name__ == "__main__":
    main()
