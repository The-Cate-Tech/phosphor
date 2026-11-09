# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Bench every model in your folders in one go, and export the table.

  /bench all [full]           in the app: loads each folder model in turn, benches it,
                              puts back the model you had, and saves the table
  phosphor --bench-all [--full]  the same without a window (a server, a cron job, SSH)

Models Phosphor already knows won't run on this llama.cpp (not a chat model, an
architecture newer than the build, or one that crashed or failed on it before) are
skipped and listed with the reason. Every result also goes to bench.csv like any /bench.

The export is a CSV (for a spreadsheet) and a JSON (for scripts and the Phosphor Link
app) with the same rows. Neither holds your user name, home folder or computer name:
the machine is described by its processor and graphics card only.
"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from . import __version__, bench, compat, llamacpp
from .privacy import scrub

COLUMNS = ["model", "file", "size_gb", "params", "quant", "status", "tok_s",
           "first_token_s", "prompt_tok_s", "tokens", "vram_max_gb", "device", "context",
           "engine", "error"]


def plan(profiles: list, exe: str | None) -> tuple[list, list[tuple[object, str]]]:
    """(folder models to bench, [(model, why skipped)])."""
    todo, skipped = [], []
    seen = set()
    for p in profiles:
        if not getattr(p, "is_folder", False) or not p.path:
            continue
        real = str(Path(p.path).resolve())
        if real in seen:
            continue
        seen.add(real)
        v = compat.check_profile(p, exe) if exe else None
        if v is not None and (v.blocks or v.kind in ("crashed", "failed", "newer", "unreadable")):
            skipped.append((p, v.short))
            continue
        todo.append(p)
    todo.sort(key=lambda p: (getattr(p, "size_gb", 0) or 0, p.name.lower()))
    return todo, skipped


def row(profile, result: dict | None, status: str = "ok", error: str = "",
        device: str = "", context: int = 0, engine: str = "") -> dict:
    s = bench.summarise(result) if result and result.get("runs") else {}
    size = getattr(profile, "size_gb", 0) or 0
    if not size and getattr(profile, "path", ""):
        try:
            size = Path(profile.path).stat().st_size / 1e9
        except OSError:
            size = 0
    return {
        "model": profile.name, "file": Path(profile.path).name if profile.path else "",
        "size_gb": round(size, 2), "params": getattr(profile, "params", "") or "",
        "quant": getattr(profile, "quant", "") or "", "status": status,
        "tok_s": _r(s.get("tok_s")), "first_token_s": _r(s.get("first_token_s"), 2),
        "prompt_tok_s": _r(s.get("prompt_tok_s")), "tokens": s.get("tokens") or "",
        "vram_max_gb": _r(s.get("gpu_vram_max_gb"), 2),
        "device": device, "context": context or "", "engine": engine,
        "error": scrub(error or (result or {}).get("error") or "")[:300],
    }


def _r(v, nd: int = 1):
    return round(v, nd) if isinstance(v, (int, float)) else ""


def export(rows: list[dict], folder: Path, machine: str, mode: str) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    base = folder / f"phosphor-bench-all-{stamp}"
    csv_path, json_path = base.with_suffix(".csv"), base.with_suffix(".json")
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})
    json_path.write_text(json.dumps({
        "phosphor": __version__, "by": "Cate-Tech", "date": time.strftime("%Y-%m-%d %H:%M"),
        "machine": scrub(machine), "mode": mode, "prompt": bench.PROMPT,
        "max_tokens": bench.MAX_TOKENS, "results": rows}, indent=1))
    return csv_path, json_path


def table(rows: list[dict], width: int = 78) -> list[str]:
    name_w = max(12, min(40, width - 36))
    out = [f"  {'model':<{name_w}} {'tok/s':>7} {'first':>6} {'read/s':>7}  status"]
    ranked = sorted(rows, key=lambda r: -(r["tok_s"] or 0) if r["status"] == "ok" else 1)
    for r in ranked:
        name = r["model"] if len(r["model"]) <= name_w else r["model"][:name_w - 1] + "…"
        first = f"{r['first_token_s']}s" if r["first_token_s"] != "" else "-"
        out.append(f"  {name:<{name_w}} {r['tok_s'] or '-':>7} {first:>6} "
                   f"{r['prompt_tok_s'] or '-':>7}  {r['status']}")
    return out


# ------------------------------------------------------------------ without a window

def run_headless(cfg: dict, hw, mode: str = "quick", out=print, folder: Path | None = None,
                 cancel=None) -> int:
    """phosphor --bench-all: every folder model, one after another, on Phosphor's own
    llama-server. Returns 0, or 1 when nothing could be benched."""
    from . import models
    from .llm import StrataClient
    exe = llamacpp.server_binary(cfg)
    if not exe:
        out("llama-server is not installed: run install.sh (it fetches llama.cpp)")
        return 1
    machine = bench.machine_name(hw)
    profiles = models.scan_folders(models.model_folders(cfg))
    todo, skipped = plan(profiles, exe)
    out(f"Phosphor {__version__} bench-all ({mode}) on {machine}: {len(todo)} models"
        + (f", {len(skipped)} skipped" if skipped else ""))
    rows = []
    for p, why in skipped:
        out(f"  skip  {p.name}: {why}")
        rows.append(row(p, None, "skipped", why))
    engine = "llama.cpp " + (llamacpp.build_of(exe) or "")
    for i, p in enumerate(todo, 1):
        if cancel is not None and cancel.is_set():
            break
        out(f"[{i}/{len(todo)}] {p.name}: loading...")
        said: list[str] = []
        model_id = models.prepare_folder(p, said.append, cfg=cfg, hw=hw, cancel=cancel)
        if model_id is None:
            why = next((s for s in reversed(said) if s.strip()), "did not load")
            out(f"        failed to load: {why[:200]}")
            rows.append(row(p, None, "load failed", why, engine=engine))
            continue
        client = StrataClient(p.url, model_id)
        result = bench.measure(client, mode=mode, profile=p, cancel=cancel,
                               info=lambda m: out("        " + m),
                               monitor_factory=(lambda: hardware_monitor(hw)) if mode == "full"
                               else None)
        status = "ok" if result.get("tok_s") else "no tokens"
        r = row(p, result, status, engine=engine, device=p.device or "auto",
                context=p.want_context or 0)
        rows.append(r)
        if result.get("runs"):
            bench.record(result, machine, p.name, __version__, distro=hw.distro, engine=engine,
                         device=p.device or "auto", context=p.want_context or 0)
        out(f"        {r['tok_s'] or '-'} tok/s, first word {r['first_token_s'] or '-'} s")
    llamacpp.stop_current()
    if not rows:
        out("No models in your folders.")
        return 1
    csv_path, json_path = export(rows, folder or downloads_dir(), machine, mode)
    out("")
    for line in table(rows):
        out(line)
    out(f"\nSaved {csv_path}\n      {json_path}")
    return 0 if any(r["status"] == "ok" for r in rows) else 1


def downloads_dir() -> Path:
    """Downloads by the desktop's own name for it (user-dirs.dirs), else ~/Downloads."""
    import os
    import re
    conf = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
    try:
        m = re.search(r'^XDG_DOWNLOAD_DIR="([^"]+)"', conf.read_text(), re.M)
    except OSError:
        m = None
    if m:
        found = Path(m.group(1).replace("$HOME", str(Path.home())))
        if found.is_dir():
            return found
    plain = Path.home() / "Downloads"
    return plain if plain.is_dir() else Path.home()


def hardware_monitor(hw):
    from . import hardware
    return hardware.BenchMonitor(hw)
