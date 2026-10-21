"""Does faster-whisper stretch the next word wherever it left out something Qwen wrote? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on after `qwen_fillers_audio.py`. Where
Qwen wrote 呃 and FW wrote nothing, FW's word to the right was stretched (>= 0.4 s per character
in 74% of them, against 9% of boundaries where both texts agree). If the same happens where Qwen
wrote real words that FW left out, a stretched, unsure word is a cheap signal for FW omissions,
which the existing offline signals (mostly aimed at hallucination) do not cover.

No model runs here: it reuses the CPU decodes with word timestamps saved by
`particle_words.py` and `qwen_fillers_audio.py`. FW production text and the local Qwen text are
aligned as in `particle_agreement.py`; every pure insertion on Qwen's side (FW wrote nothing
there) is classed by what Qwen inserted, and every boundary inside an equal block is a control.
For the FW word right of the boundary: seconds per character, probability, and the gap before
it. Boundaries that fall inside one FW token are skipped.

    uv run python experiments/stretched_words.py
    CUDA_VISIBLE_DEVICES= uv run python experiments/stretched_words.py --run-random   # decode
    uv run python experiments/stretched_words.py --random    # report on the random segments

`--run-random` decodes a seeded random sample of segments that have a Qwen text and audio and are
in neither file above (thresholds fixed beforehand in progress.md, so the re-check is not tuned on
the segments it is scored on); `--random` reports on those alone.

The segments were picked for holding a lone FW particle or a Qwen-only 呃, not at random, and a
Qwen insertion may be Qwen's addition rather than FW's omission. Prints counts, medians and AUCs.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
import particle_words as pw  # noqa: E402
from particle_agreement import TARGET, clauses  # noqa: E402
from qwen_fillers_audio import qwen_texts  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from short_no_hotwords import audio_spec  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
WORDS = (
    ROOT / "data" / "logs" / "review" / "particles" / "words.jsonl",
    ROOT / "data" / "logs" / "review" / "particles" / "qwen_fillers_words.jsonl",
)
RANDOM = ROOT / "data" / "logs" / "review" / "particles" / "random_words.jsonl"
RANDOM_N = 100
KINDS = ("呃", "其他語氣詞語助詞", "內容 1 字", "內容 2–3 字", "內容 ≥4 字", "對照")


def kind_of(ins: str) -> str:
    if all(c in TARGET for c in ins):
        return "呃" if "呃" in ins else "其他語氣詞語助詞"
    n = sum(c not in TARGET for c in ins)
    return "內容 1 字" if n == 1 else "內容 2–3 字" if n <= 3 else "內容 ≥4 字"


def boundaries(a: str, b: str) -> list[tuple[int, str]]:
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "insert":
            out.append((i1, kind_of(b[j1:j2])))
        elif op == "equal":
            out += [(i, "對照") for i in range(i1 + 1, i2)]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-random", action="store_true")
    ap.add_argument("--random", action="store_true")
    args = ap.parse_args()
    recs = {
        f"{r['job_id']}:{r['segment_index']}": r
        for r in load_segments(DB)
        if r["processed_text"].strip()
    }
    qw = qwen_texts()
    if args.run_random:
        seen = {
            json.loads(x)["key"]
            for p in WORDS
            for x in p.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }
        con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
        pool = sorted(
            k for k in recs if k in qw and k not in seen and audio_spec(con, k) is not None
        )
        keys = sorted(random.Random(20261022).sample(pool, RANDOM_N))
        print(f"可抽的段 {len(pool)}，抽 {len(keys)}", flush=True)
        pw.OUT = RANDOM  # same decode as particle_words.py, into this file
        pw.run(keys, recs)
    rows = {}
    for path in (RANDOM,) if args.random or args.run_random else WORDS:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rows.setdefault(r["key"], r)
    stats: Counter = Counter()
    items = []  # (key, kind, break, dpc, prob, gap)
    for key, rec in sorted(rows.items()):
        words = rec["words"]
        a, apos = clauses(recs[key]["processed_text"])
        b, _ = clauses(qw[key])
        norm, idx = pw.char_map(words)
        m = {}
        for op, i1, i2, j1, _ in SequenceMatcher(None, a, norm, autojunk=False).get_opcodes():
            if op == "equal":
                m.update({i1 + k: j1 + k for k in range(i2 - i1)})
        for i, kind in boundaries(a, b):
            stats[f"{kind} 全部"] += 1
            if i == 0 or i >= len(a):
                stats[f"{kind} 段首尾"] += 1
                continue
            jl, jr = m.get(i - 1), m.get(i)
            left = idx[jl] if jl is not None else -1
            right = idx[jr] if jr is not None else -1
            if left < 0 or right < 0 or right != left + 1:
                stats[f"{kind} 對不上或同 token"] += 1
                continue
            w = words[right]
            dpc = max(w["end"] - w["start"], 0.0) / max(len(w["word"].strip()), 1)
            brk = apos[i - 1][0] != apos[i][0]
            items.append(
                (key, kind, brk, dpc, w["prob"], max(w["start"] - words[left]["end"], 0.0))
            )
    print(f"段 {len(rows)}")
    print("  類別                 全部   段首尾  對不上或同 token  可用")
    for k in KINDS:
        n = sum(x[1] == k for x in items)
        print(
            f"  {k:16} {stats[f'{k} 全部']:6d}  {stats[f'{k} 段首尾']:6d}  "
            f"{stats[f'{k} 對不上或同 token']:14d}  {n:5d}"
        )

    rng = random.Random(20261021)
    ctrl = [x for x in items if x[1] == "對照"]
    print(
        "\n右邊字（FW 在這個字界右邊的字）；AUC＝跟對照比每字秒數，以段 bootstrap 95% 區間"
        "\n  類別               個數  斷句%  每字≥0.4  每字≥0.6  每字秒(中位)  機率(中位)  停頓(中位)  AUC 每字秒"
    )
    keys = sorted({x[0] for x in items})
    for k in KINDS:
        v = [x for x in items if x[1] == k]
        if len(v) < 5:
            continue
        d = np.array([x[3] for x in v])
        auc = ""
        if k != "對照":
            boots = []
            for _ in range(500):
                cnt = Counter(rng.choice(keys) for _ in keys)
                bp = [x[3] for x in v for _ in range(cnt[x[0]])]
                bn = [x[3] for x in ctrl for _ in range(cnt[x[0]])]
                if bp and bn:
                    boots.append(pw.auc(bp, bn))
            lo, hi = np.percentile(boots, [2.5, 97.5])
            auc = f"{pw.auc(list(d), [x[3] for x in ctrl]):.2f}（{lo:.2f}–{hi:.2f}）"
        print(
            f"  {k:16} {len(v):6d}  {np.mean([x[2] for x in v]):5.0%}  {np.mean(d >= 0.4):8.0%}"
            f"  {np.mean(d >= 0.6):8.0%}  {np.median(d):12.2f}  {np.median([x[4] for x in v]):10.2f}"
            f"  {np.median([x[5] for x in v]):10.2f}  {auc}"
        )

    print("\n反過來看：右邊字被拉長的字界裡，有多少是 Qwen 在那裡多寫了字（不分類別）")
    for t in (0.4, 0.6, 0.8):
        flagged = [x for x in items if x[3] >= t]
        ins = Counter(x[1] for x in flagged if x[1] != "對照")
        n = len(flagged)
        print(
            f"  每字 ≥{t} 秒：{n} 個字界，Qwen 多寫 {sum(ins.values())}（{sum(ins.values()) / n:.0%}）："
            + "、".join(f"{k} {ins[k]}" for k in KINDS if ins[k])
        )
    # Content omissions had lower right-word probabilities than 呃 (medians above); does adding a
    # probability cut leave mostly content?
    for t, p in ((0.6, 0.7), (0.4, 0.5)):
        flagged = [x for x in items if x[3] >= t and x[4] < p]
        ins = Counter(x[1] for x in flagged if x[1] != "對照")
        n = len(flagged)
        content = sum(v for k, v in ins.items() if k.startswith("內容"))
        print(
            f"  每字 ≥{t} 秒且機率 <{p}：{n} 個字界，Qwen 多寫 {sum(ins.values())}、其中內容字 {content}："
            + "、".join(f"{k} {ins[k]}" for k in KINDS if ins[k])
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
