"""What do the second-listener disagreements look like, and which signal catches which kind? (2026-10-20)

Reads the scan results of `scan_short_segments.py` (Qwen on every segment, AssemblyAI on the
flagged ones plus controls) and the faster-whisper rerun of `fw_confidence.py`, then:

1. Agreement: how many segments the three outputs (faster-whisper, Qwen, AssemblyAI) match
   exactly after normalisation, and how much the < 0.5 "clean" label tolerates.
2. A second, looser normalisation on top of `second_listener.norm`: more fillers, 他／她／它,
   a few variant characters, Arabic digits. Segments that drop below 0.5 under it were
   flagged by spelling, not by a different hearing.
3. Rule-based failure types for the flagged segments (first rule that matches wins):
   - artifact: below 0.5 under the looser normalisation
   - prompt: faster-whisper repeats a config.yaml hotword or initial_prompt word the
     listener does not have
   - loop: the same 1–3 characters four or more times in a row
   - foreign: Latin letters or kana in faster-whisper, none in Qwen
   - long: faster-whisper at least 3 times longer than the listener (and >= 4 characters)
   - filler: the listener heard only a filler or nothing, faster-whisper wrote a word
   - boundary: the shorter text is inside the longer one (a word added or dropped at an edge)
   - substitution: about the same length, different words (homophones and near-sounds)
   - other
   The clean segments with 0.2 <= disagreement < 0.5 are split into "spelling only" (0 under
   the looser normalisation) and the rest, typed by the same rules minus artifact.
4. For each type: count, audio length, how often decoding fell back to temperature > 0,
   and how many land in the top N of avg_logprob and of kNN distance (N = error count).

Nobody listened to these segments; the types are read off the text. Prints counts only
unless `--detail` is given (transcripts, terminal only).

Usage:
    python experiments/disagreement_patterns.py --limit 747
    python experiments/disagreement_patterns.py --limit 747 --detail substitution
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import statistics
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from outlier_vs_listener import FIRST, SECOND, outlier_scores  # noqa: E402
from scan_short_segments import OUT_DIR, has_text, load_results, population  # noqa: E402
from second_listener import DB, norm  # noqa: E402
from asr_input.eval.metrics import error_rate  # noqa: E402

FW = ROOT / "experiments" / "results" / "fw_confidence" / "results.jsonl"
EXTRA_FILLERS = re.compile(r"[啊哦喔哎欸誒诶唉呀耶]|mm-?hmm|hmm|mm", re.IGNORECASE)
VARIANTS = str.maketrans({"她": "他", "它": "他", "祂": "他", "裏": "裡", "份": "分"})
DIGITS = str.maketrans("0123456789", "〇一二三四五六七八九")
LATIN_KANA = re.compile(r"[A-Za-z぀-ヿ]")
LOOP = re.compile(r"(.{1,3})\1{3,}")
TYPES = [
    "artifact",
    "prompt",
    "loop",
    "foreign",
    "long",
    "filler",
    "boundary",
    "substitution",
    "other",
]


def loose(text: str) -> str:
    return EXTRA_FILLERS.sub("", norm(text)).translate(VARIANTS).translate(DIGITS).lower()


def dist(a: str, b: str, f=norm) -> float:
    a, b = f(a), f(b)
    if not a and not b:
        return 0.0
    return error_rate(a, b).errors / max(len(a), len(b))


def prompt_words() -> list[str]:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["asr"]
    words = (cfg.get("hotwords") or "").split()
    prompt = norm(cfg.get("initial_prompt") or "")
    words += [prompt[i : i + 2] for i in range(len(prompt) - 1)]
    return [w for w in words if len(w) >= 2]


def classify(fw: str, listener: str, words: list[str], artifact: bool = True) -> str:
    if artifact and dist(fw, listener, loose) < 0.5:
        return "artifact"
    a, b = norm(fw), norm(listener)
    if any(w in a and w not in b for w in words):
        return "prompt"
    if LOOP.search(a):
        return "loop"
    if LATIN_KANA.search(a) and not LATIN_KANA.search(b):
        return "foreign"
    if len(a) >= 4 and len(a) >= 3 * max(1, len(b)):
        return "long"
    if not loose(listener):
        return "filler"
    short, longer = sorted((a, b), key=len)
    if short and short in longer:
        return "boundary"
    if abs(len(a) - len(b)) <= 1:
        return "substitution"
    return "other"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--limit", type=int, required=True, help="跟 scan_short_segments.py 同一個 --limit"
    )
    ap.add_argument(
        "--detail", choices=TYPES + ["spelling"], help="列出這一型的段（含逐字稿，只印在終端）"
    )
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[: args.limit]
    keys, _raw, _X, _iso, knn = outlier_scores(conn)
    conn.close()
    knn_of = dict(zip(keys, knn))
    q = load_results(OUT_DIR / FIRST)
    a = load_results(OUT_DIR / SECOND)
    fw: dict[str, dict] = {}
    if FW.exists():
        for line in FW.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            fw[r["key"]] = r
    words = prompt_words()

    rows = []
    for it in items:
        k = it["key"]
        if not has_text(q, k):
            continue
        d1 = dist(it["local"], q[k]["text"])
        d2 = dist(it["local"], a[k]["text"]) if has_text(a, k) else None
        d12 = dist(q[k]["text"], a[k]["text"]) if has_text(a, k) else None
        if d1 >= 0.5 and d2 is not None and d2 >= 0.5:
            label = "error"
        elif d1 < 0.5 and (d2 is None or d2 < 0.5):
            label = "clean"
        else:
            label = "one"
        rows.append(dict(it, d1=d1, d2=d2, d12=d12, label=label))

    clean = [r for r in rows if r["label"] == "clean"]
    asked = [r for r in clean if r["d2"] is not None]
    print(
        f"有 Qwen 輸出 {len(rows)} 段：錯 {sum(r['label'] == 'error' for r in rows)}、"
        f"乾淨 {len(clean)}、只有一個聽者 ≥ 0.5 的 {sum(r['label'] == 'one' for r in rows)}"
    )
    print("\n1. 一致程度")
    print(
        f"  乾淨 {len(clean)} 段裡 FW 與 Qwen 正規化後完全相同 {sum(r['d1'] == 0 for r in clean)}、"
        f"0–0.2 {sum(0 < r['d1'] < 0.2 for r in clean)}、0.2–0.5 {sum(r['d1'] >= 0.2 for r in clean)}"
    )
    print(
        f"  有問 AssemblyAI 的乾淨段 {len(asked)} 段，三者完全相同 "
        f"{sum(r['d1'] == 0 and r['d2'] == 0 for r in asked)}"
    )
    for name, sel in (
        ("錯", [r for r in rows if r["label"] == "error"]),
        ("只有一個聽者", [r for r in rows if r["label"] == "one"]),
    ):
        print(
            f"  {name} {len(sel)} 段裡兩聽者彼此 < 0.5：{sum(r['d12'] < 0.5 for r in sel if r['d12'] is not None)}"
        )

    def group(sel: list[dict], artifact: bool = True) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {t: [] for t in TYPES}
        for r in sel:
            r["type"] = classify(r["local"], q[r["key"]]["text"], words, artifact)
            out[r["type"]].append(r)
        return out

    errors = [r for r in rows if r["label"] == "error"]
    labelled = [r for r in rows if r["label"] in ("error", "clean")]
    n = len(errors)
    # Top n among the labelled segments by each signal, as in outlier_vs_listener.py.
    lp = {
        r["key"]: fw[r["key"]]["min_avg_logprob"]
        for r in labelled
        if r["key"] in fw and "min_avg_logprob" in fw[r["key"]]
    }
    top_lp = set(sorted(lp, key=lp.get)[:n])
    kn = {r["key"]: knn_of[r["key"]] for r in labelled if r["key"] in knn_of}
    top_knn = set(sorted(kn, key=kn.get, reverse=True)[:n])
    print(f"\n2–4. 錯 {n} 段的失效類型（各取前 {n} 段時被抓到的數量）")
    print(
        "  類型          段數  音訊中位  FW字數中位  T>0  avg_logprob  kNN  兩者任一  兩聽者彼此相同"
    )
    for t, sel in group(errors).items():
        if not sel:
            continue
        ks = [r["key"] for r in sel]
        temp = sum(fw.get(k, {}).get("max_temperature", 0) > 0 for k in ks)
        print(
            f"  {t:13} {len(sel):4}  {statistics.median(r['audio_sec'] for r in sel):6.1f}s"
            f"  {statistics.median(len(norm(r['local'])) for r in sel):10}"
            f"  {temp:3}  {sum(k in top_lp for k in ks):11}  {sum(k in top_knn for k in ks):3}"
            f"  {sum(k in top_lp or k in top_knn for k in ks):8}"
            f"  {sum(r['d12'] < 0.5 for r in sel):6}"
        )
    print(
        f"  合計：avg_logprob {len(top_lp & {r['key'] for r in errors})}、kNN {len(top_knn & {r['key'] for r in errors})}、"
        f"兩者任一 {len((top_lp | top_knn) & {r['key'] for r in errors})}（兩者聯集共 {len(top_lp | top_knn)} 段）"
    )

    mid = [r for r in clean if r["d1"] >= 0.2]
    print(f"\n乾淨標籤裡 0.2–0.5 的 {len(mid)} 段，同一套規則：")
    spelling = [r for r in mid if dist(r["local"], q[r["key"]]["text"], loose) == 0]
    rest = [r for r in mid if r not in spelling]
    for r in spelling:
        r["type"] = "spelling"
    print(
        f"  只差寫法（寬鬆正規化後完全相同）{len(spelling)}；其餘 {len(rest)}："
        + "、".join(f"{t} {len(v)}" for t, v in group(rest, artifact=False).items() if v)
    )
    one = [r for r in rows if r["label"] == "one"]
    print(
        f"只有一個聽者 ≥ 0.5 的 {len(one)} 段："
        + "、".join(f"{t} {len(v)}" for t, v in group(one).items() if v)
    )

    if args.detail:
        for r in errors + mid + one:
            if r.get("type") == args.detail:
                k = r["key"]
                print(
                    f"{r['label']:5} {r['audio_sec']:.1f}s d1={r['d1']:.2f} FW「{r['local']}」 "
                    f"Q「{q[k]['text']}」 A「{a[k]['text'] if has_text(a, k) else '-'}」"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
