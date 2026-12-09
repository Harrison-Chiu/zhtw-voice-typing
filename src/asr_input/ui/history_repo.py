"""Pure-Python SQLite history repository for the local Workbench UI."""

from __future__ import annotations

import difflib
import io
import json
import sqlite3
import wave
from collections import defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from asr_input.ui.corrections import assess_term_risk, extract_correction_spans


def _format_local_ts(iso_ts: str | None) -> str:
    if not iso_ts:
        return ""
    try:
        dt = datetime.fromisoformat(iso_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return str(iso_ts)


def _local_date(iso_ts: str | None) -> str:
    formatted = _format_local_ts(iso_ts)
    return formatted[:10] if len(formatted) >= 10 else ""


def _final_candidates(final_text: str, segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """B9 candidate spans (beam alternatives kept per segment) placed in the job's final text.

    Spans whose text no longer matches (edited by hand since) are dropped by `locate`.
    """
    if not any(seg.get("candidates") for seg in segments):
        return []
    from asr_input.processing.candidates import locate

    kept = [seg for seg in segments if not seg.get("rejected") and not seg.get("empty")]
    return locate(
        final_text,
        [seg.get("processed_text") or "" for seg in kept],
        [seg.get("candidates") or [] for seg in kept],
    )


def _inline_diff_ops(before: str, after: str) -> list[dict[str, str]]:
    if before == after:
        return [{"op": "equal", "text": after}] if after else []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    ops: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            ops.append({"op": "equal", "text": before[i1:i2]})
        elif tag == "delete":
            ops.append({"op": "delete", "text": before[i1:i2]})
        elif tag == "insert":
            ops.append({"op": "insert", "text": after[j1:j2]})
        else:
            ops.append({"op": "delete", "text": before[i1:i2]})
            ops.append({"op": "insert", "text": after[j1:j2]})
    return ops


class UIHistoryRepository:
    """Fast, pure-Python repository powering Workbench history, stats, clips, and edits."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self, *, readonly: bool = False):
        if not self.db_path.exists():
            raise FileNotFoundError(f"History DB not found: {self.db_path}")
        if readonly:
            uri = f"{self.db_path.resolve().as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=5)
        else:
            conn = sqlite3.connect(self.db_path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        if not readonly:
            conn.execute("PRAGMA foreign_keys=ON")
        try:
            if readonly:
                yield conn
            else:
                with conn:
                    yield conn
        finally:
            conn.close()

    def exists(self) -> bool:
        return self.db_path.exists()

    def get_stats(self) -> dict[str, Any]:
        if not self.db_path.exists():
            return {
                "db_exists": False,
                "total_jobs": 0,
                "completed_jobs": 0,
                "total_segments": 0,
                "today_jobs": 0,
                "active_days": 0,
                "total_audio_sec": 0.0,
                "fallback_count": 0,
                "rejected_count": 0,
                "edited_count": 0,
                "candidate_corrections": 0,
                "confirmed_corrections": 0,
                "daily_trend": [],
            }

        with self._connect(readonly=True) as conn:
            job_rows = conn.execute(
                "SELECT id, created_at, state, sample_rate, received_frames, "
                "text, metadata_json FROM jobs"
            ).fetchall()
            total_segments = conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
            fallback_count = conn.execute(
                "SELECT COUNT(*) FROM segments WHERE fallback = 1"
            ).fetchone()[0]
            rejected_count = conn.execute(
                "SELECT COUNT(*) FROM corpus_labels WHERE label = 'hallucination-rejected'"
            ).fetchone()[0]
            corr_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM corrections GROUP BY status"
            ).fetchall()

        today_str = datetime.now().strftime("%Y-%m-%d")
        day_counts: dict[str, int] = defaultdict(int)
        total_audio_sec = 0.0
        completed_jobs = 0
        today_jobs = 0
        edited_count = 0

        for row in job_rows:
            if row["state"] == "completed":
                completed_jobs += 1
            sr = row["sample_rate"] or 16000
            total_audio_sec += (row["received_frames"] or 0) / sr
            day = _local_date(row["created_at"])
            if day:
                day_counts[day] += 1
                if day == today_str:
                    today_jobs += 1
            meta = json.loads(row["metadata_json"] or "{}")
            if "final_text" in meta and meta.get("final_text") != row["text"]:
                edited_count += 1

        corr_map = {row["status"]: row["cnt"] for row in corr_rows}
        recent_days = sorted(day_counts.items())[-14:]

        return {
            "db_exists": True,
            "total_jobs": len(job_rows),
            "completed_jobs": completed_jobs,
            "total_segments": total_segments,
            "today_jobs": today_jobs,
            "active_days": len(day_counts),
            "total_audio_sec": round(total_audio_sec, 1),
            "fallback_count": fallback_count,
            "rejected_count": rejected_count,
            "edited_count": edited_count,
            "candidate_corrections": corr_map.get("candidate", 0),
            "confirmed_corrections": corr_map.get("confirmed", 0),
            "daily_trend": [{"date": d, "count": c} for d, c in recent_days],
        }

    def list_jobs(
        self,
        *,
        q: str = "",
        date_from: str = "",
        date_to: str = "",
        tag: str = "",
        page: int = 1,
        page_size: int = 30,
    ) -> dict[str, Any]:
        if not self.db_path.exists():
            return {"jobs": [], "total": 0, "page": 1, "page_size": page_size, "total_pages": 1}

        page = max(1, int(page))
        page_size = max(1, min(100, int(page_size)))
        needle = q.strip().lower()
        tag_filter = tag.strip().lower()

        with self._connect(readonly=True) as conn:
            rows = conn.execute(
                """
                SELECT j.id, j.created_at, j.completed_at, j.state, j.sample_rate,
                       j.received_frames, j.audio_path, j.text, j.error, j.metadata_json,
                       (SELECT COUNT(*) FROM segments s WHERE s.job_id = j.id) AS seg_count,
                       (SELECT COUNT(*) FROM segments s WHERE s.job_id = j.id AND s.fallback = 1)
                           AS fallback_segs,
                       (SELECT COUNT(*) FROM segments s WHERE s.job_id = j.id
                        AND s.metadata_json LIKE '%"candidates"%') AS candidate_segs,
                       (SELECT GROUP_CONCAT(DISTINCT c.label)
                        FROM corpus_labels c WHERE c.job_id = j.id) AS labels_csv
                FROM jobs j
                ORDER BY j.created_at DESC
                """
            ).fetchall()

        filtered: list[dict[str, Any]] = []
        for row in rows:
            meta = json.loads(row["metadata_json"] or "{}")
            local_ts = _format_local_ts(row["created_at"])
            local_day = local_ts[:10]
            if date_from and local_day < date_from:
                continue
            if date_to and local_day > date_to:
                continue

            original_text = row["text"] or ""
            final_text = meta.get("final_text") if "final_text" in meta else original_text
            final_text = final_text or ""
            edited = "final_text" in meta and final_text != original_text
            labels = [lbl for lbl in (row["labels_csv"] or "").split(",") if lbl]
            has_fallback = (row["fallback_segs"] or 0) > 0 or "fallback" in labels
            has_rejected = "hallucination-rejected" in labels
            has_audio = bool(row["audio_path"]) or bool(meta.get("legacy_audio_path"))

            if tag_filter and tag_filter != "all":
                if tag_filter == "fallback" and not has_fallback:
                    continue
                if tag_filter == "fallback_exhausted" and "fallback-exhausted" not in labels:
                    continue
                if tag_filter == "rejected" and not has_rejected:
                    continue
                if tag_filter == "edited" and not edited:
                    continue
                if tag_filter == "capture_warning" and "capture-warning" not in labels:
                    continue
                if tag_filter == "slow" and "slow-transcription" not in labels:
                    continue
                if tag_filter == "has_audio" and not has_audio:
                    continue
                if tag_filter == "empty" and (final_text.strip() != ""):
                    continue
                if tag_filter == "candidates" and not row["candidate_segs"]:
                    continue

            if needle:
                haystack = f"{original_text}\n{final_text}\n{row['id']}".lower()
                if needle not in haystack:
                    continue

            sr = row["sample_rate"] or 16000
            duration_sec = round((row["received_frames"] or 0) / sr, 2)
            filtered.append(
                {
                    "id": row["id"],
                    "created_at": row["created_at"],
                    "local_time": local_ts,
                    "state": row["state"],
                    "duration_sec": duration_sec,
                    "segment_count": row["seg_count"] or 0,
                    "text": original_text,
                    "final_text": final_text,
                    "edited": edited,
                    "labels": labels,
                    "has_audio": has_audio,
                    "candidate_segments": row["candidate_segs"] or 0,
                    "error": row["error"],
                }
            )

        total = len(filtered)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        return {
            "jobs": filtered[start : start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def get_job_detail(self, job_id: str) -> dict[str, Any] | None:
        if not self.db_path.exists():
            return None
        with self._connect(readonly=True) as conn:
            job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if job is None:
                return None
            seg_rows = conn.execute(
                "SELECT * FROM segments WHERE job_id = ? ORDER BY segment_index ASC",
                (job_id,),
            ).fetchall()
            attempt_rows = conn.execute(
                "SELECT * FROM asr_attempts WHERE job_id = ? "
                "ORDER BY segment_index ASC, attempt_index ASC",
                (job_id,),
            ).fetchall()
            label_rows = conn.execute(
                "SELECT segment_index, label, source, reason, created_at "
                "FROM corpus_labels WHERE job_id = ?",
                (job_id,),
            ).fetchall()
            corr_rows = conn.execute(
                "SELECT id, original_text, replacement_text, context_text, status, created_at "
                "FROM corrections WHERE job_id = ? ORDER BY id DESC",
                (job_id,),
            ).fetchall()

        meta = json.loads(job["metadata_json"] or "{}")
        attempts_by_seg: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for a in attempt_rows:
            a_meta = json.loads(a["metadata_json"] or "{}")
            attempts_by_seg[a["segment_index"]].append(
                {
                    "attempt_index": a["attempt_index"],
                    "kind": a["kind"],
                    "audio_sec": a["audio_sec"],
                    "transcribe_sec": a["transcribe_sec"],
                    "raw_text": a["raw_text"] or "",
                    "processed_text": a["processed_text"] or "",
                    "adopted": bool(a["adopted"]),
                    "rejected": bool(a_meta.get("rejected")),
                    "decode": a_meta.get("decode"),
                }
            )

        audio_path = self._resolve_audio_path(job["audio_path"], meta)
        job_audio_exists = audio_path is not None and audio_path.exists()

        segments: list[dict[str, Any]] = []
        raw_parts: list[str] = []
        for s in seg_rows:
            s_meta = json.loads(s["metadata_json"] or "{}")
            seg_idx = s["segment_index"]
            is_rejected = bool(s_meta.get("rejected") or s_meta.get("rejected_sub_segments"))
            is_empty = bool(s_meta.get("empty"))
            raw_text = s["raw_text"] or ""
            raw_parts.append(raw_text)
            if is_rejected or is_empty:
                proc_text = s["processed_text"] or ""
            else:
                proc_text = s["processed_text"] or ""

            seg_legacy = self._resolve_audio_path(None, s_meta)
            seg_has_audio = job_audio_exists or (seg_legacy is not None and seg_legacy.exists())
            seg_attempts = attempts_by_seg.get(seg_idx, [])
            adopted_decode = next(
                (a["decode"] for a in seg_attempts if a["adopted"] and a.get("decode")),
                next((a["decode"] for a in seg_attempts if a.get("decode")), None),
            )
            clip_url = (
                f"/api/audio/clip?job_id={job['id']}&segment_index={seg_idx}"
                if seg_has_audio
                else None
            )
            segments.append(
                {
                    "segment_index": seg_idx,
                    "start_sample": s["start_sample"],
                    "end_sample": s["end_sample"],
                    "audio_sec": s["audio_sec"],
                    "transcribe_sec": s["transcribe_sec"],
                    "raw_text": raw_text,
                    "processed_text": proc_text,
                    "fallback": bool(s["fallback"]),
                    "fallback_exhausted": bool(s_meta.get("fallback_exhausted")),
                    "rejected": is_rejected,
                    "rejected_reason": s_meta.get("rejected_reason"),
                    "empty": is_empty,
                    "decode": adopted_decode,
                    "attempts": seg_attempts,
                    "clip_url": clip_url,
                    "candidates": list(s_meta.get("candidates") or []),
                }
            )

        original_text = job["text"] or ""
        final_text = meta.get("final_text") if "final_text" in meta else original_text
        final_text = final_text or ""
        final_candidates = _final_candidates(final_text, segments)
        sr = job["sample_rate"] or 16000

        return {
            "id": job["id"],
            "created_at": job["created_at"],
            "local_time": _format_local_ts(job["created_at"]),
            "state": job["state"],
            "sample_rate": sr,
            "duration_sec": round((job["received_frames"] or 0) / sr, 2),
            "raw_joined": "".join(raw_parts),
            "text": original_text,
            "final_text": final_text,
            "edited": "final_text" in meta and final_text != original_text,
            "edit_history": meta.get("edit_history", []),
            "error": job["error"],
            "audio_url": f"/api/audio/clip?job_id={job['id']}" if job_audio_exists else None,
            "segments": segments,
            "final_candidates": final_candidates,
            "corpus_labels": [dict(lbl) for lbl in label_rows],
            "corrections": [dict(c) for c in corr_rows],
            "diff_processed_final": _inline_diff_ops(original_text, final_text),
            "asr_config": meta.get("asr_config", {}),
            "streaming_config": meta.get("streaming_config", {}),
        }

    def save_job_edit(self, job_id: str, new_final_text: str) -> dict[str, Any]:
        """Persist edited text in `jobs.metadata_json` without mutating original `jobs.text`."""
        with self._connect(readonly=False) as conn:
            row = conn.execute(
                "SELECT text, metadata_json FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Job not found: {job_id}")
            meta = json.loads(row["metadata_json"] or "{}")
            previous = meta.get("final_text") if "final_text" in meta else (row["text"] or "")
            previous = previous or ""
            meta["final_text"] = new_final_text
            if previous != new_final_text:
                history = meta.setdefault("edit_history", [])
                history.append(
                    {
                        "at": datetime.now(UTC).isoformat(),
                        "previous": previous,
                        "next": new_final_text,
                    }
                )
            conn.execute(
                "UPDATE jobs SET metadata_json = ? WHERE id = ?",
                (json.dumps(meta, ensure_ascii=False), job_id),
            )
            spans = extract_correction_spans(previous, new_final_text)
            created_ids: list[int] = []
            now = datetime.now(UTC).isoformat()
            for span in spans:
                cur = conn.execute(
                    """
                    INSERT INTO corrections (
                        job_id, original_text, replacement_text, context_text,
                        status, source, created_at
                    ) VALUES (?, ?, ?, ?, 'candidate', 'observed', ?)
                    """,
                    (
                        job_id,
                        span.original_text,
                        span.replacement_text,
                        span.context_text,
                        now,
                    ),
                )
                created_ids.append(int(cur.lastrowid))

        return {
            "job_id": job_id,
            "final_text": new_final_text,
            "spans_created": len(created_ids),
            "correction_ids": created_ids,
        }

    def list_corrections(self, *, status: str | None = None) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        with self._connect(readonly=True) as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM corrections WHERE status = ? ORDER BY id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM corrections ORDER BY id DESC").fetchall()
        return [
            {
                **dict(r),
                "local_time": _format_local_ts(r["created_at"]),
                "risk": assess_term_risk(r["original_text"], r["replacement_text"]),
            }
            for r in rows
        ]

    def aggregate_correction_candidates(self) -> list[dict[str, Any]]:
        """Group corrections by (original_text, replacement_text) with frequency and risk."""
        items = self.list_corrections()
        groups: dict[tuple[str, str], dict[str, Any]] = {}
        for item in items:
            key = (item["original_text"], item["replacement_text"])
            grp = groups.get(key)
            if grp is None:
                grp = {
                    "original_text": item["original_text"],
                    "replacement_text": item["replacement_text"],
                    "count": 0,
                    "candidate_count": 0,
                    "confirmed_count": 0,
                    "rejected_count": 0,
                    "latest_id": item["id"],
                    "ids": [],
                    "contexts": [],
                    "risk": item["risk"],
                }
                groups[key] = grp
            grp["count"] += 1
            grp["ids"].append(item["id"])
            status = item["status"]
            if status == "candidate":
                grp["candidate_count"] += 1
            elif status == "confirmed":
                grp["confirmed_count"] += 1
            elif status == "rejected":
                grp["rejected_count"] += 1
            if len(grp["contexts"]) < 4 and item["context_text"] not in grp["contexts"]:
                grp["contexts"].append(item["context_text"])
        return sorted(
            groups.values(),
            key=lambda g: (g["candidate_count"], g["count"], g["latest_id"]),
            reverse=True,
        )

    def decide_correction(self, correction_id: int, status: str) -> None:
        if status not in {"confirmed", "rejected", "candidate"}:
            raise ValueError("Invalid correction status")
        with self._connect(readonly=False) as conn:
            conn.execute(
                "UPDATE corrections SET status = ? WHERE id = ?",
                (status, correction_id),
            )

    def preview_dict_rule_impact(
        self,
        source_term: str,
        target_term: str,
        *,
        limit: int = 2000,
    ) -> dict[str, Any]:
        """Scan recent jobs read-only to preview exact sentence impact before adding a rule."""
        src = source_term.strip()
        tgt = target_term.strip()
        risk = assess_term_risk(src, tgt)
        if not src or not self.db_path.exists():
            return {"match_count": 0, "scanned_jobs": 0, "risk": risk, "samples": []}

        with self._connect(readonly=True) as conn:
            rows = conn.execute(
                "SELECT id, created_at, text, metadata_json FROM jobs "
                "WHERE text IS NOT NULL AND text <> '' "
                "ORDER BY created_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()

        matches: list[dict[str, str]] = []
        match_count = 0
        for row in rows:
            meta = json.loads(row["metadata_json"] or "{}")
            text = (meta.get("final_text") if "final_text" in meta else row["text"]) or ""
            if src not in text:
                continue
            match_count += 1
            if len(matches) < 30:
                matches.append(
                    {
                        "job_id": row["id"],
                        "local_time": _format_local_ts(row["created_at"]),
                        "before": text,
                        "after": text.replace(src, tgt) if tgt else text,
                    }
                )
        return {
            "match_count": match_count,
            "scanned_jobs": len(rows),
            "risk": risk,
            "samples": matches,
        }

    def slice_audio_wav_bytes(
        self,
        job_id: str,
        *,
        start_sample: int | None = None,
        end_sample: int | None = None,
        segment_index: int | None = None,
    ) -> bytes:
        """Read job or segment audio (.wav or .flac) and return PCM16 WAV bytes."""
        with self._connect(readonly=True) as conn:
            job = conn.execute(
                "SELECT audio_path, sample_rate, metadata_json FROM jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise FileNotFoundError(f"Job not found: {job_id}")
            seg_row = None
            if segment_index is not None:
                seg_row = conn.execute(
                    "SELECT start_sample, end_sample, metadata_json "
                    "FROM segments WHERE job_id = ? AND segment_index = ?",
                    (job_id, segment_index),
                ).fetchone()

        job_meta = json.loads(job["metadata_json"] or "{}")
        seg_meta = json.loads(seg_row["metadata_json"] or "{}") if seg_row else {}
        audio_path = self._resolve_audio_path(job["audio_path"], job_meta, seg_meta)
        if audio_path is None or not audio_path.exists():
            raise FileNotFoundError(f"Audio file missing for job {job_id}")

        self._ensure_safe_audio_path(audio_path)

        if seg_row is not None and start_sample is None and end_sample is None:
            if job["audio_path"]:
                start_sample = seg_row["start_sample"]
                end_sample = seg_row["end_sample"]

        return _read_audio_slice_as_wav(
            audio_path,
            start_sample=start_sample,
            end_sample=end_sample,
            default_sample_rate=int(job["sample_rate"] or 16000),
        )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        if not self.db_path.exists():
            return default
        with self._connect(readonly=True) as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        from datetime import UTC

        with self._connect(readonly=False) as conn:
            conn.execute(
                """
                INSERT INTO app_settings(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, str(value), datetime.now(UTC).isoformat()),
            )

    def _resolve_audio_path(
        self,
        raw_audio_path: str | None,
        job_meta: dict[str, Any],
        seg_meta: dict[str, Any] | None = None,
    ) -> Path | None:
        candidates = [
            raw_audio_path,
            (seg_meta or {}).get("legacy_audio_path"),
            job_meta.get("legacy_audio_path"),
        ]
        for candidate in candidates:
            if not candidate:
                continue
            path = Path(str(candidate))
            if path.is_absolute():
                return path
            # Relative paths in legacy imports are relative to project root or logs dir
            for base in (self.db_path.parent.parent.parent, self.db_path.parent):
                resolved = (base / path).resolve()
                if resolved.exists():
                    return resolved
            return (self.db_path.parent / path).resolve()
        return None

    def _ensure_safe_audio_path(self, audio_path: Path) -> None:
        resolved = audio_path.resolve()
        logs_root = self.db_path.parent.resolve()
        if not resolved.is_relative_to(logs_root):
            raise PermissionError(f"Audio path outside allowed directory: {resolved}")


def _read_audio_slice_as_wav(
    audio_path: Path,
    *,
    start_sample: int | None,
    end_sample: int | None,
    default_sample_rate: int,
) -> bytes:
    if audio_path.suffix.lower() == ".wav":
        with wave.open(str(audio_path), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate() or default_sample_rate
            total_frames = wf.getnframes()
            s_idx = max(0, int(start_sample or 0))
            e_idx = (
                total_frames
                if end_sample is None
                else min(total_frames, max(s_idx, int(end_sample)))
            )
            wf.setpos(s_idx)
            raw_frames = wf.readframes(max(0, e_idx - s_idx))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setnchannels(n_channels)
            out.setsampwidth(sampwidth)
            out.setframerate(sr)
            out.writeframes(raw_frames)
        return buf.getvalue()

    # Lazy import keeps pure-Python top-level fast and sandbox-safe for WAV tests.
    import soundfile as sf

    info = sf.info(str(audio_path))
    total_frames = int(info.frames)
    s_idx = max(0, int(start_sample or 0))
    e_idx = total_frames if end_sample is None else min(total_frames, max(s_idx, int(end_sample)))
    data, sr = sf.read(
        str(audio_path),
        start=s_idx,
        stop=e_idx,
        dtype="int16",
        always_2d=False,
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1 if getattr(data, "ndim", 1) == 1 else data.shape[1])
        out.setsampwidth(2)
        out.setframerate(int(sr or default_sample_rate))
        out.writeframes(data.tobytes())
    return buf.getvalue()
