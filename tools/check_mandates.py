#!/usr/bin/env python3
"""Check seat mandates stay generic: four exact sections, no task detail.

Flags endpoint paths, HTTP status codes, code-quoted names, file paths, file names
with extensions, and superlatives. Exit 0 when clean, 1 with findings.
Usage: python3 check_mandates.py architect.md developer.md language.md
"""
import re
import sys
from pathlib import Path

SECTIONS = ["## Owns", "## Picks up work", "## Passes work on", "## Says no when"]
CHECKS = [
    ("endpoint path", re.compile(r"(?<![\w.])/(?:[\w{}-]+/)+[\w{}-]*")),
    ("status code", re.compile(r"\bHTTP\s*[45]\d\d\b|\b[45]\d\d\s+error\b", re.I)),
    ("name in code", re.compile(r"`[^`]+`")),
    ("file name", re.compile(r"\b[\w-]+\.(?:py|ts|js|json|md|env|yaml|yml|toml|sh|mp4)\b")),
    ("superlative", re.compile(r"\b(best|worst|fastest|slowest|greatest|most|least|always the)\b", re.I)),
]


def check(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    found = []
    for s in SECTIONS:
        if not re.search(rf"^{re.escape(s)}\s*$", text, re.M):
            found.append(f"{path.name}: missing section '{s}'")
    for n, line in enumerate(text.splitlines(), 1):
        for kind, rx in CHECKS:
            for mt in rx.finditer(line):
                found.append(f"{path.name}:{n}: {kind}: {mt.group(0)}")
    return found


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted(Path(__file__).parent.glob("*.md"))
    findings = [f for p in files for f in check(p)]
    for f in findings:
        print(f)
    print(f"checked {len(files)} files, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
