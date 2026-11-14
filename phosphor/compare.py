# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/compare: the same question to two (or three) models, one after the other, and the
answers and speeds side by side.

Fair by construction: the same prompt and system line, temperature 0, thinking off
where it can be switched off, and each model loaded on its own (graphics memory is
freed between them), so neither borrows the other's memory. What it can't do is say
which answer is better: that is yours to judge, which is the point.
"""

from __future__ import annotations

import csv
import textwrap
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import bench as benchmark
from . import llamacpp, models
from .config import DATA_DIR
from .llm import StrataClient

PATH = DATA_DIR / "compare.csv"
MAX_TOKENS = 400
THINK_ROOM = 1500  # extra tokens for models that always think first
FIELDS = ["date", "machine", "prompt", "model", "engine", "tok_s", "prompt_tok_s",
          "first_token_s", "tokens", "counts", "vram_max_gb", "power_avg", "error"]


def ask_one(profile, prompt: str, cfg: dict, hw, say: Callable[[str], None],
            cancel: threading.Event, on_line=None, monitor_factory=None) -> dict:
    """Load `profile`, ask it `prompt` once, return what came back and how fast."""
    lm = cfg.get("lmstudio", {}) or {}
    out = {"name": profile.name, "engine": models.engine_of(profile), "answer": "",
           "thought": "", "error": ""}
    try:
        if not profile.is_folder:
            llamacpp.stop_current()  # free the card for the other engine
        elif models.server_ids(lm.get("url", models.LMSTUDIO_URL)) is not None:
            models.unload_all(lm.get("url", models.LMSTUDIO_URL), say, lm.get("api_key", ""))
        if profile.source == "builtin":
            ids = models.server_ids(profile.url)
            if ids is None:
                out["error"] = "Strata isn't running (pick it under MODEL first)"
                return out
            model_id = models.resolve_model_id(profile, ids)
        else:
            if profile.is_lmstudio and not profile.api_key:
                profile.api_key = lm.get("api_key", "")
            model_id = models.prepare(profile, say, unload_others=True, cfg=cfg, hw=hw,
                                      on_line=on_line)
        if model_id is None:
            out["error"] = "could not load it"
            return out
    except Exception as exc:
        out["error"] = f"could not load it: {exc}"
        return out
    client = StrataClient(profile.url, model_id, api_key=profile.api_key)
    client.think_switch = profile.think_switch
    client.extra = profile.request_extra()
    switchable = profile.reasoning
    budget = THINK_ROOM if (profile.thinks and not switchable) else 0
    messages = [{"role": "system", "content": benchmark.SYSTEM},
                {"role": "user", "content": prompt}]
    monitor = None
    if monitor_factory is not None:
        try:
            monitor = monitor_factory()
            monitor.start()
        except Exception:
            monitor = None
    answer, thought, stats = [], [], {}
    try:
        for kind, payload in client.stream_chat(
                messages, cancel=cancel, max_tokens=MAX_TOKENS + budget, temperature=0.0,
                reasoning_effort="none" if switchable else None,
                implicit_think=bool(profile.thinks) and not switchable):
            if cancel.is_set():
                break
            if kind == "answer":
                answer.append(str(payload))
            elif kind == "thought":
                thought.append(str(payload))
            elif kind == "done":
                stats = payload or {}
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    mon = None
    if monitor is not None:
        try:
            mon = monitor.stop()
        except Exception:
            mon = None
    out.update({"answer": "".join(answer).strip(), "thought": "".join(thought).strip(),
                "tok_s": stats.get("gen_tok_s") or stats.get("approx_tok_s"),
                "prompt_tok_s": stats.get("prompt_tok_s"),
                "first_token_s": stats.get("first_token_s"),
                "tokens": stats.get("gen_tokens") or stats.get("pieces"),
                "counts": "server" if stats.get("gen_tok_s") else "estimated"})
    gpus = (mon or {}).get("gpus") or []
    if gpus:
        busiest = max(gpus, key=lambda g: g["util"]["avg"] or 0)
        out["vram_max_gb"] = (busiest["vram_used_mb"]["max"] or 0) / 1024 or None
        out["power_avg"] = busiest["power"]["avg"]
    return out


def run(profiles: list, prompt: str, cfg: dict, hw, say: Callable[[str], None],
        cancel: threading.Event, on_line=None, monitor_factory=None) -> list[dict]:
    results = []
    for i, p in enumerate(profiles, 1):
        if cancel.is_set():
            break
        say(f"compare {i}/{len(profiles)}: loading {p.name}...")
        r = ask_one(p, prompt, cfg, hw, say, cancel, on_line, monitor_factory)
        results.append(r)
        if r.get("error"):
            say(f"compare {i}/{len(profiles)}: {p.name}: {r['error']}")
        else:
            say(f"compare {i}/{len(profiles)}: {p.name}: {(r.get('tok_s') or 0):.1f} tok/s")
    return results


def _n(v, fmt: str = "{:.1f}", none: str = "-") -> str:
    return fmt.format(v) if isinstance(v, (int, float)) and v else none


def table_lines(results: list[dict], width: int) -> list[str]:
    name_w = max(12, min(34, max(len(r["name"]) for r in results)))
    head = f"  {'model':<{name_w}} {'engine':<9} {'tok/s':>7} {'read t/s':>9} {'1st word':>9} {'tokens':>7}"
    lines = [head[: max(40, width)]]
    for r in results:
        name = r["name"] if len(r["name"]) <= name_w else "…" + r["name"][-(name_w - 1):]
        if r.get("error"):
            lines.append(f"  {name:<{name_w}} {r['engine']:<9} {r['error']}")
            continue
        lines.append(f"  {name:<{name_w}} {r['engine']:<9} {_n(r.get('tok_s')):>7} "
                     f"{_n(r.get('prompt_tok_s'), '{:.0f}'):>9} "
                     f"{_n(r.get('first_token_s'), '{:.2f}s'):>9} "
                     f"{_n(r.get('tokens'), '{:.0f}'):>7}")
    ok = [r for r in results if not r.get("error") and r.get("tok_s")]
    if len(ok) >= 2:
        fast = max(ok, key=lambda r: r["tok_s"])
        slow = min(ok, key=lambda r: r["tok_s"])
        if fast is not slow:
            lines.append(f"  {fast['name']} wrote {fast['tok_s'] / slow['tok_s']:.1f}× as fast "
                         f"as {slow['name']}.")
    return lines


def answer_lines(results: list[dict], width: int) -> list[str]:
    """The answers side by side when there is room (two of them, 70+ columns), else one
    after the other."""
    shown = [r for r in results if not r.get("error")]
    if not shown:
        return []
    if len(shown) == 2 and width >= 70:
        col = (width - 5) // 2
        left = _wrap_answer(shown[0], col)
        right = _wrap_answer(shown[1], col)
        out = [f"  {_cut(shown[0]['name'], col):<{col}} │ {_cut(shown[1]['name'], col)}",
               "  " + "─" * col + "─┼─" + "─" * col]
        for i in range(max(len(left), len(right))):
            a = left[i] if i < len(left) else ""
            b = right[i] if i < len(right) else ""
            out.append(f"  {a:<{col}} │ {b}")
        return out
    out = []
    for r in shown:
        out.append(f"── {r['name']}")
        out += ["  " + line for line in _wrap_answer(r, width - 2)]
    return out


def _cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _wrap_answer(r: dict, width: int) -> list[str]:
    text = r.get("answer") or "(no answer: it only thought" + (
        f", {len(r.get('thought', ''))} characters" if r.get("thought") else "") + ")"
    lines = []
    for par in text.split("\n"):
        lines += textwrap.wrap(par, max(10, width)) or [""]
    return lines


def record(results: list[dict], prompt: str, machine: str, path: Path | None = None) -> None:
    path = path or PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with open(path, "a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            if new:
                w.writeheader()
            for r in results:
                w.writerow({"date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "machine": machine, "prompt": prompt[:200], "model": r["name"],
                            "engine": r["engine"], "tok_s": _n(r.get("tok_s"), none=""),
                            "prompt_tok_s": _n(r.get("prompt_tok_s"), none=""),
                            "first_token_s": _n(r.get("first_token_s"), "{:.2f}", ""),
                            "tokens": _n(r.get("tokens"), "{:.0f}", ""),
                            "counts": r.get("counts", ""),
                            "vram_max_gb": _n(r.get("vram_max_gb"), "{:.2f}", ""),
                            "power_avg": _n(r.get("power_avg"), "{:.0f}", ""),
                            "error": r.get("error", "")})
    except OSError:
        pass
