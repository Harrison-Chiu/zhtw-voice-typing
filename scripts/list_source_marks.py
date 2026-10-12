"""List source marks (〔實測〕〔Harrison 日期〕… and the pre-2026-10-12 forms) as a numbered table.

Used by the source-tag check (CLAUDE.md「來源追溯」, prompt in `scripts/prompts/verify-source-tags.md`):
the script enumerates the population, so whether a checker skipped anything can be
verified by counting, instead of trusting the checker to find every mark itself.

Usage:
    python scripts/list_source_marks.py                       # 預設文件的全部標記
    python scripts/list_source_marks.py --since fd90bb9       # 只列該 commit 之後改到的行（收尾查證用）
    python scripts/list_source_marks.py CLAUDE.md TODO.md     # 指定檔案
    python scripts/list_source_marks.py --json out.json

The pattern deliberately over-matches (any 「使用者」, any `observed`): the checker
decides whether a hit is a real mark; a missed mark cannot be recovered later.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_FILES = [
    "CLAUDE.md",
    "TODO.md",
    "docs/roadmap.md",
    "docs/decisions.md",
    "docs/rule-sources.md",
    "docs/asr-benchmark-proposal.md",
    "docs/faster-whisper-customization-plan.md",
    "docs/faster-whisper-source-map.md",
    "docs/vad-experiment-plan.md",
    "docs/macos-port-plan.md",
    "docs/index-html-gaps.md",
    "README.md",
    "experiments/README.md",
]

MARK_RE = re.compile(
    r"〔(?:實測|文件|口述|推測|建議|Harrison|原則實行前來源遺失)[^〕]*〕"
    r"|（Harrison[^）]*）|Harrison 20\d\d-\d\d-\d\d"
    r"|【(?:使用者|推論|查證)[^】]*】|使用者"
    r"|\b(?:observed|derived|hypothesis)\b"
    r"|來源未考"
)


def changed_lines(since: str, path: str) -> set[int] | None:
    """Line numbers in the working tree that differ from `since` (None = file untracked there)."""
    out = subprocess.run(
        ["git", "diff", "-U0", since, "--", path],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    lines: set[int] = set()
    for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", out, re.M):
        start, count = int(m.group(1)), int(m.group(2) or 1)
        lines.update(range(start, start + count))
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", default=DEFAULT_FILES)
    parser.add_argument("--since", help="只列從這個 commit 之後改到的行")
    parser.add_argument("--json", type=Path, help="另存 JSON")
    args = parser.parse_args()

    rows = []
    for rel in args.files:
        path = ROOT / rel
        if not path.exists():
            continue
        only = changed_lines(args.since, rel) if args.since else None
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if only is not None and no not in only:
                continue
            marks = MARK_RE.findall(line)
            if marks:
                rows.append(
                    {
                        "id": len(rows) + 1,
                        "file": rel,
                        "line": no,
                        "marks": marks,
                        "text": line.strip(),
                    }
                )

    for r in rows:
        print(f"{r['id']:>3}  {r['file']}:{r['line']}  {' '.join(r['marks'])}  | {r['text'][:160]}")
    if args.json:
        args.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"# {len(rows)} 行", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
