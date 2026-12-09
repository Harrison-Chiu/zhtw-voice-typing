"""B9 feasibility: candidate words from the beam's other hypotheses (2026-12-09 nightly).

FW already runs beam search with 5 beams and keeps only the best. CTranslate2's generate()
can return the other finished beams (num_hypotheses); FW reads only sequences_ids[0], so
asking for more leaves FW's own text path alone. Where the hypotheses disagree is a span
FW was unsure about, and the other hypotheses' text there is a candidate.

Questions this answers (plan B9 / lighthouse 3):
  1. is the best hypothesis identical with num_hypotheses=5 (text unchanged, a default-on rule)?
  2. on segments the audio judge called 錯, does any other hypothesis come closer to what the
     judge heard (would a candidate have helped)? on 乾淨 segments, how many spans would be marked
     (noise the user would see)?
  3. extra time (CPU here; GPU is held by another project: the ratio is a proxy, not the gate)

Labels: data/logs/review/tier_validate/judge.json (audio judge, error-labels-plan §9), judge's
heard text from the M1 run. Runs on CPU, 4 threads.

    uv run python experiments/nbest_candidates.py run --n-err 80 --n-clean 60 --check 30
    uv run python experiments/nbest_candidates.py score
    # segments after 2026-10-21 (experiments/daily_judge.py labels):
    uv run python experiments/nbest_candidates.py run --judge data/logs/review/daily_judge/judge.json --out daily.jsonl --n-err 36 --n-clean 166 --check 0

Output experiments/results/nbest_candidates/run.jsonl (gitignored: transcripts). Stdout: counts.
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))

OUT = ROOT / "experiments" / "results" / "nbest_candidates"
JUDGE = ROOT / "data" / "logs" / "review" / "tier_validate" / "judge.json"
JUDGE_MODEL = "qwen/qwen3.8-omni-flash"
PROMPT = "使用繁體中文，台灣用語。"
HOTWORDS = "詞表 待辦 清單 聲學 標點 主分支 逗號"


class NBestProxy:
    """Stands in for the CTranslate2 Whisper object; adds num_hypotheses to beam calls."""

    def __init__(self, inner, n: int):
        self._inner, self._n, self.calls = inner, n, []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def generate(self, features, prompts, **kw):
        beam = "num_hypotheses" not in kw and kw.get("beam_size", 1) > 1
        if beam and self._n > 1:
            kw["num_hypotheses"] = min(self._n, kw["beam_size"])
        res = self._inner.generate(features, prompts, **kw)
        self.calls.append(
            {
                "beam": beam,
                "seqs": [list(s) for s in res[0].sequences_ids],
                "scores": list(res[0].scores),
            }
        )
        return res


def heard_texts() -> dict[str, str]:
    import audio_judge_run as ajr

    out = {}
    for r in ajr.load_runs().values():
        if r.get("model") == JUDGE_MODEL and r.get("mode") == "m1":
            h = (r.get("parsed") or {}).get("heard")
            if h:
                out[r["clip"]] = h
    return out


def run(n_err: int, n_clean: int, check: int, judge_path: Path = JUDGE, out_name: str = "run.jsonl") -> None:
    import soundfile as sf
    from audio_judge import DB, clip_for
    from faster_whisper import WhisperModel
    from faster_whisper.tokenizer import Tokenizer
    from opencc import OpenCC

    judge = json.loads(judge_path.read_text("utf-8"))
    heard = heard_texts()
    rng = random.Random(1209)
    err = sorted(k for k, v in judge.items() if v[0] == "錯" and k in heard)
    clean = sorted(k for k, v in judge.items() if v[0] == "乾淨" and k in heard)
    keys = rng.sample(err, min(n_err, len(err))) + rng.sample(clean, min(n_clean, len(clean)))
    rng.shuffle(keys)
    OUT.mkdir(parents=True, exist_ok=True)
    done = set()
    path = OUT / out_name
    if path.exists():
        done = {json.loads(x)["key"] for x in path.read_text("utf-8").splitlines() if x.strip()}
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=4)
    tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language="zh")
    cc = OpenCC("s2t")
    inner = model.model

    def text_of(seq):
        return cc.convert(tok.decode([t for t in seq if t < tok.eot]).strip())

    def go(n):
        proxy = NBestProxy(inner, n)
        model.model = proxy
        t0 = time.perf_counter()
        segs, _ = model.transcribe(audio, language="zh", beam_size=5, initial_prompt=PROMPT, hotwords=HOTWORDS)
        text = cc.convert("".join(s.text for s in segs).strip())
        dt = time.perf_counter() - t0
        model.model = inner
        return text, dt, proxy.calls

    with path.open("a", encoding="utf-8") as f:
        for i, k in enumerate(keys):
            if k in done:
                continue
            wav = clip_for(con, k)[0]
            if wav is None:
                continue
            audio, sr = sf.read(wav, dtype="float32")
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            text5, dt5, calls = go(5)
            rec = {"key": k, "label": judge[k][0], "sec": round(len(audio) / sr, 2), "text": text5,
                   "dt5": round(dt5, 3), "heard": heard[k]}
            if i < check:
                text1, dt1, _ = go(1)
                rec.update(text1=text1, dt1=round(dt1, 3))
            rec["windows"] = [
                {"beam": c["beam"], "hyps": [text_of(s) for s in c["seqs"]], "scores": [round(x, 4) for x in c["scores"]]}
                for c in calls
            ]
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{i + 1}/{len(keys)} {rec['label']} {rec['sec']}s dt5={dt5:.1f}", flush=True)


def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def spans(best: str, alt: str) -> list[tuple[str, str]]:
    sm = difflib.SequenceMatcher(None, best, alt, autojunk=False)
    return [(best[i1:i2], alt[j1:j2]) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal"]


def score(out_name: str = "run.jsonl") -> None:
    """Uses the production filter (asr_input.processing.candidates) on s2t-converted hypotheses."""
    import audio_judge_run as ajr

    from asr_input.processing.candidates import build_candidates

    rows = [json.loads(x) for x in (OUT / out_name).read_text("utf-8").splitlines() if x.strip()]
    beam_only = [r for r in rows if all(w["beam"] for w in r["windows"])]
    same = [r for r in beam_only if "text1" in r]
    print(f"segments {len(rows)}, beam only (no temperature fallback) {len(beam_only)}")
    print(f"identity on beam-only: {sum(r['text1'] == r['text'] for r in same)}/{len(same)}; "
          f"with fallback (sampling is random either way): "
          f"{sum(r['text1'] == r['text'] for r in rows if 'text1' in r and r not in beam_only)}"
          f"/{sum(1 for r in rows if 'text1' in r and r not in beam_only)}")
    if same:
        r1, r5 = sum(r["dt1"] for r in same), sum(r["dt5"] for r in same)
        print(f"CPU time, beam-only pairs: n=1 {r1:.0f}s vs n=5 {r5:.0f}s (ratio {r5 / r1:.3f}; CPU shared with other jobs)")
    for lab in ("錯", "乾淨"):
        rs = [r for r in beam_only if r["label"] == lab]
        if not rs:
            continue
        marked = helped = n_spans = right_option = 0
        for r in rs:
            alts = []
            for wi in r["windows"]:
                for h in wi["hyps"][1:]:
                    if h and h != wi["hyps"][0] and wi["hyps"][0] in r["text"]:
                        alts.append(r["text"].replace(wi["hyps"][0], h, 1))
            spans = build_candidates(r["text"], alts)
            n_spans += len(spans)
            marked += bool(spans)
            ref = ajr.light(r["heard"])
            base = lev(ajr.light(r["text"]), ref)
            best = base
            for s in spans:
                for opt in s["options"]:
                    cand = r["text"][: s["start"]] + opt + r["text"][s["end"]:]
                    d = lev(ajr.light(cand), ref)
                    if d < best:
                        best = d
            if best < base:
                helped += 1
                right_option += base - best
        print(f"{lab}: {len(rs)} segs, with spans {marked}, spans {n_spans} (mean {n_spans / len(rs):.2f}), "
              f"some option moves text toward heard: {helped} segs ({right_option} chars)")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--n-err", type=int, default=80)
    r.add_argument("--n-clean", type=int, default=60)
    r.add_argument("--check", type=int, default=30)
    r.add_argument("--judge", type=Path, default=JUDGE)
    r.add_argument("--out", default="run.jsonl")
    sc = sub.add_parser("score")
    sc.add_argument("--out", default="run.jsonl")
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.n_err, a.n_clean, a.check, a.judge, a.out)
    else:
        score(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
