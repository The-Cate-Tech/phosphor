"""The MODEL picker: Strata, your saved profiles and everything in LM Studio's library.

Selecting a model explains it: what its name means (size, fine-tune, quantization)
and whether it will fit in this machine's graphics memory.
"""

from __future__ import annotations

import copy
import html
import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import learn, models
from ..models import Profile
from . import theme

SOURCE_TAG = {"builtin": "STRATA", "config": "CONFIG", "saved": "SAVED", "lmstudio": "LM STUDIO"}
FIT_COLOR = {"fits": theme.GREEN, "tight": theme.AMBER, "spills": theme.AMBER,
             "too big": theme.RED, "unknown": theme.DIM}


class ModelPicker(QDialog):
    _found = Signal(object)

    def __init__(self, cfg: dict, active: Profile | None, parent=None, discover=None,
                 state_path=None, hw=None, known: list[Profile] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Phosphor: choose a model")
        self.resize(980, 600)
        self.cfg = cfg
        lm = cfg.get("lmstudio", {})
        self._discover = discover or (lambda: models.discover_lmstudio(
            lm.get("url", models.LMSTUDIO_URL), lm.get("api_key", "")))
        self._state_path = state_path
        self._active = active
        self._hw = hw
        self._found_lm: list[Profile] = list(known or [])
        self.scanned = False
        self._profiles: list[Profile] = []
        self.chosen: Profile | None = None
        self.free_memory = True

        col = QVBoxLayout(self)
        col.addWidget(QLabel("◉ MODELS", objectName="plate"))
        split = QSplitter()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _i: self._use())
        split.addWidget(self.list)
        right = QWidget()
        rcol = QVBoxLayout(right)
        rcol.setContentsMargins(6, 0, 0, 0)
        rcol.addWidget(QLabel("◉ WHAT IT IS", objectName="plate"))
        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        rcol.addWidget(self.details, 1)
        split.addWidget(right)
        split.setSizes([560, 400])
        col.addWidget(split, 1)
        self.status = QLabel("", objectName="status")
        self.status.setWordWrap(True)
        col.addWidget(self.status)

        form = QFormLayout()
        self.style_box = QComboBox()
        self.style_box.addItem("as saved", "")
        for key, style in models.STYLES.items():
            self.style_box.addItem(style["label"], key)
        self.style_box.currentIndexChanged.connect(self._on_style)
        self.temp = QDoubleSpinBox()
        self.temp.setRange(0.0, 2.0)
        self.temp.setSingleStep(0.05)
        self.web = QCheckBox("allow web search for this model")
        self.free = QCheckBox("free GPU memory first", checked=True)
        form.addRow("Personality", self.style_box)
        form.addRow("Temperature", self.temp)
        form.addRow("", self.web)
        form.addRow("", self.free)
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
        self.scanned = True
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

    def found_models(self) -> list[Profile] | None:
        return self._found_lm if self.scanned else None

    def current(self) -> Profile | None:
        row = self.list.currentRow()
        return self._profiles[row] if 0 <= row < len(self._profiles) else None

    def _on_select(self, _row: int) -> None:
        p = self.current()
        self.use_btn.setEnabled(p is not None)
        self.save_btn.setEnabled(p is not None and p.source != "builtin")
        self.drop_btn.setEnabled(p is not None and p.source == "saved")
        if p is None:
            self.details.clear()
            return
        self.style_box.blockSignals(True)
        self.style_box.setCurrentIndex(0)
        self.style_box.blockSignals(False)
        self.temp.setValue(p.temperature)
        self.web.setChecked(p.tools)
        if p.source == "builtin":
            self.free.setText("unload LM Studio's models first (frees GPU memory)")
        elif p.is_lmstudio:
            self.free.setText("stop Strata and unload other models first (frees GPU memory)")
        else:
            self.free.setText("stop Strata first (frees GPU memory)")
        self.details.setHtml(self._explain(p))

    def _explain(self, p: Profile) -> str:
        """The details panel: the name decoded, the fit, what LM Studio says."""
        def row(label: str, text: str, color: str = theme.LABEL) -> str:
            return (f"<tr><td style='color:{theme.DIM};padding-right:8px'>{label}</td>"
                    f"<td style='color:{color}'>{html.escape(text)}</td></tr>")
        if p.source == "builtin":
            body = row("engine", "Strata, started by LAUNCH STRATA") + row(
                "how", "keeps a mixture-of-experts model's experts in system RAM, so a 35B "
                       "model runs on an 8 GB card") + row("memory", "managed by Strata")
            return f"<p style='color:{theme.GREEN}'><b>Strata</b></p><table>{body}</table>"
        d = learn.decode(p.key or p.name, params=p.params, quant=p.quant, arch=p.arch)
        rows = "".join(row(label, value) for label, value in d.lines())
        persona = p.resolved_persona()
        rows += row("persona", persona + (" (no hidden instructions, as in LM Studio)"
                                          if persona == "plain" else ""))
        if p.size_gb:
            rows += row("file", f"{p.size_gb:.1f} GB")
        if p.max_context:
            rows += row("context", f"up to {p.max_context:,} tokens (/explain context)")
        caps = [w for f, w in ((p.vision, "sees images"), (p.tool_use, "trained for tools"),
                               (p.thinks, "thinks before answering")) if f]
        if caps:
            rows += row("can", ", ".join(caps))
        fit_html = ""
        if self._hw is not None and p.size_gb:
            fit = learn.estimate_fit(p.size_gb, self._hw.gpus, self._hw.ram_gb,
                                     params_b=d.size_b, active_b=d.active_b)
            fit_html = (f"<p style='color:{FIT_COLOR[fit.verdict]}'>"
                        f"{html.escape(learn.fit_line(fit))}</p>"
                        f"<p style='color:{theme.DIM}'>A rough estimate: the file size plus "
                        "room for the conversation. Speed is mostly memory bandwidth.</p>")
        warn = ""
        if p.uncensored_looking:
            warn = (f"<p style='color:{theme.DIM}'>The name suggests safety tuning was "
                    "removed (/explain abliterated). It will follow instructions more "
                    "literally; it is not more accurate.</p>")
        return (f"<p style='color:{theme.GREEN}'><b>{html.escape(p.name)}</b></p>"
                f"<table>{rows}</table>{fit_html}{warn}")

    def _on_style(self, idx: int) -> None:
        key = self.style_box.itemData(idx)
        if key:
            self.temp.setValue(models.STYLES[key]["temperature"])

    # ------------------------------------------------------------ result
    def _edited(self) -> Profile | None:
        base = self.current()
        if base is None:
            return None
        p = copy.deepcopy(base)
        key = self.style_box.currentData()
        if key:
            p.with_style(key)
        p.temperature = round(self.temp.value(), 2)
        p.tools = self.web.isChecked()
        return p

    def _use(self) -> None:
        p = self._edited()
        if p is None:
            return
        self.chosen = p
        self.free_memory = self.free.isChecked()
        self.accept()

    def _save(self) -> None:
        p = self._edited()
        if p is None or p.source == "builtin":
            return
        p.api_key = ""  # the key lives in config.toml, not in the saved profile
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
