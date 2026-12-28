"""Conservative hygiene scan for every tracked-looking file in the package.

Patterns are assembled at runtime so this scanner itself stays clean.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "runtime", "dist", "__pycache__",
    ".pytest_cache", ".scratch", "clean", "build", "coverage", "test-results",
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".db", ".sqlite", ".pyc", ".zip", ".whl", ".ico"}
SKIP_FILES = {"REQUIREMENT.md", "REVIEW.md", "assets.json", "session-id.txt", "BLOCKER.md", "HANDOFF.md"}

PATTERNS = [
    ("platform key", re.compile("cph" + r"_[A-Za-z0-9]{8,}")),
    ("github token", re.compile(r"gh[pou]" + r"_[A-Za-z0-9]{20,}")),
    ("auth header", re.compile("Authorization" + r"\s*:\s*Bearer", re.I)),
    ("local address", re.compile(r"\b(?:" + "local" + "host|127" + r"\.0\.0\.1|0" + r"\.0\.0\.0)\b", re.I)),
    ("local ipv6 literal", re.compile(r"\[" + ":" + ":" + "1" + r"\]")),
    ("bare ipv4", re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")),
    ("40-hex sha", re.compile(r"\b[0-9a-f]{40}\b", re.I)),
    ("banned word", re.compile("占" + "位|place" + "holder|lorem" + " ipsum|TO" + "DO|" + "x" * 3, re.I)),
    ("windows absolute path", re.compile(r"[A-Za-z]:\\[^\s'\"<>|]+")),
]


def main() -> int:
    hits: list[str] = []
    scanned = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if relative.name in SKIP_FILES:
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            if path.stat().st_size > 1_500_000:
                continue
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        for number, line in enumerate(text.splitlines(), 1):
            for label, pattern in PATTERNS:
                match = pattern.search(line)
                if match:
                    hits.append(relative.as_posix() + ":" + str(number) + " [" + label + "] " + match.group(0)[:60])
    print("scanned files: " + str(scanned))
    if hits:
        print("hits: " + str(len(hits)))
        for hit in hits[:80]:
            print("  " + hit)
        if len(hits) > 80:
            print("  ... " + str(len(hits) - 80) + " more")
        return 1
    print("hits: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
