"""List the files in Claude's project memory folder, as the population for the memory probe.

The memory folder is outside the repo (`~/.claude/projects/<project>/memory/`). This prints
one line per file (name, bytes, frontmatter `type`) and the totals, so the count used by
the 2026-10-14 memory probe (docs/nightly/2026-10-14_紀錄品質排查/) can be re-checked.
Prints no file content.

Usage:
    python experiments/list_memory_files.py [--dir PATH]
"""

import argparse
import re
from pathlib import Path

DEFAULT_DIR = Path.home() / ".claude" / "projects" / "D--Harrison-code-test-asr-input" / "memory"


def _type(path: Path) -> str:
    if path.suffix != ".md":
        return "(not .md)"
    match = re.search(r"^\s*type:\s*(\S+)", path.read_text(encoding="utf-8"), re.MULTILINE)
    return match.group(1) if match else "(no type)"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()

    files = sorted(p for p in args.dir.iterdir() if p.is_file())
    for path in files:
        print(f"{path.name:48s} {path.stat().st_size:6d}  {_type(path)}")
    notes = [p for p in files if p.suffix == ".md" and p.name != "MEMORY.md"]
    print(f"total {len(files)} files; memory notes (.md, not MEMORY.md) {len(notes)}")


if __name__ == "__main__":
    main()
