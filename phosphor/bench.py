# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/bench: measure the current model and keep a leaderboard of your models.

Two modes. `/bench` is one generation run: the same prompt every time, greedy
decoding (temperature 0), thinking off where that can be switched off, so runs are
comparable. `/bench full` is what a review would do: three generation runs (the
median counts), plus a long-prompt run that measures how fast the model reads
(prompt processing), while the hardware is sampled twice a second: load, power,
memory, temperature and the PCIe link of every card, average and peak.

Results go to a CSV in ~/.local/share/phosphor/. A file written by an older Phosphor
is kept under another name, so nothing is mixed up.
"""

from __future__ import annotations

import csv
import json
import statistics
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR

BENCH_PATH = DATA_DIR / "bench.csv"
FIELDS = ["date", "machine", "distro", "model", "engine", "profile", "device", "context",
          "mode", "runs", "tok_s", "first_token_s", "tokens", "seconds", "prompt_tokens",
          "prompt_tok_s", "counts", "gpu", "gpu_util_avg", "gpu_util_max", "gpu_power_avg",
          "gpu_power_max", "gpu_vram_max_gb", "gpu_temp_max", "pcie_now", "pcie_max",
          "pcie_gen_avg", "cpu_util_avg", "gpus", "phosphor"]

PROMPT = ("Explain in about 120 words how an old CRT television draws a picture on its "
          "screen. Use plain sentences, no lists.")
SYSTEM = "You are a helpful assistant. Answer directly."
MAX_TOKENS = 300
FULL_RUNS = 3
PROMPT_TOKENS_WANTED = 1500  # the long-prompt run, for prompt-processing speed
PROMPT_RUN_TOKENS = 32

_FILLER = ("The engineer wrote down the reading from gauge number {n}, which showed the "
           "pressure in the {n}th chamber holding steady while the pump cycled twice. ")


def long_prompt(stamp: str = "") -> str:
    """About PROMPT_TOKENS_WANTED tokens of plain text that no server has cached:
    the stamp makes it unique. Ends with a short task so the answer is small."""
    parts = [f"Reference {stamp}." if stamp else ""]
    n = 0
    while sum(len(p) for p in parts) < PROMPT_TOKENS_WANTED * 4:
        n += 1
        parts.append(_FILLER.format(n=n))
    parts.append("\n\nIn one short sentence, what was the engineer doing?")
    return "".join(parts)


def machine_name(hw) -> str:
    gpus = " + ".join(g.short for g in hw.gpus) or "no GPU"
    return f"{hw.cpu_short} / {gpus}"


def median(values: list) -> float | None:
    vals = [v for v in values if isinstance(v, (int, float))]
    return statistics.median(vals) if vals else None


def summarise(result: dict) -> dict:
    """One row's worth of numbers from a bench result (quick or full)."""
    runs = result.get("runs") or []
    if not runs and result.get("tok_s"):  # an old-style single result
        runs = [result]
    tok = median([r.get("gen_tok_s") or r.get("tok_s") for r in runs])
    first = median([r.get("first_token_s") for r in runs])
    tokens = median([r.get("gen_tokens") or r.get("tokens") for r in runs])
    secs = median([r.get("seconds") for r in runs])
    prompt = result.get("prompt") or {}
    counts = "server" if any(r.get("gen_tok_s") for r in runs) else "estimated"
    out = {"tok_s": tok, "first_token_s": first, "tokens": int(tokens) if tokens else None,
           "seconds": secs, "runs": len(runs), "counts": counts,
           "prompt_tokens": prompt.get("prompt_tokens"),
           "prompt_tok_s": prompt.get("prompt_tok_s")}
    mon = result.get("monitor") or {}
    gpus = mon.get("gpus") or []
    if gpus:
        busiest = main_gpu(gpus)
        used = cards_used(gpus)
        out["gpus_used"] = [g["name"] for g in used]
        # every working card's link, in the same order: a split model waits on the slow
        # card's link too (a 3050 on Gen3 x4 beside a 4070 on Gen4 x16)
        out["pcie_each"] = [pcie_text(g["pcie_gen"]["max"], g["pcie_width"]["max"])
                            for g in used]
        out.update({
            "gpu": busiest["name"],
            "gpu_util_avg": busiest["util"]["avg"], "gpu_util_max": busiest["util"]["max"],
            "gpu_power_avg": busiest["power"]["avg"], "gpu_power_max": busiest["power"]["max"],
            "gpu_vram_max_gb": (busiest["vram_used_mb"]["max"] or 0) / 1024 or None,
            "gpu_temp_max": busiest["temp"]["max"],
            "pcie_now": pcie_text(busiest["pcie_gen"]["max"], busiest["pcie_width"]["max"]),
            "pcie_max": pcie_text(busiest["pcie_gen_max"], busiest["pcie_width_max"]),
            "pcie_gen_avg": busiest["pcie_gen"]["avg"],
        })
        out["gpus"] = json.dumps([{
            "name": g["name"], "util_avg": _r(g["util"]["avg"]), "util_max": _r(g["util"]["max"]),
            "power_avg": _r(g["power"]["avg"]), "power_max": _r(g["power"]["max"]),
            "vram_max_gb": _r((g["vram_used_mb"]["max"] or 0) / 1024, 2),
            "temp_max": _r(g["temp"]["max"]),
            "pcie_now": pcie_text(g["pcie_gen"]["max"], g["pcie_width"]["max"]),
            "pcie_avg_gen": _r(g["pcie_gen"]["avg"], 1),
            "pcie_max": pcie_text(g["pcie_gen_max"], g["pcie_width_max"])} for g in gpus],
            separators=(",", ":"))
    if mon.get("cpu_util"):
        out["cpu_util_avg"] = mon["cpu_util"]["avg"]
    return out


USED_UTIL = 10  # % peak load: below this, a card only showed the desktop


def cards_used(gpus: list[dict]) -> list[dict]:
    """The cards that worked on the model during the run, the one holding the most of it
    first. A card at idle (the desktop's) isn't one of them."""
    used = [g for g in gpus if (g["util"]["max"] or 0) >= USED_UTIL]
    return sorted(used, key=lambda g: -(g["vram_used_mb"]["max"] or 0))


def main_gpu(gpus: list[dict]) -> dict:
    """The card a run is reported by: of those that worked, the one holding the most of
    the model. Not the busiest: when a model is split, the slower card is busier for its
    smaller share, and the run used to be reported as if it ran there."""
    used = cards_used(gpus)
    if used:
        return used[0]
    return max(gpus, key=lambda g: (g["util"]["avg"] or 0, g["vram_used_mb"]["max"] or 0))


def _r(v, nd: int = 0):
    return None if v is None else round(v, nd)


def pcie_text(gen, width) -> str:
    if not gen or not width:
        return ""
    return f"Gen{int(round(gen))} x{int(round(width))}"


def _fmt(v, nd: int = 1) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def record(result: dict, machine: str, profile: str, version: str,
           path: Path | None = None, distro: str = "", engine: str = "", device: str = "",
           context: int = 0) -> dict:
    """Append one row; returns the summary that was written."""
    path = path or BENCH_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _retire_old_format(path)
    new = not path.exists()
    s = summarise(result)
    row = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "machine": machine, "distro": distro, "model": result.get("model", ""),
        "engine": engine, "profile": profile, "device": device or "",
        "context": context or "", "mode": result.get("mode", "quick"), "runs": s["runs"],
        "tok_s": _fmt(s["tok_s"]), "first_token_s": _fmt(s["first_token_s"], 2),
        "tokens": _fmt(s["tokens"]), "seconds": _fmt(s["seconds"]),
        "prompt_tokens": _fmt(s.get("prompt_tokens")), "prompt_tok_s": _fmt(s.get("prompt_tok_s")),
        "counts": s["counts"], "gpu": s.get("gpu", ""),
        "gpu_util_avg": _fmt(s.get("gpu_util_avg"), 0), "gpu_util_max": _fmt(s.get("gpu_util_max"), 0),
        "gpu_power_avg": _fmt(s.get("gpu_power_avg"), 0),
        "gpu_power_max": _fmt(s.get("gpu_power_max"), 0),
        "gpu_vram_max_gb": _fmt(s.get("gpu_vram_max_gb"), 2),
        "gpu_temp_max": _fmt(s.get("gpu_temp_max"), 0),
        "pcie_now": s.get("pcie_now", ""), "pcie_max": s.get("pcie_max", ""),
        "pcie_gen_avg": _fmt(s.get("pcie_gen_avg"), 1),
        "cpu_util_avg": _fmt(s.get("cpu_util_avg"), 0), "gpus": s.get("gpus", ""),
        "phosphor": version,
    }
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return s


def _retire_old_format(path: Path) -> None:
    """A bench.csv from before 0.6 has other columns: keep it next door."""
    try:
        with open(path, newline="") as fh:
            header = next(csv.reader(fh), None)
    except OSError:
        return
    if header and header != FIELDS:
        old = path.with_name(path.stem + "-old-format.csv")
        n = 1
        while old.exists():
            n += 1
            old = path.with_name(f"{path.stem}-old-format-{n}.csv")
        path.rename(old)


def rows(path: Path | None = None) -> list[dict]:
    path = path or BENCH_PATH
    try:
        with open(path, newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def leaderboard(machine: str | None = None, path: Path | None = None) -> list[dict]:
    """Best run per model (on this machine when given), fastest first."""
    best: dict[str, dict] = {}
    for r in rows(path):
        if machine and r.get("machine") != machine:
            continue
        try:
            tok = float(r.get("tok_s") or 0)
        except ValueError:
            continue
        if tok <= 0:
            continue
        key = r.get("model") or "?"
        cur = best.get(key)
        n = (cur["runs"] if cur else 0) + 1
        if cur is None or tok > cur["tok_s"]:
            best[key] = {"model": key, "tok_s": tok, "first_token_s": r.get("first_token_s"),
                         "date": r.get("date"), "runs": n, "engine": r.get("engine", ""),
                         "device": r.get("device", ""), "prompt_tok_s": r.get("prompt_tok_s"),
                         "gpu_power_max": r.get("gpu_power_max"), "pcie_now": r.get("pcie_now"),
                         "mode": r.get("mode", "")}
        else:
            cur["runs"] = n
    return sorted(best.values(), key=lambda b: -b["tok_s"])


def bar_lines(board: list[dict], width: int, mark: str = "") -> list[str]:
    """The leaderboard as text bars, sized to `width` columns."""
    if not board:
        return []
    top = board[0]["tok_s"]
    name_w = min(34, max(len(b["model"]) for b in board))
    bar_w = max(8, width - name_w - 16)
    out = []
    for b in board:
        n = max(1, round(bar_w * b["tok_s"] / top))
        name = b["model"] if len(b["model"]) <= name_w else b["model"][: name_w - 1] + "…"
        star = "*" if b["model"] == mark else " "
        out.append(f"{star}{name:<{name_w}} {'█' * n}{' ' * (bar_w - n)} {b['tok_s']:5.1f} t/s")
    return out


def result_lines(result: dict, s: dict | None = None) -> list[str]:
    """A bench result for the CRT, quick or full."""
    s = s or summarise(result)
    out = []
    runs = result.get("runs") or []
    if len(runs) > 1:
        each = ", ".join(f"{(r.get('gen_tok_s') or r.get('tok_s') or 0):.1f}" for r in runs)
        out.append(f"  generation  {s['tok_s']:.1f} tok/s  (median of {len(runs)}: {each})")
    elif s.get("tok_s"):
        out.append(f"  generation  {s['tok_s']:.1f} tok/s")
    if s.get("first_token_s") is not None:
        out.append(f"  first word  {s['first_token_s']:.2f} s")
    if s.get("tokens"):
        out.append(f"  tokens      {s['tokens']}" + (f" in {s['seconds']:.1f} s" if s.get('seconds') else "")
                   + ("  (counted by the server)" if s["counts"] == "server"
                      else "  (estimated from streamed pieces)"))
    if s.get("prompt_tok_s"):
        out.append(f"  reading     {s['prompt_tok_s']:.0f} tok/s over a "
                   f"{s['prompt_tokens']:,}-token prompt (prompt processing)")
    if s.get("gpu"):
        bits = []
        if s.get("gpu_util_avg") is not None:
            bits.append(f"load {s['gpu_util_avg']:.0f}% avg / {s['gpu_util_max']:.0f}% peak")
        if s.get("gpu_power_avg") is not None:
            bits.append(f"{s['gpu_power_avg']:.0f} W avg / {s['gpu_power_max']:.0f} W peak")
        if s.get("gpu_vram_max_gb"):
            bits.append(f"{s['gpu_vram_max_gb']:.1f} GB used")
        if s.get("gpu_temp_max") is not None:
            bits.append(f"{s['gpu_temp_max']:.0f}°C")
        out.append(f"  {s['gpu']}: " + ", ".join(bits))
        if s.get("pcie_now"):
            avg = f", average Gen{s['pcie_gen_avg']:.1f}" if s.get("pcie_gen_avg") else ""
            out.append(f"  PCIe        {s['pcie_now']} while busy{avg}"
                       + (f"; the link can do {s['pcie_max']}" if s.get("pcie_max") else ""))
        try:
            more = json.loads(s.get("gpus") or "[]")
        except ValueError:
            more = []
        for g in more:  # every other card, wherever it is in the list
            if g["name"] == s["gpu"]:
                continue
            out.append(f"  {g['name']}: load {g['util_avg'] or 0:.0f}% avg / "
                       f"{g['util_max'] or 0:.0f}% peak"
                       + (f", {g['power_max']:.0f} W peak" if g.get("power_max") else "")
                       + (f", {g['vram_max_gb']:.1f} GB used" if g.get("vram_max_gb") else "")
                       + (f", PCIe {g['pcie_now']}" if g.get("pcie_now") else ""))
    if s.get("cpu_util_avg") is not None:
        out.append(f"  CPU         {s['cpu_util_avg']:.0f}% average")
    return out


THINK_BUDGET_FORCED = 3000  # a model that always thinks gets room for it (engine.THINK_BUDGET["medium"])


def measure(client, *, mode: str = "quick", profile=None, cancel=None, current=lambda: True,
            info=lambda msg: None, monitor_factory=None, stamp: str = "") -> dict:
    """Measure the model behind `client`: the same prompt every time, greedy, thinking off
    where the model allows. quick = one run; full = FULL_RUNS runs, a long-prompt run for
    reading speed, and the hardware sampled throughout. Returns the result dict that
    record() and result_lines() take."""
    from .reader import approx_tokens
    p = profile
    switchable = p is None or p.reasoning
    effort = "none" if switchable else None
    budget = THINK_BUDGET_FORCED if (p is not None and p.thinks and not switchable) else 0
    monitor = None
    if monitor_factory is not None:
        try:
            monitor = monitor_factory()
            monitor.start()
        except Exception:
            monitor = None
    result: dict = {"model": client.model or "", "mode": mode, "runs": [],
                    "prompt": None, "monitor": None, "error": None}

    def one(messages: list[dict], max_tokens: int) -> dict:
        stats: dict = {}
        for kind, payload in client.stream_chat(
                messages, cancel=cancel, max_tokens=max_tokens,
                temperature=0.0, reasoning_effort=effort):
            if not current():
                break
            if kind == "done":
                stats = payload
        return {"tok_s": stats.get("approx_tok_s"), "gen_tok_s": stats.get("gen_tok_s"),
                "first_token_s": stats.get("first_token_s"),
                "tokens": stats.get("pieces", 0), "gen_tokens": stats.get("gen_tokens"),
                "prompt_tokens": stats.get("prompt_tokens"),
                "prompt_tok_s": stats.get("prompt_tok_s"), "seconds": stats.get("seconds", 0.0),
                "model": stats.get("model", ""), "finish_reason": stats.get("finish_reason")}

    try:
        runs = FULL_RUNS if mode == "full" else 1
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": PROMPT}]
        for i in range(runs):
            if not current():
                break
            r = one(messages, MAX_TOKENS + budget)
            result["runs"].append(r)
            result["model"] = result["model"] or r["model"]
            info(f"bench run {i + 1}/{runs}: {(r['gen_tok_s'] or r['tok_s'] or 0):.1f} tok/s")
        if mode == "full" and current():
            info("bench: reading a long prompt (prompt processing speed)...")
            long_msgs = [{"role": "user", "content": long_prompt(stamp or datetime.now().isoformat())}]
            r = one(long_msgs, PROMPT_RUN_TOKENS + budget)
            if r.get("prompt_tok_s") is None and r.get("first_token_s"):
                # no server counts: estimate from the time to the first token
                r["prompt_tokens"] = approx_tokens(long_msgs[0]["content"])
                r["prompt_tok_s"] = r["prompt_tokens"] / r["first_token_s"]
                r["estimated"] = True
            result["prompt"] = r
    except Exception as exc:  # report it like any other failed run
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if monitor is not None:
            try:
                result["monitor"] = monitor.stop()
            except Exception:
                result["monitor"] = None
    first = result["runs"][0] if result["runs"] else {}
    # the old flat fields, for anything that still reads them
    result.update({"tok_s": median([r.get("gen_tok_s") or r.get("tok_s") for r in result["runs"]]),
                   "first_token_s": first.get("first_token_s"),
                   "tokens": first.get("gen_tokens") or first.get("tokens", 0),
                   "seconds": first.get("seconds", 0.0)})
    return result
