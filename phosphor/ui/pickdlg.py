# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""PICK FOR ME: what do you want to do? Three open-licensed models that suit this
computer for it, and one button to download the one you choose (checked against Hugging
Face's SHA-256 as it arrives), then load it."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QProgressBar, QPushButton, QVBoxLayout)

from .. import catalog, getmodel, llamacpp, models
from . import theme


def machine_line(hw, cards=None) -> tuple[float, float, str]:
    """(graphics memory a model may count on in GB, RAM in GB, a line saying so). With
    CH5's reading (`cards`), memory other programs hold right now is left out, so the
    picks fit beside Resolve or a game; Phosphor's own engine counts as free."""
    from .. import vram as vr
    gpus = [g for g in (hw.gpus if hw else []) if not g.integrated]
    vram = max((g.vram_mb for g in gpus), default=0) / 1024
    ram = hw.ram_gb if hw else 8.0
    card = f"{gpus[0].name.replace('NVIDIA GeForce ', '')} {vram:.0f} GB" if gpus else \
        "no graphics card in use"
    line = f"This computer: {card} · {ram:.0f} GB RAM"
    if cards:
        room, note = vr.room_for_models_gb(cards)
        if room is not None and note:
            vram = min(vram, room) if vram else room
            line += f" · {room:.1f} GB free for a model: {note}"
    return vram, ram, line


def folder_names(win) -> set[str]:
    names = set()
    for folder in models.model_folders(win.cfg):
        try:
            names |= {p.name for p in Path(folder).rglob("*.gguf")}
        except OSError:
            pass
    return names


class PickDialog(QDialog):
    _event = Signal(object)  # ("progress", done, total) | ("done", path|Exception)

    def __init__(self, win, task: str | None = None) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Pick a model for me")
        self.setStyleSheet(theme.STYLESHEET)
        self.resize(760, 520)
        self.task = task if task in catalog.TASKS else "chat"
        self.vram, self.ram, line = machine_line(win.hw, win.vram_now())
        self.have = folder_names(win)
        self.picks: list = []
        self._cancel: threading.Event | None = None
        self.downloaded: Path | None = None

        col = QVBoxLayout(self)
        title = QLabel("WHAT DO YOU WANT TO DO?", objectName="heading")
        col.addWidget(title)
        row = QHBoxLayout()
        self.group = QButtonGroup(self)
        self.task_btns = {}
        for key in catalog.TASKS:
            b = QPushButton(models.TASKS[key]["label"], checkable=True, objectName="taskButton")
            b.setToolTip(models.TASKS[key]["tip"])
            b.setChecked(key == self.task)
            b.clicked.connect(lambda _=False, k=key: self.set_task(k))
            self.group.addButton(b)
            self.task_btns[key] = b
            row.addWidget(b)
        col.addLayout(row)
        self.machine = QLabel(line + ". Every model here is Apache-2.0: free to use, "
                              "share and build on.", wordWrap=True)
        col.addWidget(self.machine)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(4)
        self.list.currentRowChanged.connect(self._show)
        col.addWidget(self.list, 1)
        self.detail = QLabel(wordWrap=True)
        self.detail.setMinimumHeight(70)
        col.addWidget(self.detail)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        col.addWidget(self.bar)
        self.status = QLabel("", wordWrap=True)
        col.addWidget(self.status)
        buttons = QHBoxLayout()
        self.get_btn = QPushButton("⇩ DOWNLOAD AND USE")
        self.get_btn.clicked.connect(self.download)
        self.page_btn = QPushButton("↗ MODEL PAGE")
        self.page_btn.setToolTip("Opens the model's Hugging Face page in your browser")
        self.page_btn.clicked.connect(self._open_page)
        self.close_btn = QPushButton("CLOSE")
        self.close_btn.clicked.connect(self.reject)
        for b in (self.get_btn, self.page_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.close_btn)
        col.addLayout(buttons)
        self._event.connect(self._on_event)
        self.set_task(self.task)

    # ------------------------------------------------------------ the list
    def set_task(self, key: str) -> None:
        self.task = key
        for k, b in self.task_btns.items():
            b.setChecked(k == key)
        self.picks = catalog.recommend(key, self.vram, self.ram)
        self.list.clear()
        for p in self.picks:
            e = p.entry
            mark = "  ✓ in your folder" if e.filename in self.have else ""
            item = QListWidgetItem(f"{p.why.upper()}\n{e.title} · {e.size_bytes / 1e9:.1f} GB"
                                   f" · {p.text}{mark}")
            self.list.addItem(item)
        if self.picks:
            self.list.setCurrentRow(0)
        else:
            self.detail.setText("Nothing in the catalog runs well on this computer.")

    def current(self):
        i = self.list.currentRow()
        return self.picks[i] if 0 <= i < len(self.picks) else None

    def _show(self, _row: int = 0) -> None:
        p = self.current()
        if p is None:
            return
        self.detail.setText(catalog.describe(p, self.have))
        here = p.entry.filename in self.have
        self.get_btn.setText("▶ USE IT" if here else "⇩ DOWNLOAD AND USE")

    def _open_page(self) -> None:
        p = self.current()
        if p is not None:
            QDesktopServices.openUrl(QUrl(p.entry.page))

    # ------------------------------------------------------------ download
    def download(self) -> None:
        p = self.current()
        if p is None or self._cancel is not None:
            return
        e = p.entry
        if e.filename in self.have:
            self.accept()
            self.win.commands.handle(f"/model {Path(e.filename).stem}")
            return
        folder = self.win.model_folders()[0]
        if folder == llamacpp.DEFAULT_FOLDER:
            llamacpp.ensure_default_folder()
        self._cancel = threading.Event()
        self.get_btn.setEnabled(False)
        self.close_btn.setText("STOP")
        self.bar.setVisible(True)
        self.bar.setRange(0, 1000)
        self.status.setText(f"Downloading {e.title} from Hugging Face into {folder}. "
                            "Nothing else is sent. Closing stops it; it resumes next time.")
        cancel = self._cancel

        def run():
            report: dict = {}
            try:
                path = getmodel.download(e, Path(folder), lambda d, t: self._event.emit(
                    ("progress", d, t)), cancel=cancel, report=report)
                self._event.emit(("done", path, report))
            except OSError as exc:
                self._event.emit(("done", exc, report))
        threading.Thread(target=run, daemon=True).start()

    def _on_event(self, ev) -> None:
        if ev[0] == "progress":
            _, done, total = ev
            if total:
                self.bar.setValue(int(1000 * done / total))
                self.bar.setFormat(f"{done / 1e9:.1f} of {total / 1e9:.1f} GB")
            return
        _, result, report = ev
        self._cancel = None
        self.get_btn.setEnabled(True)
        self.close_btn.setText("CLOSE")
        if isinstance(result, Exception):
            self.status.setText(f"Download stopped: {result}")
            return
        self.downloaded = result
        self.have.add(result.name)
        check = ("checked: it matches Hugging Face's SHA-256" if report.get("verified") else
                 "Hugging Face gave no checksum to check it against")
        self.status.setText(f"Saved {result.name} ({check}). Loading it...")
        self.win.note_download(result, report)
        self.accept()
        stem = result.stem
        self.win._lm_models = None
        self.win.scan_models(then=lambda: self.win.commands.handle(f"/model {stem}"))

    def reject(self) -> None:
        if self._cancel is not None:
            self._cancel.set()
            self.status.setText("Stopping... the part downloaded so far is kept.")
            return
        super().reject()

    def closeEvent(self, ev) -> None:
        if self._cancel is not None:
            self._cancel.set()
        super().closeEvent(ev)
