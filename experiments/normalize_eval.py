"""Compare normalisation methods for cross-source transcript comparison (2026-10-20).

docs/nightly/2026-10-20_正規化/plan.md items 2–3. A method says two texts are "the same
writing" when they are equal after it (or, for the alignment method, when no harmful edit is
left). Three evaluation sets, all fixed before the methods are compared:

- E1 synthetic (`synth`): faster-whisper texts of clean segments, each changed once in a
  known way. Writing changes (fillers, stutter, glyphs, simplified script, pronoun, 的得地,
  particles, numerals, width and case, punctuation) should stay the same; content changes
  (another character, a homophone, a dropped or added character, two words swapped, another
  number, another person) should not. Homophones are kept apart: same sound, different word
- E2 real pairs (`judge-build` / `judge-score`): every pair of sources that still differs
  after the light fold (NFKC, spaces, punctuation, s2t), judged by a Claude subagent (prompt in
  `scripts/prompts/normalize-judge.md`) as 等價／同音異字／聽法不同／判斷不了
- E3 negative control: the strong-error segments (frozen tier `strong`), faster-whisper
  against every listener; none should become the same

Files go to `data/logs/review/normalize/` (gitignored, they contain transcripts); the terminal
gets counts only.

    uv run --with pypinyin python experiments/normalize_eval.py synth
    uv run --with pypinyin python experiments/normalize_eval.py compare
    uv run --with pypinyin python experiments/normalize_eval.py judge-build --size 110
    uv run --with pypinyin python experiments/normalize_eval.py judge-score
    uv run --with pypinyin python experiments/normalize_eval.py tiers
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from source_styles import light, load_sources  # noqa: E402

from asr_input.eval import diagnose  # noqa: E402
from asr_input.eval.metrics import loose_text  # noqa: E402
from asr_input.eval.normalize import STEPS, normalize  # noqa: E402

OUT = ROOT / "data" / "logs" / "review" / "normalize"

# 2026-10-22: 「只差寫法」 renamed 「等價」; result files written before that keep the old label
OLD_LABELS = {"只差寫法": "等價"}
SEED = 20261020
S2T = opencc.OpenCC("s2t").convert
S2TW = opencc.OpenCC("s2tw").convert
T2S = opencc.OpenCC("t2s").convert
WRITING = (
    "add_filler add_filler_latin del_filler stutter stutter_filler glyph simplified pronoun "
    "de particle numeral width_case punct_space"
).split()
CONTENT = "sub_random sub_homophone del_char ins_char swap num_change person".split()
NUM_PAIRS = [
    ("第三個", "第3個"),
    ("二十五分鐘", "25分鐘"),
    ("兩千塊", "2000塊"),
    ("百分之三十", "30%"),
    ("二零二六年", "2026年"),
    ("十點半", "10點半"),
    ("一百零五頁", "105頁"),
]
NUM_WRONG = [
    ("第三個", "第4個"),
    ("二十五分鐘", "15分鐘"),
    ("兩千塊", "200塊"),
    ("百分之三十", "13%"),
    ("二零二六年", "2025年"),
    ("十點半", "11點半"),
    ("一百零五頁", "150頁"),
]
LATIN_PAIRS = [("Python", "python"), ("ＡＰＩ", "API"), ("GitHub", "github"), ("ＶＡＤ", "vad")]
FILLERS = "呃嗯啊"
GLYPH_BACK = {"為": "爲", "裡": "裏", "才": "纔", "著": "着", "台": "臺", "群": "羣"}
PROTECT = set("呃嗯啊哦喔哎欸誒唉呀耶哼嘿噢喂哈嗎嘛吧啦了呢囉咧嘞唷吶的得地他她它")
HAN = re.compile(r"[一-鿿]")
HAN4 = re.compile(r"[一-鿿]{4}")


def make_pinyin():
    from pypinyin import lazy_pinyin

    return lambda s: lazy_pinyin(s, errors="ignore")


# --- E1 --------------------------------------------------------------------------------


def _positions(t: str) -> list[int]:
    return [i for i, ch in enumerate(t) if HAN.match(ch) and ch not in PROTECT]


def _gaps(t: str) -> list[int]:
    return [i for i in range(1, len(t)) if HAN.match(t[i - 1]) and HAN.match(t[i])]


def transform(kind: str, t: str, rng: random.Random, chars: list[str], by_sound) -> tuple:
    """(a, b) or None when the text has nothing to change for this kind."""
    pos, gaps = _positions(t), _gaps(t)
    if kind == "add_filler" and gaps:
        i = rng.choice(gaps)
        return t, t[:i] + rng.choice(FILLERS) + t[i:]
    if kind == "add_filler_latin" and gaps:
        i = rng.choice(gaps)
        return t, t[:i] + " uh " + t[i:]
    if kind == "del_filler":
        idx = [i for i, ch in enumerate(t) if ch in "呃嗯啊哦喔欸"]
        if idx:
            i = rng.choice(idx)
            return t, t[:i] + t[i + 1 :]
    if kind == "stutter" and pos:
        i = rng.choice(pos)
        n = rng.choice((1, 2))
        piece = t[i : i + n]
        if HAN.fullmatch(piece * 1) or len(piece) == 1:
            return t, t[: i + n] + piece + t[i + n :]
    if kind == "stutter_filler" and pos:
        i = rng.choice(pos)
        return t, t[: i + 1] + rng.choice(FILLERS) + t[i:]
    if kind == "glyph":
        idx = [i for i, ch in enumerate(t) if ch in GLYPH_BACK]
        if idx:
            i = rng.choice(idx)
            return t, t[:i] + GLYPH_BACK[t[i]] + t[i + 1 :]
    if kind == "simplified":
        s = T2S(t)
        if s != t:
            return t, s
    if kind == "pronoun" and "他" in t:
        i = rng.choice([i for i, ch in enumerate(t) if ch == "他"])
        return t, t[:i] + rng.choice("她它") + t[i + 1 :]
    if kind == "de":
        idx = [i for i, ch in enumerate(t) if ch == "的"]
        if idx:
            i = rng.choice(idx)
            return t, t[:i] + rng.choice("得地") + t[i + 1 :]
    if kind == "particle":
        return t, t.rstrip("。？！，") + rng.choice(("啦", "吧", "了", "呢"))
    if kind in ("numeral", "num_change") and gaps:
        k = rng.randrange(len(NUM_PAIRS))
        cn, ar = (NUM_PAIRS if kind == "numeral" else NUM_WRONG)[k]
        i = rng.choice(gaps)
        return t[:i] + cn + t[i:], t[:i] + ar + t[i:]
    if kind == "width_case" and gaps:
        x, y = rng.choice(LATIN_PAIRS)
        i = rng.choice(gaps)
        return t[:i] + x + t[i:], t[:i] + y + t[i:]
    if kind == "punct_space" and gaps:
        b = t
        for i in sorted(rng.sample(gaps, min(2, len(gaps))), reverse=True):
            b = b[:i] + rng.choice(("，", " ", "、", "……")) + b[i:]
        return t, b
    if kind == "sub_random" and pos:
        i = rng.choice(pos)
        for _ in range(20):
            c = rng.choice(chars)
            if c != t[i] and c not in PROTECT and S2T(c) != S2T(t[i]):
                return t, t[:i] + c + t[i + 1 :]
    if kind == "sub_homophone" and pos:
        for _ in range(20):
            i = rng.choice(pos)
            same = [c for c in by_sound.get(by_sound["_py"](t[i]), ()) if c != t[i]]
            same = [c for c in same if T2S(c) != T2S(t[i]) and c not in PROTECT]
            if same:
                return t, t[:i] + rng.choice(same) + t[i + 1 :]
    if kind == "del_char" and pos:
        i = rng.choice(pos)
        return t, t[:i] + t[i + 1 :]
    if kind == "ins_char" and gaps:
        i = rng.choice(gaps)
        for _ in range(20):
            c = rng.choice(chars)
            if c not in PROTECT and c != t[i - 1] and c != t[i]:
                return t, t[:i] + c + t[i:]
    if kind == "swap":
        cand = [i for i in range(len(t) - 3) if HAN4.fullmatch(t[i : i + 4]) and t[i : i + 2] != t[i + 2 : i + 4]]
        if cand:
            i = rng.choice(cand)
            return t, t[:i] + t[i + 2 : i + 4] + t[i : i + 2] + t[i + 4 :]
    if kind == "person" and "他" in t:
        i = rng.choice([i for i, ch in enumerate(t) if ch == "他"])
        return t, t[:i] + rng.choice("我你") + t[i + 1 :]
    return None


def synth(per_kind: int) -> None:
    sources, meta = load_sources()
    base = [
        s["fw"]
        for k, s in sources.items()
        if meta[k]["tier"] == "clean" and len(HAN.findall(s.get("fw") or "")) >= 6
    ]
    rng = random.Random(SEED)
    py = make_pinyin()
    chars = sorted({ch for t in base for ch in t if HAN.match(ch)})
    by_sound: dict = defaultdict(list)
    for ch in chars:
        by_sound[py(ch)[0] if py(ch) else ""].append(ch)
    by_sound["_py"] = lambda c: (py(c) or [""])[0]
    items = []
    for kind in WRITING + CONTENT:
        order = base[:]
        rng.shuffle(order)
        made = 0
        for t in order:
            pair = transform(kind, t, rng, chars, by_sound)
            if pair is None or pair[0] == pair[1]:
                continue
            expect = "same" if kind in WRITING else "homophone" if kind == "sub_homophone" else "diff"
            items.append({"kind": kind, "expect": expect, "a": pair[0], "b": pair[1]})
            made += 1
            if made == per_kind:
                break
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "e1_synth.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"E1 {len(items)} 對：" + "、".join(f"{k} {v}" for k, v in Counter(i['kind'] for i in items).items()))


# --- methods ---------------------------------------------------------------------------


def methods(pinyin) -> dict:
    def eq(f):
        return lambda a, b: f(a) == f(b)

    def ablate(step):
        rest = tuple(s for s in STEPS if s != step)
        return eq(lambda t: normalize(t, S2T, rest))

    def hybrid(a, b):
        x, y = normalize(a, S2T), normalize(b, S2T)
        return x == y or diagnose.harmful_share(x, y) == 0

    def sound(a, b):
        x, y = normalize(a, S2T), normalize(b, S2T)
        return x == y or pinyin(x) == pinyin(y) and len(x) == len(y)

    out = {
        "M0 canon": eq(lambda t: diagnose.canon(t, S2T)),
        "M1 loose_text": eq(lambda t: loose_text(t, S2T)),
        "M2 diagnose 對齊分類": lambda a, b: diagnose.pair_tags(a, b, S2T)["harmful"] == 0,
        "M3 步驟式（s2t）": eq(lambda t: normalize(t, S2T)),
        "M3 步驟式（s2tw）": eq(lambda t: normalize(t, S2TW)),
        "M3 步驟式（轉簡）": eq(lambda t: normalize(t, T2S)),
        "M5 步驟式＋對齊分類": hybrid,
        "M4 步驟式＋拼音（聲音層）": sound,
    }
    for s in STEPS:
        out[f"  M3 拿掉 {s}"] = ablate(s)
    return out


def compare() -> None:
    pinyin = make_pinyin()
    ms = methods(pinyin)
    e1 = [json.loads(x) for x in (OUT / "e1_synth.jsonl").read_text(encoding="utf-8").splitlines()]
    kinds = WRITING + CONTENT
    print("E1：判成相同的比例（寫法類應 100%，內容類應 0%；sub_homophone 只有聲音層應判相同）\n")
    print("方法".ljust(22) + " 寫法 內容 " + " ".join(k[:6].rjust(6) for k in kinds))
    for name, f in ms.items():
        by = defaultdict(list)
        for it in e1:
            by[it["kind"]].append(f(it["a"], it["b"]))
        w = sum(sum(by[k]) for k in WRITING) / sum(len(by[k]) for k in WRITING)
        c = sum(sum(by[k]) for k in CONTENT if k != "sub_homophone") / sum(
            len(by[k]) for k in CONTENT if k != "sub_homophone"
        )
        cells = " ".join(f"{100 * sum(by[k]) / len(by[k]):6.0f}" if by[k] else "     -" for k in kinds)
        print(f"{name:22} {100 * w:4.0f} {100 * c:4.0f} {cells}")

    sources, meta = load_sources()
    print("\nE3：強錯段 FW 對各聽者，被判成相同的對數（應為 0）")
    strong = [
        (s["fw"], s[k])
        for key, s in sources.items()
        if meta[key]["tier"] == "strong"
        for k in ("qw", "aa", "f3")
        if k in s and "fw" in s
    ]
    for name, f in ms.items():
        print(f"  {name:22} {sum(f(a, b) for a, b in strong)}／{len(strong)}")

    print("\n真實資料：每對來源判成相同的對數（越多代表消掉越多寫法差，但要跟 E2 一起看）")
    pair_names = [p for p in itertools.combinations(("fw", "fr", "qw", "aa", "f3"), 2)]
    for name, f in ms.items():
        cells = []
        for s, t in pair_names:
            got = [f(v[s], v[t]) for v in sources.values() if s in v and t in v]
            cells.append(f"{s}-{t} {sum(got)}/{len(got)}")
        print(f"  {name:22} " + "  ".join(cells))

    path = OUT / "e2_answers.json"
    if path.exists():
        e2 = json.loads(path.read_text(encoding="utf-8"))
        for it in e2:
            it["label"] = OLD_LABELS.get(it["label"], it["label"])
        print("\nE2：AI 判的真實對（等價的應判相同，其他應判不同）")
        labels = ("等價", "同音異字", "聽法不同", "判斷不了")
        for name, f in ms.items():
            got = defaultdict(lambda: [0, 0])
            for it in e2:
                got[it["label"]][0] += f(it["a"], it["b"])
                got[it["label"]][1] += 1
            print(
                f"  {name:22} "
                + "  ".join(f"{lab} {got[lab][0]}/{got[lab][1]}" for lab in labels if got[lab][1])
            )


# --- tiers (item 4) ---------------------------------------------------------------------


def tier_moves() -> None:
    from disagreement_patterns import loose
    from second_listener import norm

    from asr_input.eval.consensus import tier

    sources, meta = load_sources()
    m3 = lambda t: normalize(t, S2T)  # noqa: E731
    variants = {
        "9.2 正規化，QW＋AA（回歸檢查）": (norm, loose, ("qw", "aa")),
        "9.2 正規化，QW＋AA＋F3": (norm, loose, ("qw", "aa", "f3")),
        "步驟式，QW＋AA": (m3, None, ("qw", "aa")),
        "步驟式，QW＋AA＋F3": (m3, None, ("qw", "aa", "f3")),
    }
    for name, (f, lo, names) in variants.items():
        moved = Counter()
        same = 0
        for key, s in sources.items():
            t = tier(s.get("fw"), {k: s.get(k) for k in names}, f, lo, required="qw")
            if t == meta[key]["tier"]:
                same += 1
            else:
                moved[f"{meta[key]['tier']}→{t}"] += 1
        print(f"{name}：{same}／{len(sources)} 段層級不變；" + "、".join(f"{k} {n}" for k, n in moved.most_common()))


# --- E2 --------------------------------------------------------------------------------


def judge_build(size: int, n: int | None) -> None:
    sources, meta = load_sources()
    rng = random.Random(SEED)
    real = []
    for key, s in sources.items():
        for a, b in itertools.combinations([k for k in ("fw", "qw", "aa", "f3") if k in s], 2):
            if light(s[a]) == light(s[b]):
                continue
            real.append({"key": key, "pair": f"{a}-{b}", "a": s[a], "b": s[b], "kind": "real"})
    e1 = [json.loads(x) for x in (OUT / "e1_synth.jsonl").read_text(encoding="utf-8").splitlines()]
    k = max(1, round(len(real) * 0.04))
    pos = [it for it in e1 if it["expect"] == "same" and it["kind"] != "punct_space"]
    neg = [it for it in e1 if it["kind"] in ("sub_random", "del_char", "ins_char", "swap")]
    ctrl = [it | {"kind": "positive"} for it in rng.sample(pos, k)] + [
        it | {"kind": "negative"} for it in rng.sample(neg, k)
    ]
    items = real + ctrl
    rng.shuffle(items)
    items = items[:n] if n else items
    key = {}
    batches = defaultdict(list)
    for i, it in enumerate(items):
        qid = f"n{i:04d}"
        flip = rng.random() < 0.5
        a, b = (it["b"], it["a"]) if flip else (it["a"], it["b"])
        batches[i // size].append({"id": qid, "A": a, "B": b})
        key[qid] = {"kind": it["kind"], "key": it.get("key"), "pair": it.get("pair"), "a": a, "b": b}
    for old in OUT.glob("e2_batch_*.jsonl"):
        old.unlink()
    for b, qs in batches.items():
        with (OUT / f"e2_batch_{b:02d}.jsonl").open("w", encoding="utf-8") as f:
            for q in qs:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
    (OUT / "e2_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds = Counter(it["kind"] for it in items)
    print(f"E2 {len(items)} 題（實際 {kinds['real']}、陽性 {kinds['positive']}、陰性 {kinds['negative']}），{len(batches)} 批")


def judge_score() -> None:
    key = json.loads((OUT / "e2_key.json").read_text(encoding="utf-8"))
    ans = {}
    for p in sorted(OUT.glob("e2_answer_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                a = json.loads(line)
                a["label"] = OLD_LABELS.get(a.get("label"), a.get("label"))
                ans[a["id"]] = a
    labels = ("等價", "同音異字", "聽法不同", "判斷不了")
    bad = [q for q, a in ans.items() if a.get("label") not in labels]
    print(f"{len(key)} 題，回答 {len(ans)}，缺 {len(set(key) - set(ans))}，選項外 {len(bad)}")
    for kind in ("positive", "negative"):
        c = Counter(ans[q]["label"] for q, v in key.items() if v["kind"] == kind and q in ans)
        print(f"  {kind}：" + "、".join(f"{k} {n}" for k, n in c.most_common()))
    real = [
        {"label": ans[q]["label"], "kinds": ans[q].get("kinds", []), "a": v["a"], "b": v["b"], "pair": v["pair"], "key": v["key"]}
        for q, v in key.items()
        if v["kind"] == "real" and q in ans and ans[q].get("label") in labels
    ]
    c = Counter(r["label"] for r in real)
    print("  實際：" + "、".join(f"{k} {n}" for k, n in c.most_common()))
    (OUT / "e2_answers.json").write_text(json.dumps(real, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("synth", "compare", "judge-build", "judge-score", "tiers"))
    ap.add_argument("--per-kind", type=int, default=40)
    ap.add_argument("--size", type=int, default=110)
    ap.add_argument("--n", type=int)
    args = ap.parse_args()
    if args.step == "synth":
        synth(args.per_kind)
    elif args.step == "compare":
        compare()
    elif args.step == "judge-build":
        judge_build(args.size, args.n)
    elif args.step == "tiers":
        tier_moves()
    else:
        judge_score()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
