"""Text diagnostics of the listener disagreements, per topic and tier (2026-10-20).

docs/error-labels-plan.md 9.6. Inputs: the scan results of `scan_short_segments.py` (Qwen,
AssemblyAI) and the third listener of `listener_checks.py` (fish-audio, on every tier but
clean, plus 20 clean). Tags come from `asr_input.eval.diagnose`; the tiers are the frozen ones
of 9.2 (`label_tiers.tiers`), nothing is changed here.

Topics (rows of the tables, columns are tiers, a cell counts segments):
A 無傷差: a listener differs from faster-whisper only by glyph／harmless classes／sound, or in
  another script altogether
B 段的性質: short, kana, other scripts, interjections only, a listener heard nothing
C FW 失效型: `disagreement_patterns.classify` against Qwen
D 三家一致結構: listeners that agree with faster-whisper, and the most listeners behind one
  other answer
E 錯在哪: position of the harmful edits against Qwen (texts of >= 4 characters)
F 建議裁定〔建議〕: one verdict per segment from the tags, first rule that matches:
  1. 相同：every listener equal to faster-whisper after `diagnose.canon`
  2. 無傷差：every text that has words is interjections only, or every listener is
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

from asr_input.eval.diagnose import canon, segment_tags  # noqa: E402
from asr_input.processing.tw_glyphs import TW_GLYPHS  # noqa: E402

LIMIT = 747
REVIEW = ROOT / "data" / "logs" / "review"
NAMES = {"qw": "Qwen", "aa": "AssemblyAI", "f3": "fish-audio"}
VERDICTS = ["相同", "無傷差", "FW 多數", "FW 多寫字", "強錯", "跨文字", "未定"]
_GLYPHS = str.maketrans(TW_GLYPHS)


def verdict(t: dict) -> str:
    p = t["pairs"].values()
    if not p:
        return "未定"
    if all(x["same"] for x in p):
        return "相同"
    if t["all_interjection"] or (p and all(x["same"] or x["harmless"] for x in p)):
        return "無傷差"
    if t["fw_support"] * 2 > t["listeners"]:
        return "FW 多數"
    if t["listeners_interjection"]:
        return "FW 多寫字"
    if t["fw_support"] == 0 and t["best_answer"] >= 2:
        return "強錯"
    if t["fw_support"] == 0 and any(x["script"] for x in p):
        return "跨文字"
    return "未定"


def order(topic: str, tab) -> list[str]:
    if topic.startswith("F"):
        return [v for v in VERDICTS if v in tab]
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
        "A 無傷差": a,
        "B 段的性質": b,
        "C FW 失效型": [r["type"]] if r["type"] else [],
        "D 三家一致結構": d,
        "E 錯在哪（對 Qwen，≥ 4 字）": e,
        "F 建議裁定": [r["verdict"]],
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
        r["verdict"] = verdict(t)
        r["topics"] = topic_rows(r)
        rows.append(r)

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
        head = "".join(f"<th>{c}<br><small>{size[c]} 段</small></th>" for c in cols)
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

    # stacked bars: verdict share per tier
    colors = ["#9fb7e8", "#5b8def", "#46a36b", "#c8a23a", "#d9772b", "#d1495b", "#8a8f98"]
    vt = tables["F 建議裁定"]
    bars = []
    w = 560
    for i, c in enumerate(cols):
        x = 0.0
        y = 10 + i * 28
        bars.append(f'<text x="0" y="{y + 15}" class="lbl">{c}</text>')
        for v, col in zip(VERDICTS, colors, strict=True):
            n = vt[v][c]
            if not n:
                continue
            bw = w * n / size[c]
            bars.append(
                f'<rect x="{130 + x:.1f}" y="{y}" width="{bw:.1f}" height="20" fill="{col}">'
                f"<title>{c}／{v}：{n}</title></rect>"
            )
            if bw > 22:
                bars.append(f'<text x="{130 + x + 4:.1f}" y="{y + 15}" class="in">{n}</text>')
            x += bw
    legend = "".join(
        f'<span><i style="background:{c}"></i>{v}</span>'
        for v, c in zip(VERDICTS, colors, strict=True)
    )
    svg = (
        f'<svg viewBox="0 0 700 {20 + len(cols) * 28}" class="bars">{"".join(bars)}</svg>'
        f'<div class="legend">{legend}</div>'
    )
    data = json.dumps(
        [
            {
                "key": r["key"][:8] + r["key"][r["key"].rfind(":") :],
                "tier": r["tier"],
                "sec": r["sec"],
                "verdict": r["verdict"],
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
        n=len(rows),
    )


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
</style></head><body>
<h1>三聽者診斷（{n} 段，只看文字）</h1>
<p class="mut">FW＝faster-whisper（tray 輸出），QW＝Qwen3-ASR，AA＝AssemblyAI，F3＝fish-audio。
層級是 9.2 的凍結層級；「建議裁定」是規則推出來的〔建議〕，沒有人聽過。
norm 後補台灣字形重算層級的變動：{moves}。點表格的格子會篩下方的段。</p>
<details><summary>標籤說明</summary><ul>
<li>glyph：只差字形（因爲／因為這類 OpenCC 跟台灣標準字形的差別）</li>
<li>harmless：只差語助詞、他她它、阿拉伯／中文數字、短的重複（≤ 4 字）</li>
<li>sound：再放寬同音、近音字（要 pypinyin）</li>
<li>script：兩邊沒有共同文字系統（中文對英文、對假名…），通常是同一個聲音寫成別的語言</li>
<li>empty：聽者沒寫字；short：音訊 &lt; 1 秒；kana：有人寫了假名；other_script：泰文、天城文、韓文等</li>
<li>all_interjection：每家有字的都只是語助詞；listeners_interjection：FW 寫了詞，聽者都只聽到語助詞或空白</li>
<li>FW 得 x／y 票：y 家聽者裡有 x 家跟 FW 的有害差異 &lt; 0.5；別的答案最多 n 家：不同意 FW 的聽者裡，最多幾家彼此一致</li>
<li>E 欄：跟 Qwen 的有害差異在哪（whole＝沒有共同部分；head／tail＝頭尾；middle＝中間一處；several＝多處）</li>
<li>灰色數字：該聽者對 FW 的有害差異比例</li></ul></details>
<section><h2>建議裁定 × 層級（比例）</h2>{svg}</section>
{heat}
<section><h2>逐段</h2><div class="filters">
<label>層級 <select id="ft"><option value="">全部</option>{tiers}</select></label>
<label>裁定 <select id="fv"><option value="">全部</option>{verdicts}</select></label>
<label>標籤 <input id="fg" placeholder="例：script" size="14"></label>
<label>文字 <input id="fs" placeholder="搜尋四家文字" size="14"></label>
<button id="clr">清除</button><span id="cnt" class="mut"></span></div>
<table id="rows"><thead><tr><th>段</th><th>層級／裁定</th><th>FW</th><th>QW</th><th>AA</th>
<th>F3</th><th>標籤</th></tr></thead><tbody></tbody></table></section>
<script>
const R={data};
const $=id=>document.getElementById(id);
let cellTag=null;
function esc(s){{return s==null?'<span class="mut">—</span>':String(s).replace(/[&<>]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;'}}[c]))}}
function tags(r){{return Object.values(r.topics).flat()}}
function draw(){{
 const t=$('ft').value,v=$('fv').value,g=$('fg').value.trim(),s=$('fs').value.trim();
 const out=R.filter(r=>(!t||r.tier===t)&&(!v||r.verdict===v)
  &&(!g||tags(r).some(x=>x.includes(g)))
  &&(!cellTag||(r.topics[cellTag[0]]||[]).includes(cellTag[1]))
  &&(!s||[r.fw,r.qw,r.aa,r.f3].some(x=>x&&x.includes(s))));
 $('cnt').textContent=out.length+' 段'+(cellTag?'（格子：'+cellTag[0]+'／'+cellTag[1]+'）':'');
 $('rows').tBodies[0].innerHTML=out.slice(0,800).map(r=>`<tr><td class="mut">${{r.key}}<br>${{r.sec}} s</td>
 <td class="t">${{r.tier}}<br><b>${{r.verdict}}</b></td><td>${{esc(r.fw)}}</td>
 <td>${{esc(r.qw)}}<br><small>${{r.h.qw??''}}</small></td><td>${{esc(r.aa)}}<br><small>${{r.h.aa??''}}</small></td>
 <td>${{esc(r.f3)}}<br><small>${{r.h.f3??''}}</small></td>
 <td>${{tags(r).map(x=>'<span class="chip">'+esc(x)+'</span>').join('')}}</td></tr>`).join('');
}}
document.querySelectorAll('td.cell').forEach(td=>td.onclick=()=>{{
 cellTag=[td.dataset.topic,td.dataset.tag];$('ft').value=td.dataset.tier;draw();
 $('rows').scrollIntoView({{behavior:'smooth'}})}});
['ft','fv','fg','fs'].forEach(id=>$(id).oninput=draw);
$('clr').onclick=()=>{{cellTag=null;['ft','fv','fg','fs'].forEach(id=>$(id).value='');draw()}};
$('ft').value='split';draw();
</script></body></html>"""


if __name__ == "__main__":
    raise SystemExit(main())
