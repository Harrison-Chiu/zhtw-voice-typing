"""Does FW echo fragments of initial_prompt that `prompt-echo` cannot see? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on 「initial_prompt 片段回吐」.
`signals._prompt_terms` splits initial_prompt at punctuation, so `prompt-echo` matches whole clauses
(使用繁體中文 / 台灣用語) and needs two of them; a segment that writes only part of a clause is not
flagged. This finds, for every segment with FW text, the longest run of characters shared with the
prompt (the current config.yaml prompt when history recorded none: 1803 older segments have an
empty `initial_prompt`, which may mean "not recorded" rather than "not used"), and whether Qwen
wrote the same run on the same audio (then it was probably said). No model runs.

    uv run python experiments/prompt_fragments.py

Prints counts only (no text).
"""

from __future__ import annotations

import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from particle_agreement import clauses  # noqa: E402
from qwen_fillers_audio import qwen_texts  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.signals import scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
DEFAULT_PROMPT = "使用繁體中文，台灣用語。"
NS = (3, 4, 5)
TIERS = ("strong", "boundary_error", "split", "boundary_other", "clean")


def shared(text: str, prompt: str) -> str:
    """Longest run of normalized characters `text` shares with `prompt`."""
    a, b = clauses(text)[0], clauses(prompt)[0]
    m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return a[m.a : m.a + m.size]


def band(sec: float) -> str:
    return "<1 秒" if sec < 1 else "1–3 秒" if sec < 3 else "≥3 秒"


def main() -> int:
    qw = qwen_texts()
    _, meta = load_sources()
    rows = []
    for r in load_segments(DB):
        text = r["processed_text"] or ""
        if not clauses(text)[0] or not r["audio_sec"]:
            continue
        key = f"{r['job_id']}:{r['segment_index']}"
        prompt = r["_segment"].initial_prompt or DEFAULT_PROMPT
        frag = shared(text, prompt)
        q = qw.get(key)
        rows.append(
            {
                "key": key,
                "band": band(r["audio_sec"]),
                "recorded": bool(r["_segment"].initial_prompt),
                "n": len(frag),
                "qwen": None if q is None else frag in clauses(q)[0],
                "echo": any(h.name == "prompt-echo" for h in scan_segment(r["_segment"])),
                "other": any(
                    h.name in {"slow-transcription", "short-audio-slow", "phrase-repeat"}
                    for h in scan_segment(r["_segment"])
                ),
                "tier": meta.get(key, {}).get("tier"),
            }
        )
    print(f"FW 有文字的段 {len(rows)}（initial_prompt 有記錄 {sum(r['recorded'] for r in rows)}）")
    bands = ("<1 秒", "1–3 秒", "≥3 秒")
    print(
        "\n跟 initial_prompt 共同片段 ≥N 字的段數（括號：有 Qwen 的段裡 Qwen 也寫了同片段／有 Qwen 的段）"
    )
    print("  N    " + "".join(f"{b:>24}" for b in bands) + "   prompt-echo 已標   偏慢或重複已標")
    for n in NS:
        cells = []
        hit_all = [r for r in rows if r["n"] >= n]
        for b in bands:
            hit = [r for r in hit_all if r["band"] == b]
            withq = [r for r in hit if r["qwen"] is not None]
            tot = sum(r["band"] == b for r in rows)
            cells.append(f"{len(hit)}/{tot}（{sum(r['qwen'] for r in withq)}／{len(withq)}）")
        print(
            f"  ≥{n}  "
            + "".join(f"{c:>24}" for c in cells)
            + f"   {sum(r['echo'] for r in hit_all):14d}   {sum(r['other'] for r in hit_all):14d}"
        )

    print(
        "\n只看 Qwen 同段沒寫出同片段的（較可能是回吐），依段長，括號是 prompt-echo 與偏慢／重複都沒標的"
    )
    for n in NS:
        hit = [r for r in rows if r["n"] >= n and r["qwen"] is False]
        c = Counter(r["band"] for r in hit)
        u = Counter(r["band"] for r in hit if not r["echo"] and not r["other"])
        print(f"  ≥{n}  " + "  ".join(f"{b} {c[b]}（{u[b]}）" for b in bands))

    print("\n2026-10-20 <3 秒層級：共同片段 ≥N 字的段數／該層級段數")
    tiers = Counter(r["tier"] for r in rows if r["tier"])
    print("  N    " + "".join(f"{t:>18}" for t in TIERS))
    for n in NS:
        c = Counter(r["tier"] for r in rows if r["tier"] and r["n"] >= n)
        print(f"  ≥{n}  " + "".join(f"{f'{c[t]}／{tiers[t]}':>18}" for t in TIERS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
