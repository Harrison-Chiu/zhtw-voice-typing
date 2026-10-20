"""How much do the second-listener labels depend on choices made along the way? (2026-10-20)

Local checks only, no new transcription. Reads the same inputs as `disagreement_patterns.py`
(scan results of `scan_short_segments.py`, the faster-whisper rerun of `fw_confidence.py`).

1. Repeatability: keys that got a text twice from the same listener (timeouts re-sent), and
   the faster-whisper rerun against the text the tray stored. If the same input gives a
   different text, part of every disagreement is noise from the listener itself.
2. Threshold sensitivity: error / clean / one-listener counts at thresholds 0.3–0.7, and how
   many segments change label against 0.5. A label that flips at 0.4 or 0.6 rests on the
   threshold, not on the hearing.
3. Harmless differences: character alignment (difflib) of faster-whisper against each
   listener, each edit put in one class:
   - filler: inserted or dropped fillers (啊／哦／欸…)
   - variant: 他／她／它, 裡／裏 and similar spellings of the same word
   - numeral: Arabic digits against Chinese numerals
   - repeat: an inserted or dropped piece that repeats the characters next to it (stutter)
   - homophone: same characters count, same toneless pinyin
   - near-sound: same pinyin after merging zh/z ch/c sh/s n/l f/h and -ng/-n (common
     merges in Taiwan Mandarin)
   - other replace / insert / delete
   Then: how many clean segments differ only by harmless classes, how many error segments
   do (negative control: should be few), and the labels under a distance that does not
   count harmless edits. Homophone and near-sound need `pypinyin`; without it they fall
   into "other replace". It is not a project dependency, run with
   `uv run --with pypinyin`.
4. Suspicious clean segments: clean label but decoding fell back to temperature > 0, or
   avg_logprob below the median of the error segments.

Prints counts only, no transcripts.

Usage:
    uv run --with pypinyin python experiments/label_robustness.py --limit 747
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sqlite3
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from disagreement_patterns import DIGITS, EXTRA_FILLERS, FW, VARIANTS, dist  # noqa: E402
from outlier_vs_listener import FIRST, SECOND  # noqa: E402
from scan_short_segments import OUT_DIR, has_text, load_results, population  # noqa: E402
from second_listener import DB, FILLERS, norm  # noqa: E402

try:
    from pypinyin import Style, lazy_pinyin
except ImportError:  # optional, see module docstring
    lazy_pinyin = None

THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7)
HARMLESS = ("filler", "variant", "numeral", "repeat")
# Same sound, different characters: a wrong word for the reader, but not a different hearing.
SOUND = ("homophone", "near-sound")
NEAR = [("zh", "z"), ("ch", "c"), ("sh", "s"), ("ng", "n"), ("l", "n"), ("h", "f")]


def is_filler(s: str) -> bool:
    return not EXTRA_FILLERS.sub("", FILLERS.sub("", s))


def pinyin(s: str) -> list[str] | None:
    if lazy_pinyin is None:
        return None
    return lazy_pinyin(s, style=Style.NORMAL, errors="ignore")


def near(p: str) -> str:
    for a, b in NEAR:
        p = p.replace(a, b)
    return p


def classify_op(tag: str, a: str, b: str, i1: int, i2: int, j1: int, j2: int) -> str:
    x, y = a[i1:i2], b[j1:j2]
    if tag == "replace":
        if x.translate(VARIANTS) == y.translate(VARIANTS):
            return "variant"
        if x.translate(DIGITS) == y.translate(DIGITS) or (
            re.search(r"\d", x + y) and len(x) != len(y)
        ):
            return "numeral"
        if is_filler(x) and is_filler(y):
            return "filler"
        px, py = pinyin(x), pinyin(y)
        if px and py and len(x) == len(y) and len(px) == len(py):
            if px == py:
                return "homophone"
            if [near(p) for p in px] == [near(p) for p in py]:
                return "near-sound"
        return "other-replace"
    piece, ctx, at = (x, b, j1) if tag == "delete" else (y, a, i1)
    if is_filler(piece):
        return "filler"
    n = len(piece)
    if ctx[max(0, at - n) : at] == piece or ctx[at : at + n] == piece:
        return "repeat"
    own = a if tag == "delete" else b
    start = i1 if tag == "delete" else j1
    if own[max(0, start - n) : start] == piece or own[start + n : start + 2 * n] == piece:
        return "repeat"
    return "other-" + tag


def edits(fw: str, listener: str) -> list[tuple[str, int]]:
    """(class, characters) per edit, on the normalised texts."""
    a, b = norm(fw), norm(listener)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((classify_op(tag, a, b, i1, i2, j1, j2), max(i2 - i1, j2 - j1)))
    return out


def harmful_dist(fw: str, listener: str, skip: tuple[str, ...] = HARMLESS) -> float:
    a, b = norm(fw), norm(listener)
    if not a and not b:
        return 0.0
    bad = sum(n for c, n in edits(fw, listener) if c not in skip)
    return bad / max(len(a), len(b))


def ratio(fw: str, listener: str) -> float:
    a, b = norm(fw), norm(listener)
    if not a and not b:
        return 0.0
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in ops if t != "equal") / max(
        len(a), len(b)
    )


def label(d1: float, d2: float | None, th: float) -> str:
    if d1 >= th and d2 is not None and d2 >= th:
        return "error"
    if d1 < th and (d2 is None or d2 < th):
        return "clean"
    return "one"


def repeats(path: Path) -> tuple[int, int]:
    texts: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if "text" in r:
            texts.setdefault(r["key"], []).append(norm(r["text"]))
    multi = [v for v in texts.values() if len(v) > 1]
    return len(multi), sum(len(set(v)) == 1 for v in multi)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--limit", type=int, required=True)
    args = ap.parse_args()
    if lazy_pinyin is None:
        print("沒有 pypinyin：homophone／near-sound 會算進 other-replace\n")

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[: args.limit]
    conn.close()
    q = load_results(OUT_DIR / FIRST)
    a = load_results(OUT_DIR / SECOND)
    fw: dict[str, dict] = {}
    for line in FW.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        fw[r["key"]] = r

    print("1. 重現性")
    for name, f in (("Qwen", FIRST), ("AssemblyAI", SECOND)):
        n, same = repeats(OUT_DIR / f)
        print(f"  {name}：同一段拿到兩次以上文字 {n} 段，正規化後每次相同 {same}")
    reran = [it for it in items if it["key"] in fw and "text" in fw[it["key"]]]
    same = sum(norm(fw[it["key"]]["text"]) == norm(it["local"]) for it in reran)
    print(f"  FW 重跑 {len(reran)} 段，跟 tray 存的文字正規化後相同 {same}")
    changed = [it for it in reran if norm(fw[it["key"]]["text"]) != norm(it["local"])]
    print(
        f"    不同的 {len(changed)} 段裡重跑時退回取樣（T>0）"
        f" {sum(fw[it['key']]['max_temperature'] > 0 for it in changed)}"
    )

    rows = []
    for it in items:
        k = it["key"]
        if not has_text(q, k):
            continue
        rows.append(
            dict(
                it,
                q=q[k]["text"],
                a=a[k]["text"] if has_text(a, k) else None,
            )
        )
    for r in rows:
        r["d1"] = dist(r["local"], r["q"])
        r["d2"] = dist(r["local"], r["a"]) if r["a"] is not None else None
        r["base"] = label(r["d1"], r["d2"], 0.5)

    print("\n2. 門檻敏感度（d = 編輯距離 ÷ 較長的字數，跟掃描時相同）")
    print("  門檻  錯   乾淨  單一聽者  跟 0.5 不同")
    for th in THRESHOLDS:
        labs = [label(r["d1"], r["d2"], th) for r in rows]
        c = Counter(labs)
        flips = sum(lb != r["base"] for lb, r in zip(labs, rows))
        print(f"  {th:.1f}  {c['error']:4} {c['clean']:5} {c['one']:8}  {flips:6}")
    print(
        "  註：AssemblyAI 只問了 Qwen ≥ 0.5 的段和 40 段對照，門檻往下時沒問過 AAI 的段只能落在單一聽者"
    )
    by_len = Counter()
    for r in rows:
        if r["base"] == "error":
            n = len(norm(r["local"]))
            by_len["≤2" if n <= 2 else "3–5" if n <= 5 else "6–10" if n <= 10 else ">10"] += 1
    print("  錯的段依 FW 字數：" + "、".join(f"{k} 字 {v}" for k, v in sorted(by_len.items())))

    print("\n3. 無傷大雅的差異（FW 對 Qwen；括號內是 FW 對 AssemblyAI）")
    for name, sel in (
        ("乾淨", [r for r in rows if r["base"] == "clean"]),
        ("錯", [r for r in rows if r["base"] == "error"]),
        ("單一聽者", [r for r in rows if r["base"] == "one"]),
    ):
        ops_q, ops_a = Counter(), Counter()
        diff, only_harmless, only_sound, hearing = 0, 0, 0, 0
        for r in sel:
            eq = edits(r["local"], r["q"])
            ops_q.update(c for c, _ in eq)
            if r["a"] is not None:
                ops_a.update(c for c, _ in edits(r["local"], r["a"]))
            if eq:
                diff += 1
                only_harmless += all(c in HARMLESS for c, _ in eq)
                only_sound += all(c in HARMLESS + SOUND for c, _ in eq) and not all(
                    c in HARMLESS for c, _ in eq
                )
                hearing += any(c not in HARMLESS + SOUND for c, _ in eq)
        print(
            f"  {name} {len(sel)} 段：跟 Qwen 有差 {diff}；只差寫法 {only_harmless}、"
            f"最多到同音異字 {only_sound}、含聽法不同的編輯 {hearing}"
        )
        kinds = sorted(set(ops_q) | set(ops_a), key=lambda c: -ops_q[c])
        print("    " + "、".join(f"{c} {ops_q[c]}({ops_a[c]})" for c in kinds))
    same_metric = Counter()
    for r in rows:
        d1 = ratio(r["local"], r["q"])
        d2 = ratio(r["local"], r["a"]) if r["a"] is not None else None
        new = label(d1, d2, 0.5)
        if new != r["base"]:
            same_metric[f"{r['base']}→{new}"] += 1
    print(
        "  改用對齊的不同字數（不扣無害類）時標籤改變："
        + ("、".join(f"{k} {v}" for k, v in same_metric.items()) or "無")
    )
    for name, skip in (("只差寫法", HARMLESS), ("寫法＋同音異字", HARMLESS + SOUND)):
        relabel = Counter()
        for r in rows:
            h1 = harmful_dist(r["local"], r["q"], skip)
            h2 = harmful_dist(r["local"], r["a"], skip) if r["a"] is not None else None
            new = label(h1, h2, 0.5)
            if new != r["base"]:
                relabel[f"{r['base']}→{new}"] += 1
        print(
            f"  不算「{name}」的編輯時（門檻仍 0.5）標籤改變："
            + ("、".join(f"{k} {v}" for k, v in relabel.items()) or "無")
        )

    print("\n4. 可疑的乾淨段")
    clean = [r for r in rows if r["base"] == "clean" and r["key"] in fw]
    errs = [r for r in rows if r["base"] == "error" and r["key"] in fw]
    med = statistics.median(fw[r["key"]]["min_avg_logprob"] for r in errs)
    hot = [r for r in clean if fw[r["key"]]["max_temperature"] > 0]
    low = [r for r in clean if fw[r["key"]]["min_avg_logprob"] < med]
    both = [r for r in hot if r in low]
    print(f"  有 FW 重跑的乾淨段 {len(clean)}；錯的段 avg_logprob 中位 {med:.2f}")
    print(f"  T>0 {len(hot)}、avg_logprob 低於該中位 {len(low)}、兩者都是 {len(both)}")
    for name, sel in (("T>0", hot), ("低 avg_logprob", low)):
        exact = sum(r["d1"] == 0 for r in sel)
        print(f"    {name}：跟 Qwen 完全相同 {exact}、有差 {len(sel) - exact}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
