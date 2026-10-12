"""Merge another history.sqlite3 (e.g. one left in an old worktree) into the main history store.

Non-destructive: the source DB and its audio are only read; audio files are copied, not moved.
Rows whose job id already exists in the main DB are skipped, never overwritten. Each merged
job gets a `legacy_imports` row (`<tag>:<job_id>`), so a rerun skips it and the provenance
stays queryable. Before writing, the main DB is backed up with the SQLite backup API.

Usage:
    python scripts/merge_history_db.py --source data/logs/orphan_c2d4_2026-08 --tag orphan_c2d4_2026-08
    python scripts/merge_history_db.py --source ... --tag ... --apply

Without `--apply` it only reports what would be merged.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from asr_input.output.history_store import DEFAULT_DB_PATH  # noqa: E402

CHILD_TABLES = ("segments", "corpus_labels", "asr_attempts")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _columns(conn: sqlite3.Connection, schema: str, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA {schema}.table_info({table})")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--source", type=Path, required=True, help="含 history.sqlite3 與 audio/ 的資料夾"
    )
    parser.add_argument("--tag", required=True, help="寫進 legacy_imports.source_key 的前綴")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    src_db = args.source / "history.sqlite3"
    src_audio = args.source / "audio"
    main_audio = args.db.parent / "audio"

    conn = sqlite3.connect(f"file:{args.db.resolve().as_posix()}", uri=True)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("ATTACH DATABASE ? AS src", (f"file:{src_db.as_posix()}?mode=ro",))
    (src_version,) = conn.execute("SELECT version FROM src.schema_meta").fetchone()
    (main_version,) = conn.execute("SELECT version FROM main.schema_meta").fetchone()
    if src_version != main_version:
        print(f"schema 版本不同（來源 {src_version}、主庫 {main_version}），不合併")
        return 1
    for table in ("jobs", *CHILD_TABLES):
        if _columns(conn, "src", table) != _columns(conn, "main", table):
            print(f"{table} 欄位不同，不合併")
            return 1

    jobs = conn.execute(
        """SELECT id, audio_path FROM src.jobs
           WHERE id NOT IN (SELECT id FROM main.jobs)
             AND ? || ':' || id NOT IN (SELECT source_key FROM main.legacy_imports)
           ORDER BY created_at""",
        (args.tag,),
    ).fetchall()
    (total,) = conn.execute("SELECT COUNT(*) FROM src.jobs").fetchone()
    print(f"來源 {total} 個 job，待合併 {len(jobs)} 個（其餘 id 已在主庫）")

    copies = []
    for job_id, audio_path in jobs:
        if not audio_path:
            continue
        name = Path(audio_path.replace("\\", "/")).name
        src_file, dst_file = src_audio / name, main_audio / name
        if not src_file.exists():
            print(f"缺音檔：{src_file}，不合併")
            return 1
        if dst_file.exists() and _sha256(dst_file) != _sha256(src_file):
            print(f"主庫已有同名但內容不同的音檔：{dst_file}，不合併")
            return 1
        copies.append((src_file, dst_file))

    if not args.apply:
        print(f"（試跑）會複製 {len(copies)} 個音檔；加 --apply 才寫入")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = args.db.parent / "backup" / f"history_before_merge_{args.tag}_{stamp}.sqlite3"
    backup.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(backup) as dst:
        conn.backup(dst)
    print(f"已備份主庫：{backup}")

    for src_file, dst_file in copies:
        if not dst_file.exists():
            shutil.copy2(src_file, dst_file)
        if _sha256(dst_file) != _sha256(src_file):
            print(f"複製後雜湊不符：{dst_file}，中止（資料庫尚未寫入）")
            return 1

    ids = [job_id for job_id, _ in jobs]
    now = datetime.now(UTC).isoformat()
    with conn:
        conn.execute("CREATE TEMP TABLE merge_ids(id TEXT PRIMARY KEY)")
        conn.executemany("INSERT INTO merge_ids VALUES (?)", [(i,) for i in ids])
        cols = ", ".join(_columns(conn, "main", "jobs"))
        conn.execute(
            f"INSERT INTO main.jobs({cols}) SELECT {cols} FROM src.jobs WHERE id IN merge_ids"
        )
        for table in CHILD_TABLES:
            cols = ", ".join(_columns(conn, "main", table))
            conn.execute(
                f"INSERT INTO main.{table}({cols}) SELECT {cols} FROM src.{table} "
                "WHERE job_id IN merge_ids"
            )
        conn.executemany(
            "INSERT INTO main.legacy_imports(source_key, job_id, imported_at) VALUES (?, ?, ?)",
            [(f"{args.tag}:{i}", i, now) for i in ids],
        )

    for table in ("jobs", *CHILD_TABLES):
        key = "id" if table == "jobs" else "job_id"
        (n_src,) = conn.execute(
            f"SELECT COUNT(*) FROM src.{table} WHERE {key} IN merge_ids"
        ).fetchone()
        (n_main,) = conn.execute(
            f"SELECT COUNT(*) FROM main.{table} WHERE {key} IN merge_ids"
        ).fetchone()
        mark = "OK" if n_src == n_main else "不符"
        print(f"{table}: 來源 {n_src}、主庫 {n_main} {mark}")
    print(f"integrity_check: {conn.execute('PRAGMA main.integrity_check').fetchone()[0]}")
    print(
        f"foreign_key_check: {len(conn.execute('PRAGMA main.foreign_key_check').fetchall())} 筆問題"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
