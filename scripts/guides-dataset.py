#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Every question and answer of Phosphor's manual and of the other apps' guides, as JSONL.

    python3 scripts/guides-dataset.py                    the manual + the guides installed here
    python3 scripts/guides-dataset.py -g DIR -o out.jsonl   guides from DIR (app checkouts' docs)

One line per question: {"app", "section", "question", "answer", "version"}. Its first use is
a test: ask a model each question with and without the passage, and count the right answers
(docs/APPS.md). The texts are GPL-3.0-or-later, like the apps they describe.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phosphor import __version__, apps, manual  # noqa: E402


def rows(guides_dir: Path | None) -> list[dict]:
    if guides_dir is not None:
        manual.GUIDES_DIR = guides_dir
        apps.CHECK_OWNER = False  # a folder you named yourself; nothing here reaches a model
    out = []
    for e in manual.all_entries():
        if not e.question or not e.body.strip():
            continue
        out.append({"app": e.source or "Phosphor Local AI", "section": e.section,
                    "question": e.question, "answer": e.body.strip(), "version": __version__})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-g", "--guides", type=Path, help="folder of guide .md files "
                    "(default: /usr/share/phosphor/guides)")
    ap.add_argument("-o", "--out", type=Path, help="file to write (default: standard output)")
    args = ap.parse_args()
    lines = [json.dumps(r, ensure_ascii=False) for r in rows(args.guides)]
    text = "\n".join(lines) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        apps_named = sorted({json.loads(ln)["app"] for ln in lines})
        print(f"{len(lines)} questions from {len(apps_named)} app(s): {', '.join(apps_named)}",
              file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
