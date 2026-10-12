"""Extract Harrison's own messages from the local Claude Code and Codex transcripts.

The source-tag check (CLAUDE.md「來源追溯」) needs to find what Harrison actually said.
Raw transcripts mix tool output, subagent reports and system text with his messages;
this writes only the messages he typed, one per line, so a checker can grep them and
every hit carries a location that can be re-opened.

Output is TSV: source, session (first 8 chars), jsonl line, Taiwan date-time, text
(newlines shown as ⏎). It contains private conversation, so write it outside the repo
(default: print to stdout).

Usage:
    python scripts/extract_user_messages.py --out <scratch>/user_msgs.tsv
    python scripts/extract_user_messages.py --project D--Harrison-code-test-asr-input --match asr-input

Claude: `~/.claude/projects/<project>/*.jsonl`, entries with type=user and text content;
content starting with "<" (command/system wrappers) or a compaction summary is skipped.
AskUserQuestion answers are tool results, not text content; they are kept too, since an
answer typed into the "Other" box is often where a decision was stated.
Codex: `~/.codex/sessions/**/*.jsonl`, `event_msg` / `user_message`; only sessions whose
cwd or any message mentions `--match` are kept.
`timestamp` in both is UTC; converted to Asia/Taipei (+8).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TW = timezone(timedelta(hours=8))
SKIP_PREFIXES = (
    "<",
    "This session is being continued",
    "[Request interrupted",
    "The following is the Codex agent history",  # Codex 審批子代理的輸入，不是 Harrison 打的
)


ANSWER_PREFIX = "The user answered"


def _answer_text(item: dict) -> str:
    c = item.get("content")
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return c if isinstance(c, str) and c.startswith(ANSWER_PREFIX) else ""


def tw_time(ts: str) -> str:
    try:
        return (
            datetime.fromisoformat(ts.replace("Z", "+00:00"))
            .astimezone(TW)
            .strftime("%Y-%m-%d %H:%M")
        )
    except ValueError:
        return ts


def clean(text: str) -> str:
    text = text.replace("\t", " ").replace("\x00", "")
    return "⏎".join(text.splitlines())


def claude_rows(project_dir: Path):
    for f in sorted(project_dir.glob("*.jsonl")):
        with f.open(encoding="utf-8") as fh:
            for no, line in enumerate(fh, 1):
                try:
                    o = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if o.get("type") != "user" or o.get("isMeta"):
                    continue
                c = o.get("message", {}).get("content")
                if isinstance(c, list):
                    items = [x for x in c if isinstance(x, dict)]
                    c = " ".join(x.get("text", "") for x in items if x.get("type") == "text")
                    if not c.strip():
                        c = " ".join(
                            _answer_text(x) for x in items if x.get("type") == "tool_result"
                        ).strip()
                if not isinstance(c, str) or not c.strip() or c.startswith(SKIP_PREFIXES):
                    continue
                yield "claude", f.stem[:8], no, tw_time(o.get("timestamp", "")), c


def codex_rows(sessions_dir: Path, match: str):
    for f in sorted(sessions_dir.rglob("*.jsonl")):
        rows, relevant = [], False
        with f.open(encoding="utf-8") as fh:
            for no, line in enumerate(fh, 1):
                if match in line:
                    relevant = True
                try:
                    o = json.loads(line)
                except json.JSONDecodeError:
                    continue
                p = o.get("payload") or {}
                if o.get("type") == "event_msg" and p.get("type") == "user_message":
                    msg = p.get("message") or ""
                    if msg.strip() and not msg.startswith(SKIP_PREFIXES):
                        rows.append(
                            (
                                "codex",
                                f.stem.split("-")[-5][:8],
                                no,
                                tw_time(o.get("timestamp", "")),
                                msg,
                            )
                        )
        if relevant:
            yield from rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", default="D--Harrison-code-test-asr-input")
    parser.add_argument("--match", default="asr-input", help="Codex session 要提到這個字串才收")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    home = Path.home()
    rows = list(claude_rows(home / ".claude" / "projects" / args.project))
    rows += list(codex_rows(home / ".codex" / "sessions", args.match))
    rows.sort(key=lambda r: r[3])

    lines = ["\t".join([s, sess, str(no), t, clean(text)]) for s, sess, no, t, text in rows]
    if args.out:
        args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        sys.stdout.write("\n".join(lines) + "\n")
    print(f"# {len(rows)} 則訊息", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
