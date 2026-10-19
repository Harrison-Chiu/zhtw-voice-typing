"""Judge transcripts with an audio-capable model on OpenRouter (roadmap A line).

The judge hears each segment and reads the candidate transcripts (production, plus
fw_pinned / qwen when a preannotation file supplies them). Prompt and reply format
are in `asr_input.eval.api_judge`.

`plan` never touches the network except for the public model price list. Only
`send` uploads audio, so run it only after Harrison has approved the batch: the
audio is his voice. Every request asks for zero-data-retention endpoints.

The API key comes from OPENROUTER_API_KEY or Windows Credential Manager
(`asr-input/openrouter` / `api-key`), the same places the OpenRouter engine reads.

Output contains transcript text, so it goes to `data/logs/review/api_judge/<run>/`
(gitignored).

Usage:
    python scripts/api_judge.py plan  --marks --pre data/logs/review/preannotation_XXX.json
    python scripts/api_judge.py send  --marks --pre ... --model google/gemini-3.8-flash
    python scripts/api_judge.py score --run <run>
    python scripts/api_judge.py check-key
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from asr_input.asr.openrouter import read_credential  # noqa: E402
from asr_input.eval.api_judge import (  # noqa: E402
    assign_letters,
    build_request,
    parse_reply,
    unmask,
)
from asr_input.paths import logs_dir, project_root  # noqa: E402

DB = logs_dir() / "history.sqlite3"
MARKS = logs_dir() / "review" / "marks.json"
OUT_ROOT = logs_dir() / "review" / "api_judge"
BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "google/gemini-3.8-flash"
# Gemini bills audio at about 32 tokens per second (Google's published rate,
# not verified on this account); only used for the pre-send estimate.
AUDIO_TOKENS_PER_SEC = 32
TEXT_TOKENS_PER_ITEM = 900  # system prompt + candidates + reply, rough
MARK_TO_VERDICT = {"ok": "可用", "error": "有錯", "unsure": "無法判斷"}


def api_key() -> str | None:
    return os.environ.get("OPENROUTER_API_KEY") or read_credential(
        "asr-input/openrouter", "api-key"
    )


def select_keys(args) -> list[str]:
    keys: list[str] = []
    if args.marks:
        keys += list(json.loads(MARKS.read_text(encoding="utf-8"))["marks"])
    if args.keys:
        keys += [
            k.strip() for k in Path(args.keys).read_text(encoding="utf-8").splitlines() if k.strip()
        ]
    if not keys:
        raise SystemExit("沒有選到任何段：用 --marks 或 --keys")
    keys = list(dict.fromkeys(keys))
    return keys[: args.limit] if args.limit else keys


def load_items(keys: list[str], pre_path: str | None) -> list[dict]:
    alt = {}
    if pre_path:
        for r in json.loads(Path(pre_path).read_text(encoding="utf-8"))["records"]:
            alt[f"{r['job_id']}:{r['segment_index']}"] = r["texts"]

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    items = []
    for key in keys:
        job_id, idx = key.rsplit(":", 1)
        row = conn.execute(
            "SELECT s.start_sample, s.end_sample, s.audio_sec, s.processed_text, s.metadata_json, "
            "j.audio_path, j.sample_rate FROM segments s JOIN jobs j ON j.id = s.job_id "
            "WHERE s.job_id = ? AND s.segment_index = ?",
            (job_id, int(idx)),
        ).fetchone()
        if row is None:
            print(f"  找不到段 {key}，略過")
            continue
        texts = {"production": row["processed_text"] or ""}
        for src in ("fw_pinned", "qwen"):
            if src in alt.get(key, {}):
                texts[src] = alt[key][src]
        meta = json.loads(row["metadata_json"] or "{}")
        if row["audio_path"]:
            audio = {
                "path": row["audio_path"],
                "start": row["start_sample"],
                "end": row["end_sample"],
            }
        elif meta.get("legacy_audio_path"):
            audio = {"path": meta["legacy_audio_path"], "start": None, "end": None}
        else:
            print(f"  {key} 沒有音訊路徑，略過")
            continue
        items.append({"key": key, "audio_sec": row["audio_sec"], "texts": texts, "audio": audio})
    conn.close()
    return items


def read_audio(spec: dict):
    path = project_root() / spec["path"]
    start = spec["start"] or 0
    stop = spec["end"] if spec["end"] is not None else None
    data, sr = sf.read(path, start=start, stop=stop, dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, sr


def model_price(model: str) -> dict | None:
    """Public price list; no key, no user data sent."""
    try:
        with urllib.request.urlopen(f"{BASE_URL}/models", timeout=20) as resp:
            models = json.load(resp)["data"]
    except (urllib.error.URLError, TimeoutError, KeyError):
        return None
    for m in models:
        if m["id"] == model:
            p = m.get("pricing", {})
            return {
                "prompt": float(p.get("prompt") or 0),
                "audio": float(p.get("audio") or p.get("prompt") or 0),
                "completion": float(p.get("completion") or 0),
            }
    return None


def run_dir(name: str) -> Path:
    return OUT_ROOT / name


def default_run_name(model: str) -> str:
    return f"{datetime.now().strftime('%Y%m%d')}_{model.split('/')[-1]}"


def cmd_plan(args) -> int:
    items = load_items(select_keys(args), args.pre)
    total_sec = sum(i["audio_sec"] or 0 for i in items)
    src_count = Counter(len(i["texts"]) for i in items)
    print(
        f"段數 {len(items)}，音訊共 {total_sec:.1f} 秒（最短 "
        f"{min(i['audio_sec'] for i in items):.2f}、最長 {max(i['audio_sec'] for i in items):.2f}）"
    )
    print(f"候選來源數分布 {dict(src_count)}")
    price = model_price(args.model)
    if price:
        audio_tok = total_sec * AUDIO_TOKENS_PER_SEC
        text_tok = len(items) * TEXT_TOKENS_PER_ITEM
        est = audio_tok * price["audio"] + text_tok * (price["prompt"] + price["completion"]) / 2
        print(
            f"模型 {args.model}：估計 {audio_tok:.0f} 音訊 token、{text_tok} 文字 token，約 US${est:.3f}"
        )
    else:
        print(f"查不到 {args.model} 的價格")
    out = run_dir(args.run or default_run_name(args.model))
    out.mkdir(parents=True, exist_ok=True)
    preview = out / "plan.jsonl"
    with preview.open("w", encoding="utf-8") as f:
        for i in items:
            f.write(json.dumps(i, ensure_ascii=False) + "\n")
    print(f"清單寫到 {preview}（不含音訊）")
    return 0


def cmd_send(args) -> int:
    key = api_key()
    if not key:
        print("找不到 OpenRouter key（環境變數或認證管理員）")
        return 1
    items = load_items(select_keys(args), args.pre)
    out = run_dir(args.run or default_run_name(args.model))
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / "results.jsonl"
    done = set()
    if results_path.exists():
        for line in results_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r.get("parsed"):
                done.add(r["key"])
    rng = random.Random(args.seed)
    spent = 0.0
    with results_path.open("a", encoding="utf-8") as f:
        for n, item in enumerate(items, 1):
            perm = assign_letters(list(item["texts"]), rng)  # draw even when skipping: stable order
            if item["key"] in done:
                continue
            if spent >= args.max_cost:
                print(f"已花 US${spent:.4f}，達到上限 {args.max_cost}，停止")
                break
            audio, sr = read_audio(item["audio"])
            body = build_request(
                args.model, audio, sr, {L: item["texts"][s] for L, s in perm.items()}
            )
            record = {
                "key": item["key"],
                "model": args.model,
                "perm": perm,
                "at": datetime.now(UTC).isoformat(),
            }
            t0 = time.monotonic()
            try:
                req = urllib.request.Request(
                    f"{BASE_URL}/chat/completions",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=args.timeout) as resp:
                    payload = json.load(resp)
                content = payload["choices"][0]["message"]["content"] or ""
                usage = payload.get("usage") or {}
                record["usage"] = usage
                record["provider"] = payload.get("provider")
                spent += float(usage.get("cost") or 0)
                record["raw"] = content
                record["parsed"] = parse_reply(content, list(perm))
            except urllib.error.HTTPError as exc:
                record["error"] = f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:500]}"
            except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as exc:
                record["error"] = f"{type(exc).__name__}: {exc}"
            record["elapsed_sec"] = round(time.monotonic() - t0, 2)
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            status = "ok" if record.get("parsed") else record.get("error", "")[:80]
            print(f"  [{n}/{len(items)}] {item['key']} {status}  累計 US${spent:.4f}")
            if record.get("error", "").startswith(("HTTP 401", "HTTP 402", "HTTP 403")):
                print("驗證或額度問題，停止")
                break
    print(f"結果在 {results_path}")
    return 0


def cmd_score(args) -> int:
    out = run_dir(args.run)
    results = {}
    for line in (out / "results.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("parsed"):
            results[r["key"]] = r
    marks = json.loads(MARKS.read_text(encoding="utf-8"))["marks"] if MARKS.exists() else {}
    cost = sum(float((r.get("usage") or {}).get("cost") or 0) for r in results.values())
    print(f"有效結果 {len(results)} 段，費用 US${cost:.4f}")

    by_source: dict[str, Counter] = {}
    error_types = Counter()
    vs_marks = Counter()
    rows = []
    for key, r in results.items():
        verdicts = unmask(r["parsed"], r["perm"])
        for src, v in verdicts.items():
            by_source.setdefault(src, Counter())[v["verdict"]] += 1
        prod = verdicts["production"]
        error_types.update(prod["errors"])
        mark = marks.get(key)
        human = MARK_TO_VERDICT.get(mark["verdict"]) if mark else None
        if human:
            vs_marks[(human, prod["verdict"])] += 1
            rows.append((key, human, prod["verdict"], "、".join(prod["errors"]), prod["note"]))
        if r["parsed"]["problems"]:
            print(f"  {key} 回覆格式問題：{r['parsed']['problems']}")

    for src, c in by_source.items():
        print(f"{src:<11} {dict(c)}")
    print(f"production 錯誤類型 {dict(error_types)}")
    if vs_marks:
        print("\nHarrison 標記 vs 評審（production）：")
        for (human, judge), n in sorted(vs_marks.items()):
            print(f"  Harrison {human} / 評審 {judge}: {n}")
        if args.detail:
            for row in rows:
                print("  " + " | ".join(row))
    return 0


def cmd_check_key(_args) -> int:
    # Prints only whether a key is present, never the key itself.
    print(bool(api_key()))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "send"):
        p = sub.add_parser(name)
        p.add_argument("--marks", action="store_true", help="用 marks.json 裡 Harrison 標過的段")
        p.add_argument("--keys", help="一行一個 job_id:segment_index")
        p.add_argument("--pre", help="preannotation JSON，提供 fw_pinned／qwen 文字")
        p.add_argument("--limit", type=int, default=0)
        p.add_argument("--model", default=DEFAULT_MODEL)
        p.add_argument("--run", help="輸出資料夾名（預設 日期_模型）")
        p.add_argument("--seed", type=int, default=20261020, help="候選順序打亂的種子")
        if name == "send":
            p.add_argument("--max-cost", type=float, default=1.0, help="累計費用上限（美元）")
            p.add_argument("--timeout", type=float, default=90.0)
    s = sub.add_parser("score")
    s.add_argument("--run", required=True)
    s.add_argument("--detail", action="store_true", help="逐段列出（含評審 note）")
    sub.add_parser("check-key")
    args = ap.parse_args()
    handler = {"plan": cmd_plan, "send": cmd_send, "score": cmd_score, "check-key": cmd_check_key}
    return handler[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
