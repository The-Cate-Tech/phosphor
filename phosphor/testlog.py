# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The test log: which machines and distributions a Phosphor version was tried on,
and how it went. /testlog ok (or fail, with a note) writes a line; the STATS page
reminds you when this machine and OS have no line yet. The file is yours to paste
into the project's hardware matrix (docs/HARDWARE.md)."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR

PATH = DATA_DIR / "testlog.csv"
FIELDS = ["date", "phosphor", "machine", "distro", "engine", "result", "notes"]


def rows(path: Path | None = None) -> list[dict]:
    try:
        with open(path or PATH, newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def record(version: str, machine: str, distro: str, result: str, notes: str = "",
           engine: str = "", path: Path | None = None) -> dict:
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    row = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "phosphor": version,
           "machine": machine, "distro": distro, "engine": engine,
           "result": result, "notes": notes.replace("\n", " ").strip()}
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row


def status(machine: str, distro: str, version: str | None = None,
           path: Path | None = None) -> dict | None:
    """The latest line for this machine and distro (and version, when given)."""
    hits = [r for r in rows(path) if r.get("machine") == machine and r.get("distro") == distro
            and (version is None or r.get("phosphor") == version)]
    return hits[-1] if hits else None


def matrix(path: Path | None = None) -> list[str]:
    """One line per machine+distro: latest version and result. Markdown table rows."""
    latest: dict[tuple[str, str], dict] = {}
    for r in rows(path):
        latest[(r.get("machine", ""), r.get("distro", ""))] = r
    out = ["| machine | OS | Phosphor | engine | result | date | notes |",
           "|---|---|---|---|---|---|---|"]
    for (m, d), r in sorted(latest.items()):
        out.append(f"| {m} | {d} | {r.get('phosphor', '')} | {r.get('engine', '')} | "
                   f"{r.get('result', '')} | {r.get('date', '')} | {r.get('notes', '')} |")
    return out
