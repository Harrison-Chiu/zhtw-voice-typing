"""Can an audio-capable LLM check a transcript against the recording? (2026-10-22)

Harrison asked whether a language model that takes audio (Gemini Flash / Flash-Lite and the like,
through OpenRouter) could replace most of his manual listening. This sends one clip plus the
faster-whisper text to the model and asks, in a fixed JSON shape, which parts of the text were not
said. Requests go through OpenRouter with zero data retention (`provider.zdr`), like
`asr/openrouter.py`; the key comes from the same place (env OPENROUTER_API_KEY or Windows Credential
Manager `asr-input/openrouter`).

Raw answers (they contain transcript text) go to data/logs/review/audio_judge/ (gitignored); the
printout is verdicts, counts and cost only.

    uv run python experiments/audio_judge.py smoke --models google/gemini-3.5-flash-lite ...
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
from build_audit_page import cut, seg_info  # noqa: E402

from asr_input.asr.openrouter import read_credential  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "audio_judge"
URL = "https://openrouter.ai/api/v1/chat/completions"
# Models named "local/..." go to a local OpenAI-compatible server instead (llama-server with an
# audio mmproj, H line item 7); nothing leaves the machine, so no key and no OpenRouter fields.
# The part after "local/" is only a label for runs.jsonl: llama-server answers with whatever it loaded.
# A label ending in "-nothink" turns the chat template's thinking off: Gemma 4 E4B thinks before
# answering on audio prompts (about 500 hidden tokens, 8 s instead of 1 s per call, 2026-10-22).
LOCAL_URL = os.environ.get("ASR_JUDGE_LOCAL_URL", "http://127.0.0.1:8080/v1/chat/completions")
VERDICTS = ("相符", "小差異", "多處不符", "大部分沒說", "沒有說話")

PROMPT = """你會聽到一段中文（台灣口音，可能夾英文）的錄音，以及語音辨識寫出的文字。
請仔細聽錄音，判斷這段文字跟實際說的內容是否一致。只根據聲音判斷，不要因為文字通順就認定有說。

辨識文字：「{text}」

只輸出一個 JSON 物件，不要其他文字：
{{"heard": "你聽到的內容（照實寫，聽不清楚的地方寫…）",
 "verdict": "相符｜小差異｜多處不符｜大部分沒說｜沒有說話 之一",
 "not_said": ["辨識文字裡實際沒說的片段，沒有就空陣列"],
 "confidence": 0 到 1 的數字}}

判準：相符＝內容一致，只差標點或語助詞；小差異＝少數字詞聽錯（同音、近音）；多處不符＝好幾處字詞不對但大致有說；
大部分沒說＝文字大多不是錄音裡的內容；沒有說話＝錄音裡沒有人說話（只有雜音、呼吸、語助詞）。"""


BLIND_PROMPT = """你會聽到一段中文（台灣口音，可能夾英文）的錄音。請照實聽寫你聽到的內容，用繁體中文，
聽不清楚的地方寫…；沒有人說話就寫空字串。不要補上沒說的字，也不要潤飾。

只輸出一個 JSON 物件，不要其他文字：
{"heard": "聽寫的文字", "confidence": 0 到 1 的數字}"""


def api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY") or read_credential("asr-input/openrouter", "api-key")
    if not key:
        raise SystemExit("找不到 OpenRouter key")
    return key


def ask(model: str, wav: Path, text: str | None, key: str, timeout: float = 90.0, zdr: bool = True,
        prompt: str | None = None) -> dict:
    """text=None asks for blind dictation (BLIND_PROMPT) instead of checking a given text; prompt,
    when given, is sent as is (the other modes in audio_judge_run.py).

    zdr=False is only for clips a reviewer has cleared of personal information (see trial)."""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt or (BLIND_PROMPT if text is None else PROMPT.format(text=text))},
            {"type": "input_audio", "input_audio": {
                "data": base64.b64encode(wav.read_bytes()).decode("ascii"), "format": "wav"}},
        ]}],
        "temperature": 0,
    }
    headers = {"Content-Type": "application/json"}
    if model.startswith("local/"):
        url = LOCAL_URL
        if model.endswith("-nothink"):
            body["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        url = URL
        body |= {"provider": {"zdr": zdr}, "usage": {"include": True}}
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = json.load(r)
    except urllib.error.HTTPError as exc:
        return {"error": f"{exc.code} {exc.read().decode('utf-8', 'replace')[:300]}"}
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"error": str(exc)}
    msg = (payload.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    m = re.search(r"\{.*\}", msg, re.DOTALL)
    try:
        parsed = json.loads(m.group()) if m else None
    except json.JSONDecodeError:
        parsed = None
    usage = payload.get("usage") or {}
    return {"raw": msg, "parsed": parsed, "cost": usage.get("cost"),
            "sec": round(time.perf_counter() - t0, 1)}


def clip_for(con: sqlite3.Connection, key: str) -> tuple[Path | None, str]:
    info = seg_info(con, key)
    if info is None:
        return None, ""
    rel = cut(info, key.replace(":", "_"))
    return (ROOT / "data" / "logs" / "review" / "audit" / rel if rel else None), info["text"]


def smoke(models: list[str], keys: list[str]) -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    key = api_key()
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0.0
    with (OUT / "smoke.jsonl").open("a", encoding="utf-8") as f:
        for k in keys:
            wav, text = clip_for(con, k)
            if wav is None:
                print(f"{k}: 沒有音訊")
                continue
            for model in models:
                r = ask(model, wav, text, key)
                f.write(json.dumps({"key": k, "model": model, **r}, ensure_ascii=False) + "\n")
                total += r.get("cost") or 0
                p = r.get("parsed") or {}
                print(f"{k[-12:]}  {model:<40} {p.get('verdict', r.get('error', '解析失敗'))!s:<10} "
                      f"信心 {p.get('confidence')}  沒說片段 {len(p.get('not_said') or [])}  "
                      f"US${r.get('cost') or 0:.5f}  {r.get('sec')} 秒")
    print(f"合計 US${total:.5f}")


def trial(models: list[str], items_path: Path, workers: int = 8, deadline: float = 120.0,
          pii_ok: Path | None = None) -> None:
    """Items with a known answer: each is checked against its (possibly altered) text, and each
    distinct segment is also dictated blind. Items JSON: [{id, key, text, truth}] (has transcript
    text, so it lives under data/logs/review/)."""
    import os
    from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed

    items = json.loads(items_path.read_text(encoding="utf-8"))
    # Without zero data retention the provider may keep the audio. Harrison allowed that on
    # 2026-10-22 only for segments a subagent has read and cleared of personal information
    # (scripts/prompts/pii-filter.md); pii_ok is that list of cleared keys.
    zdr = pii_ok is None
    if not zdr:
        cleared = set(json.loads(pii_ok.read_text(encoding="utf-8")))
        dropped = [it["key"] for it in items if it["key"] not in cleared]
        items = [it for it in items if it["key"] in cleared]
        print(f"未過個資檢查、不送：{len(dropped)} 項", flush=True)
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    clips = {it["key"]: clip_for(con, it["key"])[0] for it in items}
    jobs = [(m, it["id"], it["key"], it["text"]) for m in models for it in items]
    jobs += [(m, "盲聽", k, None) for m in models for k in dict.fromkeys(it["key"] for it in items)]
    key = api_key()
    # urllib's timeout is per read, so a provider that trickles bytes can hold a call for minutes;
    # results are written as they arrive and whatever is still pending at the deadline is recorded
    # as a timeout, then the process exits without waiting for the stuck threads.
    pool = ThreadPoolExecutor(workers)
    futs = {pool.submit(ask, j[0], clips[j[2]], j[3], key, 60.0, zdr): j for j in jobs}
    total, errors, done = 0.0, 0, set()
    with (OUT / "trial.jsonl").open("a", encoding="utf-8") as f:
        def write(j, r):
            model, item_id, k, text = j
            f.write(json.dumps({"model": model, "item": item_id, "key": k, "blind": text is None, **r},
                               ensure_ascii=False) + "\n")
            f.flush()

        try:
            for fut in as_completed(futs, timeout=deadline):
                r = fut.result()
                write(futs[fut], r)
                done.add(fut)
                total += r.get("cost") or 0
                errors += "error" in r
        except TimeoutError:
            for fut, j in futs.items():
                if fut not in done:
                    write(j, {"error": f"timeout {deadline:.0f}s"})
                    errors += 1
    print(f"{len(jobs)} 次呼叫，錯誤 {errors}，合計 US${total:.5f}", flush=True)
    os._exit(0)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("smoke")
    s.add_argument("--models", nargs="+", required=True)
    s.add_argument("--keys", nargs="+", required=True)
    t = sub.add_parser("trial")
    t.add_argument("--models", nargs="+", required=True)
    t.add_argument("--items", type=Path, default=OUT / "trial_items.json")
    t.add_argument("--workers", type=int, default=8)
    t.add_argument("--deadline", type=float, default=120.0)
    t.add_argument("--no-zdr-cleared", type=Path, help="個資檢查放行的 key 清單；給了才關零資料保留，且只送清單內的段")
    a = ap.parse_args()
    if a.cmd == "smoke":
        smoke(a.models, a.keys)
    elif a.cmd == "trial":
        trial(a.models, a.items, a.workers, a.deadline, a.no_zdr_cleared)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
