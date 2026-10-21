"""Per-segment time of the offline checking components that are not ASR (2026-10-21).

docs/nightly/2026-10-21_短段併段與語助詞/plan.md item D. The previous task timed the seven
normalisation steps (109.5 µs a segment, docs/nightly/2026-10-20_正規化/report.md); this adds the
rest of what a resident checker would run on each segment: the signal scan
(`asr_input.eval.signals.scan_segment`), the consensus tier (`asr_input.eval.consensus.tier`,
with and without the family vote and empty-listener rule), and the pinyin conversion an error-type
check would need (pypinyin, not a project dependency, so run with `--with pypinyin`).

    uv run --with pypinyin python experiments/component_cost.py

Each component runs over its whole population REPEAT times and the best pass is kept, so a
background job on the same CPU inflates the numbers less. Counts and times only.
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from scan_error_candidates import load_segments  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval import consensus  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.eval.signals import scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
REPEAT = 3
_s2t = opencc.OpenCC("s2t").convert


def best(fn, items) -> float:
    """Best of REPEAT passes, in µs per item."""
    times = []
    for _ in range(REPEAT):
        t = time.perf_counter()
        for x in items:
            fn(x)
        times.append(time.perf_counter() - t)
    return min(times) / len(items) * 1e6


def main() -> int:
    recs = load_segments(DB)
    segs = [r["_segment"] for r in recs]
    chars = statistics.mean(len(r["processed_text"]) for r in recs)
    print(f"訊號掃描：{len(segs)} 段（平均 {chars:.1f} 字）")
    print(f"  scan_segment             {best(scan_segment, segs):8.1f} µs／段")

    sources, _ = load_sources()
    rows = list(sources.values())
    listeners = ("qw", "aa", "f3")
    fam = consensus.families(rows, listeners, ("fw", "fr"))

    def f(t: str) -> str:
        return normalize(t, _s2t)

    def plain(src):
        return consensus.tier(src.get("fw"), {k: src.get(k) for k in listeners}, f)

    def with_rules(src):
        return consensus.tier(
            src.get("fw"), {k: src.get(k) for k in listeners}, f, families=fam, empty="clean"
        )

    t = time.perf_counter()
    consensus.families(rows, listeners, ("fw", "fr"))
    fam_ms = (time.perf_counter() - t) * 1e3
    print(f"\n層級判定：{len(rows)} 段（每段 1–3 個聽者，含正規化）")
    print(f"  tier（9.2 原規則）        {best(plain, rows):8.1f} µs／段")
    print(f"  tier（家族＋空白聽者）    {best(with_rules, rows):8.1f} µs／段")
    print(f"  families（整批一次）      {fam_ms:8.1f} ms")

    try:
        from pypinyin import lazy_pinyin
    except ImportError:
        print("\n拼音：沒裝 pypinyin，略過（用 uv run --with pypinyin）")
        return 0
    texts = [f(r["processed_text"]) for r in recs]
    lazy_pinyin("暖機")
    print(f"\n拼音轉換：{len(texts)} 段正規化後文字")
    print(
        f"  lazy_pinyin              {best(lambda s: lazy_pinyin(s, errors='ignore'), texts):8.1f} µs／段"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
