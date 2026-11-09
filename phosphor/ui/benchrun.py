# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/bench all in the window: load each folder model, bench it, next; then put back the
model you had and save the table (benchall.py does the planning and the export)."""

from __future__ import annotations

import threading

from PySide6.QtCore import QTimer

from .. import bench, benchall, llamacpp
from . import card
from .commands import llamacpp_home


class BenchAllRun:
    def __init__(self, win, mode: str = "quick") -> None:
        self.win = win
        self.mode = mode
        self.cancel = threading.Event()
        self.rows: list[dict] = []
        self.todo: list = []
        self.current = None
        self.original = win.engine.profile
        self.started = 0

    # ------------------------------------------------------------ steps
    def start(self) -> None:
        win, c = self.win, self.win.commands
        if not win.models_scanned():
            c.out("Looking through your folders first...", "note")
            win.scan_models(then=self.start)
            return
        exe = llamacpp.server_binary(win.cfg)
        if not exe:
            c.out("llama-server is not installed: run install.sh (it fetches llama.cpp).",
                  "error")
            return
        self.todo, skipped = benchall.plan(win.known_profiles(), exe)
        for p, why in skipped:
            self.rows.append(benchall.row(p, None, "skipped", why))
        if not self.todo:
            c.out("No folder models to bench" + (f" ({len(skipped)} skipped: "
                  + "; ".join(f"{p.name}: {why}" for p, why in skipped) + ")"
                  if skipped else ". /pick or /get fetches one."), "error")
            return
        win.bench_all = self
        self.started = len(self.todo)
        lines = [f"## BENCH ALL   {len(self.todo)} models, {self.mode}, smallest first"]
        lines += [f"  {i:>2}. {p.name}" for i, p in enumerate(self.todo, 1)]
        lines += [f"   skip {p.name}: {why}" for p, why in skipped]
        c.out("\n".join(lines))
        c.say("Each one is loaded, benched and unloaded in turn; your model comes back at the "
              "end. HUSH (Ctrl+C) stops after the current one. The table goes to your "
              "Downloads as CSV and JSON.")
        self._next()

    def _next(self) -> None:
        if self.cancel.is_set() or not self.todo:
            self._finish()
            return
        p = self.todo.pop(0)
        self.current = p
        n = self.started - len(self.todo)
        self.win.commands.out(f"$ bench all [{n}/{self.started}] {p.name}: loading...", "help")
        self.win._model_hooks.append(self._loaded)
        self.win.switch_model(p)

    def _loaded(self, profile, model_id) -> None:
        if profile is not self.current:
            self.win._model_hooks.append(self._loaded)  # someone else's load: keep waiting
            return
        if model_id is None or self.cancel.is_set():
            why = "stopped" if self.cancel.is_set() else "did not load"
            self.rows.append(benchall.row(profile, None, "load failed" if model_id is None
                                          and not self.cancel.is_set() else "stopped", why))
            QTimer.singleShot(0, self._next)
            return
        self.win._bench_hooks.append(self._benched)
        self.win.engine.run_bench(self.mode)

    def _benched(self, result: dict) -> None:
        p = self.current
        status = "ok" if result.get("tok_s") else ("stopped" if self.cancel.is_set()
                                                  else "no tokens")
        self.rows.append(benchall.row(p, result, status, device=self.win.device_label(),
                                      context=self.win.context_limit(),
                                      engine=self.win.engine_name()))
        QTimer.singleShot(0, self._next)

    def stop(self) -> None:
        self.cancel.set()

    def _finish(self) -> None:
        win, c = self.win, self.win.commands
        win.bench_all = None
        win._model_hooks = [h for h in win._model_hooks if h != self._loaded]
        win._bench_hooks = [h for h in win._bench_hooks if h != self._benched]
        machine = bench.machine_name(win.hw)
        done = [r for r in self.rows if r["status"] == "ok"]
        if self.rows:
            csv_path, json_path = benchall.export(self.rows, card.downloads_dir(), machine,
                                                  self.mode)
            c.out(f"## BENCH ALL   {machine}\n" + "\n".join(benchall.table(self.rows, c.width)))
            c.say(f"{len(done)} of {len(self.rows)} benched"
                  + (" (stopped early)" if self.cancel.is_set() else "")
                  + f". Saved {csv_path.name} and {json_path.name} in "
                  f"{llamacpp_home(csv_path.parent)}. /bench list shows the board; "
                  "⤓ STATS IMAGE makes a picture of the last one.")
            self.csv_path, self.json_path = csv_path, json_path
        back = self.original
        if back is not None and back is not win.engine.profile:
            c.out(f"Putting back {back.name}...", "note")
            win.switch_model(back)
