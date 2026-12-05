# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The ENGINE window: every llama.cpp build Phosphor has or keeps, and what to do with them.

Opened from MODEL (⚙ ENGINE) or /llama settings. It lists the builds installed and the
releases in your archive (with or without their source code), and lets you switch to one,
save one as a backup, update to the newest, and switch on a once-a-day check that only ever
tells you about a newer release. Everything it does runs through /llama, so CH2 shows the
same lines.
"""

from __future__ import annotations

import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from .. import llamabuilds
from . import theme


class EngineDialog(QDialog):
    def __init__(self, win, parent=None) -> None:
        super().__init__(parent or win)
        self.win = win
        self.setWindowTitle("Phosphor · llama.cpp engine")
        self.resize(820, 560)
        col = QVBoxLayout(self)
        col.addWidget(QLabel("◉ ENGINE: LLAMA.CPP", objectName="plate"))
        self.summary = QLabel("", objectName="status")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.PlainText)
        col.addWidget(self.summary)
        self.list = QListWidget()
        self.list.setWordWrap(True)  # one long row wraps instead of scrolling sideways
        self.list.currentRowChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _i: self._use())
        col.addWidget(self.list, 3)
        row = QHBoxLayout()
        self.use_btn = QPushButton("▶ USE THIS BUILD")
        self.use_btn.setToolTip("Switch Phosphor to the selected release. From your archive "
                                "this works with no internet.")
        self.use_btn.clicked.connect(self._use)
        self.keep_btn = QPushButton("⤓ SAVE CURRENT ENGINE AS BACKUP")
        self.keep_btn.setToolTip("Save the selected build (the one in use, to start with) and "
                                 "its source code as a backup in your archive "
                                 "(~/Phosphor/engines), so you can go back to it with no "
                                 "internet. Downloads it once if it isn't here.")
        self.keep_btn.clicked.connect(self._keep)
        self.update_btn = QPushButton("⟳ UPDATE TO NEWEST")
        self.update_btn.setToolTip("Fetch the newest llama.cpp release (same kind of build). "
                                   "The build in use stays until the new one works, and "
                                   "stays in your archive.")
        self.update_btn.clicked.connect(lambda: self._run("latest"))
        self.check_btn = QPushButton("? CHECK NOW")
        self.check_btn.setToolTip("Ask github.com which release is the newest. Installs "
                                  "nothing.")
        self.check_btn.clicked.connect(lambda: self.win.check_llama_release(
            manual=True, listener=self._line))
        self.folder_btn = QPushButton("▤ OPEN ARCHIVE")
        self.folder_btn.setToolTip("Open ~/Phosphor/engines. Copy it to another drive or your "
                                   "NAS now and then, with ~/Phosphor/models.")
        self.folder_btn.clicked.connect(self._open_archive)
        self.stop_btn = QPushButton("■ STOP", objectName="danger")
        self.stop_btn.setToolTip("Stop the download or switch that is running. The build "
                                 "you had stays in use.")
        self.stop_btn.clicked.connect(self._stop)
        self.stop_btn.hide()
        for b in (self.use_btn, self.keep_btn, self.update_btn, self.check_btn,
                  self.folder_btn, self.stop_btn):
            row.addWidget(b)
        col.addLayout(row)
        self.daily = QCheckBox("Tell me when a newer llama.cpp is out (asks github.com once a "
                               "day; never installs anything by itself)")
        self.daily.setChecked(bool(llamabuilds.check_state().get("enabled")))
        self.daily.toggled.connect(lambda on: llamabuilds.set_check(on))
        col.addWidget(self.daily)
        self._rows: list[dict] = []
        self._gen = 0
        self.log = QTextBrowser()
        self.log.document().setMaximumBlockCount(2000)  # a long job can't fill memory
        self.log.setPlaceholderText("What the engine jobs say appears here (and on CH2).")
        col.addWidget(self.log, 2)
        close = QPushButton("CLOSE")
        close.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(close)
        col.addLayout(bottom)
        self.refresh()

    # ------------------------------------------------------------------ the list
    def rows(self) -> list[dict]:
        """One row per release: installed builds and archived releases merged."""
        out: dict[str, dict] = {}
        for b in llamabuilds.installed():
            r = out.setdefault(b.tag, {"tag": b.tag, "installed": [], "kept": [],
                                       "source": False, "current": False, "size": ""})
            r["installed"].append(b.backend)
            r["current"] = r["current"] or b.current
        for k in llamabuilds.archived():
            r = out.setdefault(k.tag, {"tag": k.tag, "installed": [], "kept": [],
                                       "source": False, "current": False, "size": ""})
            r["kept"], r["source"], r["size"] = k.backends, k.source, k.size_text
        for k in llamabuilds.kept_builds():
            r = out.setdefault(k.tag, {"tag": k.tag, "installed": [], "kept": [],
                                       "source": False, "current": False, "size": ""})
            r.setdefault("set_aside", []).append(k.backend)
        pin = llamabuilds.pinned()
        if pin and pin not in out:
            out[pin] = {"tag": pin, "installed": [], "kept": [], "source": False,
                        "current": False, "size": ""}
        return sorted(out.values(), key=lambda r: llamabuilds.tag_number(r["tag"]), reverse=True)

    def refresh(self) -> None:
        """Read what is on disk (builds, the archive, kept builds) on a background thread,
        then show it. The window never waits on a disk: an archive on a drive that is
        asleep, or on a NAS, used to stop the whole of Phosphor while it woke up."""
        self._gen = getattr(self, "_gen", 0) + 1
        gen = self._gen
        if not getattr(self, "_rows", None):
            self.summary.setText("Reading your builds and archive...")
        self._set_buttons()

        def gather():
            rows = self.rows()
            cur = next((r["tag"] for r in rows if r["current"]), "")
            archived = {r["tag"] for r in rows if r["kept"]}
            return rows, cur, archived, llamabuilds.pinned(), llamabuilds.archive_root()

        def show(result) -> None:
            if gen != self._gen:
                return  # a newer refresh is on its way
            if isinstance(result, Exception):
                self.summary.setText(f"Could not read the builds: {result}")
                return
            self._show(*result)
        self.win.run_bg(gather, show)

    def _show(self, rows: list[dict], cur: str, archived: set, pin: str, root) -> None:
        keep = self._selected()["tag"] if self._selected() else None
        self._rows = rows
        self.list.blockSignals(True)
        self.list.clear()
        for r in self._rows:
            bits = []
            kinds = ", ".join(_kind(b) for b in r["installed"])
            if r["current"]:
                bits.append(f"● IN USE: {kinds}" if kinds else "● IN USE")
            if r["installed"] and not r["current"]:
                bits.append(f"installed: {kinds}")
            if r.get("set_aside"):
                bits.append("set aside, ready to switch back: "
                            + ", ".join(_kind(b) for b in r["set_aside"]))
            if r["kept"]:
                bits.append("downloads kept: " + ", ".join(_kind(b) for b in r["kept"]))
            bits.append("source ✓" if r["source"] else "no source kept")
            if r["tag"] == pin:
                bits.append("pinned (tested with this Phosphor)")
            if r["size"]:
                bits.append(r["size"])
            item = QListWidgetItem(f"{r['tag']:<9}  " + " · ".join(bits))
            if not r["installed"] and not r["kept"]:
                item.setForeground(theme.color(theme.DIM))
            self.list.addItem(item)
            if r["tag"] == keep or (keep is None and r["current"]):
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        from pathlib import Path
        shown = str(root).replace(str(Path.home()), "~", 1)
        warn = (f"! {cur}, the build in use, has no backup yet: SAVE CURRENT ENGINE AS BACKUP "
                "keeps it (and its source)" if cur and cur not in archived else "")
        self.summary.setText(f"Archive: {shown}. Every release Phosphor downloads is kept "
                             "there with its source code, so you can switch back or build it "
                             "yourself with no internet.\n" + warn)
        self._set_buttons()

    def _busy(self) -> bool:
        return getattr(self.win, "_llama_job", None) is not None

    def _set_buttons(self) -> None:
        r = self._selected()
        busy = self._busy()
        self.use_btn.setEnabled(bool(r) and not r["current"] and not busy)
        self.keep_btn.setEnabled(bool(r) and not (r["kept"] and r["source"]) and not busy)
        # say which build it saves: the one in use, or another you picked in the list
        self.keep_btn.setText("⤓ SAVE CURRENT ENGINE AS BACKUP" if not r or r["current"]
                              else f"⤓ SAVE {r['tag']} AS BACKUP")
        self.update_btn.setEnabled(not busy)
        self.stop_btn.setVisible(busy)

    def _selected(self) -> dict | None:
        rows = getattr(self, "_rows", None) or []
        i = self.list.currentRow()
        return rows[i] if 0 <= i < len(rows) else None

    def _on_select(self, _i: int) -> None:
        self._set_buttons()

    # ------------------------------------------------------------------ actions
    def _line(self, text) -> None:
        # the job outlives the window: closed while llama.cpp was still updating, its
        # widgets are gone, and writing to them was an error (crashes.log, 0.18.0)
        from shiboken6 import isValid
        if not isValid(self) or not isValid(self.log) or not isValid(self.list):
            return
        if text is None:  # the job finished
            self.refresh()
            return
        self.log.append(str(text))

    def _run(self, tag: str, archive_only: bool = False) -> None:
        if self._busy():  # one job at a time: a second click does nothing
            return
        if self.win.commands.llama_job(tag, archive_only=archive_only, listener=self._line):
            self.log.append(f"— {'keeping a copy of' if archive_only else 'switching to'} "
                            f"{tag} —")
            self._set_buttons()

    def _stop(self) -> None:
        job = getattr(self.win, "_llama_job", None)
        if job is not None:
            job.set()
            self.log.append("stopping...")

    def _use(self) -> None:
        r = self._selected()
        if r and not r["current"]:
            self._run(r["tag"])

    def _keep(self) -> None:
        r = self._selected()
        if r:
            self._run(r["tag"], archive_only=True)

    def _open_archive(self) -> None:
        root = llamabuilds.archive_root()
        root.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", str(root)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.log.append(f"The archive is at {root}")


def _kind(backend: str) -> str:
    """cuda-13.4 -> 'CUDA 13.4 (NVIDIA)'; vulkan -> 'Vulkan'; cpu -> 'CPU only'."""
    b = backend.lower()
    if b.startswith("cuda-"):
        return f"CUDA {b[5:]} (NVIDIA)"
    return {"vulkan": "Vulkan", "cpu": "CPU only", "rocm": "ROCm (AMD)"}.get(b, backend)

