"""Words FW gets wrong more than once, from the audio-judge labels (2026-12-09 nightly, pool 5).

For clips both judge modes call wrong (tier_validate labels and the 10-21+ daily labels), align
FW's processed text with what the judge heard blind (M1, OpenCC s2t) and collect the replaced
word pieces (Han only, 1-4 characters each side). Pairs seen in >= 2 different clips are
candidates for hotwords or correction rules. The pairs are transcript wording, so they go to
data/logs/review/recurring_errors.json (gitignored); stdout has counts only.

    uv run python experiments/recurring_errors.py
"""

from __future__ import annotations

import difflib
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nbest_candidates import JUDGE, heard_texts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
DAILY = ROOT / "data" / "logs" / "review" / "daily_judge" / "judge.json"
OUT = ROOT / "data" / "logs" / "review" / "recurring_errors.json"
_HAN = re.compile(r"^[㐀-鿿]{1,4}$")


def main() -> int:
    labels = {}
    for p in (JUDGE, DAILY):
        if p.exists():
            labels.update(json.loads(p.read_text("utf-8")))
    heard = heard_texts()
    s2t = opencc.OpenCC("s2t")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    pairs: dict[tuple[str, str], set[str]] = defaultdict(set)
    n = 0
    for key, (lab, *_rest) in labels.items():
        if lab != "錯" or key not in heard:
            continue
        job, idx = key.split(":")
        row = con.execute("SELECT processed_text FROM segments WHERE job_id=? AND segment_index=?",
                          (job, int(idx))).fetchone()
        if not row or not row[0]:
            continue
        n += 1
        a = re.sub(r"[^㐀-鿿A-Za-z0-9]", "", row[0])
        b = re.sub(r"[^㐀-鿿A-Za-z0-9]", "", s2t.convert(heard[key]))
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "replace" and _HAN.match(a[i1:i2]) and _HAN.match(b[j1:j2]):
                pairs[(a[i1:i2], b[j1:j2])].add(key)
    rec = sorted(((k, len(v)) for k, v in pairs.items() if len(v) >= 2), key=lambda x: -x[1])
    OUT.write_text(json.dumps([{"fw": k[0], "heard": k[1], "clips": c} for k, c in rec],
                              ensure_ascii=False, indent=1), encoding="utf-8")
    sizes = Counter(c for _, c in rec)
    print(f"wrong clips with judge text: {n}; distinct replaced pairs {len(pairs)}; "
          f"seen in >= 2 clips: {len(rec)} {dict(sorted(sizes.items()))}")
    print(f"written to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
