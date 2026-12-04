# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The welcome screen: where are your models? On the AppImage, also: should Phosphor add
itself to your app menu and a `phosphor` command?

Shown on the first start, and once on the first AppImage start that never asked; /welcome
brings it back. It asks and does nothing by itself: no folder is added, nothing is written
to the menu, until you choose and press CONTINUE. The two AppImage boxes start unticked,
and each says exactly which file it writes."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QRadioButton, QVBoxLayout,
)

from .. import desktop, importer

ENABLED = True  # the tests turn it off: each of their windows is a "first start"
_SHARD = importer._SHARD


def count_models(folder: Path, max_entries: int = 20000, depth: int = 5) -> tuple[int, int]:
    """How many models (and bytes) are in a folder and the folders below it. Bounded, so
    a huge drive or a slow network share can't stall the screen."""
    n = size = seen = 0
    base = len(folder.parts)
    try:
        for root, dirs, files in os.walk(folder):
            if len(Path(root).parts) - base >= depth:
                dirs[:] = []
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                seen += 1
                low = f.lower()
                if not low.endswith(".gguf") or "mmproj" in low:
                    continue
                shard = _SHARD.search(f)
                try:
                    bytes_ = (Path(root) / f).stat().st_size
                except OSError:
                    continue
                size += bytes_
                if not shard or shard.group(1) == "00001":
                    n += 1
            if seen > max_entries:
                break
    except OSError:
        pass
    return n, size


def other_libraries() -> list[str]:
    """Other apps' model libraries on this computer (only whether they exist: nothing is
    read here; /import does that when asked)."""
    out = []
    if any(r.is_dir() for r in importer.lmstudio_roots()):
        out.append("LM Studio")
    if importer.ollama_roots():
        out.append("Ollama/Alpaca")
    return out


def _small(text: str) -> QLabel:
    lbl = QLabel(text, objectName="status")
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.PlainText)
    return lbl


class WelcomeDialog(QDialog):
    def __init__(self, parent, default_folder: Path, app: Path | None,
                 start_in: Path | None = None, view: str | None = None) -> None:
        super().__init__(parent)
        self.default_folder = default_folder
        self.app = app
        self.setWindowTitle("Welcome to Phosphor")
        self.setMinimumWidth(640)
        col = QVBoxLayout(self)

        col.addWidget(QLabel("◉ WHERE ARE YOUR MODELS?", objectName="plate"))
        col.addWidget(_small(
            "Phosphor runs language models stored as .gguf files. Tell it where yours are "
            "and MODEL lists them. Nothing is moved or copied, and folders below it count "
            "too."))
        self.have = QRadioButton("I have models. They're in this folder:")
        self.none = QRadioButton("I don't have any yet. Use "
                                 + desktop.home_short(default_folder))
        self.group = QButtonGroup(self)
        self.group.addButton(self.have)
        self.group.addButton(self.none)
        col.addWidget(self.have)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setPlaceholderText("choose the folder that holds your .gguf files")
        self.path.textChanged.connect(self._path_changed)
        self.choose = QPushButton("▤ CHOOSE…")
        self.choose.clicked.connect(self._choose)
        row.addWidget(self.path, 1)
        row.addWidget(self.choose)
        col.addLayout(row)
        self.found = _small("")
        col.addWidget(self.found)
        col.addWidget(self.none)
        col.addWidget(_small("   /get fetches a small free model once Phosphor is set up."))
        col.addWidget(_small(
            f"Either way, models you download with /get, and .gguf files you drop on "
            f"Phosphor's window, go to {default_folder}."))
        libs = other_libraries()
        if libs:
            col.addWidget(_small(f"{' and '.join(libs)} {'has' if len(libs) == 1 else 'have'}"
                                 " models on this computer too: /import can bring them over "
                                 "later."))

        # Simple or Full: asked on a first start (view = the one to start picked), else not
        self.simple = self.full = None
        if view is not None:
            col.addSpacing(10)
            col.addWidget(QLabel("◉ HOW DO YOU WANT TO START?", objectName="plate"))
            self.simple = QRadioButton("Just chat: a plain chat window, with a mic and "
                                       "pictures")
            self.full = QRadioButton("Full instrument panel: channels, gauges, experts, "
                                     "memory and benchmarks")
            views = QButtonGroup(self)
            views.addButton(self.simple)
            views.addButton(self.full)
            (self.full if view == "full" else self.simple).setChecked(True)
            col.addWidget(self.simple)
            col.addWidget(self.full)
            col.addWidget(_small("   Either way the other is one click away: ⚙ → Open the "
                                 "full panel, or SIMPLE VIEW in the panel. Nothing else "
                                 "changes when you switch."))

        self.menu = self.command = None
        if app is not None:
            st = desktop.status()
            col.addSpacing(10)
            col.addWidget(QLabel("◉ ADD PHOSPHOR TO THIS COMPUTER (OPTIONAL)",
                                 objectName="plate"))
            col.addWidget(_small(
                f"This AppImage runs from {desktop.home_short(app)} and installs nothing by "
                "itself. Tick what you want; /menu remove takes it out again."))
            self.menu = QCheckBox("Add Phosphor to the app menu")
            col.addWidget(self.menu)
            if st.menu_taken:
                self.menu.setEnabled(False)
                col.addWidget(_small("   Already in your menu (install.sh put it there): "
                                     "left as it is."))
            else:
                col.addWidget(_small(
                    f"   Writes {desktop.home_short(desktop.entry_path())} and its icon. "
                    "If you move the AppImage, Phosphor points the entry at its new place "
                    "the next time you start it."))
            self.command = QCheckBox("Add the  phosphor  command for the terminal")
            col.addWidget(self.command)
            if st.command_taken:
                self.command.setEnabled(False)
                col.addWidget(_small(f"   {desktop.home_short(st.command)} is already there "
                                     "(install.sh's launcher, or your own): left as it is."))
            else:
                col.addWidget(_small(
                    f"   A link at {desktop.home_short(desktop.command_path())} to this "
                    "AppImage."))

        bottom = QHBoxLayout()
        self.later = QPushButton("NOT NOW")
        self.later.setToolTip("Nothing is changed. /welcome brings this back.")
        self.later.clicked.connect(self.reject)
        self.go = QPushButton("CONTINUE")
        self.go.setDefault(True)
        self.go.clicked.connect(self.accept)
        bottom.addWidget(self.later)
        bottom.addStretch(1)
        bottom.addWidget(self.go)
        col.addLayout(bottom)
        self.have.toggled.connect(self._update)
        self.none.toggled.connect(self._update)
        if start_in is not None:
            self.path.setText(str(start_in))
            self.have.setChecked(True)
        self._update()

    # ------------------------------------------------------------ choosing
    def _choose(self) -> None:
        start = self.path.text().strip() or str(Path.home())
        got = QFileDialog.getExistingDirectory(self, "The folder with your models", start)
        if got:
            self.path.setText(got)

    def _path_changed(self, text: str) -> None:
        if text.strip():
            self.have.setChecked(True)
        self._update()

    def folder(self) -> Path | None:
        text = self.path.text().strip()
        return Path(os.path.expanduser(text)) if text else None

    def _update(self, *_a) -> None:
        f = self.folder()
        if self.have.isChecked() and f is not None:
            if not f.is_dir():
                self.found.setText("   That isn't a folder on this computer.")
            else:
                n, size = count_models(f)
                self.found.setText(
                    f"   {n} model{'s' if n != 1 else ''} found ({size / 1e9:.1f} GB)." if n
                    else "   No .gguf files in that folder yet. It's added anyway, and "
                         "anything you put there later appears under MODEL.")
        else:
            self.found.setText("")
        self.found.setVisible(bool(self.found.text()))
        ok = self.none.isChecked() or (self.have.isChecked() and f is not None and f.is_dir())
        self.go.setEnabled(ok)

    def choice(self) -> dict:
        """What was chosen: folder (None = the default one), menu and command (bools), and
        view ("simple", "full", or None when it wasn't asked)."""
        view = None
        if self.simple is not None:
            view = "simple" if self.simple.isChecked() else "full"
        return {"view": view,
                "folder": str(self.folder()) if self.have.isChecked() and self.folder()
                else None,
                "menu": bool(self.menu is not None and self.menu.isEnabled()
                             and self.menu.isChecked()),
                "command": bool(self.command is not None and self.command.isEnabled()
                                and self.command.isChecked())}
