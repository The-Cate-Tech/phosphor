"""/bench: measure the current model and keep a leaderboard of your models.

Every run uses the same prompt, greedy decoding (temperature 0) and thinking off
where that can be switched off, so runs are comparable. Results go to a CSV in
~/.local/share/phosphor/ that also fits the strata-laptop-bench repo's style.
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from .config import DATA_DIR

BENCH_PATH = DATA_DIR / "bench.csv"
FIELDS = ["date", "machine", "model", "profile", "tok_s", "first_token_s", "tokens",
          "seconds", "phosphor"]

PROMPT = ("Explain in about 120 words how an old CRT television draws a picture on its "
          "screen. Use plain sentences, no lists.")
SYSTEM = "You are a helpful assistant. Answer directly."
MAX_TOKENS = 300


def machine_name(hw) -> str:
    gpus = " + ".join(g.short for g in hw.gpus) or "no NVIDIA GPU"
    return f"{hw.cpu_short} / {gpus}"


def record(result: dict, machine: str, profile: str, version: str,
           path: Path | None = None) -> None:
    path = path or BENCH_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "machine": machine, "model": result.get("model", ""), "profile": profile,
            "tok_s": f"{result['tok_s']:.1f}" if result.get("tok_s") else "",
            "first_token_s": (f"{result['first_token_s']:.2f}"
                              if result.get("first_token_s") is not None else ""),
            "tokens": result.get("tokens", ""), "seconds": f"{result.get('seconds', 0):.1f}",
            "phosphor": version,
        })


def leaderboard(machine: str | None = None, path: Path | None = None) -> list[dict]:
    """Best run per model (on this machine when given), fastest first."""
    path = path or BENCH_PATH
    try:
        with open(path, newline="") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        return []
    best: dict[str, dict] = {}
    for r in rows:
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
        runs = (cur["runs"] if cur else 0) + 1
        if cur is None or tok > cur["tok_s"]:
            best[key] = {"model": key, "tok_s": tok, "first_token_s": r.get("first_token_s"),
                         "date": r.get("date"), "runs": runs}
        else:
            cur["runs"] = runs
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
