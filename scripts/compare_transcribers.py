"""Transcribe one segment with one OpenRouter speech-to-text model and score it.

One segment and one model per call, on purpose: each call uploads audio (Harrison's
voice) and costs money, so models are tried one at a time and every call is a
deliberate step. Results accumulate per segment, and each run prints the table of
every model tried so far, with the local sources (production / fw_pinned / qwen
from a preannotation file) as baselines.

The answer (gold) is a reference text supplied on the command line, or Harrison's
own note on that segment in `marks.json` (`--gold-from-mark`). Scoring is
normalized CER: script folded to Traditional with OpenCC s2t, punctuation and
whitespace removed, and fillers 呃／嗯 dropped from both sides, because production
strips fillers by design and that should not count as an error.

Output goes to `data/logs/review/transcriber_compare/` (gitignored: transcripts).

Usage:
    python scripts/compare_transcribers.py --key JOB:SEG --gold-from-mark \
        --pre data/logs/review/preannotation_XXX.json --model elevenlabs/scribe-v2
    python scripts/compare_transcribers.py --key JOB:SEG --gold-from-mark --pre ...   # 只印表
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from api_judge import MARKS, load_items, read_audio  # noqa: E402

from asr_input.asr.openrouter import OpenRouterASREngine  # noqa: E402
from asr_input.eval.metrics import normalized_cer  # noqa: E402
from asr_input.paths import logs_dir  # noqa: E402

OUT_DIR = logs_dir() / "review" / "transcriber_compare"
FILLERS = re.compile(r"[呃嗯]")
_s2t = opencc.OpenCC("s2t").convert


def score(gold: str, hyp: str) -> float:
    r = normalized_cer(FILLERS.sub("", gold), FILLERS.sub("", hyp), to_traditional=_s2t)
    return r.rate


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--key", required=True, help="job_id:segment_index")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--gold", help="正確逐字稿")
    g.add_argument("--gold-from-mark", action="store_true", help="用 marks.json 裡該段的 note")
    ap.add_argument("--pre", help="preannotation JSON，提供本機來源當基準")
    ap.add_argument("--model", help="OpenRouter 轉錄模型；不給就只印表")
    ap.add_argument("--language", default=None, help="語言提示，例如 zh")
    args = ap.parse_args()

    if args.gold_from_mark:
        mark = json.loads(MARKS.read_text(encoding="utf-8"))["marks"].get(args.key)
        if not mark or not mark.get("note"):
            print("marks.json 裡這段沒有 note")
            return 1
        gold = mark["note"]
    else:
        gold = args.gold

    (item,) = load_items([args.key], args.pre)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log = OUT_DIR / f"{args.key.replace(':', '_')}.jsonl"

    if args.model:
        audio, sr = read_audio(item["audio"])
        engine = OpenRouterASREngine(args.model, language=args.language)
        engine.load()
        t0 = time.monotonic()
        record = {
            "model": args.model,
            "language": args.language,
            "at": datetime.now(UTC).isoformat(),
        }
        try:
            record["text"] = engine.transcribe(audio, sr)
            u = engine.last_usage
            record["usage"] = u.__dict__ if u else None
        except RuntimeError as exc:
            record["error"] = str(exc)[:500]
        record["elapsed_sec"] = round(time.monotonic() - t0, 2)
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        if "error" in record:
            print(f"失敗：{record['error']}")

    rows = [(f"本機 {src}", text, None, None) for src, text in item["texts"].items()]
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if "text" in r:
                cost = (r.get("usage") or {}).get("cost_usd")
                rows.append((r["model"], r["text"], cost, r["elapsed_sec"]))

    print(f"段 {args.key}，{item['audio_sec']:.2f} 秒")
    print(f"答案：{gold}\n")
    for name, text, cost, sec in rows:
        extra = ""
        if sec is not None:
            extra = f"  {sec:.1f}s" + (f"  US${cost:.5f}" if cost is not None else "  費用未回報")
        print(f"CER {score(gold, text):6.1%}  {name}{extra}")
        print(f"            {text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
