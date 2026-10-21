"""Audio judge on real segments: plan item B of the 2026-10-22 nightly.

B1: every severe-ranking candidate with score >= 3 (`severe/ge3.json`, written by severe_rank.py)
instead of a fixed top 30. B2: the items that were waiting for Harrison's ears: the review page's
cases (`build_audit_page.py`), the blind tier queue of 2026-10-20 (`blind_key_2026-10-20.json`) and
the segments Haiku judged FW worse on (`disagreement_judge/**/fw_bad.json`).

Each segment gets M1 (blind dictation) and M2 (judge the FW text) from the models chosen in A2.
Models without a zero-retention endpoint only get segments a PII subagent cleared
(`real/pii_ok.json`; prompt in scripts/prompts/pii-filter.md).

    uv run python experiments/audio_judge_real.py keys        # real/keys.json + real/pii_candidates.json
    uv run python experiments/audio_judge_real.py run --models ...
    uv run python experiments/audio_judge_real.py score --models ...

Outputs under data/logs/review/audio_judge/real/ (gitignored, has transcripts); printout is counts.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
import audio_judge_run as ajr  # noqa: E402
from audio_judge import DB, OUT, clip_for  # noqa: E402
from build_audit_page import seg_info  # noqa: E402

REAL = OUT / "real"
REVIEW = ROOT / "data" / "logs" / "review"
SEVERE = ("多處不符", "大部分沒說", "沒有說話")


def _con() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)


def keys() -> None:
    import build_audit_page as bap
    from source_styles import load_sources

    groups: dict[str, set[str]] = defaultdict(set)
    for x in json.loads((REVIEW / "severe" / "ge3.json").read_text(encoding="utf-8")):
        groups[x["key"]].add("B1 嚴重 ≥3")
    sources, meta = load_sources()
    con = _con()
    for c in bap.merge_cases(con, sources, meta) + bap.loop_cases(con, sources, meta):
        groups[c["key"]].add("B2 案例：" + c["group"])
    for k in json.loads((REVIEW / "severe" / "top.json").read_text(encoding="utf-8")):
        groups[k["key"]].add("B2 案例：嚴重排行前 30")
    for k in json.loads((REVIEW / "blind_key_2026-10-20.json").read_text(encoding="utf-8")):
        groups[k].add("B2 層級盲聽")
    for p in (REVIEW / "disagreement_judge").rglob("fw_bad.json"):
        for x in json.loads(p.read_text(encoding="utf-8")):
            groups[x["key"]].add("B2 Haiku 判 FW 讀錯")
    rows, cand = [], []
    for k in sorted(groups):
        info = seg_info(con, k)
        if info is None:
            continue
        rows.append({"key": k, "groups": sorted(groups[k]), "text": info["text"], "sec": info["sec"]})
        cand.append({"key": k, "text": info["text"]})
    REAL.mkdir(parents=True, exist_ok=True)
    (REAL / "keys.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (REAL / "pii_candidates.json").write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"共 {len(rows)} 段：" + "、".join(f"{g} {n}" for g, n in
                                          sorted(Counter(g for r in rows for g in r["groups"]).items())))


def jobs(models: list[str]) -> list:
    rows = json.loads((REAL / "keys.json").read_text(encoding="utf-8"))
    con = _con()
    out = []
    for r in rows:
        wav = clip_for(con, r["key"])[0]
        if wav is None:
            continue
        for m in models:
            out.append((m, "m2", r["key"], wav, r["text"]))
            out.append((m, "m1", r["key"], wav, None))
    return out


def run(models: list[str], workers: int, deadline: float) -> None:
    # models without zero retention only get keys in real/pii_ok.json (audio_judge_run.cleared)
    ajr.run(models, jobs(models), workers, deadline)


def score(models: list[str]) -> None:
    rows = json.loads((REAL / "keys.json").read_text(encoding="utf-8"))
    runs = ajr.load_runs()
    by = {(r["model"], r["mode"], r["clip"]): r for r in runs.values()}
    for m in models:
        verdicts = Counter()
        per_group = defaultdict(Counter)
        for r in rows:
            p = (by.get((m, "m2", r["key"])) or {}).get("parsed") or {}
            v = p.get("verdict") or "沒有回答"
            verdicts[v] += 1
            for g in r["groups"]:
                per_group[g][v] += 1
        print(f"{m}：{dict(verdicts)}")
        for g, c in sorted(per_group.items()):
            print(f"  {g}：{dict(c)}")


def fw_extra(heard: str, text: str) -> tuple[int, int]:
    """(Han characters of `text` the judge did not hear, Han characters of `text`), light fold."""
    import difflib

    a, b = ajr.light(text), ajr.light(heard)
    n = len(ajr.HAN.findall(a))
    same = sum(len(ajr.HAN.findall(a[i:i + size]))
               for i, _, size in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return n - same, n


def b1(model: str, target: str) -> None:
    """Severe-ranking evidence against the audio judge, score >= 3 pool.

    Targets: any = `m1_flags` (>= 2 consecutive non-filler characters differ); severe = FW wrote
    >= 3 characters the judge did not hear and they are at least half of FW's characters.
    `target`: heard (M2's heard field), m1 (blind dictation) or either (severe under one of them;
    the heard field copies FW's text on some short hallucinations)."""
    rows = json.loads((REVIEW / "severe" / "ge3.json").read_text(encoding="utf-8"))
    text = {r["key"]: r["text"] for r in json.loads((REAL / "keys.json").read_text(encoding="utf-8"))}
    runs = ajr.load_runs().values()
    m2 = {r["clip"]: r for r in runs if r["model"] == model and r["mode"] == "m2"}
    m1 = {r["clip"]: r for r in runs if r["model"] == model and r["mode"] == "m1"}
    items = []
    for r in rows:
        if r["key"] not in text:
            continue
        heards = []
        if target in ("heard", "either"):
            heards.append(((m2.get(r["key"]) or {}).get("parsed") or {}).get("heard"))
        if target in ("m1", "either"):
            heards.append(((m1.get(r["key"]) or {}).get("parsed") or {}).get("heard"))
        if any(h is None for h in heards):
            continue
        sev, any_ = False, False
        for h in heards:
            extra, n = fw_extra(h, text[r["key"]])
            sev |= extra >= 3 and extra >= 0.5 * n
            any_ |= ajr.m1_flags(h, text[r["key"]])
        items.append(dict(r, any=any_, severe=sev))
    sev = [x for x in items if x["severe"]]
    print(f"目標 {target}；分數 ≥3 共 {len(rows)} 段，{model} 有結果 {len(items)}；有錯 {sum(x['any'] for x in items)}、"
          f"嚴重（FW 多寫 ≥3 字且 ≥一半）{len(sev)}")

    def line(name, f):
        hit = [x for x in items if f(x)]
        print(f"{name} | {len(hit)} | {sum(x['severe'] for x in hit)}/{len(sev)} | "
              f"{sum(x['any'] and not x['severe'] for x in hit)} | {sum(not x['any'] for x in hit)}")

    print("證據與門檻 | 標到段數 | 抓到嚴重 | 有錯但不嚴重 | 判沒錯")
    ev = lambda x, k: x["evidence"].get(k) or 0  # noqa: E731
    for k in ("語速", "重複", "聽者", "音節"):
        for t in (3, 5, 10, 30):
            line(f"{k} ≥{t}", lambda x, k=k, t=t: ev(x, k) >= t)
    line("聽者 ≥ 一半 FW 字數", lambda x: ev(x, "聽者") >= 3 and ev(x, "聽者") >= 0.5 * x["chars"])
    line("聽者 ≥3 且另一種證據 ≥3", lambda x: ev(x, "聽者") >= 3 and any(ev(x, k) >= 3 for k in ("語速", "重複", "音節")))
    line("不看聽者，其他任一 ≥3", lambda x: any(ev(x, k) >= 3 for k in ("語速", "重複", "音節")))
    for a in (1, 2, 3):
        line(f"兩種以上證據同意 ≥{a}", lambda x, a=a: x["agree"] >= a)
    speed65 = lambda x: x["chars"] - 6.5 * x["sec"] - 2 >= 3  # noqa: E731
    line("建議：語速(上限 6.5)、重複 ≥3、音節 ≥5、聽者 ≥一半 任一", lambda x: speed65(x) or ev(x, "重複") >= 3
         or ev(x, "音節") >= 5 or (ev(x, "聽者") >= 3 and ev(x, "聽者") >= 0.5 * x["chars"]))
    print("\n語速上限（每秒字數；段的多寫字數 = 字數 − 上限×秒數 − 2，≥3 才算）")
    for cap in (5.56, 6.5, 7.56, 9, 11, 14):
        line(f"上限 {cap}", lambda x, cap=cap: x["chars"] - cap * x["sec"] - 2 >= 3)
    print("\n秒數 × 嚴重：", dict(Counter(
        ("<1" if x["sec"] < 1 else "1–3" if x["sec"] < 3 else "≥3", x["severe"]) for x in items)))


def judge_class(model: str) -> dict[str, tuple[str, bool]]:
    """key → (錯 / 乾淨 / 分歧, severe under either mode). 錯 when M2's heard field and M1 both
    differ from FW by >= 2 consecutive non-filler characters, 乾淨 when neither does."""
    text = {r["key"]: r["text"] for r in json.loads((REAL / "keys.json").read_text(encoding="utf-8"))}
    runs = ajr.load_runs().values()
    got = defaultdict(dict)
    for r in runs:
        if r["model"] == model and r["mode"] in ("m1", "m2") and r["clip"] in text:
            h = (r.get("parsed") or {}).get("heard")
            if h is not None:
                got[r["clip"]][r["mode"]] = h
    out = {}
    for k, hs in got.items():
        if len(hs) < 2:
            continue
        flags = [ajr.m1_flags(h, text[k]) for h in hs.values()]
        sev = any(e >= 3 and e >= 0.5 * n for e, n in (fw_extra(h, text[k]) for h in hs.values()))
        out[k] = ("錯" if all(flags) else "乾淨" if not any(flags) else "分歧", sev)
    return out


def b2(model: str) -> None:
    """The B2 groups against the judge, split by the frozen 9.2 tier."""
    from source_styles import load_sources

    _, meta = load_sources()
    rows = json.loads((REAL / "keys.json").read_text(encoding="utf-8"))
    jc = judge_class(model)
    print(f"{model}：M1 與主見都有結果 {len(jc)} 段；", dict(Counter(c for c, _ in jc.values())),
          f"嚴重 {sum(s for _, s in jc.values())}")
    groups = sorted({g for r in rows for g in r["groups"]})
    for g in groups:
        rs = [r for r in rows if g in r["groups"] and r["key"] in jc]
        c = Counter((meta.get(r["key"], {}).get("tier", "沒有層級"), jc[r["key"]][0]) for r in rs)
        print(f"{g}（{len(rs)}）：" + "、".join(f"{t}/{v} {n}" for (t, v), n in sorted(c.items())))


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keys")
    b = sub.add_parser("b1")
    b.add_argument("--model", default="qwen/qwen3.8-omni-flash")
    b.add_argument("--target", choices=("heard", "m1", "either"), default="heard")
    sub.add_parser("b2").add_argument("--model", default="qwen/qwen3.8-omni-flash")
    r = sub.add_parser("run")
    r.add_argument("--models", nargs="+", required=True)
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--deadline", type=float, default=1500.0)
    s = sub.add_parser("score")
    s.add_argument("--models", nargs="+", required=True)
    a = ap.parse_args()
    if a.cmd == "keys":
        keys()
    elif a.cmd == "b1":
        b1(a.model, a.target)
    elif a.cmd == "b2":
        b2(a.model)
    elif a.cmd == "run":
        run(a.models, a.workers, a.deadline)
        sys.stdout.flush()
        os._exit(0)
    else:
        score(a.models)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
