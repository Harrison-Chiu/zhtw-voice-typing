"""Where faster-whisper and Qwen disagree, do the two texts sound alike? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/plan.md item C. A difference between two listeners that
sounds the same (同音) or nearly (近音) is most likely one of them picking the wrong word for what
was said; a difference that sounds nothing alike (不同音), or text only one side has, is where an
invention would show. This sorts every difference and looks at which segments have the second kind.

Population: every segment with a production FW text and a local Qwen text (the same as
`particle_agreement.py`). Both are normalised with every step of `asr_input.eval.normalize`, so
glyph, particle, numeral and stutter differences are already gone, and aligned with difflib. Each
piece that differs gets one class:

- 同音: same length, same toneless pinyin per character (pypinyin)
- 近音: same length, same pinyin once z/zh, c/ch, s/sh, n/ng, l/n, f/h are merged
  (`asr_input.eval.harmless.NEAR`)
- 不同音: same length, otherwise; 長度不同: both sides have text of different length
- 只有 FW / 只有 Qwen: one side wrote nothing there

Then, per segment: the characters of each class over the FW text length, split by length, by
whether any offline signal (`asr_input.eval.signals.scan_segment`) fires, and, within the
disagreement groups the two blind Haiku judges saw (`experiments/disagreement_judge.py`, 3-10 s and
>= 10 s), by their verdict on FW. Those segments were picked for a large FW-Qwen difference, so only
the comparison between verdicts inside them means anything, not their level against the rest. Where the
audio features of 2026-10-20 exist (784 segments, `data/logs/features/segment_features_*.jsonl`),
characters per estimated syllable of each side test the "text without sound" reading: the side that
wrote extra text should have more characters per syllable than usual.

    uv run --with pypinyin python experiments/sound_diff.py

Printed output and the per-segment file (`data/logs/review/sound_diff/segments.jsonl`, keys and
counts, gitignored) hold no transcript text.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from long_segment_qwen import S2T, baseline, load_new  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.harmless import NEAR  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.eval.signals import scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "sound_diff" / "segments.jsonl"
JUDGE_DIRS = (
    ROOT / "data" / "logs" / "review" / "disagreement_judge",  # 3–10 s
    ROOT / "data" / "logs" / "review" / "disagreement_judge" / "10-10000",  # >= 10 s
)
FEATURES = sorted((ROOT / "data" / "logs" / "features").glob("segment_features_*.jsonl"))
CLASSES = ("同音", "近音", "不同音", "長度不同", "只有 FW", "只有 Qwen")
BANDS = ((1.0, "<1 秒"), (3.0, "1–3 秒"), (10.0, "3–10 秒"), (float("inf"), "≥10 秒"))
_HAN = re.compile(r"^[㐀-鿿]+$")


def band(sec: float) -> str:
    return next(label for top, label in BANDS if sec < top)


def judged() -> dict[str, str]:
    """FW verdict of the two blind judges, for the disagreement groups (big, mid) both answered.

    Same reading as `disagreement_judge.score`: a label both judges gave, else 不一致.
    """
    out: dict[str, str] = {}
    for d in JUDGE_DIRS:
        seen: dict[str, list[str]] = defaultdict(list)
        group = {}
        for j in (1, 2):
            keys = {r["id"]: r for r in json.loads((d / f"key_{j}.json").read_text("utf-8"))}
            for line in (d / f"answer_{j}.jsonl").read_text("utf-8").splitlines():
                if line.strip():
                    a = json.loads(line)
                    k = keys[a["id"]]
                    seen[k["key"]].append(a[k["fw"]])
                    group[k["key"]] = k["group"]
        for key, v in seen.items():
            if len(v) == 2 and group[key] in ("big", "mid"):
                out[key] = v[0] if v[0] == v[1] else "不一致"
    return out


def near(p: str) -> str:
    for a, b in NEAR:
        p = p.replace(a, b)
    return p


def pieces(a: str, b: str, pinyin) -> Counter:
    """Characters per class (counted on the longer side of each piece)."""
    out = Counter()
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        x, y = a[i1:i2], b[j1:j2]
        if op == "equal":
            continue
        if not y:
            out["只有 FW"] += len(x)
        elif not x:
            out["只有 Qwen"] += len(y)
        elif len(x) != len(y):
            out["長度不同"] += max(len(x), len(y))
        elif _HAN.match(x) and _HAN.match(y):
            px, py = pinyin(x), pinyin(y)
            if px == py:
                out["同音"] += len(x)
            elif [near(p) for p in px] == [near(p) for p in py]:
                out["近音"] += len(x)
            else:
                out["不同音"] += len(x)
        else:
            out["不同音"] += len(x)
    return out


def share_table(title: str, groups: dict[str, list[dict]], order: list[str]) -> None:
    print(f"\n{title}（各類差異字數 ÷ FW 字數，整組加總；段＝有該類差異的段比例）")
    print(
        "  組              段數   "
        + "  ".join(f"{c:>8}" for c in CLASSES)
        + "   不同音或單方≥3 字的段"
    )
    for g in order:
        rows = groups.get(g, [])
        if not rows:
            continue
        chars = sum(r["fw_chars"] for r in rows) or 1
        cells = "  ".join(f"{100 * sum(r[c] for r in rows) / chars:7.2f}%" for c in CLASSES)
        heavy = sum(r["不同音"] + r["只有 FW"] + r["只有 Qwen"] + r["長度不同"] >= 3 for r in rows)
        print(f"  {g:14} {len(rows):6d}   {cells}   {heavy:5d}（{100 * heavy / len(rows):.1f}%）")


def auc(pos: list[float], neg: list[float]) -> float:
    """Chance a positive scores above a negative (ties count half)."""
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def judge_auc(rows: list[dict]) -> None:
    """How well each per-segment share separates the judged FW-wrong from FW-usable segments."""

    def share(*cls):
        return lambda r: sum(r[c] for c in cls) / max(r["fw_chars"], 1)

    def fw_side(r):
        total = sum(r[c] for c in CLASSES)
        return (total - r["只有 Qwen"]) / total if total else 0.0

    feats = {
        "不同音＋近音 ÷ FW 字數": share("不同音", "近音"),
        "不同音＋近音＋長度不同 ÷ FW 字數": share("不同音", "近音", "長度不同"),
        "同音 ÷ FW 字數": share("同音"),
        "只有 Qwen ÷ FW 字數（越少越像 FW 錯）": lambda r: -share("只有 Qwen")(r),
        "差異裡不是「只有 Qwen」的比例": fw_side,
    }
    bad = [r for r in rows if r["judge"] == "有錯"]
    ok = [r for r in rows if r["judge"] == "可用"]
    print(
        "\n盲判過的分歧段：各比例分開「FW 有錯」與「FW 可用」的 AUC（0.5＝分不開；括號是正／負例數）"
    )
    print("  特徵                                    全部          3–10 秒       ≥10 秒")
    for name, fn in feats.items():
        cells = []
        for cond in (lambda r: True, lambda r: r["sec"] < 10, lambda r: r["sec"] >= 10):
            p, n = [fn(r) for r in bad if cond(r)], [fn(r) for r in ok if cond(r)]
            cells.append(f"{auc(p, n):.2f}（{len(p)}／{len(n)}）" if p and n else "—")
        print(f"  {name:34} " + "  ".join(cells))


def main() -> int:
    from pypinyin import lazy_pinyin

    def pinyin(s: str) -> list[str]:
        return lazy_pinyin(s, errors="ignore")

    def f(t: str) -> str:
        return normalize(t, S2T)

    recs = {
        f"{r['job_id']}:{r['segment_index']}": r
        for r in load_segments(DB)
        if r["processed_text"].strip()
    }
    diag, _ = load_sources()
    qw = {k: v["qw"] for k, v in diag.items() if "qw" in v}
    qw.update(baseline())
    qw.update(load_new())
    keys = sorted(k for k in recs if k in qw)
    verdict = judged()
    feats = {}
    for path in FEATURES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                feats[r["key"]] = r

    rows = []
    totals = Counter()
    for key in keys:
        a, b = f(recs[key]["processed_text"]), f(qw[key])
        c = pieces(a, b, pinyin)
        totals.update(c)
        hits = scan_segment(recs[key]["_segment"])
        rows.append(
            {
                "key": key,
                "sec": recs[key]["audio_sec"] or 0.0,
                "fw_chars": len(a),
                "qw_chars": len(b),
                "signal": bool(hits),
                "signals": [h.name for h in hits],
                "judge": verdict.get(key),
                **{k: c[k] for k in CLASSES},
            }
        )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    diff_chars = sum(totals.values())
    fw_chars = sum(r["fw_chars"] for r in rows)
    print(f"FW＋本機 Qwen 的段 {len(rows)}；FW {fw_chars} 字、差異 {diff_chars} 字")
    print(
        "差異字數的組成：" + "、".join(f"{c} {100 * totals[c] / diff_chars:.1f}%" for c in CLASSES)
    )

    by_band = defaultdict(list)
    for r in rows:
        by_band[band(r["sec"])].append(r)
    share_table("依段長", by_band, [lab for _, lab in BANDS])

    by_sig = defaultdict(list)
    for r in rows:
        by_sig[f"{band(r['sec'])} {'有訊號' if r['signal'] else '無訊號'}"].append(r)
    share_table(
        "依段長 × 有沒有文字訊號",
        by_sig,
        [f"{lab} {s}" for _, lab in BANDS for s in ("有訊號", "無訊號")],
    )
    by_judge = defaultdict(list)
    for r in rows:
        if r["judge"]:
            by_judge[f"{'3–10' if r['sec'] < 10 else '≥10'} 秒 FW {r['judge']}"].append(r)
    share_table(
        "盲判過的分歧段，依兩裁判對 FW 的判定（只比組內，不比全體）",
        by_judge,
        [f"{b} 秒 FW {v}" for b in ("3–10", "≥10") for v in ("有錯", "可用", "無法判斷", "不一致")],
    )

    # Text without sound: characters per estimated syllable of each side, where features exist.
    with_feat = [r for r in rows if r["key"] in feats and feats[r["key"]]["syllables"]]
    print(f"\n有音訊特徵的段 {len(with_feat)}：每估計音節的字數（中位數）")
    groups = {
        "FW 單方多 ≥3 字": [r for r in with_feat if r["只有 FW"] >= 3],
        "Qwen 單方多 ≥3 字": [r for r in with_feat if r["只有 Qwen"] >= 3],
        "不同音 ≥3 字": [r for r in with_feat if r["不同音"] >= 3],
        "其他": [
            r for r in with_feat if r["只有 FW"] < 3 and r["只有 Qwen"] < 3 and r["不同音"] < 3
        ],
    }
    print("  組                  段數   FW 字／音節   Qwen 字／音節   FW 字多於 Qwen 的段")
    for g, rs in groups.items():
        if not rs:
            continue
        syl = [feats[r["key"]]["syllables"] for r in rs]
        fw = statistics.median(r["fw_chars"] / s for r, s in zip(rs, syl, strict=True))
        q = statistics.median(r["qw_chars"] / s for r, s in zip(rs, syl, strict=True))
        more = sum(r["fw_chars"] > r["qw_chars"] for r in rs)
        print(f"  {g:18} {len(rs):6d}   {fw:10.2f}   {q:12.2f}   {more:5d}")
    judge_auc(rows)
    print(f"\n逐段計數寫到 {OUT.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
