"""Run the audio judge on the control items and score it (2026-10-22 nightly, plan items A2/A3).

Every answer is appended to data/logs/review/audio_judge/runs.jsonl (gitignored, has transcripts)
and reused: a (model, mode, clip, text) that already has an answer without an error is not sent
again. M1 (blind dictation) does not depend on the text being judged, so one M1 answer per model
and segment serves A, B, C and E.

Models without a zero-retention endpoint only get segments in the cleared list
(controls/pii_ok.json, written from the PII subagents' output); `ask` is called with zdr=False
only for those.

    uv run python experiments/audio_judge_run.py run --models ... --split dev --modes m1 m2
    uv run python experiments/audio_judge_run.py score --split dev
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import sqlite3
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
from audio_judge import DB, OUT, api_key, ask, clip_for  # noqa: E402
from audio_judge_controls import HAN, OUT as CONTROLS, caught  # noqa: E402
from source_styles import light  # noqa: E402

from asr_input.eval.harmless import is_filler  # noqa: E402

RUNS = OUT / "runs.jsonl"
NO_ZDR = {"qwen/qwen3.8-omni-flash", "openai/gpt-audio-mini", "thinkingmachines/inkling-small"}
_lock = threading.Lock()


def _id(model: str, mode: str, clip: str, text: str | None) -> str:
    return hashlib.sha1(f"{model}|{mode}|{clip}|{text}".encode()).hexdigest()[:16]


def load_runs() -> dict[str, dict]:
    out = {}
    if RUNS.exists():
        for line in RUNS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if "error" not in r or r["id"] not in out:
                    out[r["id"]] = r
    return out


def cleared() -> set[str]:
    """Keys a PII subagent cleared: the control pool, the real segments of plan B, the samples of C, E7 and E5."""
    out = set()
    review = ROOT / "data" / "logs" / "review"
    for p in (CONTROLS / "pii_ok.json", OUT / "real" / "pii_ok.json", review / "tier_metric" / "pii_ok.json",
              review / "tier_validate" / "pii_ok.json", review / "text_judge_miss" / "pii_ok.json",
              review / "daily_judge" / "pii_ok.json"):
        if p.exists():
            out |= set(json.loads(p.read_text(encoding="utf-8")))
    return out


def run(models: list[str], jobs: list[tuple[str, str, str, Path, str | None]], workers: int,
        deadline: float, per_call: float = 60.0) -> None:
    """jobs: (model, mode, clip id, wav, text[, prompt]). Skips jobs that already have a good answer.
    The clip id's part before "#" is the segment key checked against the cleared list."""
    done = load_runs()
    ok = cleared()
    todo = []
    for model, mode, clip, wav, text, *rest in jobs:
        jid = _id(model, mode, clip, text)
        if jid in done and "error" not in done[jid]:
            continue
        if model in NO_ZDR and clip.split("#")[0] not in ok and not clip.startswith("S-"):
            continue
        todo.append((jid, model, mode, clip, wav, text, rest[0] if rest else None))
    print(f"要送 {len(todo)} 次（快取已有 {len(jobs) - len(todo)}）", flush=True)
    if not todo:
        return
    key = "" if all(m.startswith("local/") for _, m, *_ in todo) else api_key()
    pool = ThreadPoolExecutor(workers)
    futs = {pool.submit(ask, m, wav, text, key, per_call, m not in NO_ZDR, prompt): (jid, m, mode, clip, text)
            for jid, m, mode, clip, wav, text, prompt in todo}
    total, errors, finished = 0.0, 0, set()

    def write(j, r):
        jid, m, mode, clip, text = j
        with _lock, RUNS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"id": jid, "model": m, "mode": mode, "clip": clip, "text": text, **r},
                               ensure_ascii=False) + "\n")

    try:
        for fut in as_completed(futs, timeout=deadline):
            r = fut.result()
            write(futs[fut], r)
            finished.add(fut)
            total += r.get("cost") or 0
            errors += "error" in r
    except TimeoutError:
        for fut, j in futs.items():
            if fut not in finished:
                write(j, {"error": f"timeout {deadline:.0f}s"})
                errors += 1
    print(f"{len(todo)} 次，錯誤 {errors}，本次 US${total:.5f}，累計 runs US${spent():.4f}", flush=True)
    pool.shutdown(wait=False, cancel_futures=True)


def spent() -> float:
    total = 0.0
    for name in ("smoke.jsonl", "trial.jsonl", "runs.jsonl"):
        p = OUT / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    total += json.loads(line).get("cost") or 0
    return total


def control_jobs(models: list[str], split: str, modes: list[str]) -> list:
    data = json.loads((CONTROLS / "items.json").read_text(encoding="utf-8"))
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    items = [it for it in data["items"] if it["split"] == split]
    wavs = {it["key"]: clip_for(con, it["key"])[0] for it in items}
    jobs = []
    for m in models:
        if "m2" in modes:
            jobs += [(m, "m2", it["key"], wavs[it["key"]], it["text"]) for it in items]
        if "m1" in modes and m != "google/gemini-3.8-flash":
            jobs += [(m, "m1", k, wavs[k], None) for k in dict.fromkeys(it["key"] for it in items)]
    return [j for j in jobs if j[3] is not None]


# ---- M3, M4, M5 (plan A2: experimental M3/M5 on 6 dev items; M4 speech/silence and 「呃」) ----

M3_PROMPT = """你會聽到一段中文（台灣口音，可能夾英文）的錄音，以及幾家語音辨識寫出的文字（順序隨機，各家都可能有錯）。
請仔細聽錄音，寫出實際說的內容：以這幾份文字為底，只改聽錯的地方，不潤飾、不補沒說的字。

{texts}

只輸出一個 JSON 物件，不要其他文字：
{{"fixed": "改好的文字", "confidence": 0 到 1 的數字}}"""

M4_SPEECH = """這段錄音裡有沒有人在說話？只有雜音、呼吸、清喉嚨、敲鍵盤不算說話；有語助詞（呃、嗯）或任何字詞就算有。

只輸出一個 JSON 物件，不要其他文字：
{"answer": "有 或 沒有", "confidence": 0 到 1 的數字}"""

M4_UH = """這段中文錄音裡有沒有明確的「呃」（猶豫時發出的「ㄜˋ」聲）？只有明確的「呃」算有；
感嘆詞「欸」、「嗯」、單純停頓或拉長前一個字的尾音都不算。

只輸出一個 JSON 物件，不要其他文字：
{"answer": "有 或 沒有", "confidence": 0 到 1 的數字}"""

M5_PROMPT = """你會聽到一段中文（台灣口音，可能夾英文）的錄音，以及語音辨識寫出的文字。
請仔細聽錄音，列出文字裡可能聽錯的字詞（同音字、近音字、多出或漏掉的字），照文字裡的寫法抄出來；都對就給空陣列。

辨識文字：「{text}」

只輸出一個 JSON 物件，不要其他文字：
{{"suspect": ["可能聽錯的字詞"], "confidence": 0 到 1 的數字}}"""

UH = ROOT / "data" / "logs" / "review" / "particles" / "listen"
UH_WAV = OUT / "uh"


def _items() -> dict:
    return json.loads((CONTROLS / "items.json").read_text(encoding="utf-8"))


def _con() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)


def m3_jobs(model: str) -> list:
    con = _con()
    jobs = []
    for it in _items()["m3"]:
        texts = "\n".join(f"文字{'一二三'[i]}：「{t}」" for i, t in enumerate(it["texts"]))
        jobs.append((model, "m3", it["key"] + "#m3", clip_for(con, it["key"])[0], texts,
                     M3_PROMPT.format(texts=texts)))
    return [j for j in jobs if j[3] is not None]


def m5_jobs(model: str, split: str = "dev", classes=("N", "P1", "P2")) -> list:
    con = _con()
    items = [it for it in _items()["items"] if it["split"] == split and it["cls"] in classes]
    jobs = [(model, "m5", it["key"], clip_for(con, it["key"])[0], it["text"], M5_PROMPT.format(text=it["text"]))
            for it in items]
    return [j for j in jobs if j[3] is not None]


def speech_jobs(model: str, split: str) -> list:
    """Silence clips (VAD gaps, answer 沒有) and as many N items' clips (answer 有)."""
    data, con = _items(), _con()
    sil = [s for s in data["silence"] if s["split"] == split]
    pos = [it for it in data["items"] if it["split"] == split and it["cls"] == "N"][:len(sil)]
    jobs = [(model, "m4s", s["id"], ROOT / s["wav"], "silence", M4_SPEECH) for s in sil]
    jobs += [(model, "m4s", it["key"] + "#speech", clip_for(con, it["key"])[0], "speech", M4_SPEECH) for it in pos]
    return [j for j in jobs if j[3] is not None]


def uh_jobs(model: str) -> list:
    import soundfile as sf

    labels = json.loads((UH / "human_labels_2026-10-22.json").read_text(encoding="utf-8"))
    UH_WAV.mkdir(parents=True, exist_ok=True)
    jobs = []
    for it in labels["items"]:
        wav = UH_WAV / f"{it['id']}.wav"
        if not wav.exists():
            audio, sr = sf.read(UH / it["clip"], dtype="float32")
            sf.write(wav, audio, sr, subtype="PCM_16")
        jobs.append((model, "m4u", f"{it['key']}#uh{it['id']}", wav, "uh", M4_UH))
    return jobs


def overlaps(frags, item: dict) -> bool:
    """Any fragment found in the item's text overlaps the change span (one character slack)."""
    la = light(item["text"])
    lo = max(0, len(light(item["text"][:item["span"][0]])) - 1)
    hi = len(light(item["text"][:item["span"][1]])) + 1
    for frag in frags or []:
        f = light(str(frag))
        start = la.find(f) if f else -1
        while start != -1:
            if start < hi and start + len(f) > lo:
                return True
            start = la.find(f, start + 1)
    return False


def _ans(r: dict | None) -> str:
    return str(((r or {}).get("parsed") or {}).get("answer") or "")


def score_extra(models: list[str]) -> None:
    data = _items()
    runs = load_runs()
    labels = json.loads((UH / "human_labels_2026-10-22.json").read_text(encoding="utf-8"))["items"]
    for m in models:
        rs = [r for r in runs.values() if r["model"] == m]
        by = {(r["mode"], r["clip"]): r for r in rs}
        m3 = [(it, by.get(("m3", it["key"] + "#m3"))) for it in data["m3"]]
        got = [(it, (r.get("parsed") or {}).get("fixed")) for it, r in m3 if r]
        if got:
            fixed = sum(f is not None and light(f) == light(it["orig"]) for it, f in got)
            dist = [round(1 - difflib.SequenceMatcher(None, light(it["orig"]), light(f), autojunk=False).ratio(), 3)
                    for it, f in got if f is not None]
            print(f"{m} M3：改回原文 {fixed}/{len(m3)}；跟原文的差異比例 {dist}")
        m5 = [(it, by.get(("m5", it["key"]))) for it in data["items"]
              if it["split"] == "dev" and it["cls"] in ("N", "P1", "P2")]
        if any(r for _, r in m5):
            c = defaultdict(lambda: [0, 0])
            for it, r in m5:
                sus = ((r or {}).get("parsed") or {}).get("suspect")
                c[it["cls"]][1] += 1
                c[it["cls"]][0] += bool(sus) if it["cls"] == "N" else overlaps(sus, it)
            print(f"{m} M5：N 有列可疑 {c['N'][0]}/{c['N'][1]}；P1 位置對 {c['P1'][0]}/{c['P1'][1]}；"
                  f"P2 位置對 {c['P2'][0]}/{c['P2'][1]}")
        sp = [r for r in rs if r["mode"] == "m4s"]
        if sp:
            sil = [r for r in sp if r["text"] == "silence"]
            spk = [r for r in sp if r["text"] == "speech"]
            print(f"{m} M4 有沒有說話：靜音判沒有 {sum(_ans(r).startswith('沒') for r in sil)}/{len(sil)}；"
                  f"說話判有 {sum(_ans(r) == '有' for r in spk)}/{len(spk)}；失敗 {sum(not _ans(r) for r in sp)}")
        uh = {r["clip"].split("#uh")[1]: r for r in rs if r["mode"] == "m4u"}
        if uh:
            agree, diff = 0, []
            for it in labels:
                a = _ans(uh.get(it["id"]))
                if not a:
                    diff.append(f"{it['id']}失敗")
                elif (a == "有") == (it["heard"] == "有"):
                    agree += 1
                else:
                    diff.append(f"{it['id']}({it['kind']},H{it['heard']},M{a})")
            print(f"{m} M4「呃」：跟 Harrison 一致 {agree}/{len(labels)}；不一致 {diff}")


# ---- scoring -------------------------------------------------------------------------------

def m1_flags(heard: str, text: str) -> bool:
    """M1 used as a judge on a negative item: a false alarm is a difference of >= 2 consecutive
    Han characters that are not fillers (light fold on both sides)."""
    a, b = light(text), light(heard)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        x, y = a[i1:i2], b[j1:j2]
        if op != "equal" and max(len(HAN.findall(x)), len(HAN.findall(y))) >= 2 \
                and not (is_filler(x) and is_filler(y)):
            return True
    return False


def m2_located(parsed: dict, item: dict) -> bool:
    """Verdict is not 相符 and a not_said fragment overlaps the change (one character slack).
    A deletion leaves nothing to point at, so P4 counts on the verdict alone."""
    if parsed.get("verdict") in (None, "相符"):
        return False
    if item["cls"] in ("P4", "P5"):
        return True
    la = light(item["text"])
    lo = max(0, len(light(item["text"][:item["span"][0]])) - 1)
    hi = len(light(item["text"][:item["span"][1]])) + 1
    for frag in parsed.get("not_said") or []:
        f = light(str(frag))
        if not f:
            continue
        start = la.find(f)
        while start != -1:
            if start < hi and start + len(f) > lo:
                return True
            start = la.find(f, start + 1)
    return False


def score(split: str, models: list[str] | None, pair: str | None = None) -> None:
    data = json.loads((CONTROLS / "items.json").read_text(encoding="utf-8"))
    items = [it for it in data["items"] if it["split"] == split]
    runs = load_runs()
    found = defaultdict(dict)
    for r in runs.values():
        found[r["model"]][(r["mode"], r["clip"], r["text"])] = r
    names = models or sorted(found)
    print("模型 | N 誤報 M2 | N 誤報 M1 | 失敗或空回 | " + " | ".join(
        f"{c} M1/M2判/M2位/主見/任一" for c in ("P1", "P2", "P3", "P4", "P5")) + " | 任一合計 | US$")
    for m in names:
        f = found.get(m, {})
        fa2 = fa1 = bad = n_calls = 0
        per = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
        cost = sum((r.get("cost") or 0) for r in f.values())
        for it in items:
            r2 = f.get(("m2", it["key"], it["text"]))
            r1 = f.get(("m1", it["key"], None))
            p2 = (r2 or {}).get("parsed") or {}
            p1 = (r1 or {}).get("parsed") or {}
            for r, p in ((r2, p2), (r1, p1)):
                if r is not None:
                    n_calls += 1
                    bad += "error" in r or not p
            h1 = p1.get("heard") if r1 and p1 else None
            h2 = p2.get("heard") if p2 else None
            if it["cls"] == "N":
                fa2 += bool(p2) and p2.get("verdict") != "相符"
                fa1 += h1 is not None and m1_flags(h1, it["text"])
                continue
            s = per[it["cls"]]
            c1 = bool(h1) and caught(h1, it)
            c2v = bool(p2) and p2.get("verdict") not in (None, "相符")
            c2l = bool(p2) and m2_located(p2, it)
            c2h = bool(h2) and caught(h2, it)
            s[0] += c1
            s[1] += c2v
            s[2] += c2l
            s[3] += c2h
            s[4] += c1 or c2l
            s[5] += 1
        n_neg = sum(it["cls"] == "N" for it in items)
        cells = " | ".join(f"{s[0]}/{s[1]}/{s[2]}/{s[3]}/{s[4]} of {s[5]}" for _, s in sorted(per.items()))
        any_total = sum(s[4] for s in per.values())
        print(f"{m} | {fa2}/{n_neg} | {fa1}/{n_neg} | {bad}/{n_calls} | {cells} | {any_total} | {cost:.4f}")
    gates(items, found, names, pair)


def stability_items() -> list[dict]:
    """Plan A3 stability: 30 test items, 5 per class (seed 20261022)."""
    import random
    items = [it for it in _items()["items"] if it["split"] == "test"]
    rng = random.Random(20261022)
    out = []
    for c in ("N", "P1", "P2", "P3", "P4", "P5"):
        xs = [it for it in items if it["cls"] == c]
        out += rng.sample(xs, 5)
    return out


def stability(models: list[str], workers: int, deadline: float, score_only: bool) -> None:
    items = stability_items()
    if not score_only:
        con = _con()
        jobs = [(m, "m2", it["key"] + "#rerun", clip_for(con, it["key"])[0], it["text"])
                for m in models for it in items]
        run(models, [j for j in jobs if j[3] is not None], workers, deadline)
    runs = load_runs()
    found = defaultdict(dict)
    for r in runs.values():
        found[r["model"]][(r["mode"], r["clip"], r["text"])] = r
    for m in models:
        f = found[m]
        same_v = same_h = n = 0
        for it in items:
            a = f.get(("m2", it["key"], it["text"]))
            b = f.get(("m2", it["key"] + "#rerun", it["text"]))
            pa, pb = (a or {}).get("parsed") or {}, (b or {}).get("parsed") or {}
            if not pa or not pb:
                continue
            n += 1
            same_v += pa.get("verdict") == pb.get("verdict")
            fb = {("m2", it["key"], it["text"]): b}
            same_h += _flags(f, it)["主見"] == _flags(fb, it)["主見"]
        print(f"{m} 重跑 {n}/{len(items)} 題：判決一樣 {same_v}/{n}；主見抓到與否一樣 {same_h}/{n}")


GATES = {"N": 0.05, "P2": 0.90, "P3": 0.95, "P4": 0.90, "P5": 0.95}  # N: false alarms at most


def _flags(f: dict, it: dict) -> dict[str, bool]:
    """Per mode, did this model flag the item (on N: a false alarm; on P: caught)."""
    r2 = f.get(("m2", it["key"], it["text"]))
    r1 = f.get(("m1", it["key"], None))
    p2 = (r2 or {}).get("parsed") or {}
    p1 = (r1 or {}).get("parsed") or {}
    h1 = p1.get("heard") if r1 and p1 else None
    h2 = p2.get("heard") if p2 else None
    if it["cls"] == "N":
        v = bool(p2) and p2.get("verdict") != "相符"
        return {"M1": h1 is not None and m1_flags(h1, it["text"]), "M2位": v, "M2判": v,
                "主見": h2 is not None and m1_flags(h2, it["text"])}
    return {"M1": bool(h1) and caught(h1, it), "M2位": bool(p2) and m2_located(p2, it),
            "M2判": bool(p2) and p2.get("verdict") not in (None, "相符"),
            "主見": bool(h2) and caught(h2, it)}


def gates(items: list[dict], found: dict, names: list[str], pair: str | None = None) -> None:
    """Pre-registered gates per model＋mode, and the two combination rules (plan A3).
    With pair: also "pair 主見 and X 主見 both flag" for every other model X (val split, 2026-10-23)."""
    rows = {}
    for m in names:
        fl = [(it, _flags(found.get(m, {}), it)) for it in items]
        for mode in ("M1", "M2位", "M2判", "主見"):
            rows[f"{m} {mode}"] = [(it, x[mode]) for it, x in fl]
    per_model = {m: [(it, _flags(found.get(m, {}), it)) for it in items] for m in names}
    any_rule = [(it, any(per_model[m][k][1]["M1"] or per_model[m][k][1]["M2位"] for m in names))
                for k, (it, _) in enumerate(per_model[names[0]])]
    both_rule = [(it, all(per_model[m][k][1]["M1"] or per_model[m][k][1]["M2位"] for m in names))
                 for k, (it, _) in enumerate(per_model[names[0]])]
    rows["組合：任一抓到（M1 或 M2位）"] = any_rule
    rows["組合：兩家都抓到"] = both_rule
    if pair:
        for m in names:
            if m != pair:
                rows[f"{pair} 主見＋{m} 主見 都報"] = [
                    (it, a["主見"] and b["主見"]) for (it, a), (_, b) in zip(per_model[pair], per_model[m])]
    print("\n門檻（N 是誤報率，其他是抓到率）")
    print("模型＋用法 | " + " | ".join(("N", "P1", "P2", "P3", "P4", "P5")) + " | 過門檻")
    for name, xs in rows.items():
        cells, ok = [], True
        for c in ("N", "P1", "P2", "P3", "P4", "P5"):
            ys = [v for it, v in xs if it["cls"] == c]
            if not ys:
                cells.append("—")
                continue
            rate = sum(ys) / len(ys)
            if c == "N":
                ok &= rate <= GATES["N"]
            elif c in GATES:
                ok &= rate >= GATES[c]
            cells.append(f"{sum(ys)}/{len(ys)}")
        print(f"{name} | " + " | ".join(cells) + f" | {'過' if ok else '沒過'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--models", nargs="+", required=True)
    r.add_argument("--split", default="dev")
    r.add_argument("--modes", nargs="+", default=["m1", "m2"])
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--deadline", type=float, default=1200.0)
    # Gemma 4 12B on llama-server only partly fits in 8 GB VRAM: about 18 tok/s with ~900 thinking tokens, so a call
    # can pass 60 s (2026-10-23)
    r.add_argument("--per-call", type=float, default=60.0, help="每次呼叫的逾時秒數")
    s = sub.add_parser("score")
    s.add_argument("--split", default="dev")
    s.add_argument("--models", nargs="*")
    s.add_argument("--pair", help="加算「這個模型的主見＋另一個模型的主見都報」")
    x = sub.add_parser("extra", help="M3／M5（開發集）、M4 有沒有說話、M4「呃」")
    x.add_argument("--models", nargs="+", required=True)
    x.add_argument("--modes", nargs="+", default=["m3", "m5", "m4s", "m4u"])
    x.add_argument("--split", default="dev", help="m4s 用哪一份")
    x.add_argument("--workers", type=int, default=16)
    x.add_argument("--deadline", type=float, default=600.0)
    x.add_argument("--score-only", action="store_true")
    t = sub.add_parser("stability", help="測試集 30 題 M2 重跑一次")
    t.add_argument("--models", nargs="+", required=True)
    t.add_argument("--workers", type=int, default=16)
    t.add_argument("--deadline", type=float, default=600.0)
    t.add_argument("--score-only", action="store_true")
    a = ap.parse_args()
    if a.cmd == "stability":
        stability(a.models, a.workers, a.deadline, a.score_only)
        sys.stdout.flush()
        os._exit(0)
    if a.cmd == "run":
        run(a.models, control_jobs(a.models, a.split, a.modes), a.workers, a.deadline, a.per_call)
        sys.stdout.flush()
        os._exit(0)
    if a.cmd == "extra":
        if not a.score_only:
            build = {"m3": m3_jobs, "m5": m5_jobs, "m4s": lambda m: speech_jobs(m, a.split), "m4u": uh_jobs}
            run(a.models, [j for m in a.models for mode in a.modes for j in build[mode](m)], a.workers, a.deadline)
        score_extra(a.models)
        sys.stdout.flush()
        os._exit(0)
    score(a.split, a.models, a.pair)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
