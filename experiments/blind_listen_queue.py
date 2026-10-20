"""Blind listening sample for the tiered labels (2026-10-20).

docs/error-labels-plan.md 9.3 row 3 and 9.4; plan: docs/nightly/2026-10-20_特徵蒐集/plan.md
item 8. Builds only the input file of `scripts/build_review_queue.py`; nothing is started.

Sample (fixed seed):
- per failure type (`disagreement_patterns.classify` against Qwen) 3 error segments, drawn from
  strong, split and boundary_error
- 5 more strong
- 10 clean
- 5 suspect clean (9.4): clean, faster-whisper rerun fell back to T > 0, min avg_logprob below
  -1.13 (median of the error segments), and the tray text differs from Qwen after `norm`

The viewer reveals the group after a mark, so errors are "candidate" and the rest "control";
the tier of each entry goes to a separate key file. Segments already in marks.json are left out
so nothing shows up pre-marked. Both files are under `data/logs/review/` (gitignored,
transcripts).

Usage:
    python experiments/blind_listen_queue.py
    python scripts/build_review_queue.py --input data/logs/review/candidates_blind_2026-10-20.json
"""

from __future__ import annotations

import json
import random
import sqlite3
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from disagreement_patterns import classify, prompt_words  # noqa: E402
from label_tiers import tiers  # noqa: E402
from outlier_vs_listener import FIRST, SECOND  # noqa: E402
from scan_short_segments import OUT_DIR, load_results, population  # noqa: E402
from second_listener import DB, norm  # noqa: E402
from segment_features import TABLE, load  # noqa: E402

REVIEW = ROOT / "data" / "logs" / "review"
OUT = REVIEW / "candidates_blind_2026-10-20.json"
KEY = REVIEW / "blind_key_2026-10-20.json"
LIMIT = 747
SEED = 20261020
LOGPROB = -1.13


def entry(conn, key: str, group: str) -> dict:
    job_id, seg = key.rsplit(":", 1)
    row = conn.execute(
        "SELECT s.start_sample, s.end_sample, s.audio_sec, s.transcribe_sec, s.raw_text, "
        "s.processed_text, s.metadata_json, j.created_at, j.sample_rate, j.audio_path "
        "FROM segments s JOIN jobs j ON j.id=s.job_id WHERE s.job_id=? AND s.segment_index=?",
        (job_id, int(seg)),
    ).fetchone()
    start, end, sec, tsec, raw, proc, meta, created, sr, path = row
    if not path:  # before 2026-08-12 only per-segment files exist
        path = json.loads(meta or "{}").get("legacy_audio_path")
        start, end = 0, None
    return {
        "job_id": job_id,
        "segment_index": int(seg),
        "created_at": created,
        "audio_path": path,
        "sample_rate": sr or 16000,
        "start_sample": start,
        "end_sample": end,
        "audio_sec": sec,
        "transcribe_sec": tsec,
        "raw_text": raw,
        "processed_text": proc,
        "signals": [],
        "group": group,
    }


def main() -> int:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[:LIMIT]
    local = {it["key"]: it["local"] for it in items}
    first, second = load_results(OUT_DIR / FIRST), load_results(OUT_DIR / SECOND)
    tier = tiers(items, first, second)
    marks = json.loads((REVIEW / "marks.json").read_text(encoding="utf-8")).get("marks", {})
    feats = load(TABLE)
    words = prompt_words()
    rng = random.Random(SEED)

    def pool(names: tuple[str, ...]) -> list[str]:
        keys = sorted(k for k, t in tier.items() if t in names and k not in marks)
        rng.shuffle(keys)
        return keys

    picked: dict[str, str] = {}
    by_type: dict[str, list[str]] = {}
    for k in pool(("strong", "split", "boundary_error")):
        by_type.setdefault(classify(local[k], first[k]["text"], words), []).append(k)
    for t, keys in sorted(by_type.items()):
        for k in keys[:3]:
            picked[k] = f"{tier[k]}／{t}"
    for k in [k for k in pool(("strong",)) if k not in picked][:5]:
        picked[k] = "strong"
    clean = pool(("clean",))
    suspect = [
        k
        for k in clean
        if (f := feats.get(k))
        and (f.get("max_temperature") or 0) > 0
        and (f.get("min_avg_logprob") or 0) < LOGPROB
        and norm(local[k]) != norm(first[k]["text"])
    ]
    for k in suspect[:5]:
        picked[k] = "suspect_clean"
    for k in [k for k in clean if k not in picked][:10]:
        picked[k] = "clean"

    entries = [
        entry(conn, k, "control" if v in ("clean", "suspect_clean") else "candidate")
        for k, v in picked.items()
    ]
    conn.close()
    now = datetime.now(UTC).isoformat(timespec="seconds")
    OUT.write_text(
        json.dumps(
            {
                "generated_at": now,
                "seed": SEED,
                "signal_labels": {},
                "stats": {"candidates": sum(e["group"] == "candidate" for e in entries)},
                "control_count": sum(e["group"] == "control" for e in entries),
                "entries": entries,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    KEY.write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds = Counter(v.split("／")[-1] if "／" in v else v for v in picked.values())
    print(f"{len(entries)} 段：" + "、".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    print(f"可疑乾淨的母體 {len(suspect)} 段；失效類型 {len(by_type)} 種")
    print(f"寫到 {OUT.relative_to(ROOT)}、{KEY.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
