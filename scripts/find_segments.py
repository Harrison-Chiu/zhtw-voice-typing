"""Find segments in data/logs/history.sqlite3 by condition and write an anonymised manifest.

For picking material for experiments, gold expansion or a listening page. Read-only. The
manifest lists `job_id:segment_index` keys with length and the flags that matched, never the
text; it goes to data/logs/review/finds/<name>.json (gitignored). stdout has counts only.

Filters (all optional, combined with AND):
    --since 2026-10-26        job created on or after (default: D31, 2026-10-26T09:41)
    --min-sec / --max-sec     segment audio length
    --english 0.2             share of ASCII letters among word characters >= this
    --near-cap                audio >= 27 s (close to the 29.5 s cap, D33)
    --tail-ellipsis           processed text ends with "…"
    --candidates              has B9 candidates
    --fallback                went through a fallback attempt
    --rejected [REASON]       rejected segments (optionally only this rejected_reason)
    --logprob-below -0.8      adopted attempt's lowest window avg_logprob below this
    --sample 30 --seed 0      random sample of the matches

    uv run python scripts/find_segments.py --english 0.2 --min-sec 3 --sample 20 --name mixed_en
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "finds"
_WORD = re.compile(r"[A-Za-z㐀-鿿]")


def english_share(text: str) -> float:
    w = _WORD.findall(text or "")
    return sum(c.isascii() for c in w) / len(w) if w else 0.0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--since", default="2026-10-26T09:41")
    ap.add_argument("--min-sec", type=float)
    ap.add_argument("--max-sec", type=float)
    ap.add_argument("--english", type=float)
    ap.add_argument("--near-cap", action="store_true")
    ap.add_argument("--tail-ellipsis", action="store_true")
    ap.add_argument("--candidates", action="store_true")
    ap.add_argument("--fallback", action="store_true")
    ap.add_argument("--rejected", nargs="?", const="*")
    ap.add_argument("--logprob-below", type=float)
    ap.add_argument("--sample", type=int)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--name", default="find")
    ap.add_argument("--db", type=Path, default=DB)
    a = ap.parse_args()

    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT s.job_id, s.segment_index, s.audio_sec, s.processed_text, s.fallback, s.metadata_json "
        "FROM segments s JOIN jobs j ON j.id = s.job_id WHERE j.created_at >= ? "
        "ORDER BY j.created_at, s.segment_index",
        (a.since,),
    ).fetchall()
    out = []
    for job, idx, sec, text, fb, meta in rows:
        m = json.loads(meta or "{}")
        sec = sec or 0.0
        rejected = bool(m.get("rejected"))
        flags = {}
        if a.rejected:
            if not rejected or (a.rejected != "*" and m.get("rejected_reason") != a.rejected):
                continue
            flags["rejected_reason"] = m.get("rejected_reason")
        elif rejected or m.get("empty"):
            continue
        if a.min_sec is not None and sec < a.min_sec:
            continue
        if a.max_sec is not None and sec > a.max_sec:
            continue
        if a.near_cap and sec < 27:
            continue
        if a.english is not None:
            share = english_share(text)
            if share < a.english:
                continue
            flags["english"] = round(share, 2)
        if a.tail_ellipsis and not (text or "").rstrip().endswith("…"):
            continue
        if a.candidates:
            if not m.get("candidates"):
                continue
            flags["candidate_spans"] = len(m["candidates"])
        if a.fallback and not fb:
            continue
        if a.logprob_below is not None:
            dec = con.execute(
                "SELECT metadata_json FROM asr_attempts WHERE job_id=? AND segment_index=? AND adopted=1",
                (job, idx),
            ).fetchone()
            segs = (json.loads(dec[0] or "{}").get("decode") or {}).get("segments") if dec else None
            if not segs:
                continue
            low = min(s["avg_logprob"] for s in segs)
            if low >= a.logprob_below:
                continue
            flags["min_logprob"] = round(low, 3)
        out.append({"key": f"{job}:{idx}", "audio_sec": round(sec, 2), **flags})
    matched = len(out)
    if a.sample and matched > a.sample:
        out = random.Random(a.seed).sample(out, a.sample)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{a.name}.json"
    path.write_text(
        json.dumps(
            {
                "args": {k: v for k, v in vars(a).items() if k != "db"} | {"db": str(a.db)},
                "matched": matched,
                "items": out,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    secs = sorted(x["audio_sec"] for x in out)
    med = secs[len(secs) // 2] if secs else 0
    print(
        f"segments scanned {len(rows)}; matched {matched}; written {len(out)} "
        f"(audio median {med:.1f}s, total {sum(secs) / 60:.1f} min) -> {shown}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
