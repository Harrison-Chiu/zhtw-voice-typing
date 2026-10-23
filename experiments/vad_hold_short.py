"""TODO 階段 3 第 18 項（短段）：VAD 不切出過短的段、改併進下一段，輸出會不會比較好？

Harrison 2026-10-23 問「我避免短段過短嗎？這樣會有幫助嗎？可以實驗看看」。
即時 VAD 若在短段後面的靜音不切、繼續累積，結果等於把短段跟下一段之間的原始音訊（含停頓）連成一段，
所以這裡用重播（experiments/vad_replay.py，與即時切段 99% 一致）找出短段，直接切那一段原始音訊：

- S：短段單獨（現在的做法）；N：下一段單獨；M：從短段開頭到下一段結尾（VAD 不切時會送的那段）
- 只看不是最後一段的短段（最後一段沒有下一段可併）；兩段之間停頓超過 GAP_MAX 秒的不併（那是另一句話）
- S 照即時規則套 D15/D16：<3 秒且轉錄 >1.5 秒就捨棄文字
- 參考答案：本機 Qwen3-Omni 盲聽 M 的音訊（m1），比 S+N 與 M 哪個離它近；
  另一份參考是 S、N 分開盲聽再接起來，排除「參考本身聽的是併段音訊、所以偏向併段」的可能

步驟（GPU 一次只放一個模型）：
  uv run python experiments/vad_hold_short.py asr      # FW（config.yaml 設定），寫 hold.jsonl
  uv run python experiments/vad_hold_short.py judge    # 要先開 llama-server（Qwen3-Omni），m1 盲聽 M
  uv run python experiments/vad_hold_short.py score    # 只印統計；逐段文字在 hold_scored.json
  uv run python experiments/vad_hold_short.py chart    # 把各長度區間的 *_scored.json 畫成 bands.svg（只有統計）
  三個子命令都可加 --band 1.0-1.5（放在子命令前），看下一個長度區間是否還有好處
輸出在 data/logs/review/short/（gitignore，含逐字稿與音訊）。
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
import vad_replay as V  # noqa: E402

OUT = ROOT / "data/logs/review/short"
HOLD = OUT / "hold.jsonl"
CLIPS = OUT / "clips"
BAND = (0.0, 1.0)  # short-segment length band in seconds; --band 1.0-1.5 checks the next band up
GAP_MAX = 3.0
MAX_SEC = 30.0  # live max_segment_sec: a held segment cannot grow past it, so longer M are skipped
JUDGE = "local/qwen3-omni-30b-a3b-q4-nothink"


def pairs(con: sqlite3.Connection) -> list[dict]:
    """Short (in BAND) non-last segments with their next segment, from the replayed live cut."""
    out = []
    for jid, audio, meta in V.jobs(con):
        segs = V.replay(audio, V.params_from(meta))
        used = -1
        for i in range(len(segs) - 1):
            s, n = segs[i], segs[i + 1]
            gap = (n["start"] - s["end"]) / 16000
            if not BAND[0] <= s["audio_sec"] < BAND[1] or i <= used or gap > GAP_MAX:
                continue
            if (n["end"] - s["start"]) / 16000 > MAX_SEC:
                continue
            used = i + 1
            out.append({"key": f"{jid}:{i}", "job": jid, "S": (s["start"], s["end"]), "N": (n["start"], n["end"]),
                        "M": (s["start"], n["end"]), "gap": round(gap, 2), "S_sec": s["audio_sec"],
                        "S_speech_win": sum(p >= 0.5 for p in s["probs"])})
    return out


def asr() -> None:
    from asr_input.asr import build_engine
    from asr_input.config import load_config
    from asr_input.main import build_pipeline

    cfg = load_config()
    engine = build_engine(cfg["asr"])
    engine.load()
    pipe = build_pipeline(cfg, include_output=False)
    con = sqlite3.connect(f"file:{V.DB.as_posix()}?mode=ro", uri=True)
    paths = dict(con.execute("SELECT id, audio_path FROM jobs"))
    todo = pairs(con)
    print(f"{len(todo)} 組", flush=True)
    HOLD.parent.mkdir(parents=True, exist_ok=True)
    CLIPS.mkdir(parents=True, exist_ok=True)
    with hold_path().open("w", encoding="utf-8") as fh:
        for case in todo:
            p = Path(paths[case["job"]])
            p = p if p.is_absolute() else ROOT / p
            for part in ("S", "N", "M"):
                a, b = case[part]
                audio, _ = sf.read(p, start=a, stop=b, dtype="float32")
                audio = audio.mean(axis=1) if audio.ndim > 1 else audio
                if part == "M":
                    sf.write(CLIPS / f"{case['key'].replace(':', '_')}_M.wav", audio, 16000)
                t = time.time()
                raw = engine.transcribe(np.asarray(audio, dtype=np.float32))
                case[f"{part}_asr_sec"] = round(time.time() - t, 2)
                case[f"{part}_raw"] = raw
                case[part + "_text"] = pipe.run(raw) if raw else ""
            # live rule D15/D16 for the short segment alone: <3 s and slow -> text dropped
            case["S_dropped"] = case["S_asr_sec"] > 1.5
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")
            print(f"{case['key'][:8]} S {case['S_sec']:.2f}s {case['S_asr_sec']:.2f}s M {case['M_asr_sec']:.2f}s", flush=True)
    engine.unload()


def judge(deadline: float) -> None:
    import audio_judge_run as R

    cases = [json.loads(x) for x in hold_path().read_text(encoding="utf-8").splitlines()]
    con = sqlite3.connect(f"file:{V.DB.as_posix()}?mode=ro", uri=True)
    paths = dict(con.execute("SELECT id, audio_path FROM jobs"))
    jobs = []
    for c in cases:
        # M is the reference; S and N heard separately are a second reference that cannot favour the merge
        for part in ("M", "S", "N"):
            wav = CLIPS / f"{c['key'].replace(':', '_')}_{part}.wav"
            if not wav.exists():
                p = Path(paths[c["job"]])
                audio, _ = sf.read(p if p.is_absolute() else ROOT / p, start=c[part][0], stop=c[part][1], dtype="float32")
                sf.write(wav, audio.mean(axis=1) if audio.ndim > 1 else audio, 16000)
            jobs.append((JUDGE, "m1", f"{c['key']}#{part}", wav, None))
    R.run([JUDGE], jobs, workers=1, deadline=deadline, per_call=300)


def hold_path() -> Path:
    return HOLD if BAND == (0.0, 1.0) else OUT / f"hold_{BAND[0]}-{BAND[1]}.jsonl"


def han(t: str) -> str:
    return re.sub(r"[^一-鿿A-Za-z0-9]", "", t or "")


def score() -> None:
    import audio_judge_run as R

    from asr_input.eval.metrics import error_rate

    def distance(a: str, b: str) -> int:  # absolute character edits, not a ratio (TODO 第 15 項的討論)
        return error_rate(a, b).errors if a or b else 0

    heard = {r["clip"]: (r.get("parsed") or {}).get("heard") for r in R.load_runs().values()
             if r.get("model") == JUDGE and r.get("mode") == "m1"}
    cases = [json.loads(x) for x in hold_path().read_text(encoding="utf-8").splitlines()]
    tally, tally2, rows = Counter(), Counter(), []
    skipped = [c for c in cases if (c["M"][1] - c["M"][0]) / 16000 > MAX_SEC]
    for c in cases:
        if c in skipped:
            continue
        ref = heard.get(c["key"] + "#M")
        cur = ("" if c["S_dropped"] else c["S_text"]) + c["N_text"]
        new = c["M_text"]
        row = {**c, "ref": ref, "cur": cur, "new": new}
        if ref is None:
            tally["沒有參考"] += 1
        else:
            dc, dn = distance(han(cur), han(ref)), distance(han(new), han(ref))
            row["d_cur"], row["d_new"] = dc, dn
            tally["併段較近" if dn < dc else "現在較近" if dc < dn else "一樣"] += 1
        s_ref, n_ref = heard.get(c["key"] + "#S"), heard.get(c["key"] + "#N")
        if s_ref is not None and n_ref is not None:
            ref2 = s_ref + n_ref
            dc2, dn2 = distance(han(cur), han(ref2)), distance(han(new), han(ref2))
            row["d_cur2"], row["d_new2"] = dc2, dn2
            tally2["併段較近" if dn2 < dc2 else "現在較近" if dc2 < dn2 else "一樣"] += 1
        row["same_text"] = han(cur) == han(new)
        rows.append(row)
    (OUT / hold_path().name.replace(".jsonl", "_scored.json")).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    n = len(rows)
    print(f"{n} 組（09-01 後、{BAND[0]}–{BAND[1]} 秒、非最後一段、停頓 ≤{GAP_MAX} 秒、併後 ≤{MAX_SEC:.0f} 秒；"
          f"另 {len(skipped)} 組併後超過 {MAX_SEC:.0f} 秒不算）")
    print("  S 單獨被 D15/D16 捨棄：", sum(r["S_dropped"] for r in rows))
    print("  併段後文字（去標點）跟現在一樣：", sum(r["same_text"] for r in rows))
    print("  離盲聽參考（本機 Qwen3-Omni）：", dict(tally))
    print("  離「S、N 分開盲聽再接起來」的參考：", dict(tally2))
    d2 = [r for r in rows if "d_cur2" in r]
    if d2:
        print(f"    字差合計：現在 {sum(r['d_cur2'] for r in d2)}，併段 {sum(r['d_new2'] for r in d2)}")
    d = [r for r in rows if "d_cur" in r]
    if d:
        print(f"  字差合計：現在 {sum(r['d_cur'] for r in d)}，併段 {sum(r['d_new'] for r in d)}")
    print(f"  轉錄耗時合計：S+N {sum(r['S_asr_sec'] + r['N_asr_sec'] for r in rows):.1f}s，M {sum(r['M_asr_sec'] for r in rows):.1f}s；"
          f"M 最慢 {max(r['M_asr_sec'] for r in rows):.2f}s")

CHART_BANDS = ((0.0, 1.0), (1.0, 1.5), (1.5, 2.0))


def chart() -> None:
    """One stacked bar per band and reference: merge closer / same / current closer, plus edit totals."""
    global BAND
    W, row_h, left, bar_w = 820, 30, 210, 380
    refs = (("d_cur", "d_new", "參考 A：盲聽併段音訊"), ("d_cur2", "d_new2", "參考 B：S、N 分開盲聽"))
    colors = (("併段較近", "#2e7d32"), ("一樣", "#9e9e9e"), ("現在較近", "#c62828"))
    body, y = [], 70
    for band in CHART_BANDS:
        BAND = band
        f = OUT / hold_path().name.replace(".jsonl", "_scored.json")
        if not f.exists():
            continue
        rows = json.loads(f.read_text(encoding="utf-8"))
        body.append(f'<text x="10" y="{y + 4}" font-size="14" font-weight="bold">短段 {band[0]}–{band[1]} 秒（{len(rows)} 組）</text>')
        y += 12
        for kc, kn, name in refs:
            d = [r for r in rows if kc in r]
            cnt = {"併段較近": sum(r[kn] < r[kc] for r in d), "一樣": sum(r[kn] == r[kc] for r in d),
                   "現在較近": sum(r[kn] > r[kc] for r in d)}
            body.append(f'<text x="20" y="{y + 20}" font-size="12">{name}</text>')
            x = left
            for label, col in colors:
                w = bar_w * cnt[label] / max(len(d), 1)
                if w:
                    body.append(f'<rect x="{x:.1f}" y="{y + 6}" width="{w:.1f}" height="{row_h - 10}" fill="{col}"/>')
                    if w > 18:
                        body.append(f'<text x="{x + w / 2:.1f}" y="{y + 20}" font-size="12" fill="#fff" text-anchor="middle">{cnt[label]}</text>')
                x += w
            body.append(f'<text x="{left + bar_w + 12}" y="{y + 20}" font-size="12">字差合計 現在 {sum(r[kc] for r in d)} → 併段 {sum(r[kn] for r in d)}</text>')
            y += row_h
        y += 18
    legend = "".join(f'<rect x="{left + i * 110}" y="38" width="12" height="12" fill="{c}"/><text x="{left + i * 110 + 16}" y="49" font-size="12">{t}</text>'
                     for i, (t, c) in enumerate(colors))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y + 10}" font-family="sans-serif">'
           f'<rect width="100%" height="100%" fill="#fff"/>'
           f'<text x="10" y="22" font-size="15" font-weight="bold">短段併進下一段 vs 現在分開切：哪個離參考較近（09-01 後、停頓 ≤{GAP_MAX:.0f} 秒）</text>'
           f'{legend}{"".join(body)}</svg>')
    (OUT / "bands.svg").write_text(svg, encoding="utf-8")
    print(OUT / "bands.svg")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("asr")
    j = sub.add_parser("judge")
    j.add_argument("--deadline", type=float, default=3600)
    sub.add_parser("score")
    sub.add_parser("chart")
    ap.add_argument("--band", default="0.0-1.0")
    a = ap.parse_args()
    global BAND
    BAND = tuple(float(x) for x in a.band.split("-"))
    {"asr": asr, "score": score, "chart": chart}.get(a.cmd, lambda: judge(a.deadline))()


if __name__ == "__main__":
    main()
