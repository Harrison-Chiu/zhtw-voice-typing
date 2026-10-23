"""TODO 階段 3 第 18 項（短段）：短段裡有什麼、捨棄段能不能在送辨識前就分出來。

母體：2026-09-01（D15／D16 上線）之後、有整段 FLAC、<3 秒的段。
每段依「現在系統的結果」分類（rejected／empty／filler／short ≤2 字／content ≥3 字），
從 FLAC 重算送辨識前就拿得到的音訊特徵（asr_input.audio.features 與 Silero ONNX 機率），
看各類在特徵上分不分得開。不跑 ASR 模型，CPU 幾十秒。

另外用 experiments/vad_replay.py 重播即時 VAD，取回每段每個 32 ms 窗的 Silero 機率，
數「機率 ≥0.5 的窗」＝真的被判成語音的長度（`speech` 子命令，約 2 分鐘）。
即時 VAD 的 min_speech_ms（250）量的是整段長度，含前後各 100 ms 留白，所以只有 2 窗語音的雜音也會送辨識。

輸出（gitignore，含逐字稿）：data/logs/review/short/rows.json、speechwin.json、*.svg
用法：uv run python experiments/short_segments.py [speech]
"""

from __future__ import annotations

import collections
import json
import re
import sqlite3
from pathlib import Path

import numpy as np
import soundfile as sf

from asr_input.audio import features as af
from asr_input.audio.vad_backend import SileroOnnxVAD

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/logs/history.sqlite3"
OUT = ROOT / "data/logs/review/short"
SINCE = "2026-09-01"
FILLER = set("嗯呃啊喔哦噢欸誒唉哎嘿呀吧呢嘛啦耶哇蛤恩額阿")
CLASSES = ["rejected", "empty", "filler", "short", "content"]
COLORS = {"rejected": "#d62728", "empty": "#7f7f7f", "filler": "#ff7f0e", "short": "#1f77b4", "content": "#2ca02c"}
LABELS = {"rejected": "捨棄（D15/D16/D29）", "empty": "空白", "filler": "只有語助詞", "short": "1–2 字", "content": "≥3 字"}
BUCKETS = [0, 0.5, 1.0, 1.5, 2.0, 3.0]


def classify(text: str | None, meta: dict) -> str:
    if meta.get("rejected_reason"):
        return "rejected"
    han = re.sub(r"[^一-鿿A-Za-z0-9]", "", text or "")
    if not han:
        return "empty"
    if all(c in FILLER for c in han):
        return "filler"
    return "short" if len(han) <= 2 else "content"


def silero(vad: SileroOnnxVAD, audio: np.ndarray) -> dict:
    vad.reset_states()
    probs = [vad(audio[i : i + 512], 16000) for i in range(0, len(audio) - 511, 512)]
    p = np.array(probs or [0.0])
    return {"vad_mean": round(float(p.mean()), 3), "vad_speech_sec": round(float((p > 0.5).sum()) * 0.032, 3)}


def load_rows() -> list[dict]:
    con = sqlite3.connect(DB)
    q = """SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, s.audio_sec, s.processed_text,
                  s.metadata_json, j.audio_path, j.sample_rate,
                  (SELECT COUNT(*) FROM segments t WHERE t.job_id = s.job_id) AS n
           FROM segments s JOIN jobs j ON j.id = s.job_id
           WHERE j.created_at >= ? AND s.audio_sec < 3 AND j.audio_path IS NOT NULL"""
    vad = SileroOnnxVAD()
    rows = []
    for jid, idx, a, b, sec, text, meta, path, sr, n in con.execute(q, (SINCE,)):
        meta = json.loads(meta or "{}")
        if a is None or not (ROOT / path).exists():
            continue
        audio, sr2 = sf.read(ROOT / path, start=a, stop=b, dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        attempts = meta.get("attempts") or []
        rows.append({
            "key": f"{jid}:{idx}", "audio_sec": sec, "class": classify(text, meta), "text": text or "",
            "reason": meta.get("rejected_reason"), "multi": n > 1, "last": idx == n - 1,
            "asr_sec": round(sum(x.get("transcribe_sec", 0) for x in attempts) or meta.get("transcribe_sec", 0), 2),
            "rms": round(float(np.sqrt(np.mean(audio**2))), 5),
            **af.basic_features(audio, sr2), **af.spectral_features(audio, sr2), **af.pitch_features(audio, sr2),
            **silero(vad, audio),
        })
    return rows


def bucket(sec: float) -> int:
    return next(i for i in range(len(BUCKETS) - 1) if sec < BUCKETS[i + 1])


def svg_bars(rows: list[dict]) -> str:
    counts = collections.defaultdict(collections.Counter)
    for r in rows:
        counts[bucket(r["audio_sec"])][r["class"]] += 1
    W, H, L, B, T = 640, 380, 60, 60, 50
    nb = len(BUCKETS) - 1
    bw = (W - L - 20) / nb
    # log-free: bars are shares (100% stacked) with the count written on top
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<text x="{W/2}" y="20" text-anchor="middle" font-size="15">2026-09-01 後 &lt;3 秒段：各長度的結果組成</text>']
    ph = H - T - B
    for i in range(nb):
        tot = sum(counts[i].values())
        y = T + ph
        x = L + i * bw + 8
        for c in CLASSES:
            k = counts[i][c]
            if not k:
                continue
            h = ph * k / tot
            y -= h
            out.append(f'<rect x="{x:.0f}" y="{y:.1f}" width="{bw-16:.0f}" height="{h:.1f}" fill="{COLORS[c]}"/>')
            if h > 13:
                out.append(f'<text x="{x+(bw-16)/2:.0f}" y="{y+h/2+4:.1f}" text-anchor="middle" fill="white">{k}</text>')
        out.append(f'<text x="{x+(bw-16)/2:.0f}" y="{T-6}" text-anchor="middle">共 {tot}</text>')
        out.append(f'<text x="{x+(bw-16)/2:.0f}" y="{T+ph+18}" text-anchor="middle">{BUCKETS[i]}–{BUCKETS[i+1]} 秒</text>')
    for j, c in enumerate(CLASSES):
        out.append(f'<rect x="{L + j*112}" y="{H-24}" width="12" height="12" fill="{COLORS[c]}"/>'
                   f'<text x="{L + j*112 + 16}" y="{H-14}">{LABELS[c]}</text>')
    out.append("</svg>")
    return "\n".join(out)


def svg_scatter(rows: list[dict], xk: str, yk: str, title: str, xlab: str, ylab: str, xmax: float, ymax: float) -> str:
    W, H, L, B, T, R = 640, 440, 60, 70, 40, 20
    pw, ph = W - L - R, H - T - B
    sx = lambda v: L + pw * min(v, xmax) / xmax  # noqa: E731
    sy = lambda v: T + ph - ph * min(v, ymax) / ymax  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<text x="{W/2}" y="22" text-anchor="middle" font-size="15">{title}</text>',
           f'<rect x="{L}" y="{T}" width="{pw}" height="{ph}" fill="none" stroke="#999"/>']
    for k in range(6):
        xv, yv = xmax * k / 5, ymax * k / 5
        out.append(f'<text x="{sx(xv):.0f}" y="{T+ph+15}" text-anchor="middle">{xv:g}</text>')
        out.append(f'<text x="{L-6}" y="{sy(yv)+4:.0f}" text-anchor="end">{yv:g}</text>')
    out.append(f'<text x="{L+pw/2}" y="{T+ph+34}" text-anchor="middle">{xlab}</text>')
    out.append(f'<text x="16" y="{T+ph/2}" text-anchor="middle" transform="rotate(-90 16 {T+ph/2})">{ylab}</text>')
    order = ["content", "short", "empty", "filler", "rejected"]
    for c in order:
        for r in rows:
            if r["class"] != c:
                continue
            rad = 5 if c in ("rejected", "filler", "empty") else 3
            out.append(f'<circle cx="{sx(r[xk]):.1f}" cy="{sy(r[yk]):.1f}" r="{rad}" fill="{COLORS[c]}" fill-opacity="0.75"/>')
    for j, c in enumerate(CLASSES):
        out.append(f'<circle cx="{L + j*112 + 6}" cy="{H-16}" r="5" fill="{COLORS[c]}"/>'
                   f'<text x="{L + j*112 + 16}" y="{H-12}">{LABELS[c]}</text>')
    out.append("</svg>")
    return "\n".join(out)


def speech() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "experiments"))
    import vad_replay as V

    con = sqlite3.connect(DB)
    out = []
    for jid, audio, meta in V.jobs(con, SINCE):
        segs = V.replay(audio, V.params_from(meta))
        q = """SELECT segment_index, start_sample, audio_sec, processed_text, metadata_json,
                      (SELECT COUNT(*) FROM segments t WHERE t.job_id = s.job_id) FROM segments s WHERE job_id = ?"""
        for idx, a, sec, text, meta_s, n in con.execute(q, (jid,)).fetchall():
            g = min(segs, key=lambda s: abs(s["start"] - a), default=None)
            if not g or abs(g["start"] - a) > 512:
                continue
            p = g["probs"]
            out.append({"key": f"{jid}:{idx}", "sec": sec, "cls": classify(text, json.loads(meta_s or "{}")),
                        "n": n, "idx": idx, "speech_win": sum(x >= 0.5 for x in p),
                        "mean": round(float(np.mean(p)), 3) if p else 0.0})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "speechwin.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    for r in out:
        r["audio_sec"], r["class"], r["speech_ms"] = r["sec"], r["cls"], r["speech_win"] * 32
    sub = [r for r in out if r["sec"] < 1.2]
    svg = svg_scatter(sub, "audio_sec", "speech_ms", "&lt;1.2 秒段：段長 vs 真的被判成語音的長度",
                      "段長（秒，含前後留白）", "Silero 機率 ≥0.5 的長度（ms）", 1.2, 1000)
    y = 40 + (440 - 40 - 70) * (1 - 96 / 1000)
    svg = svg.replace("</svg>", f'<line x1="60" x2="620" y1="{y:.1f}" y2="{y:.1f}" stroke="#d62728" stroke-dasharray="5,4"/>'
                      f'<text x="616" y="{y-5:.1f}" text-anchor="end" fill="#d62728">96 ms（3 窗）</text></svg>')
    (OUT / "scatter_speech.svg").write_text(svg, encoding="utf-8")
    print(f"對到 {len(out)} 段")
    for c in CLASSES:
        g = sorted(r["speech_win"] for r in out if r["cls"] == c)
        if g:
            print(f"  {c:9s} n={len(g):4d} 語音窗數最少的幾段 {g[:8]}")


def main() -> None:
    import sys

    if sys.argv[1:] == ["speech"]:
        speech()
        return
    rows = load_rows()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "bars.svg").write_text(svg_bars(rows), encoding="utf-8")
    sub = [r for r in rows if r["audio_sec"] < 1.5]
    (OUT / "scatter_vad.svg").write_text(svg_scatter(
        sub, "audio_sec", "vad_speech_sec", "&lt;1.5 秒段：段長 vs Silero 判為語音的秒數",
        "段長（秒）", "Silero 機率 &gt;0.5 的秒數", 1.5, 1.5), encoding="utf-8")
    (OUT / "scatter_rms.svg").write_text(svg_scatter(
        sub, "audio_sec", "rms", "&lt;1.5 秒段：段長 vs 音量（RMS）", "段長（秒）", "RMS", 1.5, 0.08), encoding="utf-8")

    print(f"母體 {len(rows)} 段（09-01 後、<3 秒、有整段 FLAC）")
    tab = collections.defaultdict(collections.Counter)
    for r in rows:
        tab[bucket(r["audio_sec"])][r["class"]] += 1
    for i in sorted(tab):
        print(f"  {BUCKETS[i]}–{BUCKETS[i+1]}s", {c: tab[i][c] for c in CLASSES if tab[i][c]})
    keys = ["audio_sec", "rms", "voiced_sec", "syllables", "snr_db", "pitched_ratio", "flatness", "vad_mean", "vad_speech_sec"]
    print("\n<1 秒段各類特徵範圍（min / 中位 / max）")
    for c in CLASSES:
        g = [r for r in rows if r["class"] == c and r["audio_sec"] < 1]
        if not g:
            continue
        print(f"  {c} n={len(g)} ASR 總耗時 {sum(r['asr_sec'] for r in g):.1f}s")
        for k in keys:
            v = np.array([r[k] for r in g], dtype=float)
            print(f"    {k:15s} {v.min():8.3f} {np.median(v):8.3f} {v.max():8.3f}")
    print("\n捨棄段：", collections.Counter(r["reason"] for r in rows if r["class"] == "rejected"))
    print("只有語助詞的段：", [(r["multi"], r["last"]) for r in rows if r["class"] == "filler"])


if __name__ == "__main__":
    main()
