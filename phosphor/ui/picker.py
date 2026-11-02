"""The MODEL picker: Strata, your saved profiles and everything in LM Studio's library."""

from __future__ import annotations

import copy
import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from .. import models
from ..models import Profile

SOURCE_TAG = {"builtin": "STRATA", "config": "CONFIG", "saved": "SAVED", "lmstudio": "LM STUDIO"}


class ModelPicker(QDialog):
    _found = Signal(object)

    def __init__(self, cfg: dict, active: Profile | None, parent=None,
                 discover=models.discover_lmstudio, state_path=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Phosphor: choose a model")
        self.resize(760, 560)
        self.cfg = cfg
        self._discover = discover
        self._state_path = state_path
        self._active = active
        self._found_lm: list[Profile] = []
        self._profiles: list[Profile] = []
        self.chosen: Profile | None = None
        self.stop_strata = True

        col = QVBoxLayout(self)
        col.addWidget(QLabel("◉ MODELS", objectName="plate"))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _i: self._use())
        col.addWidget(self.list, 1)
        self.status = QLabel("", objectName="status")
        self.status.setWordWrap(True)
        col.addWidget(self.status)

        form = QFormLayout()
        self.style_box = QComboBox()
        self.style_box.addItems(["as saved", "assistant (short, factual)",
                                 "creative (looser, plain-spoken)"])
        self.style_box.currentIndexChanged.connect(self._on_style)
        self.temp = QDoubleSpinBox()
        self.temp.setRange(0.0, 2.0)
        self.temp.setSingleStep(0.05)
        self.web = QCheckBox("allow web search for this model")
        self.stop = QCheckBox("stop Strata first (frees its GPU memory)", checked=True)
        form.addRow("Personality", self.style_box)
        form.addRow("Temperature", self.temp)
        form.addRow("", self.web)
        form.addRow("", self.stop)
        col.addLayout(form)

        row = QHBoxLayout()
        self.refresh_btn = QPushButton("⟳ RESCAN LM STUDIO")
        self.refresh_btn.clicked.connect(self.rescan)
        self.save_btn = QPushButton("★ SAVE PROFILE")
        self.save_btn.setToolTip("Keep these settings under this model's name.")
        self.save_btn.clicked.connect(self._save)
        self.drop_btn = QPushButton("✕ REMOVE SAVED")
        self.drop_btn.setObjectName("danger")
        self.drop_btn.clicked.connect(self._drop)
        self.use_btn = QPushButton("▶ USE THIS MODEL")
        self.use_btn.clicked.connect(self._use)
        cancel = QPushButton("CANCEL")
        cancel.clicked.connect(self.reject)
        for b in (self.refresh_btn, self.save_btn, self.drop_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.use_btn)
        col.addLayout(row)

        self._found.connect(self._on_found)
        self._rebuild()
        self.rescan()

    # ------------------------------------------------------------ list
    def _rebuild(self) -> None:
        state = models.load_state(self._state_path)
        self._profiles = models.all_profiles(self.cfg, self._found_lm, state)
        self.list.blockSignals(True)
        self.list.clear()
        pick = 0
        for i, p in enumerate(self._profiles):
            size = f"  {p.size_gb:.1f} GB" if p.size_gb else ""
            star = "★ " if p.source == "lmstudio" and p.uncensored_looking else "  "
            here = "● " if self._active and p.name == self._active.name else "  "
            item = QListWidgetItem(f"{here}{star}[{SOURCE_TAG.get(p.source, p.source)}] "
                                   f"{p.name}{size}")
            if p.note:
                item.setToolTip(p.note)
            self.list.addItem(item)
            if self._active and p.name == self._active.name:
                pick = i
        self.list.blockSignals(False)
        self.list.setCurrentRow(pick)
        self._on_select(pick)

    def rescan(self) -> None:
        self.refresh_btn.setEnabled(False)
        self.status.setText("Looking through LM Studio's library...")

        def run():
            try:
                found = self._discover()
            except Exception:  # discovery must never take the picker down
                found = []
            self._found.emit(found)
        threading.Thread(target=run, daemon=True).start()

    def _on_found(self, found) -> None:
        self._found_lm = list(found)
        self.refresh_btn.setEnabled(True)
        n = len(self._found_lm)
        self.status.setText(
            f"{n} LM Studio model{'s' if n != 1 else ''} found. ★ marks names that look "
            "uncensored (a guess from the file name)." if n else
            "No LM Studio models found. Download one in LM Studio, then rescan.")
        keep = self.current().name if self.current() else None
        self._rebuild()
        if keep:
            for i, p in enumerate(self._profiles):
                if p.name == keep:
                    self.list.setCurrentRow(i)

    def current(self) -> Profile | None:
        row = self.list.currentRow()
        return self._profiles[row] if 0 <= row < len(self._profiles) else None

    def _on_select(self, _row: int) -> None:
        p = self.current()
        self.use_btn.setEnabled(p is not None)
        self.save_btn.setEnabled(p is not None and p.source != "builtin")
        self.drop_btn.setEnabled(p is not None and p.source == "saved")
        if p is None:
            return
        self.style_box.blockSignals(True)
        self.style_box.setCurrentIndex(0)
        self.style_box.blockSignals(False)
        self.temp.setValue(p.temperature)
        self.web.setChecked(p.tools)
        self.web.setEnabled(True)
        self.stop.setVisible(p.source != "builtin")

    def _on_style(self, idx: int) -> None:
        if idx <= 0:
            return
        style = ("assistant", "creative")[idx - 1]
        self.temp.setValue(models.STYLES[style]["temperature"])

    # ------------------------------------------------------------ result
    def _edited(self) -> Profile | None:
        base = self.current()
        if base is None:
            return None
        p = copy.deepcopy(base)
        idx = self.style_box.currentIndex()
        if idx > 0:
            p.with_style(("assistant", "creative")[idx - 1])
        p.temperature = round(self.temp.value(), 2)
        p.tools = self.web.isChecked()
        return p

    def _use(self) -> None:
        p = self._edited()
        if p is None:
            return
        self.chosen = p
        self.stop_strata = self.stop.isChecked() and p.source != "builtin"
        self.accept()

    def _save(self) -> None:
        p = self._edited()
        if p is None or p.source == "builtin":
            return
        models.save_profile(p, self._state_path)
        self.status.setText(f"Saved {p.name}.")
        self._rebuild()

    def _drop(self) -> None:
        p = self.current()
        if p is None or p.source != "saved":
            return
        models.forget_profile(p.name, self._state_path)
        self.status.setText(f"Removed the saved profile for {p.name}.")
        self._rebuild()
