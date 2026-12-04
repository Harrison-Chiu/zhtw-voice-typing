"""H-line trial: error-correlation clustering on cached local data (TODO H #1, no GPU).

Pure Python (no GPU, no cloud API, no numpy). Uses:
- `data/logs/review/diagnosis_2026-10-20.json` (`fw`, `qw`, `aa`, `f3`)
- `experiments/results/fw_confidence/results.jsonl` (`fr`: FW rerun)
- `data/logs/review/audio_judge/runs.jsonl` (cached M1 blind dictation `heard`)

Outputs statistics and ASCII cluster trees only (no transcript text). Writes
summary JSON to `experiments/results/source_families_trial_2026-12-05.json`.

Usage:
    $env:PYTHONPATH='src;.venv/Lib/site-packages'
    python experiments/source_families_trial.py
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from asr_input.eval.consensus import families as legacy_families  # noqa: E402
from asr_input.eval.families import (  # noqa: E402
    agglomerative_cluster,
    cut_families,
    format_dendrogram,
    pairwise_error_correlation,
)
from asr_input.eval.normalize import STEPS, normalize  # noqa: E402

REVIEW = ROOT / "data" / "logs" / "review"
DIAG_PATH = REVIEW / "diagnosis_2026-10-20.json"
RERUN_PATH = ROOT / "experiments" / "results" / "fw_confidence" / "results.jsonl"
RUNS_PATH = REVIEW / "audio_judge" / "runs.jsonl"
OUT_JSON = ROOT / "experiments" / "results" / "source_families_trial_2026-12-05.json"

S2T = opencc.OpenCC("s2t").convert
NORM_STEPS = tuple(s for s in STEPS if s != "repeat")

ASR_SOURCES = ("fw", "fr", "qw", "aa", "f3")
JUDGE_MODELS = {
    "om_cloud": "qwen/qwen3.8-omni-flash",
    "om_local": "local/qwen3-omni-30b-a3b-q4km",
    "mimo": "xiaomi/mimo-v2.6-flash",
    "gemma_e4b": "local/gemma-4-e4b-qat-q4_0",
}


def norm_fn(text: str | None) -> str:
    return normalize(text or "", S2T, steps=NORM_STEPS)


def load_dataset() -> tuple[list[dict[str, str | None]], dict[str, int]]:
    diag_rows = json.loads(DIAG_PATH.read_text(encoding="utf-8"))
    rerun: dict[str, str] = {}
    if RERUN_PATH.exists():
        for line in RERUN_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rerun[r["key"]] = r["text"]

    # Load cached M1 blind dictation `heard` per (clip, judge_alias)
    m1_heard: dict[str, dict[str, str]] = {}
    if RUNS_PATH.exists():
        runs: dict[str, dict] = {}
        for line in RUNS_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if "error" not in r or r["id"] not in runs:
                    runs[r["id"]] = r
        alias_of = {v: k for k, v in JUDGE_MODELS.items()}
        for r in runs.values():
            if r.get("mode") != "m1":
                continue
            alias = alias_of.get(r.get("model", ""))
            if not alias:
                continue
            heard = (r.get("parsed") or {}).get("heard")
            if heard is not None:
                m1_heard.setdefault(r["clip"], {})[alias] = heard

    rows: list[dict[str, str | None]] = []
    for r in diag_rows:
        k = r["key"]
        item: dict[str, str | None] = {
            "fw": r.get("fw"),
            "fr": rerun.get(k),
            "qw": r.get("qw"),
            "aa": r.get("aa"),
            "f3": r.get("f3"),
        }
        for alias in JUDGE_MODELS:
            item[alias] = m1_heard.get(k, {}).get(alias)
        rows.append(item)

    counts = {
        name: sum(1 for row in rows if row.get(name) is not None)
        for name in (*ASR_SOURCES, *JUDGE_MODELS)
    }
    return rows, counts


def print_corr_table(title: str, corr: dict, sources: tuple[str, ...]) -> None:
    print(f"\n=== {title} ===")
    print("  Pair       | n_com | n_act | n11 | same | id_jacc | co_jacc | kappa  | dist  | 95% CI")
    for pair, c in sorted(corr.items(), key=lambda kv: kv[1].distance):
        print(
            f"  {pair[0]:9s}-{pair[1]:9s} | {c.n_common:5d} | {c.n_active:5d} | "
            f"{c.n_both_wrong:3d} | {c.n_same_error:4d} | {c.identical_error_jaccard:7.3f} | "
            f"{c.co_error_jaccard:7.3f} | {c.error_kappa:6.3f} | {c.distance:5.3f} | "
            f"[{c.distance_ci_low:.3f}, {c.distance_ci_high:.3f}]"
        )
    merges = agglomerative_cluster(sources, corr)
    print(format_dendrogram(merges))
    if merges:
        # Show families at mid-cut 0.65 and 0.75 for inspection
        for th in (0.60, 0.70, 0.80):
            fams = cut_families(sources, merges, th)
            groups: dict[str, list[str]] = {}
            for s, g in fams.items():
                groups.setdefault(g, []).append(s)
            pretty = " | ".join("+".join(v) for v in groups.values())
            print(f"  cut@{th:.2f} ({len(groups)} 族): {pretty}")


def serialize_corr(corr: dict, sources: tuple[str, ...]) -> dict:
    merges = agglomerative_cluster(sources, corr)
    return {
        "pairs": {f"{k[0]}-{k[1]}": asdict(v) for k, v in corr.items()},
        "merges": [asdict(m) for m in merges],
        "cuts": {f"{th:.2f}": cut_families(sources, merges, th) for th in (0.60, 0.70, 0.80)},
    }


def main() -> int:
    rows, counts = load_dataset()
    print(f"總段數：{len(rows)}；各來源覆蓋：{counts}")

    common5 = [r for r in rows if all(r.get(s) is not None for s in ASR_SOURCES)]
    print(f"ASR 五來源共同段數：{len(common5)}")

    # Legacy baseline on common5
    old_fams = legacy_families(common5, ("qw", "aa", "f3"), ("fw", "fr"), ratio=0.8)
    print(f"舊版 consensus.families(ratio=0.8) on common5：{old_fams}")

    out: dict = {"counts": counts, "common5_n": len(common5), "legacy_families_common5": old_fams}

    # 1a: ASR 5 sources on common5, ref_pool WITHOUT duplicate `fr`
    corr_1a = pairwise_error_correlation(
        common5,
        ASR_SOURCES,
        normalizer=norm_fn,
        ref_pool=("fw", "qw", "aa", "f3"),
    )
    print_corr_table(
        "實驗 1a：ASR 五來源（common5 n=105，ref_pool 排除分身 fr）", corr_1a, ASR_SOURCES
    )
    out["exp1a_common5_no_fr_ref"] = serialize_corr(corr_1a, ASR_SOURCES)

    # 1a-all: ASR 5 sources on ALL 747 segments (not just common5) with ref_pool excluding fr
    corr_1a_all = pairwise_error_correlation(
        rows,
        ASR_SOURCES,
        normalizer=norm_fn,
        ref_pool=("fw", "qw", "aa", "f3"),
    )
    print_corr_table(
        "實驗 1a-all：ASR 五來源（全體 747 段各自共同覆蓋，ref_pool 排除 fr）",
        corr_1a_all,
        ASR_SOURCES,
    )
    out["exp1a_all_no_fr_ref"] = serialize_corr(corr_1a_all, ASR_SOURCES)

    # 1a-with-fr: control showing bias when twin `fr` stays in ref_pool
    corr_1a_with_fr = pairwise_error_correlation(
        common5,
        ASR_SOURCES,
        normalizer=norm_fn,
        ref_pool=ASR_SOURCES,
    )
    print_corr_table(
        "對照：ASR 五來源（common5，ref_pool 含分身 fr）", corr_1a_with_fr, ASR_SOURCES
    )
    out["exp1a_common5_with_fr_ref"] = serialize_corr(corr_1a_with_fr, ASR_SOURCES)

    # 1b: ASR 5 sources evaluated against cached audio judge M1 (`om_cloud`) as external_ref
    corr_1b = pairwise_error_correlation(
        rows,
        ASR_SOURCES,
        normalizer=norm_fn,
        external_ref="om_cloud",
    )
    print_corr_table(
        "實驗 1b：ASR 五來源（以外部音訊裁判 om_cloud M1 盲聽為參考）", corr_1b, ASR_SOURCES
    )
    out["exp1b_ext_om_cloud"] = serialize_corr(corr_1b, ASR_SOURCES)

    # 2: Cross-source including audio judges (pairwise overlap + leave-one-out excluding twin fr)
    # Check pairwise sample sizes with audio judges first
    cross_sources = ("fw", "qw", "aa", "f3", "om_cloud", "om_local", "mimo", "gemma_e4b")
    corr_2 = pairwise_error_correlation(
        rows,
        cross_sources,
        normalizer=norm_fn,
        ref_pool=("fw", "qw", "aa", "f3", "om_cloud", "mimo"),
    )
    print_corr_table(
        "實驗 2：跨來源（ASR 聽者 + 快取音訊裁判 M1 盲聽，各自共同覆蓋）", corr_2, cross_sources
    )
    out["exp2_cross_all"] = serialize_corr(corr_2, cross_sources)

    # Also check strict common subset for om_cloud + fw + qw + aa + f3
    common_om = [
        r for r in rows if all(r.get(s) is not None for s in ("fw", "qw", "aa", "f3", "om_cloud"))
    ]
    print(f"\n其中 fw+qw+aa+f3+om_cloud 五者共有段數：{len(common_om)}")
    if common_om:
        corr_2_sub = pairwise_error_correlation(
            common_om,
            ("fw", "qw", "aa", "f3", "om_cloud"),
            normalizer=norm_fn,
        )
        print_corr_table(
            f"實驗 2b：fw+qw+aa+f3+om_cloud 嚴格共同段（n={len(common_om)}）",
            corr_2_sub,
            ("fw", "qw", "aa", "f3", "om_cloud"),
        )
        out["exp2b_common_om"] = serialize_corr(corr_2_sub, ("fw", "qw", "aa", "f3", "om_cloud"))

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已寫入統計結果：{OUT_JSON}（不含逐字稿）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
