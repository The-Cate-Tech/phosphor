# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""IMPORT: bring the models LM Studio and Alpaca (Ollama) already have into your
Phosphor folder. A list to tick, how to bring them (move, link or copy), what will
happen in plain words, and an undo afterwards (/import undo)."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout,
)

from .. import importer

MODE_TEXT = {
    "move": "Move: they leave LM Studio and Alpaca (instant on the same drive)",
    "link": "Hard link: no extra space, LM Studio and Alpaca keep them too",
    "copy": "Copy: a second full copy (needs the space)",
}


def home_short(path) -> str:
    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text.startswith(home) else text


class ImportDialog(QDialog):
    _done = Signal(object)

    def __init__(self, folder: Path, parent=None, finder=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Phosphor: import models")
        self.resize(820, 520)
        self.folder = Path(folder)
        self.imported = 0
        self._finder = finder or (lambda: importer.find("all"))
        self._found: list[importer.Found] = []

        col = QVBoxLayout(self)
        col.addWidget(QLabel("◉ IMPORT MODELS", objectName="plate"))
        intro = QLabel(
            "Models you already downloaded in LM Studio or Alpaca can run in Phosphor's own "
            f"engine. Tick the ones to bring into {home_short(self.folder)}.",
            objectName="status")
        intro.setWordWrap(True)
        col.addWidget(intro)
        self.list = QListWidget()
        self.list.itemChanged.connect(lambda _i: self._summarise())
        col.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("How"))
        self.mode = QComboBox()
        for key in importer.MODES:
            self.mode.addItem(MODE_TEXT[key], key)
        self.mode.currentIndexChanged.connect(lambda _i: self._summarise())
        row.addWidget(self.mode, 1)
        col.addLayout(row)
        self.summary = QLabel("Looking for models...", objectName="status")
        self.summary.setWordWrap(True)
        col.addWidget(self.summary)
        buttons = QHBoxLayout()
        self.all_btn = QPushButton("TICK ALL")
        self.all_btn.clicked.connect(lambda: self._tick_all(True))
        self.none_btn = QPushButton("TICK NONE")
        self.none_btn.clicked.connect(lambda: self._tick_all(False))
        cancel = QPushButton("CLOSE")
        cancel.clicked.connect(self.accept)
        self.go = QPushButton("⇄ IMPORT")
        self.go.setEnabled(False)
        self.go.clicked.connect(self._run)
        for b in (self.all_btn, self.none_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.go)
        col.addLayout(buttons)
        self._done.connect(self._on_done)
        threading.Thread(target=self._find, daemon=True).start()

    # ------------------------------------------------------------ finding
    def _find(self) -> None:
        try:
            found = self._finder()
        except Exception as exc:  # never take the window down
            found = exc
        self._done.emit(("found", found))

    def _fill(self, found: list) -> None:
        self._found = found
        self.mode.setEnabled(True)
        self.list.blockSignals(True)
        self.list.clear()
        for f in found:
            item = QListWidgetItem(f.label if f.ok else f"{f.label}: {f.note}")
            item.setData(Qt.UserRole, f)
            if f.ok:
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.list.addItem(item)
        self.list.blockSignals(False)
        if not found:
            self.summary.setText(
                "No LM Studio or Alpaca models found. LM Studio keeps them in "
                "~/.lmstudio/models, Alpaca in ~/.var/app/com.jeffser.Alpaca/data/.ollama. "
                "From a terminal: phosphor --import all --from PATH for another place.")
        self._summarise()

    def _tick_all(self, on: bool) -> None:
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def chosen(self) -> list:
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if (it.flags() & Qt.ItemIsUserCheckable) and it.checkState() == Qt.Checked:
                out.append(it.data(Qt.UserRole))
        return out

    def plan(self) -> importer.Plan:
        return importer.plan(self.chosen(), self.folder, self.mode.currentData())

    def _summarise(self) -> None:
        if not self._found:
            self.go.setEnabled(False)
            return
        pl = self.plan()
        mode = pl.mode
        verb = {"move": "moved", "link": "linked", "copy": "copied"}[mode]
        text = (f"{pl.count} model(s), {pl.bytes_moving / 1e9:.1f} GB, will be {verb} into "
                f"{home_short(self.folder)}.")
        skipped = [s.skip for _, st in pl.items for s in st if s.kind == "model" and s.skip]
        if skipped:
            text += f" {len(skipped)} file(s) left alone ({skipped[0]})."
        if mode == "move" and pl.count:
            text += " LM Studio and Alpaca will no longer have them."
        text += " /import undo on CH2 puts it all back."
        if pl.problems:
            text = "Can't: " + "; ".join(pl.problems)
        self.summary.setText(text)
        self.go.setEnabled(pl.count > 0 and not pl.problems)
        self.go.setText({"move": "⇄ MOVE", "link": "⇄ LINK", "copy": "⇄ COPY"}[mode]
                        + f" {pl.count}")

    # ------------------------------------------------------------ doing it
    def _run(self) -> None:
        pl = self.plan()
        self.go.setEnabled(False)
        self.list.setEnabled(False)
        self.mode.setEnabled(False)
        self.summary.setText("Working... (moves on the same drive are instant; copies "
                             "take as long as the disk needs)")

        def work():
            try:
                res = importer.run(pl, progress=lambda m: self._done.emit(("progress", m)))
            except Exception as exc:
                res = exc
            self._done.emit(("ran", res))
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, msg) -> None:
        what, data = msg
        if what == "found":
            if isinstance(data, Exception):
                self.summary.setText(f"Could not look for models: {data}")
                return
            self._fill(list(data))
        elif what == "progress":
            self.summary.setText(str(data))
        elif what == "ran":
            if isinstance(data, Exception):
                self.summary.setText(f"Import failed: {data}")
                self.list.setEnabled(True)
                self.mode.setEnabled(True)
                return
            self.imported = data["done"]
            fails = data["failed"]
            self.summary.setText(
                f"Done: {data['done']} model(s) are in {home_short(self.folder)}."
                + (f" Problems: {'; '.join(fails[:3])}" if fails else "")
                + " CLOSE, then pick them under the PHOSPHOR tab. /import undo reverses it.")
            self.list.setEnabled(True)
            threading.Thread(target=self._find, daemon=True).start()
