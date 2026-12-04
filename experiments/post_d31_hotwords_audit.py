"""Offline audit of post-D31 logs and hotwords usage (TODO item 21, no GPU).

Reads `data/logs/history.sqlite3` in read-only URI mode and compares three eras:
- `pre_0901`: created_at < 2026-09-01 (before D15/D16 short-segment rejection)
- `0901_to_d31`: from 2026-09-01 up to the first job with D31 (`min_segment_sec == 1.5`)
- `post_d31`: from the first D31 job onward

Reports pure counts only (never prints transcript text):
1. Job / segment / duration / length-band distributions per era
2. Slow segments (`transcribe_sec > 1.5`), slow-time share, fallback, and rejections
3. Deterministic signal hit rates (`asr_input.eval.signals.scan_segment`)
4. Occurrence counts of the 7 configured `hotwords` and common homophone errors

Also exports segment IDs (no transcript text) of `post_d31` segments that contain any
configured hotword to `data/logs/review/hotwords_audit/post_d31_hotword_segments.json`
for future GPU A/B testing (with vs. without hotwords).

Usage:
    $env:PYTHONPATH='src;.venv/Lib/site-packages'
    python experiments/post_d31_hotwords_audit.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from asr_input.eval.signals import SLOW_TRANSCRIBE_SEC, Segment, scan_segment  # noqa: E402

DB_PATH = ROOT / "data" / "logs" / "history.sqlite3"
CONFIG_PATH = ROOT / "config.yaml"
OUT_DIR = ROOT / "data" / "logs" / "review" / "hotwords_audit"

HOTWORDS_BEFORE_ASR_CONFIG = "詞表 待辦 清單 聲學 標點 主分支 逗號"
HOTWORDS_SINCE = "2026-06-17"

# Common homophone / typo variants for the 7 configured hotwords (for reference counts).
HOMOPHONE_VARIANTS: dict[str, tuple[str, ...]] = {
    "詞表": ("辭表", "詞錶"),
    "待辦": ("代辦", "帶辦", "待班"),
    "清單": ("輕單", "清擔", "青單"),
    "聲學": ("生學", "升學", "身學"),
    "標點": ("表點", "標店"),
    "主分支": ("主分之", "主分枝"),
    "逗號": ("都號", "豆號", "逗好"),
}


def duration_band(audio_sec: float | None) -> str:
    if audio_sec is None:
        return "unknown"
    if audio_sec < 1.0:
        return "<1s"
    if audio_sec < 1.5:
        return "1-1.5s"
    if audio_sec < 3.0:
        return "1.5-3s"
    if audio_sec < 10.0:
        return "3-10s"
    return ">=10s"


def main() -> int:
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    cfg_hotwords = (cfg.get("asr") or {}).get("hotwords", "")
    hotword_list = [w for w in cfg_hotwords.split() if w]

    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    jobs: dict[str, dict] = {}
    d31_timestamps: list[str] = []
    for row in conn.execute(
        "SELECT id, created_at, state, audio_path, sample_rate, received_frames, metadata_json FROM jobs"
    ):
        meta = json.loads(row["metadata_json"] or "{}")
        asr_cfg = meta.get("asr_config") or {}
        stream_cfg = meta.get("streaming_config") or {}
        min_seg = stream_cfg.get("min_segment_sec")
        if min_seg is not None and float(min_seg) >= 1.5:
            d31_timestamps.append(row["created_at"])

        hotwords = asr_cfg.get("hotwords")
        if hotwords is None and not asr_cfg and (row["created_at"] or "") >= HOTWORDS_SINCE:
            hotwords = HOTWORDS_BEFORE_ASR_CONFIG

        jobs[row["id"]] = {
            "id": row["id"],
            "created_at": row["created_at"],
            "state": row["state"],
            "audio_path": row["audio_path"],
            "sample_rate": row["sample_rate"],
            "received_frames": row["received_frames"],
            "min_segment_sec": min_seg,
            "hotwords": hotwords or "",
            "initial_prompt": asr_cfg.get("initial_prompt") or "",
            "entry_point": meta.get("entry_point", "tray"),
        }

    d31_start = min(d31_timestamps) if d31_timestamps else "2026-10-23T00:00:00"

    def era_of(created_at: str, min_seg: float | None) -> str:
        if created_at < "2026-09-01":
            return "pre_0901"
        if created_at < d31_start:
            return "0901_to_d31"
        # Some CLI jobs or older replays after d31_start might not set min_segment_sec;
        # partition strictly by timeline so eras stay contiguous and complete.
        return "post_d31"

    for j in jobs.values():
        j["era"] = era_of(j["created_at"], j["min_segment_sec"])

    segments_by_era: dict[str, list[dict]] = defaultdict(list)
    total_segs = 0
    for row in conn.execute(
        "SELECT job_id, segment_index, start_sample, end_sample, audio_sec, transcribe_sec, "
        "raw_text, processed_text, fallback, metadata_json FROM segments ORDER BY job_id, segment_index"
    ):
        total_segs += 1
        job = jobs.get(row["job_id"])
        if job is None:
            continue
        meta = json.loads(row["metadata_json"] or "{}")
        raw_text = row["raw_text"] or ""
        proc_text = row["processed_text"] or ""
        seg = Segment(
            audio_sec=row["audio_sec"],
            transcribe_sec=row["transcribe_sec"],
            raw_text=raw_text,
            processed_text=proc_text,
            fallback=bool(row["fallback"]),
            rms=meta.get("rms"),
            fallback_exhausted=bool(meta.get("fallback_exhausted")),
            rejected=bool(meta.get("rejected")),
            hotwords=job["hotwords"],
            initial_prompt=job["initial_prompt"],
        )
        segments_by_era[job["era"]].append(
            {
                "job_id": row["job_id"],
                "segment_index": row["segment_index"],
                "created_at": job["created_at"],
                "audio_path": job["audio_path"],
                "start_sample": row["start_sample"],
                "end_sample": row["end_sample"],
                "audio_sec": row["audio_sec"],
                "transcribe_sec": row["transcribe_sec"],
                "raw_text": raw_text,
                "processed_text": proc_text,
                "fallback": bool(row["fallback"]),
                "fallback_exhausted": bool(meta.get("fallback_exhausted")),
                "rejected": bool(meta.get("rejected")),
                "rejected_reason": meta.get("rejected_reason"),
                "rejected_sub_segments": int(meta.get("rejected_sub_segments") or 0),
                "min_segment_sec": job["min_segment_sec"],
                "entry_point": job["entry_point"],
                "_segment": seg,
            }
        )
    conn.close()

    era_order = ("pre_0901", "0901_to_d31", "post_d31")
    job_counts_by_era = Counter(j["era"] for j in jobs.values())
    all_dates = [j["created_at"] for j in jobs.values() if j["created_at"]]
    print(f"DB 總計：jobs={len(jobs)}, segments={total_segs}")
    print(f"時間範圍：{min(all_dates)} ～ {max(all_dates)}")
    print(
        f"D31 (min_segment_sec=1.5) 首次出現：{d31_start}（共 {len(d31_timestamps)} 個 jobs 帶此設定）"
    )
    print(f"Hotwords ({len(hotword_list)} 個)：{' '.join(hotword_list)}\n")

    summary: dict[str, dict] = {}
    post_d31_hotword_hits: list[dict] = []

    for era in era_order:
        segs = segments_by_era[era]
        n_segs = len(segs)
        total_audio = sum(s["audio_sec"] or 0.0 for s in segs)
        total_dt = sum(s["transcribe_sec"] or 0.0 for s in segs)
        slow_segs = [
            s
            for s in segs
            if s["transcribe_sec"] is not None and s["transcribe_sec"] > SLOW_TRANSCRIBE_SEC
        ]
        slow_dt = sum(s["transcribe_sec"] or 0.0 for s in slow_segs)
        slow_short = [s for s in slow_segs if (s["audio_sec"] or 0.0) < 3.0]
        slow_adopted = [s for s in slow_segs if not s["rejected"]]

        band_counts = Counter(duration_band(s["audio_sec"]) for s in segs)
        fb_count = sum(1 for s in segs if s["fallback"])
        fb_ex_count = sum(1 for s in segs if s["fallback_exhausted"])
        rej_segs = [s for s in segs if s["rejected"]]
        rej_reasons = Counter(s["rejected_reason"] or "unspecified" for s in rej_segs)
        rej_subs = sum(s["rejected_sub_segments"] for s in segs)

        sig_counts: Counter[str] = Counter()
        adopted_sig_counts: Counter[str] = Counter()
        for s in segs:
            hits = scan_segment(s["_segment"])
            for h in hits:
                sig_counts[h.name] += 1
                if not s["rejected"]:
                    adopted_sig_counts[h.name] += 1

        # Hotwords counts on adopted (and all) segments
        hw_seg_counts: Counter[str] = Counter()
        hw_job_sets: dict[str, set[str]] = defaultdict(set)
        hw_any_segs = 0
        hw_any_jobs: set[str] = set()
        homo_counts: Counter[str] = Counter()

        for s in segs:
            text = s["processed_text"] or s["raw_text"]
            matched = [w for w in hotword_list if w in text]
            if matched and not s["rejected"]:
                hw_any_segs += 1
                hw_any_jobs.add(s["job_id"])
                for w in matched:
                    hw_seg_counts[w] += 1
                    hw_job_sets[w].add(s["job_id"])
                if era == "post_d31":
                    post_d31_hotword_hits.append(
                        {
                            "job_id": s["job_id"],
                            "segment_index": s["segment_index"],
                            "created_at": s["created_at"],
                            "audio_path": s["audio_path"],
                            "start_sample": s["start_sample"],
                            "end_sample": s["end_sample"],
                            "audio_sec": s["audio_sec"],
                            "transcribe_sec": s["transcribe_sec"],
                            "matched_hotwords": matched,
                        }
                    )
            if not s["rejected"]:
                for w, variants in HOMOPHONE_VARIANTS.items():
                    for v in variants:
                        if v in text:
                            homo_counts[f"{w}->{v}"] += 1

        print(f"=== 時期：{era} ===")
        print(
            f"  jobs={job_counts_by_era[era]}, segs={n_segs}, "
            f"audio={total_audio / 3600:.2f}h ({total_audio:.1f}s), "
            f"transcribe={total_dt:.1f}s"
        )
        print(
            "  段長分布："
            + ", ".join(
                f"{b}:{band_counts[b]}" for b in ("<1s", "1-1.5s", "1.5-3s", "3-10s", ">=10s")
            )
        )
        pct_slow = (len(slow_segs) / n_segs * 100) if n_segs else 0.0
        pct_slow_dt = (slow_dt / total_dt * 100) if total_dt else 0.0
        print(
            f"  慢段(>1.5s)：{len(slow_segs)}/{n_segs} ({pct_slow:.2f}%), "
            f"佔轉錄時間 {slow_dt:.1f}/{total_dt:.1f}s ({pct_slow_dt:.2f}%), "
            f"其中 <3s={len(slow_short)}, 未被捨棄={len(slow_adopted)}"
        )
        print(
            f"  fallback={fb_count}, fallback_exhausted={fb_ex_count}, "
            f"整段捨棄={len(rej_segs)} {dict(rej_reasons)}, 捨棄子段={rej_subs}"
        )
        print(f"  全段訊號(含捨棄)：{dict(sig_counts.most_common())}")
        print(f"  已採用訊號(不含整段捨棄)：{dict(adopted_sig_counts.most_common())}")
        print(
            f"  含任一 hotword 的已採用段：{hw_any_segs}/{n_segs} "
            f"({(hw_any_segs / n_segs * 100) if n_segs else 0.0:.2f}%), "
            f"jobs={len(hw_any_jobs)}/{job_counts_by_era[era]}"
        )
        print(
            "  各詞段數/job數："
            + ", ".join(f"{w}:{hw_seg_counts[w]}/{len(hw_job_sets[w])}" for w in hotword_list)
        )
        print(f"  常見同音誤寫候選(已採用段)：{dict(homo_counts.most_common())}\n")

        summary[era] = {
            "jobs": job_counts_by_era[era],
            "segments": n_segs,
            "audio_sec": round(total_audio, 2),
            "transcribe_sec": round(total_dt, 2),
            "bands": {b: band_counts[b] for b in ("<1s", "1-1.5s", "1.5-3s", "3-10s", ">=10s")},
            "slow_segments": len(slow_segs),
            "slow_transcribe_sec": round(slow_dt, 2),
            "slow_short_lt3s": len(slow_short),
            "slow_unrejected": len(slow_adopted),
            "fallback": fb_count,
            "fallback_exhausted": fb_ex_count,
            "rejected_segments": len(rej_segs),
            "rejected_reasons": dict(rej_reasons),
            "rejected_sub_segments": rej_subs,
            "signals_all": dict(sig_counts),
            "signals_adopted": dict(adopted_sig_counts),
            "hotwords_any_segments": hw_any_segs,
            "hotwords_any_jobs": len(hw_any_jobs),
            "hotwords_per_term_segments": {w: hw_seg_counts[w] for w in hotword_list},
            "hotwords_per_term_jobs": {w: len(hw_job_sets[w]) for w in hotword_list},
            "homophone_variant_hits": dict(homo_counts),
        }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "post_d31_hotword_segments.json").write_text(
        json.dumps(
            {
                "d31_start": d31_start,
                "hotwords": hotword_list,
                "count": len(post_d31_hotword_hits),
                "segments": post_d31_hotword_hits,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    (OUT_DIR / "era_summary.json").write_text(
        json.dumps(
            {
                "d31_start": d31_start,
                "total_jobs": len(jobs),
                "total_segments": total_segs,
                "eras": summary,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"已寫入：{OUT_DIR / 'post_d31_hotword_segments.json'}（不含逐字稿）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
