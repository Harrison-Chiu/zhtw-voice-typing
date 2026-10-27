"""Build a one-page HTML comparison of Breeze-ASR-25 and the production faster-whisper (2026-10-27).

Reads the results of `experiments/breeze_asr25.py` (run, long-file, omni) and writes
`experiments/results/breeze_asr25/compare.html`. The page holds transcripts, so it stays in the
gitignored results folder; open it locally in a browser. Also reads `data/logs/history.sqlite3`
(read-only) for how often the live system still hits slow or prompt-echo attempts, and runs Silero
ONNX over the hallucination and normal short segments for their peak speech probability.

    uv run python experiments/breeze_compare_page.py
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from breeze_asr25 import OUT_DIR, asr_cfg, cer_parts, jsonl, omni_heard  # noqa: E402
from long_segment_qwen import S2T  # noqa: E402
from second_listener import DB, audio_spec, read_audio  # noqa: E402

from asr_input.eval.signals import prompt_echo  # noqa: E402

PAGE = OUT_DIR / "compare.html"
# D31 (VAD segment floor 1.5 s) went live at commit 52acf3c, 2026-10-23 21:07 Taiwan time
D31_UTC = "2026-10-23T13:07"
D15_UTC = "2026-09-01T00:00"
SLOW = 1.5

ENGINES = {
    "fw": "現行 FW（prompt＋hotwords）",
    "fw_hotonly": "turbo 只給 hotwords",
    "fw_nohot": "turbo 只給 prompt",
    "fw_noprompt": "turbo 都不給",
    "breeze": "Breeze 不給 prompt",
    "breeze_prompt": "Breeze＋prompt＋hotwords",
    "v2": "原版 large-v2 不給",
    "v2_prompt": "原版 large-v2＋prompt",
    "v3": "原版 large-v3 不給",
    "v3_prompt": "原版 large-v3＋prompt",
}
GROUPS = {
    "gold": "Harrison 標過",
    "normal": "正常短段",
    "mid": "3–10 秒",
    "long": "≥10 秒",
    "halluc_case": "已知幻覺",
    "halluc_rejected": "被捨棄",
}
HALLUC = ("halluc_case", "halluc_rejected")
DEFAULT_COLS = ("fw", "fw_noprompt", "breeze", "breeze_prompt", "v3")
HAN = re.compile(r"[㐀-鿿]")
PUNCT = set("，。、？！：；…「」『』（）,.?!:;'\"()")


def esc(s: object) -> str:
    return html.escape(str(s), quote=True)


def han(text: str) -> int:
    return len(HAN.findall(text))


def simplified(text: str) -> int:
    return sum(S2T(c) != c for c in HAN.findall(text))


def vad_peaks(keys: list[str]) -> dict[str, float]:
    from asr_input.audio.vad_backend import SileroOnnxVAD

    model = SileroOnnxVAD()
    conn = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    out = {}
    for key in keys:
        audio, sr = read_audio(audio_spec(conn, key)[0])
        model.reset_states()
        p = [model(audio[i : i + 512], sr) for i in range(0, len(audio) - 511, 512)]
        out[key] = float(max(p)) if p else 0.0
    return out


def live_frequency() -> list[dict]:
    """Per period: segments, segments with any attempt over 1.5 s, prompt-echo attempts."""
    cfg = asr_cfg()
    conn = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    out = []
    for label, since, until in (
        ("2026-09-01 到 D31 上線前", D15_UTC, D31_UTC),
        ("D31 上線後（2026-10-23 21:07 起）", D31_UTC, "9999"),
    ):
        segs = slow = echo = 0
        slow_sec = total_sec = 0.0
        for (meta,) in conn.execute(
            "SELECT s.metadata_json FROM segments s JOIN jobs j ON j.id=s.job_id "
            "WHERE j.created_at >= ? AND j.created_at < ?",
            (since, until),
        ):
            segs += 1
            attempts = json.loads(meta or "{}").get("attempts", [])
            secs = [a.get("transcribe_sec") or 0.0 for a in attempts]
            total_sec += sum(secs)
            if any(s > SLOW for s in secs):
                slow += 1
                slow_sec += sum(s for s in secs if s > SLOW)
            echo += any(
                prompt_echo(a.get("raw") or "", cfg.get("hotwords"), cfg.get("initial_prompt"))
                for a in attempts
            )
        out.append(
            {
                "label": label,
                "segs": segs,
                "slow": slow,
                "slow_sec": slow_sec,
                "total_sec": total_sec,
                "echo": echo,
            }
        )
    return out


def collect() -> dict:
    todo = json.loads((OUT_DIR / "items.json").read_text("utf-8"))
    rows = {e: {r["key"]: r for r in jsonl(OUT_DIR / f"{e}.jsonl") if "key" in r} for e in ENGINES}
    metas = {e: [r["meta"] for r in jsonl(OUT_DIR / f"{e}.jsonl") if "meta" in r] for e in ENGINES}
    heard = omni_heard()
    longs = {}
    for e in ENGINES:
        p = OUT_DIR / f"long_file_{e}.json"
        if p.exists():
            longs[e] = json.loads(p.read_text("utf-8"))

    stats = {}
    for e in ENGINES:
        rs = rows[e]
        gap = {}
        for g in GROUPS:
            err = n = 0
            for it in todo:
                k = it["key"]
                if it["group"] == g and k in rs and heard.get(k) is not None:
                    x, y = cer_parts(heard[k], rs[k]["text"])
                    err, n = err + x, n + y
            gap[g] = (err, n)
        texts = [r["text"] for r in rs.values()]
        hanc = sum(han(t) for t in texts)
        audio = sum(r["audio_sec"] for r in rs.values())
        trans = sum(r["transcribe_sec"] for r in rs.values())
        longseg = sorted(r["transcribe_sec"] for r in rs.values() if r["audio_sec"] >= 10)
        m = metas[e][-1] if metas[e] else {}
        stats[e] = {
            "n": len(rs),
            "gap": gap,
            "slow": sum(r["transcribe_sec"] > SLOW for r in rs.values()),
            "slow_short": sum(
                r["transcribe_sec"] > SLOW and r["audio_sec"] < 3 for r in rs.values()
            ),
            "punct": 100 * sum(c in PUNCT for t in texts for c in t) / max(hanc, 1),
            "simplified": sum(simplified(t) for t in texts),
            "rtf": trans / audio if audio else 0,
            "long_median": longseg[len(longseg) // 2] if longseg else None,
            "vram": m.get("vram_mib"),
            "load": m.get("load_sec"),
            "long_file": longs[e]["transcribe_sec"] if e in longs else None,
        }

    keys = [it["key"] for it in todo if it["group"] in (*HALLUC, "normal")]
    return {
        "todo": todo,
        "rows": rows,
        "heard": heard,
        "stats": stats,
        "longs": longs,
        "vad": vad_peaks(keys),
        "live": live_frequency(),
    }


# ---------- rendering ----------


def bar_chart(title: str, items: list[tuple], unit: str, note: str = "") -> str:
    """Horizontal single-series bars. items: (label, value, tooltip[, shown value])."""
    top = max((it[1] for it in items), default=1) or 1
    out = [f'<figure class="chart"><figcaption>{esc(title)}</figcaption>']
    for label, v, tip, *shown in items:
        w = 100 * v / top
        val = shown[0] if shown else f"{v:g}{unit}"
        out.append(
            f'<div class="bar-row" data-tip="{esc(tip)}"><span class="bar-label">{esc(label)}</span>'
            f'<span class="bar-track"><span class="bar" style="width:{w:.1f}%"></span></span>'
            f'<span class="bar-val">{esc(val)}</span></div>'
        )
    if note:
        out.append(f'<p class="note">{note}</p>')
    out.append("</figure>")
    return "".join(out)


def gap_table(stats: dict) -> str:
    worst = {g: max(stats[e]["gap"][g][0] for e in ENGINES) or 1 for g in HALLUC}
    head = "".join(f"<th>{esc(GROUPS[g])}</th>" for g in GROUPS)
    body = []
    for e, label in ENGINES.items():
        cells = []
        for g in GROUPS:
            err, n = stats[e]["gap"][g]
            rate = err / n if n else 0
            # Omni hears one filler word in a hallucination segment, so a rate there is
            # meaningless; shade those columns by the worst engine instead
            shade = err / worst[g] if g in HALLUC else min(rate, 1.0)
            shown = "" if g in HALLUC else f"<small> ({rate:.0%})</small>"
            cells.append(
                f'<td class="heat" style="--a:{shade:.2f}" data-tip="{esc(label)}・{esc(GROUPS[g])}：'
                f'差 {err} 字／Omni 聽到 {n} 字">{err}{shown}</td>'
            )
        body.append(f"<tr><th scope=row>{esc(label)}</th>{''.join(cells)}</tr>")
    return (
        f'<div class="scroll"><table class="grid"><thead><tr><th>引擎</th>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def engine_table(stats: dict) -> str:
    cols = (
        ("VRAM", lambda s: f"{s['vram'] / 1024:.1f} GB" if s["vram"] else "–"),
        ("74 段 RTF", lambda s: f"{s['rtf']:.3f}"),
        ("≥10 秒段轉錄中位數", lambda s: f"{s['long_median']:.2f} s" if s["long_median"] else "–"),
        ("8 分鐘整檔", lambda s: f"{s['long_file']:.0f} s" if s["long_file"] else "–"),
        ("轉錄 >1.5 秒（段）", lambda s: str(s["slow"])),
        ("其中 <3 秒短段", lambda s: str(s["slow_short"])),
        ("標點／100 漢字", lambda s: f"{s['punct']:.1f}"),
        ("簡體字", lambda s: str(s["simplified"])),
        (
            "18 段幻覺段多寫（字）",
            lambda s: str(sum(s["gap"][g][0] for g in HALLUC)),
        ),
    )
    head = "".join(f"<th>{esc(c)}</th>" for c, _ in cols)
    body = "".join(
        f"<tr><th scope=row>{esc(label)}</th>"
        + "".join(f"<td>{f(stats[e])}</td>" for _, f in cols)
        + "</tr>"
        for e, label in ENGINES.items()
    )
    return (
        f'<div class="scroll"><table class="grid num"><thead><tr><th>引擎</th>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def segment_table(d: dict) -> str:
    todo, rows, heard, vad = d["todo"], d["rows"], d["heard"], d["vad"]
    head = "<th>組</th><th>秒</th><th>VAD 最高</th><th>Omni 盲聽</th><th>Qwen3-ASR／標記</th>"
    head += "".join(
        f'<th data-col="{e}"{"" if e in DEFAULT_COLS else " hidden"}>{esc(ENGINES[e])}</th>'
        for e in ENGINES
    )
    body = []
    order = list(GROUPS)
    for it in sorted(todo, key=lambda x: order.index(x["group"])):
        k = it["key"]
        sec = next((rows[e][k]["audio_sec"] for e in ENGINES if k in rows[e]), 0)
        v = f"{vad[k]:.2f}" if k in vad else "–"
        cells = [
            f"<td>{esc(GROUPS[it['group']])}</td>",
            f'<td class="n">{sec:.2f}</td>',
            f'<td class="n">{v}</td>',
            f"<td>{esc(heard.get(k) or '')}</td>",
            f"<td>{esc(it['ref'] or '')}</td>",
        ]
        for e in ENGINES:
            r = rows[e].get(k)
            hid = "" if e in DEFAULT_COLS else " hidden"
            if r is None:
                cells.append(f'<td data-col="{e}"{hid}>–</td>')
                continue
            slow = r["transcribe_sec"] > SLOW
            flag = '<span class="flag">⚠ 慢</span> ' if slow else ""
            text = esc(r["text"]) if r["text"].strip() else '<span class="muted">（空）</span>'
            cells.append(
                f'<td data-col="{e}"{hid} class="{"slow" if slow else ""}">{text}'
                f'<small class="sec">{flag}{r["transcribe_sec"]:.2f} s</small></td>'
            )
        body.append(f'<tr data-group="{it["group"]}">{"".join(cells)}</tr>')
    toggles = "".join(
        f'<label><input type="checkbox" data-toggle="{e}"{" checked" if e in DEFAULT_COLS else ""}>'
        f"{esc(ENGINES[e])}</label>"
        for e in ENGINES
    )
    filters = '<button data-filter="all" aria-pressed="true">全部 74 段</button>' + "".join(
        f'<button data-filter="{g}" aria-pressed="false">{esc(label)}</button>'
        for g, label in GROUPS.items()
    )
    return (
        f'<div class="controls"><div class="filters">{filters}</div>'
        f'<details class="cols"><summary>選要並排的引擎</summary><div>{toggles}</div></details></div>'
        f'<div class="scroll tall"><table class="segs"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def halluc_summary(d: dict) -> dict:
    todo, rows, vad = d["todo"], d["rows"], d["vad"]
    hk = [it["key"] for it in todo if it["group"] in HALLUC]
    nk = [it["key"] for it in todo if it["group"] == "normal"]
    sec = {k: rows["fw"][k]["audio_sec"] for k in hk + nk if k in rows["fw"]}
    return {
        "n": len(hk),
        "short": sum(sec[k] < 1.1 for k in hk),
        "vad_low": sum(vad[k] < 0.2 for k in hk),
        "normal_n": len(nk),
        "normal_min_vad": min(vad[k] for k in nk),
        "fw_sec": sum(rows["fw"][k]["transcribe_sec"] for k in hk),
        "breeze_sec": sum(rows["breeze"][k]["transcribe_sec"] for k in hk),
    }


def prompt_table(stats: dict) -> str:
    sub = ("fw", "fw_hotonly", "fw_nohot", "fw_noprompt")
    ok = ("gold", "normal", "mid", "long")
    cols = (
        ("initial_prompt", lambda e: "有" if e in ("fw", "fw_nohot") else "–"),
        ("hotwords", lambda e: "有" if e in ("fw", "fw_hotonly") else "–"),
        ("轉錄 >1.5 秒（段）", lambda e: str(stats[e]["slow"])),
        ("18 段幻覺段多寫（字）", lambda e: str(sum(stats[e]["gap"][g][0] for g in HALLUC))),
        ("簡體字", lambda e: str(stats[e]["simplified"])),
        ("標點／100 漢字", lambda e: f"{stats[e]['punct']:.1f}"),
        (
            "其他 56 段對 Omni 差（字）",
            lambda e: str(sum(stats[e]["gap"][g][0] for g in ok)),
        ),
    )
    head = "".join(f"<th>{esc(c)}</th>" for c, _ in cols)
    body = "".join(
        f"<tr><th scope=row>{esc(ENGINES[e])}</th>"
        + "".join(f"<td>{f(e)}</td>" for _, f in cols)
        + "</tr>"
        for e in sub
    )
    return (
        f'<div class="scroll"><table class="grid num"><thead><tr><th>設定</th>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def live_table(live: list[dict]) -> str:
    body = "".join(
        f"<tr><th scope=row>{esc(p['label'])}</th><td>{p['segs']}</td><td>{p['slow']}</td>"
        f"<td>{p['slow_sec']:.0f} s／{p['total_sec']:.0f} s"
        f"（{p['slow_sec'] / p['total_sec']:.0%}）</td><td>{p['echo']}</td></tr>"
        if p["total_sec"]
        else f"<tr><th scope=row>{esc(p['label'])}</th><td colspan=4>無資料</td></tr>"
        for p in live
    )
    return (
        '<div class="scroll"><table class="grid num"><thead><tr><th>期間</th><th>段數</th>'
        "<th>有嘗試轉錄 >1.5 秒的段</th><th>這些嘗試花的時間／全部轉錄時間</th>"
        f"<th>有回吐嘗試的段</th></tr></thead><tbody>{body}</tbody></table></div>"
    )


def render(d: dict) -> str:
    st = d["stats"]
    hs = halluc_summary(d)
    fw, br = st["fw"], st["breeze"]
    hall = {e: sum(st[e]["gap"][g][0] for g in HALLUC) for e in ENGINES}
    live = d["live"]
    after = live[-1]

    kpis = [
        (
            "18 段幻覺段多寫的字",
            f"{hall['fw']} → {hall['breeze']}",
            "現行 FW → Breeze；對本機 Qwen3-Omni 盲聽的差字數",
        ),
        (
            "<3 秒短段轉錄超過 1.5 秒",
            f"{fw['slow_short']} → {br['slow_short']}",
            f"Breeze 的 {br['slow']} 段慢段都是 ≥3 秒的長段，不是卡住",
        ),
        ("標點／100 漢字", f"{fw['punct']:.1f} → {br['punct']:.1f}", "Breeze 全形、半形都不出"),
        (
            "8 分鐘整檔轉錄",
            f"{fw['long_file']:.0f} s → {br['long_file']:.0f} s",
            "不切段、模型自己的 30 秒視窗",
        ),
        (
            "VRAM",
            f"{fw['vram'] / 1024:.1f} → {br['vram'] / 1024:.1f} GB",
            "turbo 解碼器 4 層，large-v2 是 32 層",
        ),
        (
            "D31 上線後的現行系統",
            f"{after['slow']} 慢段、{after['echo']} 回吐",
            f"{after['segs']} 段實際使用紀錄",
        ),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="kpi-label">{esc(a)}</div><div class="kpi-val">{esc(b)}</div>'
        f'<div class="kpi-note">{esc(c)}</div></div>'
        for a, b, c in kpis
    )

    slow_bars = bar_chart(
        "轉錄超過 1.5 秒的段數（74 段裡，沒有 D14／D16／D29 擋）",
        [
            (
                ENGINES[e],
                st[e]["slow"],
                f"{ENGINES[e]}：{st[e]['slow']} 段，其中 <3 秒短段 {st[e]['slow_short']} 段",
                f"{st[e]['slow']}（短 {st[e]['slow_short']}）",
            )
            for e in ENGINES
        ],
        " 段",
        "括號是其中 3 秒以下的短段。短段慢才是幻覺的訊號；長段慢只是內容多。",
    )
    hall_bars = bar_chart(
        f"{hs['n']} 段幻覺段多寫的字（對 Omni 盲聽，Omni 共聽到 "
        f"{sum(st['fw']['gap'][g][1] for g in HALLUC)} 字）",
        [(ENGINES[e], hall[e], f"{ENGINES[e]}：多寫或寫錯 {hall[e]} 字") for e in ENGINES],
        " 字",
    )
    punct_bars = bar_chart(
        "每 100 個漢字的標點數",
        [(ENGINES[e], round(st[e]["punct"], 1), f"{ENGINES[e]}") for e in ENGINES],
        "",
        "initial_prompt 寫成全形標點的繁體句，turbo 就會跟著打標點（D4）。",
    )
    speed_bars = bar_chart(
        "≥10 秒段的轉錄時間中位數（15 段）",
        [
            (ENGINES[e], round(st[e]["long_median"], 2), f"{ENGINES[e]}，RTF {st[e]['rtf']:.3f}")
            for e in ENGINES
            if st[e]["long_median"]
        ],
        " s",
    )

    long_html = ""
    if "fw" in d["longs"] and "breeze" in d["longs"]:
        long_html = (
            '<details><summary>8 分鐘整檔：兩邊全文並排</summary><div class="two">'
            f"<div><h4>{esc(ENGINES['fw'])}（{fw['long_file']:.0f} s）</h4>"
            f"<p>{esc(d['longs']['fw']['text'])}</p></div>"
            f"<div><h4>{esc(ENGINES['breeze'])}（{br['long_file']:.0f} s）</h4>"
            f"<p>{esc(d['longs']['breeze']['text'])}</p></div></div></details>"
        )

    before = live[0]
    return TEMPLATE.format(
        kpis=kpi_html,
        hs_n=hs["n"],
        hs_short=hs["short"],
        hs_vad_low=hs["vad_low"],
        normal_n=hs["normal_n"],
        normal_min_vad=f"{hs['normal_min_vad']:.2f}",
        fw_hsec=f"{hs['fw_sec']:.0f}",
        br_hsec=f"{hs['breeze_sec']:.0f}",
        gap_table=gap_table(st),
        slow_bars=slow_bars,
        hall_bars=hall_bars,
        punct_bars=punct_bars,
        speed_bars=speed_bars,
        engine_table=engine_table(st),
        prompt_table=prompt_table(st),
        live_table=live_table(live),
        before_slow=before["slow"],
        before_pct=f"{before['slow_sec'] / before['total_sec']:.0%}"
        if before["total_sec"]
        else "–",
        after_segs=after["segs"],
        segment_table=segment_table(d),
        long_html=long_html,
        hot_slow=st["fw_hotonly"]["slow"],
        nohot_slow=st["fw_nohot"]["slow"],
        noprompt_slow=st["fw_noprompt"]["slow"],
        noprompt_simp=st["fw_noprompt"]["simplified"],
        hot_punct=f"{st['fw_hotonly']['punct']:.1f}",
        hot_segs=sum(
            any(w in (d["heard"].get(it["key"]) or "") for w in asr_cfg()["hotwords"].split())
            for it in d["todo"]
        ),
        fw_long=f"{fw['long_file']:.0f}",
        br_long=f"{br['long_file']:.0f}",
        vram_more=f"{(br['vram'] - fw['vram']) / 1024:.1f}",
    )


TEMPLATE = """<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Breeze 與 FW 對照</title>
<style>
:root {{
  color-scheme: light;
  --page:#f9f9f7; --surface:#fcfcfb; --ink:#0b0b0b; --ink2:#52514e; --muted:#898781;
  --grid:#e1e0d9; --axis:#c3c2b7; --bar:#2a78d6; --heat:42,120,214; --ring:rgba(11,11,11,.10);
  --warn-bg:#fff4dc;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    color-scheme: dark;
    --page:#0d0d0d; --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --axis:#383835; --bar:#3987e5; --heat:57,135,229; --ring:rgba(255,255,255,.10);
    --warn-bg:#3a2e12;
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
  --page:#0d0d0d; --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --axis:#383835; --bar:#3987e5; --heat:57,135,229; --ring:rgba(255,255,255,.10);
  --warn-bg:#3a2e12;
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--page); color:var(--ink);
  font:15px/1.6 system-ui,-apple-system,"Segoe UI","Microsoft JhengHei",sans-serif; }}
main {{ max-width:1100px; margin:0 auto; padding:24px 16px 64px; }}
h1 {{ font-size:24px; margin:0 0 4px; }}
h2 {{ font-size:19px; margin:40px 0 8px; padding-top:8px; border-top:1px solid var(--grid); }}
h4 {{ margin:0 0 6px; }}
p, li {{ color:var(--ink2); }}
.sub {{ color:var(--muted); margin:0 0 20px; }}
.card {{ background:var(--surface); border:1px solid var(--ring); border-radius:10px; padding:16px 18px; }}
.verdict {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; }}
.verdict ul {{ margin:6px 0 0; padding-left:20px; }}
.verdict h3 {{ margin:0; font-size:16px; }}
.kpis {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(220px,1fr)); gap:10px; margin:16px 0; }}
.kpi {{ background:var(--surface); border:1px solid var(--ring); border-radius:10px; padding:12px 14px; }}
.kpi-label {{ font-size:13px; color:var(--ink2); }}
.kpi-val {{ font-size:24px; font-weight:600; margin:2px 0; }}
.kpi-note {{ font-size:12px; color:var(--muted); }}
.charts {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; }}
.chart {{ margin:0; background:var(--surface); border:1px solid var(--ring); border-radius:10px; padding:14px 16px; }}
.chart figcaption {{ font-weight:600; margin-bottom:10px; font-size:14px; }}
.bar-row {{ display:grid; grid-template-columns:210px 1fr 96px; align-items:center; gap:8px;
  padding:3px 0; font-size:13px; cursor:default; }}
.bar-row:hover {{ background:var(--grid); border-radius:4px; }}
.bar-label {{ color:var(--ink2); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.bar-track {{ height:12px; border-left:1px solid var(--axis); }}
.bar {{ display:block; height:100%; background:var(--bar); border-radius:0 4px 4px 0; min-width:2px; }}
.bar-val {{ text-align:right; font-variant-numeric:tabular-nums; }}
.note {{ font-size:12px; color:var(--muted); margin:8px 0 0; }}
.scroll {{ overflow-x:auto; border:1px solid var(--ring); border-radius:10px; background:var(--surface); }}
.scroll.tall {{ max-height:80vh; overflow-y:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:13px; }}
th, td {{ padding:6px 8px; border-bottom:1px solid var(--grid); text-align:left; vertical-align:top; }}
thead th {{ position:sticky; top:0; background:var(--surface); color:var(--ink2); font-weight:600;
  border-bottom:1px solid var(--axis); z-index:1; }}
.num td {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
.grid tbody th {{ font-weight:500; white-space:nowrap; }}
td.heat {{ background:rgba(var(--heat),calc(var(--a)*.55)); text-align:right;
  font-variant-numeric:tabular-nums; white-space:nowrap; }}
td.heat small {{ color:var(--ink2); }}
.segs td {{ min-width:120px; max-width:280px; }}
.segs td.n {{ min-width:0; font-variant-numeric:tabular-nums; }}
.segs td.slow {{ background:var(--warn-bg); }}
.sec {{ display:block; color:var(--muted); font-size:11px; }}
.flag {{ color:var(--ink); font-weight:600; }}
.muted {{ color:var(--muted); }}
.controls {{ display:flex; flex-wrap:wrap; gap:8px; align-items:flex-start; margin:8px 0; }}
.filters {{ display:flex; flex-wrap:wrap; gap:6px; }}
button {{ font:inherit; font-size:13px; padding:4px 10px; border-radius:999px; cursor:pointer;
  border:1px solid var(--axis); background:var(--surface); color:var(--ink); }}
button[aria-pressed="true"] {{ background:var(--ink); color:var(--surface); border-color:var(--ink); }}
.cols summary {{ cursor:pointer; font-size:13px; color:var(--ink2); padding:4px 0; }}
.cols div {{ display:flex; flex-wrap:wrap; gap:4px 14px; font-size:13px; padding:6px 0; }}
details > summary {{ cursor:pointer; }}
.two {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:10px; }}
.two p {{ font-size:13px; white-space:pre-wrap; }}
#tip {{ position:fixed; pointer-events:none; background:var(--ink); color:var(--surface);
  font-size:12px; padding:6px 8px; border-radius:6px; max-width:320px; display:none; z-index:10; }}
@media (max-width:760px) {{
  .verdict, .charts, .two {{ grid-template-columns:1fr; }}
  .bar-row {{ grid-template-columns:120px 1fr 80px; }}
}}
</style></head><body><main>
<h1>Breeze-ASR-25 與現行 faster-whisper 對照</h1>
<p class="sub">2026-10-27 小型支線。同一批 74 段，每段直接送進模型，不經 RMS 重試、重切、D14／D16／D29／D30 捨棄，
看的是模型本身。產生方式：<code>experiments/breeze_compare_page.py</code>。</p>

<div class="verdict">
  <div class="card"><h3>Breeze 的優點</h3><ul>
    <li>{hs_n} 段幻覺段裡，FW 寫出 prompt／hotwords 的字或亂碼、每段卡 2–4 秒；Breeze 寫空字串或一個短詞。
      這 {hs_n} 段 FW 共花 {fw_hsec} 秒，Breeze {br_hsec} 秒。</li>
    <li>近乎無聲時不寫「感謝觀看」這類字幕句。原版 large-v2 會寫，所以這是聯發科微調的效果，不是底模本來就這樣。</li>
    <li>給不給 prompt 都穩，不會被 prompt 帶壞。</li>
  </ul></div>
  <div class="card"><h3>Breeze 的缺點</h3><ul>
    <li>完全不出標點（全形、半形都沒有），只有空格；給了 prompt 也一樣。</li>
    <li>長段慢：8 分鐘整檔 FW {fw_long} 秒、Breeze {br_long} 秒；VRAM 多 {vram_more} GB。</li>
    <li>一般段的準確度跟 FW 差不多，沒有明顯更準；對 Harrison 標過的 7 段，FW 仍最接近。</li>
    <li>這些幻覺段在現行系統已由 D16（捨棄極短子段）、D29（捨棄回吐）、D31（段落下限 1.5 秒）擋掉，
      D31 上線後 {after_segs} 段沒有再出現。所以 Breeze 的優點，現在主要省的是被擋之前那幾秒。</li>
  </ul></div>
</div>

<div class="kpis">{kpis}</div>

<h2>1. 幻覺段：兩邊各寫了什麼</h2>
<p>{hs_n} 段＝已知幻覺 6 段＋被 D16／D29 捨棄 12 段。其中 {hs_short} 段短於 1.1 秒；本機 Qwen3-ASR 和 Qwen3-Omni
都只聽到一個語助詞。Silero 對整段的最高語音機率：{hs_vad_low} 段不到 0.2；對照的 {normal_n} 段正常短段最低也有 {normal_min_vad}。
逐段內容在下方第 5 節，選「已知幻覺」「被捨棄」就能並排看。</p>
<div class="charts">{hall_bars}{slow_bars}</div>

<h2>2. 一般段：對本機 Qwen3-Omni 盲聽差多少字</h2>
<p>參考是本機 Qwen3-Omni 不給任何提示的聽寫，不是正解；它跟 Qwen3-ASR 在非幻覺段差 100／2080 字（約 5%），
所以 5% 以內的差距分不出誰對。格子裡是差字數（差字數÷Omni 字數），顏色越深差越多，滑過去看分母。
最後兩欄 Omni 每段只聽到一個語助詞，比例沒有意義，只列多寫的字數，顏色以該欄最差的引擎為最深。</p>
{gap_table}

<h2>3. 速度、標點</h2>
<div class="charts">{speed_bars}{punct_bars}</div>
{long_html}

<h2>4. 全部引擎一字排開</h2>
{engine_table}

<h2>5. 逐段並排（74 段）</h2>
<p>黃底加「⚠ 慢」是轉錄超過 1.5 秒的格。VAD 最高只算幻覺段和正常短段：是把那段單獨餵給 Silero 的結果，
跟即時串流當時看到的前後文不同，只當「有沒有人聲」的粗略參考。</p>
{segment_table}

<h2>6. 現在的 FW 幻覺是 prompt 造成的嗎</h2>
<p>把 prompt 拆開跑同一批 74 段（turbo、同樣解碼設定）：</p>
{prompt_table}
<ul>
  <li>主因是 hotwords：只給 hotwords 有 {hot_slow} 段超過 1.5 秒，只給 initial_prompt 剩 {nohot_slow} 段，都不給 {noprompt_slow} 段。</li>
  <li>initial_prompt 不是純虧損：拿掉後 turbo 輸出 {noprompt_simp} 個簡體字、標點變少，近乎無聲的段會寫「感谢观看」這類字幕句。</li>
  <li>標點來自 initial_prompt：只給 hotwords 時每 100 字只剩 {hot_punct} 個標點。</li>
  <li>hotwords 帶來多少好處沒量過；D8 當時只確認短詞不傷品質。這 74 段裡 Omni 聽到的文字含 hotwords 詞的只有
    {hot_segs} 段，所以上表最後一欄看不出 hotwords 的好處，也看不出壞處（各設定差距在 Omni 本身約 5% 的誤差內）。</li>
</ul>
<p>現行系統實際發生的頻率（<code>history.sqlite3</code> 的每次嘗試）：</p>
{live_table}
<p>D31 上線前，有 {before_slow} 段曾出現超過 1.5 秒的嘗試，佔全部轉錄時間的 {before_pct}；
這些都會被 D14／D16／D29 擋掉或重試，代價是那幾秒的等待。D31 上線後還沒有再出現，但資料只有幾天。</p>

<h2>資料來源</h2>
<ul>
  <li>74 段＝<code>second_listener.build_set</code> 的 44 段（已知幻覺 6、被捨棄 12、正常短段 19、Harrison 標過的 7）
    ＋已有 Qwen3-ASR 文字的 3–10 秒、≥10 秒各隨機 15 段（seed 0）。</li>
  <li>各引擎的原始輸出：<code>experiments/results/breeze_asr25/*.jsonl</code>，由
    <code>experiments/breeze_asr25.py run</code> 產生；Omni 盲聽快取在 <code>data/logs/review/audio_judge/runs.jsonl</code>。</li>
  <li>差字數用 <code>asr_input.eval.metrics.error_rate</code>，正規化不折疊重複（重複迴圈正是要看的）。</li>
  <li>文字結論與歷次紀錄：<code>docs/faster-whisper-customization-plan.md</code>「Breeze-ASR-25」兩節。</li>
</ul>
</main>
<div id="tip" role="tooltip"></div>
<script>
const tip = document.getElementById('tip');
document.addEventListener('mousemove', e => {{
  const t = e.target.closest('[data-tip]');
  if (!t) {{ tip.style.display = 'none'; return; }}
  tip.textContent = t.dataset.tip;
  tip.style.display = 'block';
  const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
  tip.style.left = x + 'px';
  tip.style.top = (e.clientY + 14) + 'px';
}});
document.querySelectorAll('[data-filter]').forEach(b => b.addEventListener('click', () => {{
  document.querySelectorAll('[data-filter]').forEach(x => x.setAttribute('aria-pressed', x === b));
  const g = b.dataset.filter;
  document.querySelectorAll('.segs tbody tr').forEach(r => {{
    r.hidden = g !== 'all' && r.dataset.group !== g;
  }});
}}));
document.querySelectorAll('[data-toggle]').forEach(c => c.addEventListener('change', () => {{
  document.querySelectorAll(`[data-col="${{c.dataset.toggle}}"]`).forEach(x => x.hidden = !c.checked);
}}));
</script>
</body></html>
"""


def main() -> int:
    PAGE.write_text(render(collect()), encoding="utf-8")
    print(PAGE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
