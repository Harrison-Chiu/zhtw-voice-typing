"""Scan adopted short segments with a second listener to find hallucinations that escaped.

Follows `second_listener.py`: on 44 labelled segments, a second listener (AssemblyAI or
Qwen) disagreeing with faster-whisper by >= 0.5 flagged 17/18 known hallucinations and
1/19 normal segments (2026-10-20). Here the same measure runs over the history segments
the tray kept: shorter than 3 s with non-empty processed text, minus those 44.

The population is shuffled with a fixed seed and `--limit` takes a prefix, so growing the
limit step by step (50 → 200 → all) reuses what earlier steps already transcribed.

Listener texts come from `data/logs/review/preannotation_*.json` when an earlier run already
has them for `--preannotation-source`; the rest go to `--model` on OpenRouter. Results
(contain transcripts) go to `experiments/results/scan_short/`; the terminal report prints
only counts unless `--detail` is given.

Usage:
    python experiments/scan_short_segments.py --limit 50
    python experiments/scan_short_segments.py --limit 200 --max-cost 0.05
    python experiments/scan_short_segments.py --limit 50 --report-only --detail
    python experiments/scan_short_segments.py --limit 50 --model assemblyai/universal-3-6-pro         --preannotation-source none --confirm qwen__qwen3-asr-1.7b+pre-qwen.jsonl --controls 8

`--confirm` sends only the segments that file flagged (disagreement >= 0.5) plus the first
`--controls` unflagged ones in shuffle order, and reports how the two listeners agree. A
segment where both listeners differ from faster-whisper and match each other is the strong
candidate; the controls show whether the first listener misses what the second one catches.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from second_listener import (  # noqa: E402
    DB,
    OpenRouterASREngine,
    audio_spec,
    build_set,
    disagreement,
    norm,
    preannotation_texts,
    read_audio,
)

OUT_DIR = ROOT / "experiments" / "results" / "scan_short"
MAX_SEC = 3.0
BINS = (0.0, 0.2, 0.5, 0.8, 1.01)


def population(conn: sqlite3.Connection) -> list[dict]:
    validation = {it["key"] for it in build_set(conn)}
    rows = conn.execute(
        "SELECT job_id, segment_index, audio_sec, raw_text, processed_text FROM segments "
        "WHERE audio_sec < ? AND coalesce(processed_text, '') <> '' "
        "ORDER BY job_id, segment_index",
        (MAX_SEC,),
    ).fetchall()
    items = [
        {"key": f"{j}:{s}", "audio_sec": sec, "local": raw or proc}
        for j, s, sec, raw, proc in rows
        if f"{j}:{s}" not in validation
    ]
    random.Random(0).shuffle(items)
    return items


def load_results(path: Path) -> dict[str, dict]:
    done: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if "text" in r or r["key"] not in done:
                done[r["key"]] = r
    return done


def has_text(done: dict[str, dict], key: str) -> bool:
    return key in done and "text" in done[key]


def cross_report(items: list[dict], first: dict[str, dict], second: dict[str, dict]) -> None:
    rows = {}
    for it in items:
        k = it["key"]
        if not (has_text(first, k) and has_text(second, k)):
            continue
        d1 = disagreement(it["local"], first[k]["text"])
        d2 = disagreement(it["local"], second[k]["text"])
        d12 = disagreement(first[k]["text"], second[k]["text"])
        cell = (
            "第一聽者" + ("≥0.5" if d1 >= 0.5 else "<0.5"),
            "第二聽者" + ("≥0.5" if d2 >= 0.5 else "<0.5"),
            "兩聽者相同" if d12 < 0.5 else "兩聽者不同",
        )
        rows[cell] = rows.get(cell, 0) + 1
    print("\n交叉（兩個聽者各自跟本機比，以及兩聽者彼此比）：")
    for cell, n in sorted(rows.items()):
        print(f"  {' '.join(cell)}：{n}")


def report(items: list[dict], done: dict[str, dict], detail: bool) -> None:
    scored = [
        (disagreement(it["local"], done[it["key"]]["text"]), it)
        for it in items
        if it["key"] in done and "text" in done[it["key"]]
    ]
    print(f"\n有聽者輸出 {len(scored)}／{len(items)} 段")
    for lo, hi in zip(BINS, BINS[1:]):
        print(f"  分歧 {lo:.1f}–{min(hi, 1):.1f}：{sum(lo <= d < hi for d, _ in scored)}")
    empty = sum(not norm(done[it["key"]]["text"]) for _, it in scored)
    print(f"  聽者空白：{empty}")
    origins: dict[str, int] = {}
    for r in done.values():
        origins[r.get("origin", "?")] = origins.get(r.get("origin", "?"), 0) + 1
    print(f"  來源：{origins}")
    cost = sum((r.get("usage") or {}).get("cost_usd") or 0 for r in done.values())
    print(f"  雲端累計 US${cost:.4f}")
    if detail:
        for d, it in sorted(scored, key=lambda x: -x[0]):
            if d >= 0.5:
                r = done[it["key"]]
                print(
                    f"{d:5.2f} {it['audio_sec']:4.1f}s {it['key']} 本機「{it['local']}」 聽者「{r['text']}」"
                )


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--limit", type=int, required=True, help="取洗牌後的前幾段")
    ap.add_argument("--model", default="qwen/qwen3-asr-1.7b")
    ap.add_argument("--preannotation-source", default="qwen")
    ap.add_argument("--max-cost", type=float, default=0.05, help="本支累計費用上限（美元）")
    ap.add_argument("--confirm", help="experiments/results/scan_short/ 裡第一個聽者的結果檔名")
    ap.add_argument("--controls", type=int, default=0, help="--confirm 時另加幾段沒被標出的對照")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument(
        "--detail", action="store_true", help="列出分歧 ≥ 0.5 的段（含逐字稿，只印在終端）"
    )
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[: args.limit]
    first: dict[str, dict] = {}
    if args.confirm:
        first = load_results(OUT_DIR / args.confirm)
        flagged = [
            it
            for it in items
            if has_text(first, it["key"])
            and disagreement(it["local"], first[it["key"]]["text"]) >= 0.5
        ]
        flagged_keys = {it["key"] for it in flagged}
        controls = [
            it for it in items if has_text(first, it["key"]) and it["key"] not in flagged_keys
        ][: args.controls]
        items = flagged + controls
        print(f"確認 {len(flagged)} 段被標出的＋{len(controls)} 段對照")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{args.model.replace('/', '__')}+pre-{args.preannotation_source}.jsonl"
    done = load_results(out)

    def append(rec: dict) -> None:
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        done[rec["key"]] = rec

    if not args.report_only:
        pre = preannotation_texts(args.preannotation_source)
        for it in items:
            if it["key"] not in done and it["key"] in pre:
                text, origin = pre[it["key"]]
                append({"key": it["key"], "text": text, "origin": origin})

        engine = None
        spent = sum((r.get("usage") or {}).get("cost_usd") or 0 for r in done.values())
        for it in items:
            if it["key"] in done and "text" in done[it["key"]]:
                continue
            if spent >= args.max_cost:
                print(f"到達費用上限 US${args.max_cost}，停止")
                break
            spec = audio_spec(conn, it["key"])
            if spec is None:
                if it["key"] not in done:
                    append({"key": it["key"], "error": "no audio"})
                continue
            if engine is None:
                engine = OpenRouterASREngine(args.model)
                engine.load()
            audio, sr = read_audio(spec[0])
            rec = {"key": it["key"], "audio_sec": spec[1], "origin": "cloud"}
            t0 = time.monotonic()
            try:
                rec["text"] = engine.transcribe(audio, sr)
                u = engine.last_usage
                rec["usage"] = u.__dict__ if u else None
                spent += (u.cost_usd if u and u.cost_usd else 0) or 0
            except RuntimeError as exc:
                rec["error"] = str(exc)[:300]
                print(f"  {it['key']} 失敗：{rec['error'][:120]}")
                if any(code in rec["error"] for code in ("(401)", "(402)", "(403)")):
                    break
            rec["elapsed_sec"] = round(time.monotonic() - t0, 2)
            append(rec)
    conn.close()

    report(items, done, args.detail)
    if args.confirm:
        cross_report(items, first, done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
