"""Convert the wav files referenced by history jobs to FLAC, then point the DB at them.

Per file, in this order, so a failure at any step leaves a playable file that the DB
points at:
1. `storage.flac_archive.convert_to_flac` writes `<id>.flac` next to the wav and checks
   it sample-for-sample (the wav is untouched)
2. the DB path is updated to the `.flac` (same path style as before)
3. the wav is moved, not deleted, into `--backup-dir`

Two kinds of reference, one per run:
- default: `jobs.audio_path` (one wav per recording, `data/logs/audio/<id>.wav`)
- `--segments`: `segments.metadata_json.legacy_audio_path`, the per-segment wavs of
  recordings made before 2026-08-12 (`data/logs/sessions/<dir>/seg_NNN.wav`, the only
  audio those recordings have). Their file names repeat across session dirs, so the
  backup keeps the session dir: `<backup-dir>/<dir>/seg_NNN.wav`. The raw `legacy_entry`
  in the same metadata still says `seg_NNN.wav`; it is the original log line and is left as is.

Zero-frame wavs cannot be FLAC and are left as they are. The DB is backed up first.

Usage:
    python scripts/migrate_audio_to_flac.py                  # 試跑：只統計
    python scripts/migrate_audio_to_flac.py --apply --backup-dir data/logs/wav_backup_2026-10-13
    python scripts/migrate_audio_to_flac.py --segments --apply --backup-dir data/logs/wav_backup_sessions
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from asr_input.output.history_store import DEFAULT_DB_PATH  # noqa: E402
from asr_input.storage.flac_archive import convert_to_flac  # noqa: E402


def _resolve(text: str) -> Path:
    path = Path(text)
    return path if path.is_absolute() else ROOT / path


def _flac_text(text: str) -> str:
    return text[: -len(".wav")] + ".flac"


def _job_rows(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    return conn.execute(
        "SELECT id, audio_path FROM jobs WHERE audio_path LIKE '%.wav' ORDER BY created_at"
    ).fetchall()


def _segment_rows(conn: sqlite3.Connection) -> list[tuple[tuple[str, int], str]]:
    rows = conn.execute(
        """
        SELECT job_id, segment_index, json_extract(metadata_json, '$.legacy_audio_path') AS path
        FROM segments WHERE path LIKE '%.wav' ORDER BY job_id, segment_index
        """
    ).fetchall()
    return [((job_id, index), path) for job_id, index, path in rows]


def _point_job(conn: sqlite3.Connection, job_id: str, text: str) -> None:
    conn.execute("UPDATE jobs SET audio_path = ? WHERE id = ?", (_flac_text(text), job_id))


def _point_segment(conn: sqlite3.Connection, key: tuple[str, int], text: str) -> None:
    (meta,) = conn.execute(
        "SELECT metadata_json FROM segments WHERE job_id = ? AND segment_index = ?", key
    ).fetchone()
    metadata = json.loads(meta)
    metadata["legacy_audio_path"] = _flac_text(text)
    conn.execute(
        "UPDATE segments SET metadata_json = ? WHERE job_id = ? AND segment_index = ?",
        (json.dumps(metadata, ensure_ascii=False), *key),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument(
        "--segments", action="store_true", help="轉舊版逐段音檔（legacy_audio_path）"
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    rows = _segment_rows(conn) if args.segments else _job_rows(conn)
    point = _point_segment if args.segments else _point_job
    kind = "舊版分段" if args.segments else "job"
    missing = [row_id for row_id, text in rows if not _resolve(text).exists()]
    total_bytes = sum(_resolve(t).stat().st_size for _, t in rows if _resolve(t).exists())
    print(f"wav {kind} {len(rows)} 個（{total_bytes / 1e6:.0f} MB），檔案不存在 {len(missing)} 個")
    if not args.apply:
        print("（試跑）加 --apply --backup-dir <dir> 才轉檔")
        return 0
    if args.backup_dir is None:
        print("--apply 需要 --backup-dir")
        return 1

    backup_dir = args.backup_dir if args.backup_dir.is_absolute() else ROOT / args.backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    db_backup = args.db.parent / "backup" / f"history_before_flac_{stamp}.sqlite3"
    db_backup.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_backup) as dst:
        conn.backup(dst)
    print(f"已備份主庫：{db_backup}")

    status = Counter()
    flac_bytes = 0
    started = time.perf_counter()
    for n, (row_id, text) in enumerate(rows, 1):
        wav = _resolve(text)
        if not wav.exists():
            status["missing"] += 1
            continue
        result = convert_to_flac(wav)
        status[result.status] += 1
        if not result.ok:
            if result.status == "failed":
                print(f"失敗 {row_id}: {result.error}")
            continue
        flac_bytes += result.target_bytes or 0
        with conn:
            point(conn, row_id, text)
        target = backup_dir / wav.parent.name / wav.name if args.segments else backup_dir / wav.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(wav), str(target))
        if n % 100 == 0:
            print(f"{n}/{len(rows)} {time.perf_counter() - started:.0f}s")

    print(dict(status))
    print(f"FLAC 合計 {flac_bytes / 1e6:.0f} MB（wav 原為 {total_bytes / 1e6:.0f} MB）")
    print(f"耗時 {time.perf_counter() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
