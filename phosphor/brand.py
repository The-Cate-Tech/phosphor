# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Who made Phosphor, said the same way everywhere (boot screen, /about, the stat card,
anything copied for pasting). The maker's links live in the config ([about] links), so
they can be added later without touching the code."""

from __future__ import annotations

from . import __version__

AUTHOR = "Cate-Tech"
APP = "Phosphor Local AI"  # the name in the software store and on the window's bars
MAKER = "By Dennis Godowsky, a.k.a. Cate-Tech"
_links: list[str] = []


def configure(cfg: dict | None) -> None:
    """Remember the links from the config. Called once at startup."""
    global _links
    raw = ((cfg or {}).get("about") or {}).get("links") or []
    if isinstance(raw, str):
        raw = [raw]
    _links = [str(x).strip() for x in raw if str(x).strip()]


def links() -> list[str]:
    return list(_links)


def credit(version: str | None = None, with_version: bool = True) -> str:
    """The line for a window's bar: 'Phosphor Local AI 0.20.0 · By Dennis Godowsky, a.k.a.
    Cate-Tech' (asked for on 2026-12-23: small, and out of the way)."""
    head = f"{APP} {version or __version__}" if with_version else APP
    return f"{head} · {MAKER}"


def name(version: str | None = None) -> str:
    """'Phosphor 0.7.6 by Cate-Tech'"""
    return f"Phosphor {version or __version__} by {AUTHOR}"


def signature(version: str | None = None) -> str:
    """The name, then the links if there are any: one line for pasting under a result."""
    return " · ".join([name(version)] + _links)
