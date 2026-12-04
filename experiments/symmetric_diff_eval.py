"""Evaluate symmetric sequential diff on cached audio-judge and 747-segment data (TODO item 15).

Pure Python (no GPU, no cloud API, no numpy/soundfile). Reads cached outputs from:
- `data/logs/review/diagnosis_2026-10-20.json`
- `data/logs/review/tier_metric/sample.json`
- `data/logs/review/audio_judge/runs.jsonl`
- `experiments/results/fw_confidence/results.jsonl` (optional `fr` rerun)

Prints counts only (never prints transcript text) and writes non-transcript summary
metrics to `data/logs/review/diff_compare/eval_summary.json`.

Usage:
    $env:PYTHONPATH='src;.venv/Lib/site-packages'
    python experiments/symmetric_diff_eval.py
"""

from __future__ import annotations

import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc
import pypinyin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from asr_input.eval.diff_compare import (  # noqa: E402
    ORTHOGRAPHY_TOLERATED,
    WITH_HOMOPHONE_TOLERATED,
    WITH_PARTICLE_TOLERATED,
    WITH_SOUND_TOLERATED,
    pair_diff_summary,
    prepare_text,
    symmetric_compare,
)
from asr_input.eval.harmless import is_filler  # noqa: E402

REVIEW = ROOT / "data" / "logs" / "review"
DIAG_PATH = REVIEW / "diagnosis_2026-10-20.json"
SAMPLE_PATH = REVIEW / "tier_metric" / "sample.json"
RUNS_PATH = REVIEW / "audio_judge" / "runs.jsonl"
RERUN_PATH = ROOT / "experiments" / "results" / "fw_confidence" / "results.jsonl"
OUT_DIR = REVIEW / "diff_compare"

S2T = opencc.OpenCC("s2t").convert
HAN_RE = re.compile(r"[\u4e00-\u9fff]")
JUDGE_MODEL = "qwen/qwen3.8-omni-flash"

PRESETS = {
    "P1_基礎寫法": ORTHOGRAPHY_TOLERATED,
    "P2_+語尾助詞": WITH_PARTICLE_TOLERATED,
    "P3_+同音字": WITH_HOMOPHONE_TOLERATED,
    "P4_+近音字": WITH_SOUND_TOLERATED,
}


def pinyin_toneless(text: str) -> list[str]:
    return pypinyin.lazy_pinyin(text)


def m1_flags(heard: str, fw_text: str) -> bool:
    """Same target rule as `tier_validate.judge`: >= 2 consecutive non-filler Han chars."""
    a = prepare_text(fw_text, S2T)
    b = prepare_text(heard, S2T)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        x, y = a[i1:i2], b[j1:j2]
        if (
            op != "equal"
            and max(len(HAN_RE.findall(x)), len(HAN_RE.findall(y))) >= 2
            and not (is_filler(x) and is_filler(y))
        ):
            return True
    return False


def band(sec: float) -> str:
    if sec < 1.0:
        return "<1s"
    if sec < 3.0:
        return "1-3s"
    if sec < 10.0:
        return "3-10s"
    return ">=10s"


def load_judge_targets(diag_by_key: dict[str, dict]) -> dict[str, str]:
    """Return key -> 'err' | 'clean' | 'disagree' from cached qwen-omni M1+M2."""
    runs: dict[str, dict] = {}
    for line in RUNS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if "error" not in r or r["id"] not in runs:
            runs[r["id"]] = r

    heard: dict[str, dict[str, str]] = defaultdict(dict)
    for r in runs.values():
        k = r.get("clip")
        if r.get("model") != JUDGE_MODEL or k not in diag_by_key:
            continue
        mode = r.get("mode")
        if mode not in ("m1", "m2"):
            continue
        if mode == "m2" and r.get("text") != (diag_by_key[k].get("fw") or ""):
            continue
        h = (r.get("parsed") or {}).get("heard")
        if h is not None:
            heard[k][mode] = h

    targets: dict[str, str] = {}
    for k, hs in heard.items():
        if len(hs) < 2:
            continue
        fw = diag_by_key[k].get("fw") or ""
        flags = [m1_flags(h, fw) for h in hs.values()]
        if all(flags):
            targets[k] = "err"
        elif not any(flags):
            targets[k] = "clean"
        else:
            targets[k] = "disagree"
    return targets


def main() -> int:
    diag_rows = json.loads(DIAG_PATH.read_text(encoding="utf-8"))
    diag_by_key = {r["key"]: r for r in diag_rows}
    sample_rows = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    sample_keys = {r["key"] for r in sample_rows}

    rerun: dict[str, str] = {}
    if RERUN_PATH.exists():
        for line in RERUN_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rerun[r["key"]] = r["text"]

    targets = load_judge_targets(diag_by_key)
    target_counts = Counter(targets.values())
    print(
        f"診斷母體：{len(diag_rows)} 段；快取音訊裁判（M1+M2 一致）覆蓋：{len(targets)} 段 {dict(target_counts)}"
    )

    # Evaluate on all judge-labelled segments (and separately on tier_metric sample)
    eval_sets = {
        "all_judged": [r for r in diag_rows if targets.get(r["key"]) in ("err", "clean")],
        "tier_metric_sample": [
            r
            for r in diag_rows
            if r["key"] in sample_keys and targets.get(r["key"]) in ("err", "clean")
        ],
    }

    summary_out: dict = {
        "diag_total": len(diag_rows),
        "judge_coverage": dict(target_counts),
        "eval_sets": {},
        "symmetric_747": {},
    }

    for set_name, rows in eval_sets.items():
        pos_total = sum(1 for r in rows if targets[r["key"]] == "err")
        neg_total = sum(1 for r in rows if targets[r["key"]] == "clean")
        print(f"\n=== 音訊裁判對照集：{set_name}（錯={pos_total}, 乾淨={neg_total}）===")

        # Precompute closest-listener effective_chars per preset
        # Note: to measure whether FW itself differs from listeners, take min over available listeners
        # (qw, aa, f3) — same pairing idea as tier_metric.py, now using sequential diff!
        set_results = {}
        for pname, ignore in PRESETS.items():
            closest_errs: dict[str, int] = {}
            for r in rows:
                fw = r.get("fw") or ""
                vals = [
                    pair_diff_summary(
                        fw, r[lk], ignore=ignore, to_traditional=S2T, pinyin=pinyin_toneless
                    ).effective_chars
                    for lk in ("qw", "aa", "f3")
                    if r.get(lk) is not None
                ]
                closest_errs[r["key"]] = min(vals) if vals else 0

            preset_table = {}
            for k_thresh in (1, 2, 3, 4):
                by_band = {}
                for b in ("全部", "<1s", "1-3s", "3-10s", ">=10s"):
                    sub = [r for r in rows if b == "全部" or band(r["sec"]) == b]
                    pos = [r for r in sub if targets[r["key"]] == "err"]
                    neg = [r for r in sub if targets[r["key"]] == "clean"]
                    tp = sum(1 for r in pos if closest_errs[r["key"]] >= k_thresh)
                    fp = sum(1 for r in neg if closest_errs[r["key"]] >= k_thresh)
                    by_band[b] = {"tp": tp, "pos": len(pos), "fp": fp, "neg": len(neg)}
                all_b = by_band["全部"]
                print(
                    f"  {pname:14s} | 差異>={k_thresh}字 | 抓到 {all_b['tp']:2d}/{all_b['pos']} | "
                    f"誤標 {all_b['fp']:2d}/{all_b['neg']}"
                )
                preset_table[f">={k_thresh}"] = by_band
            set_results[pname] = preset_table
        summary_out["eval_sets"][set_name] = set_results

    # Symmetric comparison across all 747 segments (FW, QW, AA, F3)
    print("\n=== 全體 747 段對稱結構分布（不以 FW 為主角，暫定容許 P2_+語尾助詞）===")
    for max_diff in (1, 2):
        status_counts: Counter[str] = Counter()
        outlier_counts: Counter[str] = Counter()
        for r in diag_rows:
            srcs = {k: r.get(k) for k in ("fw", "qw", "aa", "f3") if r.get(k) is not None}
            res = symmetric_compare(
                srcs,
                max_diff_chars=max_diff,
                ignore=WITH_PARTICLE_TOLERATED,
                to_traditional=S2T,
                pinyin=pinyin_toneless,
            )
            status_counts[res.status] += 1
            if res.status == "single_outlier" and res.outlier:
                outlier_counts[res.outlier] += 1
        print(
            f"  容許<= {max_diff} 字：狀態={dict(status_counts)} | "
            f"single_outlier 歸屬={dict(outlier_counts)}"
        )
        summary_out["symmetric_747"][f"max_diff_{max_diff}"] = {
            "status": dict(status_counts),
            "outliers": dict(outlier_counts),
        }

    # Check common 5-source subset (fw, fr, qw, aa, f3)
    common5 = [
        r
        for r in diag_rows
        if r["key"] in rerun and all(r.get(k) is not None for k in ("fw", "qw", "aa", "f3"))
    ]
    c5_status: Counter[str] = Counter()
    c5_outliers: Counter[str] = Counter()
    for r in common5:
        srcs = {
            "fw": r["fw"],
            "fr": rerun[r["key"]],
            "qw": r["qw"],
            "aa": r["aa"],
            "f3": r["f3"],
        }
        res = symmetric_compare(
            srcs,
            max_diff_chars=1,
            ignore=WITH_PARTICLE_TOLERATED,
            to_traditional=S2T,
            pinyin=pinyin_toneless,
        )
        c5_status[res.status] += 1
        if res.status == "single_outlier" and res.outlier:
            c5_outliers[res.outlier] += 1
    print(
        f"  五來源共有 {len(common5)} 段（容許<=1字）：狀態={dict(c5_status)} | "
        f"single_outlier 歸屬={dict(c5_outliers)}"
    )
    summary_out["symmetric_common5"] = {
        "n": len(common5),
        "status": dict(c5_status),
        "outliers": dict(c5_outliers),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "eval_summary.json").write_text(
        json.dumps(summary_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n已寫入統計摘要：{OUT_DIR / 'eval_summary.json'}（不含逐字稿）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
