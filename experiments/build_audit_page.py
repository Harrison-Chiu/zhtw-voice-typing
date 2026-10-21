"""Local review page for the follow-up of 「短段併段與語助詞」 (2026-10-21).

One page with: the charts behind docs/nightly/2026-10-21_短段併段與語助詞/followup.md (tier metric,
merge vs simpler rules, severe leaks per month), the 40 blind 「呃」 clips, and the cases worth
hearing (only-FW < 3 s segments of the merge runs, the < 3 s loops after 2026-09-01, the severe
top 30). Answers are written to `data/logs/review/audit/answers.json` by the bundled server.

    uv run python experiments/tier_metric_audit.py         # inputs for the charts
    uv run python experiments/merge_first_principles.py
    uv run python experiments/build_audit_page.py --serve   # build, then serve on 127.0.0.1:9123

Everything it writes (page, clips, answers) is under `data/logs/review/` (gitignored: it holds
transcripts and audio).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from severe_rank import repeat_extra  # noqa: E402
from short_content import classify  # noqa: E402
from short_merge import cases, done_runs, extra_and_kept, segment_rows  # noqa: E402
from source_styles import load_sources  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
REVIEW = ROOT / "data" / "logs" / "review"
AUDIT = REVIEW / "audit"
CLIPS = AUDIT / "clips"
ANSWERS = AUDIT / "answers.json"
LISTEN = REVIEW / "particles" / "listen"
MERGE = REVIEW / "short_merge"
SR = 16000
RATE_P99 = 5.56
_PUNCT = re.compile(r"[^\w]")


def seg_info(con: sqlite3.Connection, key: str) -> dict | None:
    job, idx = key.rsplit(":", 1)
    row = con.execute(
        "SELECT s.start_sample, s.end_sample, s.audio_sec, s.processed_text, s.metadata_json, "
        "j.audio_path, j.created_at FROM segments s JOIN jobs j ON j.id = s.job_id "
        "WHERE s.job_id = ? AND s.segment_index = ?",
        (job, int(idx)),
    ).fetchone()
    if row is None:
        return None
    a, b, sec, text, meta, path, created = row
    legacy = json.loads(meta or "{}").get("legacy_audio_path")
    return {
        "a": a, "b": b, "sec": sec, "text": text or "", "created": created or "",
        "path": path, "legacy": legacy,
    }


def cut(info: dict, name: str, a: int | None = None, b: int | None = None) -> str | None:
    """Write a 16 kHz wav of the segment (or of [a, b] in the job audio); return its page path."""
    out = CLIPS / f"{name}.wav"
    if not out.exists():
        try:
            if info["path"] and info["a"] is not None:
                lo, hi = (a, b) if a is not None else (info["a"], info["b"])
                audio, sr = sf.read(ROOT / info["path"], start=lo, stop=hi, dtype="float32")
            elif info["legacy"] and a is None:
                audio, sr = sf.read(ROOT / info["legacy"], dtype="float32")
            else:
                return None
        except (OSError, RuntimeError):
            return None
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        CLIPS.mkdir(parents=True, exist_ok=True)
        sf.write(out, np.asarray(audio, dtype=np.float32), sr)
    return f"clips/{out.name}"


def listeners(src: dict) -> dict:
    names = {"qw": "Qwen", "aa": "AssemblyAI", "f3": "fish-audio"}
    return {names[k]: src[k] for k in names if src.get(k) is not None}


def merge_cases(con, sources, meta) -> list[dict]:
    runs = done_runs()
    pads = {}
    for name in ("pad_runs.jsonl", "pad_runs_1to3.jsonl"):
        p = MERGE / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    pads[r["key"]] = r["P"]
    jobs = segment_rows(con)
    keys = sorted(k for k in sources if meta[k]["sec"] < 3)
    cs, _ = cases(keys, jobs)
    out = []
    for c in cs:
        k = c["key"]
        if k not in runs or classify(sources[k])[0] != "只有 FW 有":
            continue
        r = runs[k]
        info = seg_info(con, k)
        extra, kept = extra_and_kept(r["M"], r["N"], r["side"])
        tag = k.replace(":", "_")
        out.append(
            {
                "group": "只有 FW 有（併段實驗）",
                "key": k,
                "date": info["created"][:10],
                "sec": round(meta[k]["sec"], 2),
                "texts": {"FW（tray 當時）": sources[k]["fw"], "S 單段重跑": r["S"],
                          "M 併段後短段那側": extra, "P 加留白": pads.get(k, "—"),
                          **listeners(sources[k])},
                "clips": {"這一段": cut(info, tag),
                          "連同鄰段": cut(info, tag + "_m", c["M"][0], c["M"][1])},
                "why": "三家聽者都沒寫內容（空白或只有語氣詞），FW 卻有字。聽聽看是不是真的沒說話",
            }
        )
    return out


def loop_cases(con, sources, meta) -> list[dict]:
    rows = con.execute(
        "SELECT s.job_id, s.segment_index FROM segments s JOIN jobs j ON j.id = s.job_id "
        "WHERE s.audio_sec < 3 AND j.created_at >= '2026-09-01'"
    ).fetchall()
    out = []
    for job, idx in rows:
        k = f"{job}:{idx}"
        info = seg_info(con, k)
        if repeat_extra(info["text"]) < 10:
            continue
        out.append(
            {
                "group": "09-01 後的短段迴圈",
                "key": k, "date": info["created"][:10], "sec": round(info["sec"], 2),
                "texts": {"FW（tray 當時）": info["text"], **listeners(sources.get(k, {}))},
                "clips": {"這一段": cut(info, k.replace(":", "_"))},
                "why": "現行規則放行的重複迴圈。聽聽看是說了一次還是真的重複說",
            }
        )
    return out


def severe_cases(con, sources) -> list[dict]:
    top = json.loads((REVIEW / "severe" / "top.json").read_text(encoding="utf-8"))
    out = []
    for i, t in enumerate(top, 1):
        k = t["key"]
        info = seg_info(con, k)
        if info is None:
            continue
        out.append(
            {
                "group": "嚴重排行前 30",
                "key": k, "date": t["date"], "sec": round(t["sec"], 2),
                "rank": i, "score": t["score"], "evidence": t["evidence"],
                "texts": {"FW（tray 當時）": info["text"], **listeners(sources.get(k, {}))},
                "clips": {"這一段": cut(info, k.replace(":", "_"))},
                "why": f"估計多寫 {t['score']} 字（證據：{t['evidence']}）",
            }
        )
    return out


def monthly(con) -> dict:
    """< 3 s segments whose estimated extra characters reach 10, per month."""
    by = defaultdict(Counter)
    for text, sec, created, tsec in con.execute(
        "SELECT s.processed_text, s.audio_sec, j.created_at, s.transcribe_sec FROM segments s "
        "JOIN jobs j ON j.id = s.job_id "
        "WHERE s.audio_sec < 3 AND s.processed_text IS NOT NULL AND s.processed_text != ''"
    ):
        raw = len(_PUNCT.sub("", text))
        est = max(repeat_extra(text), raw - math.ceil(RATE_P99 * sec))
        if est < 10:
            continue
        kind = "轉錄 >1.5 秒（D15／D16 現在會捨棄）" if (tsec or 0) > 1.5 else "不偏慢（現行規則放行）"
        by[created[:7]][kind] += 1
    months = sorted(by)
    return {"months": months, "series": {k: [by[m][k] for m in months] for k in
            ("轉錄 >1.5 秒（D15／D16 現在會捨棄）", "不偏慢（現行規則放行）")}}


def listen_items() -> list[dict]:
    return [{"clip": f"../particles/listen/{p.name}", "id": p.stem}
            for p in sorted(LISTEN.glob("*.flac"))]


def build() -> Path:
    sources, meta = load_sources()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    data = {
        "metric": json.loads((AUDIT / "tier_metric.json").read_text(encoding="utf-8")),
        "merge": json.loads((AUDIT / "merge_fp.json").read_text(encoding="utf-8")),
        "monthly": monthly(con),
        "listen": listen_items(),
        "cases": merge_cases(con, sources, meta) + loop_cases(con, sources, meta)
        + severe_cases(con, sources),
        "answers": json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {},
    }
    html = (Path(__file__).with_name("audit_page.html")).read_text(encoding="utf-8")
    html = html.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = AUDIT / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"寫入 {out.relative_to(ROOT)}：案例 {len(data['cases'])}、盲聽 {len(data['listen'])}、"
          f"剪好的音訊 {len(list(CLIPS.glob('*.wav')))} 段")
    return out


def serve(port: int) -> None:
    import http.server
    from functools import partial

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - stdlib naming
            if not self.path.rstrip("/").endswith("api/answers"):
                self.send_error(404)
                return
            try:
                payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except json.JSONDecodeError:
                self.send_error(400, "invalid json")
                return
            ANSWERS.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), partial(Handler, directory=str(REVIEW))
    )
    print(f"http://127.0.0.1:{port}/audit/index.html（Ctrl+C 停止；回答寫到 {ANSWERS.relative_to(ROOT)}）",
          flush=True)
    server.serve_forever()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", type=int, nargs="?", const=9123)
    args = ap.parse_args()
    build()
    if args.serve:
        serve(args.serve)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
