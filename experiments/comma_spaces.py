"""Word-by-word commas: which spaces in the raw faster-whisper output are pauses (2026-10-22 nightly, D).

`processing/punct_norm.py` turns every CJK-space-CJK into a comma. Some FW outputs put a space
between every word, which then reads as a comma after every word. Step 1 (this file, `classify`)
only reads the database: how dense the spaces are per segment and since when the dense pattern
shows up. See docs/nightly/2026-10-22_音訊裁判層級逗號/D_逗號.md.

    uv run python experiments/comma_spaces.py classify
    uv run python experiments/comma_spaces.py rerun     # GPU: FW with word timestamps, +/- hotwords

Step 2 (`rerun`) reruns faster-whisper with the tray's settings and `word_timestamps=True`, once
with the config hotwords and once without, and once more with hotwords but without word
timestamps to time what word timestamps cost. For every CJK space in the rerun's own output it
records the silence between the words on either side (next word start - previous word end).

Writes the segment list to data/logs/review/comma/ (gitignored); prints counts only.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "comma"
HAN = r"[㐀-鿿]"
CJK_SPACE = re.compile(rf"(?<={HAN}) +(?={HAN})")


def rows(con) -> list[dict]:
    out = []
    q = ("SELECT s.job_id, s.segment_index, s.raw_text, s.audio_sec, j.created_at "
         "FROM segments s JOIN jobs j ON j.id = s.job_id WHERE s.raw_text IS NOT NULL")
    for job, idx, raw, sec, created in con.execute(q):
        n_space = len(CJK_SPACE.findall(raw))
        n_han = len(re.findall(HAN, raw))
        out.append({"key": f"{job}:{idx}", "raw": raw, "sec": sec, "created": created or "",
                    "spaces": n_space, "han": n_han})
    return out


def kind(r: dict) -> str:
    """dense: on average a space every <= 3 Han characters (word by word);
    sparse: >= 2 spaces but fewer than that; none / one: fewer than 2."""
    if r["spaces"] < 2:
        return "0-1"
    return "dense" if r["han"] / (r["spaces"] + 1) <= 3 else "sparse"


def classify() -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    rs = rows(con)
    by_month = Counter((r["created"][:7], kind(r)) for r in rs)
    months = sorted({m for m, _ in by_month})
    print(f"共 {len(rs)} 段；≥2 個空格 {sum(kind(r) != '0-1' for r in rs)} 段")
    print("月份 | 段數 | 稀疏 | 密集（平均 ≤3 字一個空格）")
    for m in months:
        tot = sum(v for (mm, _), v in by_month.items() if mm == m)
        print(f"{m} | {tot} | {by_month[(m, 'sparse')]} | {by_month[(m, 'dense')]}")
    OUT.mkdir(parents=True, exist_ok=True)
    picked = [dict(r, kind=kind(r)) for r in rs if kind(r) != "0-1"]
    (OUT / "segments.json").write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")


def rerun(limit: int | None, cfgs: list[str]) -> None:
    import time

    import numpy as np
    import soundfile as sf
    import yaml
    from faster_whisper import WhisperModel

    sys.path.insert(0, str(ROOT / "experiments"))
    from build_audit_page import seg_info

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["asr"]
    segs = json.loads((OUT / "segments.json").read_text(encoding="utf-8"))[:limit]
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    model = WhisperModel(cfg["model_id"], device="cuda", compute_type=cfg["compute_type"])
    out = OUT / "rerun.jsonl"
    done = set()
    if out.exists():
        rows_done = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x]
        done = {(x["key"], x["cfg"]) for x in rows_done}
    hot = cfg["hotwords"]
    runs = {"hot": (hot, True), "nohot": (None, True), "hot_nowt": (hot, False),
            # step 3: the same words without spaces between them
            "hot_dun": (hot.replace(" ", "、"), True), "hot_comma": (hot.replace(" ", "，"), True),
            "hot_nospace": (hot.replace(" ", ""), True)}
    runs = {k: v for k, v in runs.items() if k in cfgs}
    with out.open("a", encoding="utf-8") as f:
        for r in segs:
            info = seg_info(con, r["key"])
            if info is None:
                continue
            try:
                if info["path"] and info["a"] is not None:
                    audio, _ = sf.read(ROOT / info["path"], start=info["a"], stop=info["b"], dtype="float32")
                elif info["legacy"]:
                    audio, _ = sf.read(ROOT / info["legacy"], dtype="float32")
                else:
                    continue
            except (OSError, RuntimeError):
                continue
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            audio = np.asarray(audio, dtype=np.float32)
            for name, (hot, wt) in runs.items():
                if (r["key"], name) in done:
                    continue
                t0 = time.perf_counter()
                segments, _ = model.transcribe(audio, language=cfg["language"], beam_size=cfg["beam_size"],
                                               initial_prompt=cfg["initial_prompt"], hotwords=hot,
                                               word_timestamps=wt)
                segments = list(segments)
                sec = time.perf_counter() - t0
                text = "".join(s.text for s in segments).strip()
                gaps = []
                if wt:
                    words = [w for s in segments for w in (s.words or [])]
                    for prev, w in zip(words, words[1:]):
                        if w.word.startswith(" ") and re.search(HAN + "$", prev.word) \
                                and re.match(" *" + HAN, w.word):
                            gaps.append(round(w.start - prev.end, 3))
                f.write(json.dumps({"key": r["key"], "cfg": name, "text": text, "sec": round(sec, 3),
                                    "spaces": len(CJK_SPACE.findall(text)), "gaps": gaps},
                                   ensure_ascii=False) + "\n")
                f.flush()


PARTICLES = set("呃嗯啊哦喔欸誒唉呀耶嘛吧啦了呢喔齁啦對")
PUNCT = set("，。？！、；：,.?!")


def _boundaries(text: str) -> list[tuple[int, str, str]]:
    """Each CJK space as (number of Han characters before it, char before, char after)."""
    out = []
    for m in CJK_SPACE.finditer(text):
        before = text[: m.start()]
        out.append((len(re.findall(HAN, before)), before[-1], text[m.end()]))
    return out


def _punct_after(text: str) -> set[int]:
    """Han-character counts after which `text` has a punctuation mark."""
    out, n = set(), 0
    for ch in text:
        if re.match(HAN, ch):
            n += 1
        elif ch in PUNCT:
            out.add(n)
    return out


def analyze() -> None:
    """Step 3: candidates against two targets, per space in the rerun with hotwords.

    gap: silence between the words on either side (word_timestamps) >= 0.3 s.
    nohot: the rerun without hotwords has a punctuation mark at the same place (Han
    characters aligned with difflib; only spaces whose surrounding characters line up count)."""
    import difflib

    rows = [json.loads(x) for x in (OUT / "rerun.jsonl").read_text(encoding="utf-8").splitlines() if x]
    by: dict[str, dict] = {}
    for r in rows:
        by.setdefault(r["key"], {})[r["cfg"]] = r
    items = []
    for k, v in by.items():
        if "hot" not in v or "nohot" not in v:
            continue
        hot, nohot = v["hot"]["text"], v["nohot"]["text"]
        ha, na = "".join(re.findall(HAN, hot)), "".join(re.findall(HAN, nohot))
        pos = {}
        for a, b, size in difflib.SequenceMatcher(None, ha, na, autojunk=False).get_matching_blocks():
            for i in range(size + 1):
                pos[a + i] = b + i
        np_ = _punct_after(nohot)
        n_han = len(ha)
        n_sp = v["hot"]["spaces"]
        dense = n_sp >= 2 and n_han / (n_sp + 1) <= 3
        for (i, prev, nxt), gap in zip(_boundaries(hot), v["hot"]["gaps"]):
            # aligned only when the characters on both sides line up in the nohot text
            aligned = i in pos and (i - 1) in pos and (i + 1) in pos and pos[i] - pos[i - 1] == 1 \
                and pos[i + 1] - pos[i] == 1
            items.append({"gap": gap, "nohot": (pos[i] in np_) if aligned else None,
                          "particle": prev in PARTICLES, "dense": dense})
    al = [x for x in items if x["nohot"] is not None]
    print(f"空格 {len(items)} 個；能對齊到不給 hotwords 版本的 {len(al)} 個，其中那邊有標點 {sum(x['nohot'] for x in al)}")
    print("詞間隔 × 不給 hotwords 有標點：")
    for lo, hi in ((0, 0.001), (0.001, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.6), (0.6, 99)):
        xs = [x for x in al if lo <= x["gap"] < hi]
        if xs:
            print(f"  [{lo}, {hi}) 秒：{sum(x['nohot'] for x in xs)}/{len(xs)}")
    rules = {
        "現行：全部換逗號": lambda x: True,
        "全部刪掉": lambda x: False,
        "A：密集段刪、其他換逗號": lambda x: not x["dense"],
        "B：只有語助詞後換逗號": lambda x: x["particle"],
        "C：間隔 ≥0.1 秒換逗號": lambda x: x["gap"] >= 0.1,
        "C：間隔 ≥0.2 秒換逗號": lambda x: x["gap"] >= 0.2,
        "C：間隔 ≥0.3 秒換逗號": lambda x: x["gap"] >= 0.3,
    }
    print("\n做法 | 目標＝不給 hotwords 有標點：保留/目標 誤加/非目標 | 目標＝間隔 ≥0.3 秒：保留/目標 誤加/非目標")
    for name, f in rules.items():
        p1 = [x for x in al if x["nohot"]]
        n1 = [x for x in al if not x["nohot"]]
        p2 = [x for x in items if x["gap"] >= 0.3]
        n2 = [x for x in items if x["gap"] < 0.3]
        print(f"{name} | {sum(map(f, p1))}/{len(p1)} {sum(map(f, n1))}/{len(n1)} | "
              f"{sum(map(f, p2))}/{len(p2)} {sum(map(f, n2))}/{len(n2)}")


# --- 2026-10-23: dense segments only (TODO 階段 3 第 17 項 (b)) ------------------------------
# Interjections that stand alone as a token, and characters that end a clause when a token ends
# with them. A space after either kind is kept as a comma; other spaces in a dense segment go.
FILLER_TOKENS = {"呃", "嗯", "嗯嗯", "欸", "誒", "唉", "啊", "哦", "喔", "噢", "對", "對啊", "對阿", "對呀",
                 "好", "好啊", "那"}
CLAUSE_END = set("嘛吧啦呢耶喔啊呀了")
# Conjunctions that start a new clause; variant C puts a comma before them when the clause so far
# has at least CONJ_MIN_RUN Han characters.
CONJUNCTIONS = ("因為", "但是", "可是", "所以", "然後", "如果", "並且", "而且", "或者", "就是", "不過")
CONJ_MIN_RUN = 3
HOTWORDS_BEFORE_ASR_CONFIG = "詞表 待辦 清單 聲學 標點 主分支 逗號"  # config.yaml since 2026-06-25 (f327cde)


def _joiners(tokens: list[str], variant: str) -> list[str]:
    """What goes between tokens[i] and tokens[i+1]: '，' or ''."""
    out, run = [], 0
    for i, tok in enumerate(tokens[:-1]):
        run += len(re.findall(HAN, tok))
        nxt = tokens[i + 1]
        if variant == "now":
            comma = True
        elif variant == "A":
            comma = False
        else:
            comma = tok in FILLER_TOKENS or (len(tok) >= 2 and tok[-1] in CLAUSE_END)
            if variant == "C" and not comma and nxt.startswith(CONJUNCTIONS) and run >= CONJ_MIN_RUN:
                comma = True
        out.append("，" if comma else "")
        if comma:
            run = 0
    return out


def apply_variant(raw: str, variant: str) -> str:
    """Apply a variant to the CJK spaces of a raw FW output, then the tray's punctuation normalizer."""
    from asr_input.processing.punct_norm import PunctuationNormalizer

    tokens = CJK_SPACE.split(raw)
    joined = tokens[0] + "".join(j + t for j, t in zip(_joiners(tokens, variant), tokens[1:]))
    return PunctuationNormalizer().process(joined)


def _hallucinated(con, key: str, raw: str) -> str | None:
    """Why a segment is a hallucination rather than a punctuation question, or None."""
    from asr_input.eval.signals import detect_phrase_repeat

    job, idx = key.split(":")
    t, meta = con.execute(
        "SELECT s.transcribe_sec, j.metadata_json FROM segments s JOIN jobs j ON j.id = s.job_id "
        "WHERE s.job_id = ? AND s.segment_index = ?", (job, int(idx))).fetchone()
    hw = (json.loads(meta or "{}").get("asr_config") or {}).get("hotwords") or HOTWORDS_BEFORE_ASR_CONFIG
    han = "".join(re.findall(HAN, raw))
    rest = han
    for term in sorted({x for x in hw.split() if len(x) >= 2}, key=len, reverse=True):
        rest = rest.replace(term, "")
    if han and 1 - len(rest) / len(han) >= 0.5:
        return "hotword-echo"
    if detect_phrase_repeat(raw) or re.search(r"(.)\1{4,}", raw):
        return "repeat"
    if t is not None and t > 1.5:
        return "slow"
    return None


def dense(write_pairs: bool) -> None:
    """Dense segments: how many are hallucinations, and variants now/A/B/C against the nohot target.

    The nohot target (spaces where the rerun without hotwords has punctuation) is computed on the
    rerun's own text, like `analyze`; the judging pairs use the logged raw text."""
    import difflib
    import random

    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    segs = [s for s in json.loads((OUT / "segments.json").read_text(encoding="utf-8")) if s["kind"] == "dense"]
    reruns: dict[str, dict] = {}
    for line in (OUT / "rerun.jsonl").read_text(encoding="utf-8").splitlines():
        if line:
            r = json.loads(line)
            reruns.setdefault(r["key"], {})[r["cfg"]] = r["text"]
    why = Counter()
    keep = []
    for s in segs:
        w = _hallucinated(con, s["key"], s["raw"])
        why[w or "punctuation"] += 1
        if not w:
            keep.append(s)
    print(f"密集段 {len(segs)}：" + "、".join(f"{k} {v}" for k, v in why.most_common()))
    variants = ("now", "A", "B", "C")
    score = {v: [0, 0, 0, 0] for v in variants}  # kept/target, added/non-target
    for s in keep:
        v = reruns.get(s["key"], {})
        if "hot" not in v or "nohot" not in v:
            continue
        hot, nohot = v["hot"], v["nohot"]
        ha, na = "".join(re.findall(HAN, hot)), "".join(re.findall(HAN, nohot))
        pos = {}
        for a, b, size in difflib.SequenceMatcher(None, ha, na, autojunk=False).get_matching_blocks():
            for i in range(size + 1):
                pos[a + i] = b + i
        np_ = _punct_after(nohot)
        tokens = CJK_SPACE.split(hot)
        for var in variants:
            for (i, _, _), j in zip(_boundaries(hot), _joiners(tokens, var)):
                aligned = all(k in pos for k in (i - 1, i, i + 1)) and pos[i] - pos[i - 1] == 1 \
                    and pos[i + 1] - pos[i] == 1
                if not aligned:
                    continue
                target = pos[i] in np_
                score[var][0 if target else 2] += j == "，"
                score[var][1 if target else 3] += 1
    print("做法 | 不給 hotwords 有標點的位置：保留/目標 | 沒標點的位置：誤加/非目標")
    for var, (k, nt, f, nn) in score.items():
        print(f"{var} | {k}/{nt} | {f}/{nn}")
    if not write_pairs:
        return
    rng = random.Random(20261023)
    labels = "甲乙丙丁"
    items, key = [], {}
    for n, s in enumerate(keep):
        texts: dict[str, list[str]] = {}
        for var in variants:
            texts.setdefault(apply_variant(s["raw"], var), []).append(var)
        options = list(texts.items())
        rng.shuffle(options)
        iid = f"d{n:03d}"
        items.append({"id": iid, **{labels[i]: t for i, (t, _) in enumerate(options)}})
        key[iid] = {"key": s["key"], **{labels[i]: vs for i, (_, vs) in enumerate(options)}}
    (OUT / "dense_pairs.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "dense_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"寫出 {len(items)} 題到 {OUT / 'dense_pairs.json'}")


def dense_score(files: list[str]) -> None:
    """Tally judge outputs: how often each variant is among the judge's best picks."""
    key = json.loads((OUT / "dense_key.json").read_text(encoding="utf-8"))
    picks = [{x["id"]: x["best"] for x in json.loads((OUT / f).read_text(encoding="utf-8"))} for f in files]
    for name, pk in zip(files, picks):
        c = Counter(v for iid, best in pk.items() for lab in best for v in key[iid][lab])
        print(name, f"{len(pk)} 題；在最自然之列：", dict(c))
    if len(picks) == 2:
        both = Counter()
        n = 0
        for iid in key:
            a, b = picks[0].get(iid), picks[1].get(iid)
            if a is None or b is None:
                continue
            n += 1
            va = {v for lab in a for v in key[iid][lab]}
            vb = {v for lab in b for v in key[iid][lab]}
            both.update(va & vb)
        print(f"兩個都選進最自然之列（{n} 題）：", dict(both))


def echo() -> None:
    """(c): the old prompt-echo rule (>= 2 distinct terms) against the current one, on every segment.

    Jobs logged before 2026-08-12 have no asr_config; they get HOTWORDS_BEFORE_ASR_CONFIG, the
    config.yaml value at the time (assumes nobody overrode it locally). Prints dates and numbers
    only; texts go to data/logs/review/comma/echo.json."""
    from asr_input.eval.signals import Segment, _prompt_echo, _prompt_terms

    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    jobs = {}
    for jid, created, meta in con.execute("SELECT id, created_at, metadata_json FROM jobs"):
        cfg = json.loads(meta or "{}").get("asr_config") or {}
        hw = cfg.get("hotwords")
        if hw is None:
            hw = HOTWORDS_BEFORE_ASR_CONFIG if (created or "") >= "2026-06-17" else ""
        jobs[jid] = (created or "", hw, cfg.get("initial_prompt") or "")
    rows, n = [], 0
    q = ("SELECT job_id, segment_index, raw_text, processed_text, audio_sec, transcribe_sec FROM segments")
    for jid, idx, raw, proc, asec, tsec in con.execute(q):
        created, hw, ip = jobs[jid]
        seg = Segment(audio_sec=asec, transcribe_sec=tsec, raw_text=raw or "", processed_text=proc or "",
                      hotwords=hw, initial_prompt=ip)
        if not seg.text.strip():
            continue
        n += 1
        old = len([t for t in _prompt_terms(seg) if t in seg.text]) >= 2
        new = _prompt_echo(seg)
        if old or new:
            rows.append({"key": f"{jid}:{idx}", "date": created[:10], "audio_sec": asec, "transcribe_sec": tsec,
                         "old": old, "new": new.detail if new else None,
                         "in_output": bool((proc or "").strip()), "text": seg.text})
    print(f"有文字的段 {n}；舊規則報 {sum(r['old'] for r in rows)}、新規則報 {sum(bool(r['new']) for r in rows)}、"
          f"兩者都報 {sum(r['old'] and bool(r['new']) for r in rows)}")
    for r in sorted(rows, key=lambda r: r["date"]):
        print(r["date"], f"音訊 {r['audio_sec']:.2f}s 轉錄 {r['transcribe_sec']}s", "舊" if r["old"] else "  ",
              "新" if r["new"] else "  ", "進了輸出" if r["in_output"] else "已捨棄", r["new"] or "")
    (OUT / "echo.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


ECHO_JUDGE = "local/qwen3-omni-30b-a3b-q4-nothink"


def echo_verify(deadline: float) -> None:
    """(c) follow-up: for the segments the current prompt-echo rule flags, does the rerun without
    hotwords (cfg "nohot" in rerun.jsonl) match what was said? Needs llama-server with Qwen3-Omni
    on 127.0.0.1:8080 (no key, nothing leaves the machine). Per segment: blind dictation (M1),
    "is anyone speaking" (M4), and the M2 verdict on the nohot text and on the logged echo text
    (control: the echo should come out as not said). Prints verdicts only; texts go to
    data/logs/review/comma/echo_verify.json."""
    sys.path.insert(0, str(ROOT / "experiments"))
    import audio_judge_run as R
    from audio_judge import clip_for

    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    segs = [r for r in json.loads((OUT / "echo.json").read_text(encoding="utf-8")) if r["new"]]
    nohot = {r["key"]: r["text"] for r in map(json.loads, (OUT / "rerun.jsonl").open(encoding="utf-8"))
             if r["cfg"] == "nohot"}
    jobs, wavs = [], {}
    for s in segs:
        wav = wavs[s["key"]] = clip_for(con, s["key"])[0]
        if wav is None:
            print(s["key"], "沒有音訊")
            continue
        jobs += [(ECHO_JUDGE, "m1", s["key"], wav, None),
                 (ECHO_JUDGE, "m4s", s["key"], wav, None, R.M4_SPEECH),
                 (ECHO_JUDGE, "m2", s["key"], wav, nohot[s["key"]]),
                 (ECHO_JUDGE, "m2", s["key"], wav, s["text"])]
    R.run([ECHO_JUDGE], jobs, workers=1, deadline=deadline, per_call=300)
    done = {(r["mode"], r["clip"], r.get("text")): r for r in R.load_runs().values() if r.get("model") == ECHO_JUDGE}

    def parsed(mode, key, text=None):
        return (done.get((mode, key, text)) or {}).get("parsed") or {}

    out = []
    print("日期        轉錄秒  有說話  nohot 判定      回吐文字判定")
    for s in sorted(segs, key=lambda s: s["date"]):
        k = s["key"]
        row = {"key": k, "date": s["date"], "echo": s["text"], "nohot": nohot[k],
               "heard": parsed("m1", k).get("heard"), "speech": parsed("m4s", k).get("answer"),
               "nohot_verdict": parsed("m2", k, nohot[k]).get("verdict"),
               "echo_verdict": parsed("m2", k, s["text"]).get("verdict")}
        out.append(row)
        print(f"{s['date']}  {s['transcribe_sec']:5.2f}  {row['speech']!s:<6} {row['nohot_verdict']!s:<14} "
              f"{row['echo_verdict']!s}")
    print("nohot 判定:", dict(Counter(r["nohot_verdict"] for r in out)),
          " 回吐文字判定:", dict(Counter(r["echo_verdict"] for r in out)))
    (OUT / "echo_verify.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("classify")
    sub.add_parser("analyze")
    sub.add_parser("echo")
    ev = sub.add_parser("echo-verify")
    ev.add_argument("--deadline", type=float, default=3600)
    d = sub.add_parser("dense")
    d.add_argument("--write-pairs", action="store_true")
    ds = sub.add_parser("dense-score")
    ds.add_argument("files", nargs="+")
    r = sub.add_parser("rerun")
    r.add_argument("--limit", type=int)
    r.add_argument("--cfgs", nargs="+", default=["hot", "nohot", "hot_nowt"])
    a = ap.parse_args()
    if a.cmd == "classify":
        classify()
    elif a.cmd == "analyze":
        analyze()
    elif a.cmd == "echo":
        echo()
    elif a.cmd == "echo-verify":
        echo_verify(a.deadline)
    elif a.cmd == "dense":
        dense(a.write_pairs)
    elif a.cmd == "dense-score":
        dense_score(a.files)
    else:
        rerun(a.limit, a.cfgs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
