"""Text diagnostics of the listener disagreements, per topic and tier (2026-10-20).

docs/error-labels-plan.md 9.6. Inputs: the scan results of `scan_short_segments.py` (Qwen,
AssemblyAI) and the third listener of `listener_checks.py` (fish-audio, on every tier but
clean, plus 20 clean). Tags come from `asr_input.eval.diagnose`; the tiers are the frozen ones
of 9.2 (`label_tiers.tiers`), nothing is changed here.

Topics (rows of the tables, columns are tiers, a cell counts segments):
A 只差寫法: a listener differs from faster-whisper only by glyph／harmless classes／sound, or in
  another script altogether
B 段的性質: short, kana, other scripts, interjections only, a listener heard nothing
C FW 失效型: `disagreement_patterns.classify` against Qwen
D 三家一致結構: listeners that agree with faster-whisper, and the most listeners behind one
  other answer
E 錯在哪: position of the harmful edits against Qwen (texts of >= 4 characters)
F 建議裁定〔建議〕: one verdict per segment from the tags, first rule that matches:
  1. 相同：every listener equal to faster-whisper after `diagnose.canon`
  2. 只差寫法：every text that has words is interjections only, or every listener is
     same／harmless／glyph against faster-whisper
  3. FW 多數：more than half of the listeners agree with faster-whisper
  4. FW 多寫字：faster-whisper wrote words, every listener only interjections or nothing
  5. 強錯：no listener agrees and two listeners agree on another answer
  6. 跨文字：no listener agrees and at least one wrote another script (text cannot decide)
  7. 未定
Also the recount of the tiers with the Taiwan glyph fold after `norm` (the 因爲／因為 gap).

Terminal and docs get counts only. Per-segment rows with transcripts go to
`data/logs/review/diagnosis_<date>.json` and a local page `diagnosis_<date>.html` (charts,
click a cell to filter, text search); both gitignored.

Pinyin needs `pypinyin`, which is not a project dependency:
    uv run --with pypinyin python experiments/three_way_diagnosis.py
"""

from __future__ import annotations

import datetime
import html
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from disagreement_patterns import classify, prompt_words  # noqa: E402
from label_tiers import TIER_ORDER, counts, pinyin, tiers  # noqa: E402
from listener_checks import RESULTS, THIRD  # noqa: E402
from outlier_vs_listener import FIRST, SECOND  # noqa: E402
from scan_short_segments import OUT_DIR, has_text, load_results, population  # noqa: E402
from second_listener import DB, _s2t, norm  # noqa: E402

from asr_input.eval.consensus import distance as norm_distance  # noqa: E402
from asr_input.eval.consensus import tier as norm_tier  # noqa: E402
from asr_input.eval.diagnose import canon, segment_tags  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.eval.harmless import HARMLESS  # noqa: E402
from asr_input.processing.tw_glyphs import TW_GLYPHS  # noqa: E402

LIMIT = 747
REVIEW = ROOT / "data" / "logs" / "review"
NAMES = {"qw": "Qwen", "aa": "AssemblyAI", "f3": "fish-audio"}
VERDICTS = ["相同", "只差寫法", "FW 多數", "FW 多寫字", "強錯", "跨文字", "未定"]
MEANING = ["意思一樣", "多數一樣", "差一點", "意思不同", "判斷不了", "沒判過"]
SEMANTIC = REVIEW / "semantic" / "meaning.json"
_GLYPHS = str.maketrans(TW_GLYPHS)


def _new_norm(text: str) -> str:
    return normalize(text, _s2t)


def verdict(t: dict) -> str:
    p = t["pairs"].values()
    if not p:
        return "未定"
    if all(x["same"] for x in p):
        return "相同"
    if t["all_interjection"] or (p and all(x["same"] or x["harmless"] for x in p)):
        return "只差寫法"
    if t["fw_support"] * 2 > t["listeners"]:
        return "FW 多數"
    if t["listeners_interjection"]:
        return "FW 多寫字"
    if t["fw_support"] == 0 and t["best_answer"] >= 2:
        return "強錯"
    if t["fw_support"] == 0 and any(x["script"] for x in p):
        return "跨文字"
    return "未定"


def meaning_verdict(r: dict, judged: dict | None) -> tuple[str, list[str]]:
    """Verdict from meaning (9.7)〔建議〕 and the per-listener answers it used.

    A listener agrees in meaning when the rules found no harmful edit (same or writing only)
    or the judge said 一樣; 差一點／同音字 is near; 不同 differs. With L listeners:
    all agree -> 意思一樣; more than half agree -> 多數一樣; more than half agree or near ->
    差一點; more than half differ -> 意思不同; otherwise 判斷不了.
    """
    pairs = r["tags"]["pairs"]
    if not pairs:
        return "沒判過", []
    got = []
    for n, p in pairs.items():
        if p["harmful"] == 0:
            got.append("一樣")
        elif judged and n in judged:
            got.append(judged[n]["meaning"])
        else:
            return "沒判過", []
    agree = got.count("一樣")
    near = got.count("差一點") + got.count("同音字")
    big = len(got)
    if agree == big:
        return "意思一樣", got
    if agree * 2 > big:
        return "多數一樣", got
    if (agree + near) * 2 > big:
        return "差一點", got
    if got.count("不同") * 2 > big:
        return "意思不同", got
    return "判斷不了", got


def order(topic: str, tab) -> list[str]:
    if topic.startswith("F"):
        return [v for v in VERDICTS if v in tab]
    if topic.startswith("G"):
        return [v for v in MEANING if v in tab]
    if topic.startswith("D"):
        return sorted(tab)
    return sorted(tab, key=lambda x: -sum(tab[x].values()))


def topic_rows(r: dict) -> dict[str, list[str]]:
    """Topic -> tags of one segment (a segment can carry several tags in A and B)."""
    pairs = r["tags"]["pairs"]
    a = []
    for key in ("glyph", "harmless", "sound", "script", "empty"):
        who = [NAMES[n] for n, p in pairs.items() if p[key]]
        if who:
            a.append(f"{key}（任一家）")
            if len(who) == len(pairs):
                a.append(f"{key}（每一家）")
    t = r["tags"]
    b = [k for k in ("short", "kana", "other_script", "all_interjection") if t[k]]
    if t["listeners_interjection"]:
        b.append("listeners_interjection")
    if any(p["empty"] for p in pairs.values()):
        b.append("有聽者空白")
    d = [
        f"FW 得 {t['fw_support']}／{t['listeners']} 票",
        f"別的答案最多 {t['best_answer']} 家",
    ]
    e = []
    q = pairs.get("qw")
    if q and q["position"] and max(len(r["canon_fw"]), len(r["canon_qw"])) >= 4:
        e.append(q["position"])
    return {
        "A 只差寫法": a,
        "B 段的性質": b,
        "C FW 失效型": [r["type"]] if r["type"] else [],
        "D 三家一致結構": d,
        "E 錯在哪（對 Qwen，≥ 4 字）": e,
        "F 建議裁定": [r["verdict"]],
        "G 語意裁定": [r["meaning"]],
        "H 每家的語意判斷": sorted(set(r["answers"])),
        "I 意思不同時誰讀得通": r["fluent"],
    }


def main() -> int:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[:LIMIT]
    conn.close()
    first, second = load_results(OUT_DIR / FIRST), load_results(OUT_DIR / SECOND)
    third = load_results(RESULTS / f"third__{THIRD.replace('/', '__')}.jsonl")
    tier = tiers(items, first, second)
    words = prompt_words()
    if pinyin is None:
        print("沒有 pypinyin：sound 標籤一律不成立\n")

    glyph_t = tiers(items, first, second, f=lambda s: norm(s).translate(_GLYPHS))
    moved = Counter(f"{tier[k]}→{glyph_t[k]}" for k in tier if tier[k] != glyph_t[k])
    print("層級（9.2，凍結）：" + counts(tier))
    print(
        "norm 後補台灣字形再算一次：層級改變 "
        + ("、".join(f"{k} {v}" for k, v in moved.most_common()) or "無")
        + "（spelling 那一步只在 f is norm 時跑，所以 spelling→strong 是比較方式造成的，不算）"
    )

    semantic = (
        json.loads(SEMANTIC.read_text(encoding="utf-8"))["pairs"] if SEMANTIC.exists() else {}
    )
    if not semantic:
        print(
            "沒有 semantic/meaning.json：G、H、I 一律沒判過（先跑 experiments/semantic_match.py）"
        )
    rows = []
    for it in items:
        k = it["key"]
        lis = {
            n: (res[k]["text"] if has_text(res, k) else None)
            for n, res in (("qw", first), ("aa", second), ("f3", third))
            if k in res
        }
        t = segment_tags(it["local"], lis, it["audio_sec"], _s2t, pinyin=pinyin)
        err = tier[k] not in ("clean", "none")
        r = {
            "key": k,
            "tier": tier[k],
            "sec": round(it["audio_sec"], 2),
            "fw": it["local"],
            **{n: lis.get(n) for n in NAMES},
            "canon_fw": canon(it["local"], _s2t),
            "canon_qw": canon(lis.get("qw"), _s2t),
            "type": classify(it["local"], lis["qw"], words) if err and lis.get("qw") else None,
            "tags": t,
        }
        # 2026-10-20 正規化任務第 4 項: new normalisation, every listener that has text (QW, AA, F3)
        r["tier_new"] = norm_tier(it["local"], lis, _new_norm, required="qw")
        r["nd"] = {
            n: round(norm_distance(it["local"], v, _new_norm), 2)
            for n, v in lis.items()
            if v is not None
        }
        r["verdict"] = verdict(t)
        old = segment_tags(it["local"], lis, it["audio_sec"], _s2t, pinyin=pinyin, skip=HARMLESS)
        r["verdict_old"] = verdict(old)
        judged = semantic.get(k)
        r["meaning"], r["answers"] = meaning_verdict(r, judged)
        r["fluent"] = sorted(
            {v["fluent"] for v in (judged or {}).values() if v["meaning"] == "不同" and v["fluent"]}
        )
        r["topics"] = topic_rows(r)
        rows.append(r)

    new_moves = Counter(f"{r['tier']}→{r['tier_new']}" for r in rows if r["tier"] != r["tier_new"])
    print(
        "新正規化、QW＋AA＋F3 重算層級（不改凍結）：改變 "
        + ("、".join(f"{k} {v}" for k, v in new_moves.most_common()) or "無")
    )
    shift = Counter(
        f"{r['tier']}：{r['verdict_old']}→{r['verdict']}"
        for r in rows
        if r["verdict_old"] != r["verdict"]
    )
    print(
        "加上語尾助詞、的得地之後裁定改變："
        + ("、".join(f"{k} {v}" for k, v in shift.most_common()) or "無")
    )

    tables: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for r in rows:
        for topic, tags in r["topics"].items():
            for tag in tags:
                tables[topic][tag][r["tier"]] += 1
    size = Counter(r["tier"] for r in rows)
    cols = [t for t in TIER_ORDER if size[t]]
    third_n = Counter(r["tier"] for r in rows if r["f3"] is not None)
    print("有第三聽者的段：" + "、".join(f"{t} {third_n[t]}／{size[t]}" for t in cols))
    for topic, tab in tables.items():
        print(f"\n== {topic} ==")
        print(f"  {'':26}" + "".join(f"{c:>15}" for c in cols))
        for tag in order(topic, tab):
            print(f"  {tag:26}" + "".join(f"{tab[tag][c]:>15}" for c in cols))

    date = datetime.date.today()
    REVIEW.mkdir(parents=True, exist_ok=True)
    out = REVIEW / f"diagnosis_{date}.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    page = REVIEW / f"diagnosis_{date}.html"
    page.write_text(render(rows, tables, cols, size, moved), encoding="utf-8")
    print(f"\n寫到 {out.relative_to(ROOT)}、{page.relative_to(ROOT)}")
    return 0


def render(rows, tables, cols, size, moved) -> str:
    def heat(topic: str, tab) -> str:
        head = "".join(
            f"<th>{TIER_ZH.get(c, c)}<br><small>{c}，{size[c]} 段</small></th>" for c in cols
        )
        body = []
        for tag in order(topic, tab):
            cells = []
            for c in cols:
                n = tab[tag][c]
                share = n / size[c] if size[c] else 0
                cells.append(
                    f'<td class="cell" style="--a:{share:.3f}" data-topic="{html.escape(topic)}" '
                    f'data-tag="{html.escape(tag)}" data-tier="{c}">{n or ""}</td>'
                )
            body.append(f"<tr><th class='tag'>{html.escape(tag)}</th>{''.join(cells)}</tr>")
        return (
            f"<section><h2>{html.escape(topic)}</h2><table class='heat'><tr><th></th>{head}</tr>"
            + "".join(body)
            + "</table></section>"
        )

    def stacked(topic: str, labels: list[str]) -> str:
        """Share of each label per tier as stacked bars."""
        colors = ["#9fb7e8", "#5b8def", "#46a36b", "#c8a23a", "#d9772b", "#d1495b", "#8a8f98"]
        vt = tables[topic]
        bars = []
        w = 540
        for i, c in enumerate(cols):
            x = 0.0
            y = 10 + i * 28
            bars.append(f'<text x="0" y="{y + 15}" class="lbl">{TIER_ZH.get(c, c)}</text>')
            for v, col in zip(labels, colors, strict=False):
                n = vt[v][c]
                if not n:
                    continue
                bw = w * n / size[c]
                bars.append(
                    f'<rect x="{150 + x:.1f}" y="{y}" width="{bw:.1f}" height="20" fill="{col}">'
                    f"<title>{c}／{v}：{n}</title></rect>"
                )
                if bw > 22:
                    bars.append(f'<text x="{150 + x + 4:.1f}" y="{y + 15}" class="in">{n}</text>')
                x += bw
        legend = "".join(
            f'<span><i style="background:{c}"></i>{v}</span>'
            for v, c in zip(labels, colors, strict=False)
        )
        return (
            f"<section><h2>{html.escape(topic)} × 層級（比例）</h2>"
            f'<svg viewBox="0 0 700 {20 + len(cols) * 28}" class="bars">{"".join(bars)}</svg>'
            f'<div class="legend">{legend}</div></section>'
        )

    # rule verdict against meaning verdict, all tiers together
    cross = Counter((r["verdict"], r["meaning"]) for r in rows)
    used = [m for m in MEANING if any(cross[(v, m)] for v in VERDICTS)]
    xt = (
        "<section><h2>規則裁定 × 語意裁定（全部層級）</h2><table><tr><th></th>"
        + "".join(f"<th>{m}</th>" for m in used)
        + "</tr>"
        + "".join(
            f"<tr><th class='tag'>{v}</th>"
            + "".join(f"<td>{cross[(v, m)] or ''}</td>" for m in used)
            + "</tr>"
            for v in VERDICTS
        )
        + "</table></section>"
    )
    svg = stacked("F 建議裁定", VERDICTS) + stacked("G 語意裁定", MEANING) + xt
    data = json.dumps(
        [
            {
                "key": r["key"][:8] + r["key"][r["key"].rfind(":") :],
                "tier": r["tier"],
                "tier_new": r["tier_new"],
                "nd": r["nd"],
                "sec": r["sec"],
                "verdict": r["verdict"],
                "meaning": r["meaning"],
                "topics": r["topics"],
                "fw": r["fw"],
                "qw": r["qw"],
                "aa": r["aa"],
                "f3": r["f3"],
                "h": {n: round(p["harmful"], 2) for n, p in r["tags"]["pairs"].items()},
            }
            for r in rows
        ],
        ensure_ascii=False,
    )
    moves = "、".join(f"{k} {v}" for k, v in moved.most_common()) or "無"
    return TEMPLATE.format(
        svg=svg,
        heat="".join(heat(t, tab) for t, tab in tables.items()),
        data=data.replace("</", "<\\/"),
        moves=html.escape(moves),
        tiers="".join(f"<option>{c}</option>" for c in cols),
        verdicts="".join(f"<option>{v}</option>" for v in VERDICTS),
        meanings="".join(f"<option>{v}</option>" for v in MEANING),
        glossary=GLOSSARY,
        n=len(rows),
    )


TIER_ZH = {
    "strong": "強錯",
    "split": "錯，答案未定",
    "boundary_error": "邊界（錯）",
    "spelling": "寫法誤標",
    "clean": "乾淨",
    "boundary_other": "邊界（其他）",
    "one": "單一聽者",
    "none": "沒結果",
}

# Top of the page: the terms and the mechanisms that can change how the page reads. Harrison
# asked for it on 2026-10-20 (docs/error-labels-plan.md 9.7); this is the only copy, the docs
# point here. Counts are those of the frozen tiers (9.2).
GLOSSARY = """<section class="intro"><h2>看之前先讀</h2>
<h3>這頁在做什麼</h3>
<p>tray 的 747 段錄音，把 FW 寫的字跟另外三個辨識器（下面叫「聽者」）寫的字比對，想在不靠耳朵的情況下，
從文字判斷 FW 哪些段寫錯。全部只看文字，沒有人聽過。目標是「意思一樣就算一致」，
所以語助詞、字形、數字寫法、中英寫法這些差別不算錯。</p>
<h3>四家</h3>
<ul><li><b>FW</b>：faster-whisper，tray 實際輸出的文字，被檢查的對象</li>
<li><b>QW</b>：Qwen3-ASR；<b>AA</b>：AssemblyAI；<b>F3</b>：fish-audio（第三聽者）</li>
<li>聽者也是機器，也會錯，沒有一家是標準答案。QW、AA 每段都有；F3 補在乾淨以外的層級，乾淨只有 20 段有</li></ul>
<h3>差異比例（逐段表每家文字下面的灰色數字）</h3>
<p>兩份文字先統一寫法（簡轉繁、去標點、統一字形），逐字對齊，數出「不是只差寫法」的字有幾個，
除以較長那份的字數。0 是一樣或只差寫法，0.5 大約一半的字不同，1 是完全不同。</p>
<p>「／新」後面的數字、層級欄的「新：」是 2026-10-20 正規化任務的版本（<code>asr_input.eval.normalize</code>）：
先刪語助詞、語尾助詞、口吃重複，統一字形、他她它、的得地、中文數字，再逐字算「不同的字÷較長那份的字數」，
不再分哪些差異無害。新層級用所有有字的聽者（QW、AA，有 F3 的段也算進去），沒有「寫法誤標」那一步。
只是並列參考，凍結的層級沒改。</p>
<h3>層級：8 種，不是 4 種</h3>
<p>2026-10-20 凍結，只用 QW、AA 兩家算：差異比例 ≥ 0.5 就算那家不同意 FW。8 種可以看成「算錯的 4 種」加
「不算錯的 4 種」。「門檻 0.4–0.6 都一樣」是把 0.5 換成 0.4、0.6 重算，結果不變；判斷順序是先看門檻會不會變，
再看放寬寫法。</p>
<table class="def"><tr><th>層級</th><th>代號</th><th>條件</th><th>段數</th></tr>
<tr><td colspan="4" class="grp">算錯的</td></tr>
<tr><td>強錯</td><td>strong</td><td>兩家都不同意 FW、兩家彼此同意；換門檻、放寬寫法後都還是錯</td><td>45</td></tr>
<tr><td>錯，答案未定</td><td>split</td><td>同上，但兩家彼此也不同（都說 FW 錯，答案不一樣）</td><td>27</td></tr>
<tr><td>邊界（錯）</td><td>boundary_error</td><td>門檻 0.5 算錯，換成 0.4 或 0.6 會變</td><td>18</td></tr>
<tr><td>寫法誤標</td><td>spelling</td><td>門檻 0.5 算錯，放寬寫法後就不是錯</td><td>1</td></tr>
<tr><td colspan="4" class="grp">不算錯的</td></tr>
<tr><td>乾淨</td><td>clean</td><td>門檻 0.4–0.6 都算乾淨</td><td>631</td></tr>
<tr><td>邊界（其他）</td><td>boundary_other</td><td>門檻 0.5 算乾淨或單一聽者，換門檻會變</td><td>13</td></tr>
<tr><td>單一聽者</td><td>one</td><td>只有一家不同意 FW</td><td>7</td></tr>
<tr><td>沒結果</td><td>none</td><td>聽者沒有結果</td><td>5</td></tr></table>
<p>用途：之後測「改偵測規則有沒有變差」時，硬指標只用強錯和乾淨，其他層級只看趨勢。</p>
<h3>規則裁定：7 種，照順序套第一條成立的〔建議〕</h3>
<table class="def"><tr><th>裁定</th><th>規則</th></tr>
<tr><td>相同</td><td>每家統一寫法後都跟 FW 一樣</td></tr>
<tr><td>只差寫法</td><td>每家只差語助詞、語尾助詞、的得地、他她它、數字寫法、短重複，或每家都只是語助詞
（暫用名稱，原本叫「無傷差」，名稱等你選）</td></tr>
<tr><td>FW 多數</td><td>過半聽者的差異比例 &lt; 0.5</td></tr>
<tr><td>FW 多寫字</td><td>FW 寫了詞，聽者都只聽到語助詞或沒寫字</td></tr>
<tr><td>強錯</td><td>沒有聽者同意 FW，兩家以上彼此同意另一個答案</td></tr>
<tr><td>跨文字</td><td>沒有聽者同意 FW，有聽者寫成別的語言，文字判不了</td></tr>
<tr><td>未定</td><td>以上都不是</td></tr></table>
<h3>語意裁定：AI 讀文字判「是不是同一句話」〔建議〕</h3>
<p>規則判不了的每一對（FW 對某家聽者）交給 AI（Claude Sonnet 子代理），只給兩份文字和錄音長度，
不告訴它哪份是 FW。每對五選一：<b>一樣</b>（意思相同，包括中英寫法、換個說法）、<b>差一點</b>（只差一兩個詞）、
<b>同音字</b>（念起來一樣、字選錯）、<b>不同</b>、<b>判斷不了</b>（兩份都太短或不成句）。
規則判只差寫法的直接算一樣。再合成每段一個裁定：</p>
<ul><li><b>意思一樣</b>：每家都一樣；<b>多數一樣</b>：過半一樣</li>
<li><b>差一點</b>：過半是一樣、差一點或同音字（FW 可能有小錯或選字不同）</li>
<li><b>意思不同</b>：過半不同（FW 很可能寫錯）；<b>判斷不了</b>：其他；<b>沒判過</b>：沒有聽者文字</li></ul>
<h3>會影響你判斷的機制</h3>
<ul>
<li><b>多數不等於對</b>：兩家寫一樣只代表兩票。看過一段兩家相同、第三家寫的才合語意</li>
<li><b>層級只看門檻 0.5</b>：差異 0.3 的算同意，就算意思不同，所以乾淨段裡也藏著小錯（語意裁定的「差一點」多半在這）</li>
<li><b>層級是凍結的</b>：規則裁定和語意裁定都不會改層級。要不要依裁定改層級，等你看完再決定</li>
<li><b>簡體與字形</b>：聽者多寫簡體，比對前先轉繁並統一字形；網頁顯示的是原文，所以你會看到簡體</li>
<li><b>短段</b>：不到 1 秒的段常只有一兩個字，文字很難判；強錯 45 段裡 31 段、答案未定 27 段裡 18 段是短段</li>
<li><b>跨文字</b>：同一個聲音被寫成英文、假名、泰文，比對上完全不同，實際可能是同一個聲音</li>
<li><b>AI 只讀文字</b>：它判兩份是不是同一句話，不判誰對。換成同義詞也算一樣，
所以「意思一樣」不代表聽到同一個聲音。摻了 50 題對照（已知一樣、已知不同各 25），AI 全部答對</li>
<li><b>F3 不平均</b>：乾淨只有 20 段有三家，其他是兩家，「過半」對乾淨段比較容易成立</li>
</ul>
<h3>標〔建議〕的</h3>
<p>還沒被你採納的做法；依據見 <code>docs/error-labels-plan.md</code> 9.6、9.7。</p>
<h3>怎麼用</h3>
<p>點熱度表的格子，下方逐段表會篩出那一格的段；也可以用層級、規則裁定、語意裁定、標籤、文字篩。
逐段表第二欄由上到下是層級、規則裁定、語意裁定。</p>
</section>"""

TEMPLATE = """<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>三聽者診斷</title><style>
:root{{--bg:#fafafa;--fg:#1d1f23;--mut:#6b7079;--line:#dfe2e6;--hl:91,141,239;--card:#fff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16181c;--fg:#e6e8eb;--mut:#9aa0a8;
--line:#30343a;--hl:120,160,255;--card:#1e2126}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,"Microsoft JhengHei",sans-serif;
margin:0;padding:16px;max-width:1200px;margin:auto}}
h1{{font-size:20px}}h2{{font-size:16px;margin:18px 0 6px}}small,.mut{{color:var(--mut)}}
section{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;
margin:10px 0;overflow-x:auto}}
table{{border-collapse:collapse}}th,td{{padding:3px 8px;border-bottom:1px solid var(--line);
text-align:right;white-space:nowrap}}th.tag{{text-align:left;font-weight:normal}}
td.cell{{background:rgba(var(--hl),calc(var(--a)*0.85));cursor:pointer}}
td.cell:hover{{outline:2px solid rgb(var(--hl))}}
.bars{{width:100%;max-width:700px}}.bars .lbl{{fill:var(--fg);font-size:12px}}
.bars .in{{fill:#fff;font-size:11px}}
.legend span{{margin-right:12px;white-space:nowrap}}.legend i{{display:inline-block;width:10px;
height:10px;margin-right:4px;border-radius:2px}}
.filters{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}}
input,select,button{{font:inherit;padding:3px 6px;background:var(--card);color:var(--fg);
border:1px solid var(--line);border-radius:4px}}
#rows td{{text-align:left;white-space:normal;vertical-align:top}}
#rows td{{min-width:72px}}#rows td.t{{min-width:110px}}.chip{{display:inline-block;border:1px solid var(--line);border-radius:10px;
padding:0 6px;margin:1px;font-size:12px;color:var(--mut)}}
h3{{font-size:14px;margin:14px 0 4px}}.intro p,.intro li{{max-width:900px}}
table.def td,table.def th{{text-align:left;white-space:normal}}td.grp{{color:var(--mut);font-weight:bold}}
</style></head><body>
<h1>三聽者診斷（{n} 段，只看文字）</h1>
{glossary}
<p class="mut">norm 後補台灣字形重算層級的變動：{moves}。</p>
<details><summary>A–I 各表的標籤說明</summary><ul>
<li>glyph：只差字形（因爲／因為這類 OpenCC 跟台灣標準字形的差別）</li>
<li>harmless：只差寫法（語助詞、語尾助詞、的得地、他她它、數字、短的重複，或兩邊都只是語助詞）</li>
<li>sound：再放寬同音、近音字（要 pypinyin）</li>
<li>script：兩邊沒有共同文字系統（中文對英文、對假名…），通常是同一個聲音寫成別的語言</li>
<li>empty：聽者沒寫字；short：音訊 &lt; 1 秒；kana：有人寫了假名；other_script：泰文、天城文、韓文等</li>
<li>all_interjection：每家有字的都只是語助詞；listeners_interjection：FW 寫了詞，聽者都只聽到語助詞或空白</li>
<li>FW 得 x／y 票：y 家聽者裡有 x 家跟 FW 的差異比例 &lt; 0.5；別的答案最多 n 家：不同意 FW 的聽者裡，最多幾家彼此一致</li>
<li>E：跟 Qwen 的差異在哪（whole＝沒有共同部分；head／tail＝頭尾；middle＝中間一處；several＝多處）</li>
<li>H：每家聽者的語意判斷（規則已判只差寫法的記為一樣）；I：判「不同」的那幾對，AI 覺得哪份讀得通</li>
</ul></details>
{svg}
{heat}
<section><h2>逐段</h2><div class="filters">
<label>層級 <select id="ft"><option value="">全部</option>{tiers}</select></label>
<label>新正規化層級 <select id="fn"><option value="">全部</option>{tiers}</select></label>
<label>規則裁定 <select id="fv"><option value="">全部</option>{verdicts}</select></label>
<label>語意裁定 <select id="fm"><option value="">全部</option>{meanings}</select></label>
<label>標籤 <input id="fg" placeholder="例：script" size="14"></label>
<label>文字 <input id="fs" placeholder="搜尋四家文字" size="14"></label>
<button id="clr">清除</button><span id="cnt" class="mut"></span></div>
<table id="rows"><thead><tr><th>段</th><th>層級／規則／語意</th><th>FW</th><th>QW</th><th>AA</th>
<th>F3</th><th>標籤</th></tr></thead><tbody></tbody></table></section>
<script>
const R={data};
const $=id=>document.getElementById(id);
let cellTag=null;
function esc(s){{return s==null?'<span class="mut">—</span>':String(s).replace(/[&<>]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;'}}[c]))}}
function tags(r){{return Object.values(r.topics).flat()}}
function draw(){{
 const t=$('ft').value,tn=$('fn').value,v=$('fv').value,m=$('fm').value,g=$('fg').value.trim(),s=$('fs').value.trim();
 const out=R.filter(r=>(!t||r.tier===t)&&(!tn||r.tier_new===tn)&&(!v||r.verdict===v)&&(!m||r.meaning===m)
  &&(!g||tags(r).some(x=>x.includes(g)))
  &&(!cellTag||(r.topics[cellTag[0]]||[]).includes(cellTag[1]))
  &&(!s||[r.fw,r.qw,r.aa,r.f3].some(x=>x&&x.includes(s))));
 $('cnt').textContent=out.length+' 段'+(cellTag?'（格子：'+cellTag[0]+'／'+cellTag[1]+'）':'');
 $('rows').tBodies[0].innerHTML=out.slice(0,800).map(r=>`<tr><td class="mut">${{r.key}}<br>${{r.sec}} s</td>
 <td class="t">${{r.tier}}<br><small>新：${{r.tier_new}}</small><br><b>${{r.verdict}}</b><br><b>${{r.meaning}}</b></td><td>${{esc(r.fw)}}</td>
 <td>${{esc(r.qw)}}<br><small>${{r.h.qw??''}}${{r.nd.qw!=null?'／新 '+r.nd.qw:''}}</small></td><td>${{esc(r.aa)}}<br><small>${{r.h.aa??''}}${{r.nd.aa!=null?'／新 '+r.nd.aa:''}}</small></td>
 <td>${{esc(r.f3)}}<br><small>${{r.h.f3??''}}${{r.nd.f3!=null?'／新 '+r.nd.f3:''}}</small></td>
 <td>${{tags(r).map(x=>'<span class="chip">'+esc(x)+'</span>').join('')}}</td></tr>`).join('');
}}
document.querySelectorAll('td.cell').forEach(td=>td.onclick=()=>{{
 cellTag=[td.dataset.topic,td.dataset.tag];$('ft').value=td.dataset.tier;draw();
 $('rows').scrollIntoView({{behavior:'smooth'}})}});
['ft','fn','fv','fm','fg','fs'].forEach(id=>$(id).oninput=draw);
$('clr').onclick=()=>{{cellTag=null;['ft','fn','fv','fm','fg','fs'].forEach(id=>$(id).value='');draw()}};
draw();
</script></body></html>"""


if __name__ == "__main__":
    raise SystemExit(main())
