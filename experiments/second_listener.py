"""Can a cloud transcription model act as a "second listener" that flags local errors?

Idea: send the same audio to a cloud speech-to-text model. Where the cloud text
disagrees strongly with what the local engine produced, the local text is suspect.
If disagreement separates known hallucinations from known-normal segments, it can
label escaped hallucinations without anyone listening (the input a kNN / outlier
detector would need later).

Sets, all from existing labels, nobody labels anything new:
- halluc_case: `tests/data/short_segment_cases.json` label=hallucination
  (judged by Claude on 2026-09-01, not reviewed by Harrison)
- halluc_rejected: `corpus_labels` hallucination-rejected (the local rule rejected
  them for slow transcription; whether the text was really wrong is unknown)
- normal: a fixed sample of short_segment_cases label=normal
- gold: marks.json segments Harrison marked ok (production text is the answer)
  or wrote a transcript for (note)

Per segment the local text is the attempt the label refers to (raw text, before
rejection), and the cloud text comes from one OpenRouter transcription model.
Disagreement = edit distance / max(len) after normalisation (OpenCC s2t,
punctuation, whitespace and fillers 呃／嗯／um／uh removed; cloud models write
hesitations as English "Um," where the local text has 呃), so an empty cloud reply
against non-empty local text scores 1.0.

Calls are sequential and cached in the results file, so a rerun only sends
segments not yet done. Output (contains transcripts) goes to
`experiments/results/second_listener/`.

Usage:
    python experiments/second_listener.py --model assemblyai/universal-3-6-pro --max-cost 0.1
    python experiments/second_listener.py --model ... --report-only
    python experiments/second_listener.py --model qwen/qwen3-asr-1.7b --preannotation-source qwen

`--preannotation-source` takes the texts an earlier run already produced for that source
(`data/logs/review/preannotation_*.json`, newest file wins) and only sends the segments
those files lack. Use it when the cloud model is the same model as that source (the cloud
Qwen fills in for local Qwen while the GPU is busy), so nothing already transcribed is paid
for again. Each record keeps `origin` (preannotation file or cloud).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
import time
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from api_judge import DB, MARKS, read_audio  # noqa: E402

from asr_input.asr.openrouter import OpenRouterASREngine  # noqa: E402
from asr_input.eval.metrics import error_rate, normalize_text, strip_punctuation  # noqa: E402

OUT_DIR = ROOT / "experiments" / "results" / "second_listener"
REVIEW_DIR = ROOT / "data" / "logs" / "review"
CASES = ROOT / "tests" / "data" / "short_segment_cases.json"
FILLERS = re.compile(r"[呃嗯]|\b(?:um|uh|hmm)\b", re.IGNORECASE)
NORMAL_SAMPLE = 20
_s2t = opencc.OpenCC("s2t").convert


def norm(text: str) -> str:
    return FILLERS.sub("", strip_punctuation(normalize_text(text or "", _s2t)))


def disagreement(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a and not b:
        return 0.0
    return error_rate(a, b).errors / max(len(a), len(b))


def build_set(conn: sqlite3.Connection) -> list[dict]:
    items: dict[str, dict] = {}

    def add(key: str, group: str, local: str, ref: str | None = None) -> None:
        items.setdefault(key, {"key": key, "group": group, "local": local, "ref": ref})

    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    normals = [c for c in cases if c["label"] == "normal"]
    random.Random(0).shuffle(normals)
    for c in [c for c in cases if c["label"] == "hallucination"] + normals[:NORMAL_SAMPLE]:
        prefix, seg, _att = c["source"].split("#")
        job = conn.execute("SELECT id FROM jobs WHERE id LIKE ?", (prefix + "%",)).fetchone()
        if job:
            group = "halluc_case" if c["label"] == "hallucination" else "normal"
            add(f"{job[0]}:{int(seg[3:])}", group, c["raw"])

    for job_id, seg in conn.execute(
        "SELECT job_id, segment_index FROM corpus_labels WHERE label='hallucination-rejected'"
    ):
        row = conn.execute(
            "SELECT raw_text FROM asr_attempts WHERE job_id=? AND segment_index=? "
            "AND kind='original'",
            (job_id, seg),
        ).fetchone()
        add(f"{job_id}:{seg}", "halluc_rejected", row[0] if row else "")

    for key, m in json.loads(MARKS.read_text(encoding="utf-8"))["marks"].items():
        job_id, seg = key.rsplit(":", 1)
        prod = conn.execute(
            "SELECT processed_text FROM segments WHERE job_id=? AND segment_index=?",
            (job_id, int(seg)),
        ).fetchone()
        if prod is None:
            continue
        if m.get("note"):
            add(key, "gold", prod[0], ref=m["note"])
        elif m.get("verdict") == "ok":
            add(key, "gold", prod[0], ref=prod[0])
    return list(items.values())


def audio_spec(conn: sqlite3.Connection, key: str) -> tuple[dict, float] | None:
    job_id, seg = key.rsplit(":", 1)
    row = conn.execute(
        "SELECT s.start_sample, s.end_sample, s.audio_sec, s.metadata_json, j.audio_path "
        "FROM segments s JOIN jobs j ON j.id=s.job_id WHERE s.job_id=? AND s.segment_index=?",
        (job_id, int(seg)),
    ).fetchone()
    if row is None:
        return None
    start, end, sec, meta, path = row
    if path:
        return {"path": path, "start": start, "end": end}, sec
    legacy = json.loads(meta or "{}").get("legacy_audio_path")
    if legacy:
        return {"path": legacy, "start": None, "end": None}, sec
    return None


def preannotation_texts(source: str) -> dict[str, tuple[str, str]]:
    texts: dict[str, tuple[str, str]] = {}
    for f in sorted(REVIEW_DIR.glob("preannotation_*.json")):
        for r in json.loads(f.read_text(encoding="utf-8"))["records"]:
            text = r["texts"].get(source)
            if text is not None:
                texts[f"{r['job_id']}:{r['segment_index']}"] = (text, f.name)
    return texts


def report(items: list[dict], done: dict[str, dict]) -> None:
    groups: dict[str, list[tuple[float, dict]]] = {}
    for it in items:
        r = done.get(it["key"])
        if r and "text" in r:
            groups.setdefault(it["group"], []).append((disagreement(it["local"], r["text"]), it))
    print("\n組別             段數  分歧中位數  分歧≥0.5  雲端空白")
    for g in ("halluc_case", "halluc_rejected", "normal", "gold"):
        rows = groups.get(g, [])
        if not rows:
            continue
        ds = sorted(d for d, _ in rows)
        med = ds[len(ds) // 2]
        hi = sum(d >= 0.5 for d in ds)
        empty = sum(not norm(done[it["key"]]["text"]) for _, it in rows)
        print(f"{g:16} {len(rows):4}  {med:10.2f}  {hi:8}  {empty:8}")

    gold = [(it, done[it["key"]]) for _, it in groups.get("gold", [])]
    if gold:
        loc = sum(disagreement(it["ref"], it["local"]) for it, _ in gold) / len(gold)
        cld = sum(disagreement(it["ref"], r["text"]) for it, r in gold) / len(gold)
        print(f"\ngold {len(gold)} 段平均錯誤率：本機 {loc:.1%}，雲端 {cld:.1%}")

    cost = sum((r.get("usage") or {}).get("cost_usd") or 0 for r in done.values())
    print(f"\n已送 {len(done)} 段，累計 US${cost:.4f}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--model", required=True)
    ap.add_argument("--max-cost", type=float, default=0.1, help="本次累計費用上限（美元）")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument(
        "--preannotation-source", help="先用 preannotation 檔裡這個來源的輸出，缺的才送 --model"
    )
    ap.add_argument("--detail", action="store_true", help="逐段列出分歧（含逐字稿，只印在終端）")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = build_set(conn)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    name = args.model.replace("/", "__")
    if args.preannotation_source:
        name += f"+pre-{args.preannotation_source}"
    out = OUT_DIR / f"{name}.jsonl"
    done = {}
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["key"]] = r

    if args.preannotation_source and not args.report_only:
        pre = preannotation_texts(args.preannotation_source)
        for it in items:
            if it["key"] not in done and it["key"] in pre:
                text, origin = pre[it["key"]]
                rec = {"key": it["key"], "group": it["group"], "text": text, "origin": origin}
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                done[it["key"]] = rec
        n_pre = sum(r.get("origin", "cloud") != "cloud" for r in done.values())
        print(f"preannotation 取得 {n_pre} 段")

    if not args.report_only:
        engine = OpenRouterASREngine(args.model)
        engine.load()
        spent = sum((r.get("usage") or {}).get("cost_usd") or 0 for r in done.values())
        for it in items:
            if it["key"] in done and "text" in done[it["key"]]:
                continue
            if spent >= args.max_cost:
                print(f"到達費用上限 US${args.max_cost}，停止")
                break
            spec = audio_spec(conn, it["key"])
            if spec is None:
                print(f"  {it['key']} 沒有音訊，略過")
                continue
            audio, sr = read_audio(spec[0])
            rec = {"key": it["key"], "group": it["group"], "audio_sec": spec[1], "origin": "cloud"}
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
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done[it["key"]] = rec
    conn.close()

    report(items, done)
    if args.detail:
        for it in items:
            r = done.get(it["key"])
            if r and "text" in r:
                d = disagreement(it["local"], r["text"])
                print(f"{d:5.2f} {it['group']:15} 本機「{it['local']}」 雲端「{r['text']}」")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
