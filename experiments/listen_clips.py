"""Blind listening clips: is there an 呃 where faster-whisper stretched the next word? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on 「呃的盲聽片段」. Where Qwen wrote 呃 and
FW wrote nothing, FW's word to the right is usually stretched (`stretched_words.py`), but voiced
energy and pitch could not tell a spoken 呃 from a silent pause (`qwen_fillers_audio.py`). Only
listening can. This cuts, from the CPU word-timestamp decodes already saved, boundaries whose
right word lasts at least 0.6 s per character: 20 where Qwen wrote 呃 and 20 where FW and Qwen
agree, from 0.3 s before the left word to 0.3 s after the right word. Clips go to
data/logs/review/particles/listen/ (gitignored) in shuffled order; which is which is in
answer_key.json in the same folder. Writes files only; plays nothing.

    uv run python experiments/listen_clips.py
"""

from __future__ import annotations

import json
import random
import sqlite3
import sys
from difflib import SequenceMatcher
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
import particle_words as pw  # noqa: E402
from particle_agreement import clauses  # noqa: E402
from qwen_fillers_audio import qwen_texts  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from short_no_hotwords import audio_spec  # noqa: E402
from stretched_words import RANDOM, WORDS, boundaries  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "particles" / "listen"
N_EACH = 20
MIN_DPC = 0.6
PAD = 0.3


def main() -> int:
    recs = {f"{r['job_id']}:{r['segment_index']}": r for r in load_segments(DB)}
    qw = qwen_texts()
    rows = {}
    for path in (*WORDS, RANDOM):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rows.setdefault(r["key"], r)
    cands = {"呃": [], "對照": []}
    for key, rec in sorted(rows.items()):
        words = rec["words"]
        a, _ = clauses(recs[key]["processed_text"])
        b, _ = clauses(qw[key])
        norm, idx = pw.char_map(words)
        m = {}
        for op, i1, i2, j1, _ in SequenceMatcher(None, a, norm, autojunk=False).get_opcodes():
            if op == "equal":
                m.update({i1 + k: j1 + k for k in range(i2 - i1)})
        for i, kind in boundaries(a, b):
            if kind not in cands or i == 0 or i >= len(a):
                continue
            jl, jr = m.get(i - 1), m.get(i)
            if jl is None or jr is None or idx[jr] != idx[jl] + 1:
                continue
            left, right = words[idx[jl]], words[idx[jr]]
            dpc = max(right["end"] - right["start"], 0.0) / max(len(right["word"].strip()), 1)
            if dpc >= MIN_DPC:
                cands[kind].append((key, left["start"], right["end"], round(dpc, 2)))
    rng = random.Random(20261023)
    picked = []
    for kind, v in cands.items():
        # One boundary per segment, so a single recording cannot fill the sample.
        per_seg = {}
        for c in rng.sample(v, len(v)):
            per_seg.setdefault(c[0], c)
        pool = sorted(per_seg.values())
        picked += [(kind, *c) for c in rng.sample(pool, min(N_EACH, len(pool)))]
        print(f"{kind}：候選字界 {len(v)}（{len(pool)} 段），抽 {min(N_EACH, len(pool))}")
    rng.shuffle(picked)

    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    key_rows = []
    for n, (kind, key, t0, t1, dpc) in enumerate(picked, 1):
        path, s0, s1 = audio_spec(con, key)
        info = sf.info(path)
        base = s0 or 0
        end = s1 if s1 is not None else info.frames
        a = max(base, base + int((t0 - PAD) * info.samplerate))
        b = min(end, base + int((t1 + PAD) * info.samplerate))
        audio, sr = sf.read(path, start=a, stop=b, dtype="float32", always_2d=False)
        sf.write(OUT / f"{n:02d}.flac", audio, sr)
        key_rows.append(
            {
                "clip": f"{n:02d}.flac",
                "kind": kind,
                "key": key,
                "dpc": dpc,
                "sec": round(len(audio) / sr, 2),
            }
        )
    (OUT / "answer_key.json").write_text(
        json.dumps(key_rows, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    sheet = ["clip,聽到呃（有／沒有／聽不出）"] + [f"{r['clip']}," for r in key_rows]
    (OUT / "sheet.csv").write_text("\n".join(sheet) + "\n", encoding="utf-8-sig")
    secs = [r["sec"] for r in key_rows]
    print(
        f"寫了 {len(key_rows)} 段到 {OUT.relative_to(ROOT)}，每段 {min(secs):.1f}–{max(secs):.1f} 秒，合計 {sum(secs):.0f} 秒"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
