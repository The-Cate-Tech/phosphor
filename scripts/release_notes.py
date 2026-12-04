#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Print one version's notes from CHANGELOG.md: for a release page or a tag's message.

    scripts/release_notes.py 0.16.0            the notes, as Markdown
    scripts/release_notes.py 0.7.4             a version inside a range ("0.7.1 to 0.7.13")
    scripts/release_notes.py 0.16.0 --title    only its title line ("a Simple view, ...")

Exits 1 when CHANGELOG has no entry for that version: a release without notes isn't made.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HEAD = re.compile(r"^## (\d+\.\d+\.\d+)(?: to (\d+\.\d+\.\d+))?(?: \(([^)]*)\))?:?\s*(.*)$")


def _key(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def section(text: str, version: str) -> tuple[str, str, str] | None:
    """(heading, date, body) of the entry that covers `version`, or None."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = HEAD.match(line)
        if not m:
            continue
        first, last = m.group(1), m.group(2) or m.group(1)
        if not _key(first) <= _key(version) <= _key(last):
            continue
        if _key(first[:first.rfind(".")] + ".0") != _key(version[:version.rfind(".")] + ".0"):
            continue  # a range never spans minor versions
        body = []
        for later in lines[i + 1:]:
            if later.startswith("## "):
                break
            body.append(later)
        return m.group(4).strip(), (m.group(3) or "").strip(), "\n".join(body).strip()
    return None


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    version = argv[0].lstrip("v")
    changelog = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
    found = section(changelog.read_text(encoding="utf-8"), version)
    if found is None:
        print(f"CHANGELOG.md has no entry for {version}", file=sys.stderr)
        return 1
    title, date, body = found
    if "--title" in argv:
        print(title or f"Phosphor {version}")
        return 0
    print(f"**Phosphor {version}**" + (f" ({date})" if date else "")
          + (f": {title}" if title else "") + "\n\n" + body)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
