"""TODO 階段 3 第 18 項（短段）第二組實驗：短段的問題是「聲音短」還是「段短」、接縫的標點準不準。

Harrison 2026-10-23：「這種短段如果切長一點的話會有幫助嗎？」「是聲音短還是段短的問題？有實驗數據嗎？」
「因為如果不是切在句子結束的話逗號句號不會很準欸，類似刪節號那區的問題嗎？你整合一下」

A. 加長不加話（context）：沿用 vad_hold_short.py 的短段（S），另外轉兩個版本，都不多加說話內容：
   - C：往前往後各多切最多 PAD_SEC 秒的實際錄音（不超過前一段的結尾、下一段的開頭，所以加進來的是 VAD 判成非語音的部分）
   - Z：前後各補 PAD_SEC 秒數位靜音
   跟 S 一起比離「S 單獨盲聽」的參考多遠；併段（M）的結果在 vad_hold_short.py。
   若 C、Z 跟 S 差不多、M 明顯較好，問題是話太少（缺上下文），不是音訊太短。
B. 接縫標點（junction）：09-01 後相鄰兩段（都有文字、併起來 ≤MAX_PAIR_SEC 秒）隨機抽 N_JUNCTION 組，
   本機 Qwen3-Omni 聽整段併起來的音訊、依語意加標點（PUNCT_PROMPT），當參考。
   比「現在的輸出」在接縫處、段內各位置的標點跟參考一不一致；也比 FW 轉整段併起來的音訊在同一個接縫位置的標點。
C. 只有「呃」的段（D30 捨棄的那種）盲聽複查，確認沒有漏聽的內容。
D. 併的方向（direction）：短段問句幾乎都是前一句的句尾（「……嗎？」），只往後併可能併錯邊。
   對有前一段（P）的短段，比四種切法離「聽 P+S+N 整段、依語意加標點」的參考多遠：
   現在 P|S|N、往後併 P|S+N（vad_hold_short.py 的 M）、往前併 P+S|N、三段一起 P+S+N；
   也看參考把句子斷在 P|S 還是 S|N，判斷短段語意上屬於哪一邊。

步驟（GPU 一次只放一個模型）：
  uv run python experiments/short_context.py asr      # FW（A、B、C）
  uv run python experiments/short_context.py asr2     # FW（D）
  uv run python experiments/short_context.py judge    # 要先開 llama-server（Qwen3-Omni）
  uv run python experiments/short_context.py score    # 只印統計
輸出在 data/logs/review/short/（gitignore，含逐字稿與音訊）。
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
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
CLIPS = OUT / "clips"
CTX = OUT / "context.jsonl"
JUNC = OUT / "junction.jsonl"
UH = OUT / "uh.jsonl"
DIR = OUT / "direction.jsonl"
HOLD_FILES = ("hold.jsonl", "hold_1.0-1.5.jsonl", "hold_1.5-2.0.jsonl")
PAD_SEC = 1.0
GAP_MAX = 3.0
N_JUNCTION = 150
MAX_PAIR_SEC = 25.0
SEED = 20261023
JUDGE = "local/qwen3-omni-30b-a3b-q4-nothink"
PUNCT_PROMPT = """你會聽到一段中文（台灣口音，可能夾英文）的錄音。請照實聽寫你聽到的內容，用繁體中文、全形標點。
標點依語意：一句話講完用句號，問句用問號，句子中間的停頓用逗號，話沒講完就中斷才用刪節號。
不要補上沒說的字，也不要潤飾；沒有人說話就寫空字串。

只輸出一個 JSON 物件，不要其他文字：
{"heard": "聽寫的文字", "confidence": 0 到 1 的數字}"""


def ro() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{V.DB.as_posix()}?mode=ro", uri=True)


def job_audio(con: sqlite3.Connection, jid: str) -> np.ndarray:
    (path,) = con.execute("SELECT audio_path FROM jobs WHERE id = ?", (jid,)).fetchone()
    p = Path(path)
    audio, _ = sf.read(p if p.is_absolute() else ROOT / p, dtype="float32")
    return audio.mean(axis=1) if audio.ndim > 1 else audio


def ctx_cases(con: sqlite3.Connection) -> list[dict]:
    cases = []
    for name in HOLD_FILES:
        f = OUT / name
        if f.exists():
            cases += [json.loads(x) | {"band": name} for x in f.read_text(encoding="utf-8").splitlines()]
    prev_end = {}
    for jid in {c["job"] for c in cases}:
        (meta,) = con.execute("SELECT metadata_json FROM jobs WHERE id = ?", (jid,)).fetchone()
        segs = V.replay(job_audio(con, jid), V.params_from(json.loads(meta)))
        for i, s in enumerate(segs):
            prev_end[f"{jid}:{i}"] = (segs[i - 1] if i else None, s["start"], s["end"])
    for c in cases:
        prev, s0, s1 = prev_end[c["key"]]
        assert (s0, s1) == tuple(c["S"]), c["key"]  # same replay as vad_hold_short.py
        c["prev_end"] = prev["end"] if prev else 0
        c["P"] = (prev["start"], prev["end"]) if prev else None
    return cases


def junction_cases(con: sqlite3.Connection) -> list[dict]:
    q = """SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, s.processed_text
           FROM segments s JOIN jobs j ON j.id = s.job_id
           WHERE j.created_at >= '2026-09-01' AND j.audio_path IS NOT NULL ORDER BY s.job_id, s.segment_index"""
    rows, out = con.execute(q).fetchall(), []
    for a, b in zip(rows, rows[1:]):
        if a[0] != b[0] or b[1] != a[1] + 1 or not (a[4] or "").strip() or not (b[4] or "").strip():
            continue
        if (b[3] - a[2]) / 16000 > MAX_PAIR_SEC:
            continue
        out.append({"key": f"J:{a[0]}:{a[1]}", "job": a[0], "M": (a[2], b[3]), "gap": round((b[2] - a[3]) / 16000, 2),
                    "S_sec": round((a[3] - a[2]) / 16000, 2), "S_text": a[4], "N_text": b[4]})
    print(f"接縫母體 {len(out)} 組，抽 {N_JUNCTION}")
    return random.Random(SEED).sample(out, N_JUNCTION)


def uh_cases(con: sqlite3.Connection) -> list[dict]:
    q = """SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, s.processed_text
           FROM segments s JOIN jobs j ON j.id = s.job_id WHERE j.created_at >= '2026-09-01'"""
    return [{"key": f"U:{j}:{i}", "job": j, "range": (a, b), "text": t} for j, i, a, b, t in con.execute(q)
            if re.fullmatch(r"[呃额額]+", re.sub(r"[\W_]", "", t or ""))]


def wav_path(key: str, part: str) -> Path:
    return CLIPS / f"{key.replace(':', '_')}_{part}.wav"


def asr() -> None:
    from asr_input.asr import build_engine
    from asr_input.config import load_config
    from asr_input.main import build_pipeline

    cfg = load_config()
    engine = build_engine(cfg["asr"])
    engine.load()
    pipe = build_pipeline(cfg, include_output=False)
    con = ro()
    CLIPS.mkdir(parents=True, exist_ok=True)

    def run(audio: np.ndarray) -> dict:
        t = time.time()
        raw = engine.transcribe(np.asarray(audio, dtype=np.float32))
        return {"sec": round(time.time() - t, 2), "raw": raw, "text": pipe.run(raw) if raw else ""}

    pad = int(PAD_SEC * 16000)
    with CTX.open("w", encoding="utf-8") as fh:
        for c in ctx_cases(con):
            audio = job_audio(con, c["job"])
            s0, s1 = c["S"]
            c0, c1 = max(c["prev_end"], s0 - pad), min(c["N"][0], s1 + pad)
            variants = {"S": audio[s0:s1], "C": audio[c0:c1],
                        "Z": np.concatenate([np.zeros(pad, np.float32), audio[s0:s1], np.zeros(pad, np.float32)])}
            sf.write(wav_path(c["key"], "C"), variants["C"], 16000)
            c["C_range"] = (c0, c1)
            for k, a in variants.items():
                c[k + "_run"] = run(a)
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
            print(c["key"][:8], {k: c[k + "_run"]["sec"] for k in variants}, flush=True)
    with JUNC.open("w", encoding="utf-8") as fh:
        for c in junction_cases(con):
            a, b = c["M"]
            m = job_audio(con, c["job"])[a:b]
            sf.write(wav_path(c["key"], "M"), m, 16000)
            c["M_run"] = run(m)
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    with UH.open("w", encoding="utf-8") as fh:
        for c in uh_cases(con):
            a, b = c["range"]
            sf.write(wav_path(c["key"], "U"), job_audio(con, c["job"])[a:b], 16000)
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    engine.unload()


def asr2() -> None:
    """D: FW on P, P+S and P+S+N for short segments that have a previous segment within GAP_MAX."""
    from asr_input.asr import build_engine
    from asr_input.config import load_config
    from asr_input.main import build_pipeline

    cfg = load_config()
    engine = build_engine(cfg["asr"])
    engine.load()
    pipe = build_pipeline(cfg, include_output=False)
    con = ro()
    with DIR.open("w", encoding="utf-8") as fh:
        done = {c["key"]: c for c in load(CTX)}
        for fresh in ctx_cases(con):
            c = done[fresh["key"]] | {"P": fresh["P"]}
            if not c["P"] or (c["S"][0] - c["P"][1]) / 16000 > GAP_MAX or (c["N"][1] - c["P"][0]) / 16000 > 30:
                continue
            audio = job_audio(con, c["job"])
            (p0, p1), (_, s1), (_, n1) = c["P"], c["S"], c["N"]
            for k, (a, b) in {"P": (p0, p1), "PS": (p0, s1), "PSN": (p0, n1)}.items():
                t = time.time()
                raw = engine.transcribe(np.asarray(audio[a:b], dtype=np.float32))
                c[k + "_run"] = {"sec": round(time.time() - t, 2), "raw": raw, "text": pipe.run(raw) if raw else ""}
            sf.write(wav_path(c["key"], "PSN"), audio[p0:n1], 16000)
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
            print(c["key"][:8], {k: c[k + "_run"]["sec"] for k in ("P", "PS", "PSN")}, flush=True)
    engine.unload()


def load(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def judge(deadline: float) -> None:
    import audio_judge_run as R

    jobs = [(JUDGE, "m1", c["key"] + "#C", wav_path(c["key"], "C"), None) for c in load(CTX)]
    jobs += [(JUDGE, "p1", c["key"], wav_path(c["key"], "M"), None, PUNCT_PROMPT) for c in load(JUNC)]
    jobs += [(JUDGE, "m1", c["key"], wav_path(c["key"], "U"), None) for c in load(UH)]
    if DIR.exists():
        jobs += [(JUDGE, "p1", c["key"] + "#PSN", wav_path(c["key"], "PSN"), None, PUNCT_PROMPT) for c in load(DIR)]
    R.run([JUDGE], jobs, workers=1, deadline=deadline, per_call=300)


# --- scoring ---------------------------------------------------------------

WORD = re.compile(r"[一-鿿A-Za-z0-9]")


def han(t: str | None) -> str:
    return "".join(WORD.findall(t or "")).lower()


def tokens(text: str) -> tuple[str, list[str]]:
    """Word characters and the punctuation right after each one."""
    chars, after = [], []
    for ch in text or "":
        if WORD.match(ch):
            chars.append(ch.lower())
            after.append("")
        elif chars:
            after[-1] += ch
    return "".join(chars), after


def pclass(p: str) -> str:
    if "…" in p or "..." in p:
        return "刪節號"
    if re.search(r"[？?]", p):
        return "問號"
    if re.search(r"[。！!.]", p):
        return "句號"
    if re.search(r"[，,、；;：:]", p):
        return "逗號"
    return "無"


def boundary_map(a: str, b: str) -> dict[int, int]:
    """Boundary after a[k] -> boundary after b[r], when a[k], a[k+1] match b[r], b[r+1]."""
    pos = {}
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for d in range(blk.size):
            pos[blk.a + d] = blk.b + d
    return {k: pos[k] for k in pos if k + 1 in pos and pos[k + 1] == pos[k] + 1 and k + 1 < len(a)}


def score() -> None:
    import audio_judge_run as R

    from asr_input.eval.metrics import error_rate

    def dist(a: str, b: str) -> int:
        return error_rate(a, b).errors if a or b else 0

    runs = R.load_runs().values()
    heard = {(r["mode"], r["clip"]): (r.get("parsed") or {}).get("heard") for r in runs if r.get("model") == JUDGE}

    print("A. 加長不加話：離「S 單獨盲聽」的字差、偏慢（>1.5 秒）段數、轉錄耗時、段尾刪節號")
    for name in HOLD_FILES:
        cs = [c for c in load(CTX) if c["band"] == name and heard.get(("m1", c["key"] + "#S")) is not None]
        if not cs:
            continue
        print(f"  {name}（{len(cs)} 組）")
        base = {c["key"]: dist(han(c["S_run"]["text"]), han(heard[("m1", c["key"] + "#S")])) for c in cs}
        for k, label in (("S", "S 原樣"), ("C", f"C 前後多切 ≤{PAD_SEC:.0f} 秒實際錄音"), ("Z", f"Z 前後補 {PAD_SEC:.0f} 秒靜音")):
            ds = {c["key"]: dist(han(c[k + "_run"]["text"]), han(heard[("m1", c["key"] + "#S")])) for c in cs}
            slow = sum(c[k + "_run"]["sec"] > 1.5 for c in cs)
            sec = sum(c[k + "_run"]["sec"] for c in cs)
            ell = sum(bool(re.search(r"(…|\.{3})\W*$", c[k + "_run"]["text"])) for c in cs)
            better = sum(ds[x] < base[x] for x in ds)
            worse = sum(ds[x] > base[x] for x in ds)
            big = sum(v >= 5 for v in ds.values())
            print(f"    {label:22} 字差 {sum(ds.values()):4}（比 S 好 {better:2}／差 {worse:2}；單段 ≥5 字 {big:2}，最大 {max(ds.values()):3}）"
                  f"  偏慢 {slow:2}  耗時 {sec:5.1f}s  段尾刪節號 {ell:2}")
        diff_ref = sum(han(heard.get(("m1", c["key"] + "#C"))) != han(heard[("m1", c["key"] + "#S")]) for c in cs)
        print(f"    （C 的音訊單獨盲聽跟 S 盲聽不一樣的：{diff_ref} 組，表示多切進來的部分可能有話）")

    print("\nB. 接縫標點：跟「聽整段併起來音訊、依語意加標點」的參考比")
    junc = [c for c in load(JUNC) if heard.get(("p1", c["key"]))]
    jc, jm, interior_c, interior_m = Counter(), Counter(), Counter(), Counter()
    unmapped = 0
    by_len = {"S <1.5 秒": Counter(), "S ≥1.5 秒": Counter()}
    for c in junc:
        rch, rafter = tokens(heard[("p1", c["key"])])
        sch, safter = tokens(c["S_text"])
        nch, nafter = tokens(c["N_text"])
        cch, cafter = sch + nch, safter + nafter
        mch, mafter = tokens(c["M_run"]["text"])
        cmap, mmap = boundary_map(cch, rch), boundary_map(mch, rch)
        j = len(sch) - 1
        for k, r in cmap.items():
            if k != j:
                interior_c[(pclass(cafter[k]), pclass(rafter[r]))] += 1
        for _k, r in mmap.items():
            interior_m[(pclass(mafter[_k]), pclass(rafter[r]))] += 1
        if j not in cmap:
            unmapped += 1
            continue
        r = cmap[j]
        jc[(pclass(cafter[j]), pclass(rafter[r]))] += 1
        by_len["S <1.5 秒" if c["S_sec"] < 1.5 else "S ≥1.5 秒"][(pclass(cafter[j]), pclass(rafter[r]))] += 1
        inv = {v: k for k, v in mmap.items()}
        jm[(pclass(mafter[inv[r]]) if r in inv else "對不上", pclass(rafter[r]))] += 1

    def agree(cnt: Counter, marked_only: bool = False) -> str:
        items = [(a, b, n) for (a, b), n in cnt.items() if a != "對不上" and (not marked_only or a != "無" or b != "無")]
        tot = sum(n for *_, n in items)
        same = sum(n for a, b, n in items if a == b)
        return f"{same}/{tot} = {same / tot:.0%}" if tot else "—"

    print(f"  {len(junc)} 組有參考；接縫對不上參考的 {unmapped} 組不算")
    print(f"  接縫處標點跟參考一致：現在 {agree(jc)}；FW 轉整段 {agree(jm)}")
    print(f"  段內（有任一方加標點的位置）一致：現在 {agree(interior_c, True)}；FW 轉整段 {agree(interior_m, True)}")
    for name, cnt in by_len.items():
        print(f"  接縫一致（{name}）：{agree(cnt)}")
    classes = ["無", "逗號", "句號", "問號", "刪節號"]
    print("  接縫處 現在（列）× 參考（欄）：" + " ".join(f"{x:>4}" for x in classes))
    for a in classes:
        print(f"    {a:4}" + "".join(f"{jc[(a, b)]:6}" for b in classes))
    print("  段內 現在（列）× 參考（欄）：")
    for a in classes:
        print(f"    {a:4}" + "".join(f"{interior_c[(a, b)]:6}" for b in classes))

    if DIR.exists():
        score_direction(heard, dist)

    print("\nC. 只有呃的段盲聽：")
    for c in load(UH):
        print(f"    {c['key'][:10]} FW「{c['text']}」 盲聽「{heard.get(('m1', c['key']))}」")


def score_direction(heard: dict, dist) -> None:
    from asr_input.eval.signals import SLOW_TRANSCRIBE_SEC

    cases = [c for c in load(DIR) if heard.get(("p1", c["key"] + "#PSN"))]
    print(f"\nD. 併的方向（{len(cases)} 組有前一段的短段）：離「聽 P+S+N 整段」參考的字差合計")
    tot, wins, side = Counter(), Counter(), Counter()
    for c in cases:
        ref = han(heard[("p1", c["key"] + "#PSN")])
        s_text = "" if c["S_asr_sec"] > SLOW_TRANSCRIBE_SEC else c["S_text"]  # live D15/D16 on S alone
        texts = {"現在 P|S|N": c["P_run"]["text"] + s_text + c["N_text"],
                 "往後併 P|S+N": c["P_run"]["text"] + c["M_text"],
                 "往前併 P+S|N": c["PS_run"]["text"] + c["N_text"],
                 "三段一起": c["PSN_run"]["text"]}
        d = {k: dist(han(v), ref) for k, v in texts.items()}
        for k, v in d.items():
            tot[k] += v
        best = min(d.values())
        for k, v in d.items():
            wins[k] += v == best
        # where does the reference put a sentence end: after P or after S?
        rch, rafter = tokens(heard[("p1", c["key"] + "#PSN")])
        pch, _ = tokens(c["P_run"]["text"])
        sch, _ = tokens(c["PS_run"]["text"])
        m = boundary_map(*[x[0] for x in (tokens(c["PS_run"]["text"] + c["N_text"]),)], rch)
        jp, js = len(pch) - 1, len(sch) - 1
        cp = pclass(rafter[m[jp]]) if jp in m else "對不上"
        cs = pclass(rafter[m[js]]) if js in m else "對不上"
        end = {"句號", "問號"}
        side["屬於前一句" if cs in end and cp not in end else "屬於後一句" if cp in end and cs not in end
             else "兩邊都斷" if cp in end and cs in end else "兩邊都沒斷或對不上"] += 1
    for k in tot:
        print(f"    {k:14} 字差 {tot[k]:4}  （最接近參考或並列最接近 {wins[k]} 組）")
    print("  參考的斷句：", dict(side))


def chart() -> None:
    """context.svg: lengthening without more speech vs merging (per-case wins), and junction punctuation."""
    import audio_judge_run as R

    from asr_input.eval.metrics import error_rate

    def dist(a: str, b: str) -> int:
        return error_rate(a, b).errors if a or b else 0

    heard = {(r["mode"], r["clip"]): (r.get("parsed") or {}).get("heard") for r in R.load_runs().values()
             if r.get("model") == JUDGE}
    rows = []
    for name, scored, label in (("hold.jsonl", "hold_scored.json", "0–1 秒"),
                                ("hold_1.0-1.5.jsonl", "hold_1.0-1.5_scored.json", "1–1.5 秒")):
        cs = [c for c in load(CTX) if c["band"] == name]
        for k, what in (("Z", "前後補 1 秒靜音"), ("C", "前後多切 ≤1 秒錄音")):
            d = [(dist(han(c[k + "_run"]["text"]), han(heard[("m1", c["key"] + "#S")])),
                  dist(han(c["S_run"]["text"]), han(heard[("m1", c["key"] + "#S")]))) for c in cs]
            rows.append((f"{label} {what}", sum(a < b for a, b in d), sum(a > b for a, b in d), len(d)))
        sc = [r for r in json.loads((OUT / scored).read_text(encoding="utf-8")) if "d_cur2" in r]
        rows.append((f"{label} 併進下一段", sum(r["d_new2"] < r["d_cur2"] for r in sc),
                     sum(r["d_new2"] > r["d_cur2"] for r in sc), len(sc)))
    W, left, bw = 860, 230, 420
    body, y = [], 64
    body.append(f'<text x="10" y="{y}" font-size="14" font-weight="bold">① 短段變長的三種做法，逐段比現在：變好（綠）／變差（紅）／一樣（灰）</text>')
    y += 12
    for label, good, bad, n in rows:
        body.append(f'<text x="16" y="{y + 17}" font-size="12">{label}</text>')
        x = left
        for v, col in ((good, "#2e7d32"), (n - good - bad, "#bdbdbd"), (bad, "#c62828")):
            w = bw * v / n
            body.append(f'<rect x="{x:.1f}" y="{y + 4}" width="{w:.1f}" height="18" fill="{col}"/>')
            if w > 16:
                body.append(f'<text x="{x + w / 2:.1f}" y="{y + 17}" font-size="11" fill="#fff" text-anchor="middle">{v}</text>')
            x += w
        body.append(f'<text x="{left + bw + 10}" y="{y + 17}" font-size="12">{n} 組</text>')
        y += 26
    y += 26
    # junction punctuation
    jc, jm = Counter(), Counter()
    for c in load(JUNC):
        ref = heard.get(("p1", c["key"]))
        if not ref:
            continue
        rch, rafter = tokens(ref)
        sch, safter = tokens(c["S_text"])
        nch, nafter = tokens(c["N_text"])
        cmap = boundary_map(sch + nch, rch)
        j = len(sch) - 1
        if j not in cmap:
            continue
        r = cmap[j]
        jc[(pclass((safter + nafter)[j]), pclass(rafter[r]))] += 1
        mch, mafter = tokens(c["M_run"]["text"])
        inv = {v: k for k, v in boundary_map(mch, rch).items()}
        if r in inv:
            jm[pclass(mafter[inv[r]]) == pclass(rafter[r])] += 1
    tot = sum(jc.values())
    body.append(f'<text x="10" y="{y}" font-size="14" font-weight="bold">② 兩段接縫處現在的標點，跟「聽整段、依語意加標點」的參考比（抽 150 組，對得上 {tot} 組）</text>')
    y += 12
    for cls in ("刪節號", "句號", "無", "逗號", "問號"):
        n = sum(v for (a, _), v in jc.items() if a == cls)
        same = jc[(cls, cls)]
        body.append(f'<text x="16" y="{y + 17}" font-size="12">現在是「{cls}」</text>')
        x = left
        for v, col in ((same, "#2e7d32"), (n - same, "#c62828")):
            w = bw * v / tot
            body.append(f'<rect x="{x:.1f}" y="{y + 4}" width="{w:.1f}" height="18" fill="{col}"/>')
            if w > 16:
                body.append(f'<text x="{x + w / 2:.1f}" y="{y + 17}" font-size="11" fill="#fff" text-anchor="middle">{v}</text>')
            x += w
        body.append(f'<text x="{left + bw * n / tot + 10:.1f}" y="{y + 17}" font-size="12">參考一致 {same}／{n}</text>')
        y += 26
    same_all = sum(v for (a, b), v in jc.items() if a == b)
    body.append(f'<text x="16" y="{y + 16}" font-size="12">合計一致：現在 {same_all}/{tot} = {same_all / tot:.0%}；'
                f'兩段併起來給 FW 轉 {jm[True]}/{sum(jm.values())} = {jm[True] / sum(jm.values()):.0%}（綠＝跟參考一致，紅＝不一致）</text>')
    y += 30
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y}" font-family="sans-serif">'
           '<rect width="100%" height="100%" fill="#fff"/>'
           '<text x="10" y="24" font-size="15" font-weight="bold">短段：加長 vs 併段、接縫標點（09-01 後，參考是本機 Qwen3-Omni 盲聽）</text>'
           f'{"".join(body)}</svg>')
    (OUT / "context.svg").write_text(svg, encoding="utf-8")
    print(OUT / "context.svg")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("asr")
    sub.add_parser("asr2")
    j = sub.add_parser("judge")
    j.add_argument("--deadline", type=float, default=5400)
    sub.add_parser("score")
    sub.add_parser("chart")
    a = ap.parse_args()
    {"asr": asr, "asr2": asr2, "score": score, "chart": chart}.get(a.cmd, lambda: judge(a.deadline))()


if __name__ == "__main__":
    main()
