# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The MODEL picker: your models folder first (Phosphor's own engine), then, under their
own tabs, LM Studio's library, Strata and your saved profiles.

An empty folder shows a guide instead of an empty list: get a starter model, import
the ones LM Studio or Alpaca already have, or drop a .gguf into the folder.

Selecting a model explains it: what its name means (size, fine-tune, quantization)
and whether it will fit in this machine's graphics memory. Models from your own
folder also get the engine settings Phosphor controls: which graphics card, how much
context, and whether a mixture of experts keeps its experts in system RAM.
"""

from __future__ import annotations

import copy
import os
import html
import shutil
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QSplitter,
    QStackedWidget, QTabBar, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import compat, getmodel, learn, llamacpp, models
from ..models import Profile
from . import theme

SOURCE_TAG = {"builtin": "STRATA", "config": "CONFIG", "saved": "SAVED", "lmstudio": "LM STUDIO",
              "folder": "FOLDER", "remote": "REMOTE"}
TABS = ("phosphor", "lmstudio", "strata", "remote", "other", "all")


def strata_installed() -> bool:
    return bool(shutil.which("strata") or (Path.home() / ".local" / "bin" / "strata").exists())


def home_short(path) -> str:
    text = str(path)
    home = str(Path.home())
    return "~" + text[len(home):] if text.startswith(home) else text


def guide_html(folder, hw=None) -> str:
    """What to do when the models folder is empty, step by step."""
    vram = max((g.vram_mb for g in (hw.gpus if hw else []) if not g.integrated), default=0)
    best = getmodel.pick_for(hw.ram_gb if hw else 8, vram / 1024)
    size = (f"a file a bit smaller than your graphics memory ({vram / 1024:.0f} GB here)"
            if vram else "a small one (1 to 4 GB) to start")
    g, d, a = theme.GREEN, theme.DIM, theme.AMBER
    return f"""
<p style='color:{g}; font-size:14px'><b>YOUR MODELS FOLDER IS EMPTY</b></p>
<p style='color:{theme.LABEL}'>Phosphor runs models itself, with nothing else to install.
A model is one file ending in <b>.gguf</b>. Three ways to get one:</p>
<table cellspacing='6'>
<tr><td style='color:{a}'><b>1</b></td><td style='color:{g}'><b>⇩ GET STARTER</b></td>
<td style='color:{theme.LABEL}'>a small, free model picked for this machine:
{html.escape(best.title)}, {best.size_mb / 1024:.1f} GB</td></tr>
<tr><td style='color:{a}'><b>2</b></td><td style='color:{g}'><b>⇄ IMPORT</b></td>
<td style='color:{theme.LABEL}'>bring over the models LM Studio or Alpaca already have</td></tr>
<tr><td style='color:{a}'><b>3</b></td><td style='color:{g}'><b>▤ OPEN FOLDER</b></td>
<td style='color:{theme.LABEL}'>drop any .gguf you downloaded into<br>
<span style='color:{g}'>{html.escape(home_short(folder))}</span> (or onto Phosphor's
window): it shows up here by itself</td></tr>
</table>
<p style='color:{d}'>Where to find more: huggingface.co, search for a model's name plus
"GGUF". Which file? Pick {size}; the name decoder on the right and /fit say whether it
fits. Models are files you run: take them from publishers you trust.</p>"""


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
        self._discover = discover or (lambda: models.discover_all(cfg))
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
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.currentChanged.connect(self._on_tab)
        col.addWidget(self.tabs)
        self._tab = str(models.load_state(state_path).get("picker_tab") or "phosphor")
        if self._tab not in TABS:
            self._tab = "phosphor"
        self.hint = QLabel("", objectName="status")
        self.hint.setWordWrap(True)
        col.addWidget(self.hint)
        # type to narrow the list: every word must appear in the name, its folder or its
        # architecture ("qwen q4", "heretic 8b", "gemma vision")
        self.search = QLineEdit()
        self.search.setPlaceholderText("⌕ Search: type part of a name; more words narrow it "
                                       "(Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._rebuild(keep_tabs=True))
        self.search.returnPressed.connect(self._search_enter)
        col.addWidget(self.search)
        split = QSplitter()
        self.stack = QStackedWidget()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _i: self._use())
        self.list.installEventFilter(self)  # letters typed on the list go to the search box
        self.stack.addWidget(self.list)
        guide = QWidget()
        gcol = QVBoxLayout(guide)
        gcol.setContentsMargins(0, 0, 0, 0)
        self.guide = QTextBrowser()
        self.guide.setOpenLinks(False)
        gcol.addWidget(self.guide, 1)
        grow = QHBoxLayout()
        self.g_pick = QPushButton("✦ PICK FOR ME")
        self.g_pick.setToolTip("Say what you want to do; get three open models that suit "
                               "this computer, and download one with a click.")
        self.g_pick.clicked.connect(self._pick)
        grow.addWidget(self.g_pick)
        self.g_get = QPushButton("⇩ GET STARTER")
        self.g_get.clicked.connect(self._get_starter)
        self.g_import = QPushButton("⇄ IMPORT")
        self.g_import.clicked.connect(self._import)
        self.g_open = QPushButton("▤ OPEN FOLDER")
        self.g_open.clicked.connect(self._open_folder)
        for b in (self.g_get, self.g_import, self.g_open):
            grow.addWidget(b)
        grow.addStretch(1)
        gcol.addLayout(grow)
        self.stack.addWidget(guide)
        split.addWidget(self.stack)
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
        # Phosphor's own engine (folder models): where and how it runs
        self.device_box = QComboBox()
        self.device_box.setToolTip("Which graphics card llama-server uses for this model.")
        self.device_box.addItem("auto: the fastest card, others only if it doesn't fit", "auto")
        for g in (hw.gpus if hw is not None else []):
            label = f"GPU {g.index}: {g.short} ({g.mem_text}" + (
                f", PCIe {g.pcie}" if g.pcie else "") + (", integrated" if g.integrated else "") + ")"
            self.device_box.addItem(label, f"gpu:{g.index}")
        if hw is not None and len([g for g in hw.gpus if not g.integrated]) > 1:
            self.device_box.addItem("all cards, split by layers, the fastest first", "gpu:all")
        self.device_box.addItem("CPU only (no graphics card)", "cpu")
        self.ctx = QSpinBox()
        self.ctx.setRange(0, 1_048_576)
        self.ctx.setSingleStep(4096)
        self.ctx.setSpecialValueText("model default (trimmed to fit)")
        self.ctx.setToolTip("How many tokens of conversation the model keeps in view. "
                            "More needs more memory. /explain context")
        self.moe = QSpinBox()
        self.moe.setRange(-1, 512)
        self.moe.setSpecialValueText("all experts in system RAM")
        self.moe.setToolTip("For a mixture of experts too big for the card: keep the first N "
                            "layers' experts in system RAM (0 = none, the lowest value = all, "
                            "like Strata). CH4 shows where they end up.")
        form.addRow("Personality", self.style_box)
        form.addRow("Temperature", self.temp)
        form.addRow("Run on", self.device_box)
        form.addRow("Context", self.ctx)
        form.addRow("Experts in RAM", self.moe)
        form.addRow("", self.web)
        form.addRow("", self.free)
        self._engine_rows = (self.device_box, self.ctx, self.moe)
        col.addLayout(form)

        row = QHBoxLayout()
        self.pick_btn = QPushButton("✦ PICK FOR ME")
        self.pick_btn.setToolTip("Say what you want to do; get three open models that suit "
                                 "this computer, and download one with a click.")
        self.pick_btn.clicked.connect(self._pick)
        self.refresh_btn = QPushButton("⟳ RESCAN")
        self.refresh_btn.setToolTip("Look through your models folders and LM Studio again.")
        self.refresh_btn.clicked.connect(self.rescan)
        self.add_folder_btn = QPushButton("+ ADD FOLDER")
        self.add_folder_btn.setToolTip("Another folder with .gguf files: Downloads, a big drive...")
        self.add_folder_btn.clicked.connect(self._add_folder)
        self.open_folder_btn = QPushButton("▤ OPEN FOLDER")
        self.open_folder_btn.setToolTip("Open your models folder: drop downloaded .gguf files in.")
        self.open_folder_btn.clicked.connect(self._open_folder)
        self.import_btn = QPushButton("⇄ IMPORT")
        self.import_btn.setToolTip("Bring models from LM Studio or Alpaca into your folder.")
        self.import_btn.clicked.connect(self._import)
        self.engine_btn = QPushButton("⚙ ENGINE")
        self.engine_btn.setToolTip("Phosphor's llama.cpp: which build runs your folder, the "
                                   "archive of every build (with source), update or go back.")
        self.engine_btn.clicked.connect(self._engine)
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
        for b in (self.pick_btn, self.refresh_btn, self.add_folder_btn, self.open_folder_btn,
                  self.import_btn,
                  self.engine_btn, self.save_btn, self.drop_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.use_btn)
        col.addLayout(row)

        self._found.connect(self._on_found)
        self._rebuild()
        self.rescan()

    # ------------------------------------------------------------ list
    def _tab_keys(self, every: list) -> list[str]:
        """The tabs worth showing: Phosphor always, the others when installed or used."""
        want = models.sources(self.cfg, self._state_path)
        count = {k: sum(models.engine_of(p) == k for p in every) for k in TABS}
        keys = ["phosphor"]
        if "lmstudio" in want and (count["lmstudio"] or models.lms_bin()):
            keys.append("lmstudio")
        if "strata" in want and strata_installed():
            keys.append("strata")
        if count["remote"]:
            keys.append("remote")
        if count["other"]:
            keys.append("other")
        if len(keys) > 1:
            keys.append("all")
        return keys

    def _set_tabs(self, every: list) -> None:
        keys = self._tab_keys(every)
        if self._tab not in keys:
            self._tab = "phosphor"
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for k in keys:
            n = len(every) if k == "all" else sum(models.engine_of(p) == k for p in every)
            label = "ALL" if k == "all" else models.ENGINE_LABEL[k]
            i = self.tabs.addTab(f"{label} · {n}" if k != "strata" else label)
            self.tabs.setTabData(i, k)
        self.tabs.setCurrentIndex(keys.index(self._tab))
        self.tabs.blockSignals(False)

    def _on_tab(self, idx: int) -> None:
        key = self.tabs.tabData(idx)
        if not key:
            return
        self._tab = key
        state = models.load_state(self._state_path)
        state["picker_tab"] = key
        try:
            models.save_state(state, self._state_path)
        except OSError:
            pass
        self._rebuild(keep_tabs=True)

    def _rebuild(self, keep_tabs: bool = False) -> None:
        state = models.load_state(self._state_path)
        every = models.all_profiles(self.cfg, self._found_lm, state)
        if not keep_tabs:
            self._set_tabs(every)
        tab = self._tab
        self._profiles = every if tab == "all" else [p for p in every
                                                     if models.engine_of(p) == tab]
        shown_of = len(self._profiles)
        words = self.search.text().lower().split() if hasattr(self, "search") else []
        if words:
            self._profiles = [p for p in self._profiles if all(w in _haystack(p) for w in words)]
        folder = self._folders()[0] if self._folders() else llamacpp.DEFAULT_FOLDER
        if tab == "phosphor":
            self.hint.setText(f"Phosphor's own llama.cpp runs these (picture and video models "
                              "open in CH6 with stable-diffusion.cpp). Your models folder: "
                              f"{home_short(folder)}. Drop .gguf files in (or onto the window): "
                              "they show up by themselves. Or IMPORT from LM Studio or Alpaca.")
        elif tab == "lmstudio":
            self.hint.setText("LM Studio runs these (its server must be on). IMPORT moves "
                              "them into your Phosphor folder so Phosphor runs them itself.")
        elif tab == "strata":
            self.hint.setText("Strata is a separate engine with one model of its own, so this "
                              "tab only ever lists Strata. Pick it to start it (CH1 shows it); "
                              "⏏ UNLOAD stops it. Your .gguf files are under LLAMA.CPP.")
        else:
            self.hint.setText("")
        if words:
            self.hint.setText(f"{len(self._profiles)} of {shown_of} match "
                              f"“{self.search.text().strip()}”. Esc clears the search.")
        empty = tab == "phosphor" and not self._profiles and not words
        self.stack.setCurrentIndex(1 if empty else 0)
        if empty:
            self.guide.setHtml(guide_html(folder, self._hw))
        self.list.blockSignals(True)
        self.list.clear()
        pick = 0
        exe = llamacpp.server_binary(self.cfg)
        for i, p in enumerate(self._profiles):
            verdict = compat.check_profile(p, exe)
            size = f"  {p.size_gb:.1f} GB" if p.size_gb else ""
            star = "★ " if p.source in ("lmstudio", "folder") and p.uncensored_looking else "  "
            here = "● " if self._active and p.name == self._active.name else "  "
            tag = f"[{SOURCE_TAG.get(p.source, p.source)}] " if tab in ("all", "other") \
                or p.source == "saved" else ""
            picture = verdict is not None and verdict.kind == "picture"
            mark = (f"   ▣ {verdict.short}" if picture else f"   ✗ {verdict.short}" if verdict
                    else "")
            if _looped(p):
                mark = "   ↻ looped" + mark
            item = QListWidgetItem(f"{here}{star}{tag}{p.name}{size}{mark}")
            if picture:
                item.setToolTip(verdict.why)
            elif verdict:
                item.setForeground(QColor(theme.DIM))
                item.setToolTip(verdict.why)
            elif p.note:
                item.setToolTip(p.note)
            self.list.addItem(item)
            if self._active and p.name == self._active.name:
                pick = i
        self.list.blockSignals(False)
        self.list.setCurrentRow(pick)
        self._on_select(pick)

    def rescan(self) -> None:
        self.refresh_btn.setEnabled(False)
        self.status.setText("Looking through your models folders and LM Studio's library...")

        def run():
            try:
                found = self._discover()
            except Exception:  # discovery must never take the picker down
                found = []
            self._found.emit(found)
        threading.Thread(target=run, daemon=True).start()

    def _on_found(self, found) -> None:
        if isinstance(found, tuple):  # a message from a background job
            what, text = found
            if what == "progress":
                self.status.setText(text)
            elif what == "rescan":
                self.rescan()
            elif what == "starter_done":
                self.g_get.setEnabled(True)
            return
        self._found_lm = list(found)
        self.scanned = True
        self.refresh_btn.setEnabled(True)
        mine = sum(p.is_folder for p in self._found_lm)
        lms = len(self._found_lm) - mine
        folder = self._folders()[0] if self._folders() else llamacpp.DEFAULT_FOLDER
        if mine:
            self.status.setText(
                f"{mine} in your folder" + (f", {lms} in LM Studio" if lms else "")
                + ". ★ marks names that look uncensored (a guess from the file name). "
                "Double-click to use one.")
        else:
            self.status.setText(
                f"Your folder {home_short(folder)} has no models yet: GET STARTER, IMPORT, "
                "or drop a .gguf in: it shows up by itself.")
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
        for w in (self.style_box, self.temp, self.web, self.free):
            w.setEnabled(p is not None)
        self.use_btn.setEnabled(p is not None)
        self.save_btn.setEnabled(p is not None and p.source != "builtin")
        self.drop_btn.setEnabled(p is not None and p.source == "saved")
        if p is None:
            for w in self._engine_rows:
                w.setEnabled(False)
            self.details.clear()
            return
        self.style_box.blockSignals(True)
        self.style_box.setCurrentIndex(0)
        self.style_box.blockSignals(False)
        self.temp.setValue(p.temperature)
        self.web.setChecked(p.tools)
        for w in self._engine_rows:
            w.setEnabled(p.is_folder)
        if p.is_folder:
            i = self.device_box.findData(p.device or "auto")
            self.device_box.setCurrentIndex(i if i >= 0 else 0)
            self.ctx.setValue(int(p.want_context or 0))
            self.moe.setValue(int(p.cpu_moe or 0))
        else:
            self.device_box.setCurrentIndex(0)
            self.ctx.setValue(0)
            self.moe.setValue(0)
        if p.source == "builtin":
            self.free.setText("stop Phosphor's engine and unload LM Studio's models first "
                              "(frees GPU memory)")
        elif p.is_folder:
            self.free.setText("stop Strata and unload LM Studio's models first (frees GPU memory)")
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
            body = row("engine", "Strata: picking it here starts it") + row(
                "how", "keeps a mixture-of-experts model's experts in system RAM, so a 35B "
                       "model runs on an 8 GB card") + row("memory", "managed by Strata")
            return f"<p style='color:{theme.GREEN}'><b>Strata</b></p><table>{body}</table>"
        d = learn.decode(p.key or p.name, params=p.params, quant=p.quant, arch=p.arch)
        rows = "".join(row(label, value) for label, value in d.lines())
        persona = p.resolved_persona()
        rows += row("persona", persona + (" (no hidden instructions, as in LM Studio)"
                                          if persona == "plain" else ""))
        failed_html = ""
        if p.is_folder:
            exe = llamacpp.server_binary(self.cfg)
            verdict = compat.check_profile(p, exe)
            if verdict is not None and verdict.kind == "picture":
                failed_html = (f"<p style='color:{theme.GREEN}'>▣ "
                               f"{html.escape(verdict.short.capitalize())}</p>"
                               f"<p style='color:{theme.DIM}'>{html.escape(verdict.why)}</p>")
            elif verdict:
                failed_html = (
                    f"<p style='color:{theme.RED}'>✗ {html.escape(verdict.short.capitalize())}"
                    "</p>"
                    f"<p style='color:{theme.DIM}'>{html.escape(verdict.why)}</p>"
                    + ("" if verdict.blocks else
                       f"<p style='color:{theme.DIM}'>You can still double-click to try "
                       "it.</p>"))
            rows += row("engine", f"Phosphor's llama-server ({llamacpp.backend_of(exe)} build)"
                        if exe else ("llama-server is not installed: /setup fetches it" if os.environ.get("PHOSPHOR_APPIMAGE") else "llama-server is not installed: run install.sh again"),
                        theme.LABEL if exe else theme.RED)
            rows += row("makes", makes(p))
            if _looped(p):
                rows += row("design", "looped: it runs its layers "
                            + (f"{p.loops} times" if p.loops else "several times")
                            + " for every token, so it reasons more than its size suggests, "
                            "and is slower per token than a plain model of the same size. "
                            "It needs a llama.cpp that knows looped models (/llama update).")
            rows += row("file", home_short(p.path))
            if p.note:
                rows += row("inside", p.note)
        if p.is_folder:
            kind, sentence = learn.license_text(p.license)
            rows += row("licence", sentence, {"open": theme.GREEN, "terms": theme.LABEL,
                                              "unknown": theme.DIM}[kind])
        if p.size_gb:
            rows += row("size", f"{p.size_gb:.1f} GB")
        if p.max_context:
            rows += row("context", f"up to {p.max_context:,} tokens (/explain context)")
        caps = [w for f, w in ((p.vision, "sees images"), (p.tool_use, "trained for tools"),
                               (p.thinks, "thinks before answering")) if f]
        if caps:
            rows += row("can", ", ".join(caps))
        fit_html = ""
        if self._hw is not None and p.size_gb and not p.not_chat:
            from .. import models as _models
            fit = _models.fit_of(p, self._hw, self.cfg)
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
                f"{failed_html}<table>{rows}</table>{fit_html}{warn}")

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
        if p.is_folder:
            p.device = self.device_box.currentData() or "auto"
            p.want_context = int(self.ctx.value())
            p.cpu_moe = int(self.moe.value())
        return p

    def _search_enter(self) -> None:
        """Enter in the search box: with one match, use it; else go to the list."""
        if self.list.count() == 1:
            self.list.setCurrentRow(0)
            self._use()
        elif self.list.count():
            self.list.setFocus()
            if self.list.currentRow() < 0:
                self.list.setCurrentRow(0)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802  (Qt's name)
        from PySide6.QtCore import QEvent, Qt
        if obj is self.list and event.type() == QEvent.KeyPress:
            text = event.text()
            if (text and text.isprintable() and not text.isspace()
                    and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
                self.search.setFocus()
                self.search.setText(self.search.text() + text)
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802  (Qt's name)
        from PySide6.QtCore import Qt
        key, text = event.key(), event.text()
        if key == Qt.Key_F and event.modifiers() & Qt.ControlModifier:
            self.search.setFocus()
            self.search.selectAll()
            return
        if key == Qt.Key_Escape and self.search.text():
            self.search.clear()
            return
        # typing a letter anywhere in the window starts a search
        if (text and text.isprintable() and not text.isspace() and not self.search.hasFocus()
                and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            from PySide6.QtWidgets import QAbstractSpinBox, QLineEdit as _LE, QComboBox as _CB
            focus = self.focusWidget()
            if not isinstance(focus, (_LE, QAbstractSpinBox, _CB)):
                self.search.setFocus()
                self.search.setText(self.search.text() + text)
                return
        super().keyPressEvent(event)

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

    def _folders(self) -> list:
        try:
            return models.model_folders(self.cfg, self._state_path)
        except Exception:
            return [llamacpp.DEFAULT_FOLDER]

    def _add_folder(self) -> None:
        start = str(self._folders()[0]) if self._folders() else ""
        folder = QFileDialog.getExistingDirectory(self, "A folder with .gguf models", start)
        if folder:
            models.add_folder(folder, self._state_path)
            self.status.setText(f"Added {folder}. Rescanning...")
            self.rescan()

    def _open_folder(self) -> None:
        folder = self._folders()[0] if self._folders() else llamacpp.DEFAULT_FOLDER
        if folder == llamacpp.DEFAULT_FOLDER:
            llamacpp.ensure_default_folder()
        folder.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", str(folder)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        self.status.setText(f"Your models folder is {folder}. Drop .gguf files in: Phosphor "
                            "picks them up by itself once they have finished copying.")

    def _engine(self) -> None:
        win = self.parent()
        if win is not None and hasattr(win, "open_engine_settings"):
            win.open_engine_settings(over=self)  # on top of this modal picker, or it freezes
            self._rebuild()  # another build may run more (or fewer) of these models
        else:
            self.status.setText("Type /llama on CH2 for Phosphor's llama.cpp builds.")

    def _pick(self) -> None:
        win = self.parent()
        if win is None or not hasattr(win, "open_pick"):
            return
        self.reject()
        QTimer.singleShot(0, win.open_pick)

    def _get_starter(self) -> None:
        hw = self._hw
        vram = max((g.vram_mb for g in (hw.gpus if hw else []) if not g.integrated), default=0)
        s = getmodel.pick_for(hw.ram_gb if hw else 8, vram / 1024)
        folder = self._folders()[0] if self._folders() else llamacpp.DEFAULT_FOLDER
        ok = QMessageBox.question(
            self, "Download a starter model",
            f"{getmodel.describe(s)}\n\nDownload it from {s.page} into "
            f"{home_short(folder)}? Nothing else is sent.")
        if ok != QMessageBox.Yes:
            return
        if folder == llamacpp.DEFAULT_FOLDER:
            llamacpp.ensure_default_folder()
        self.g_get.setEnabled(False)
        self.status.setText(f"Downloading {s.title}...")

        def progress(done, total):
            pct = f" {100 * done / total:.0f}%" if total else ""
            self._found.emit(("progress", f"Downloading {s.title}: {done / 1e6:,.0f} MB{pct}"))

        def run():
            try:
                path = getmodel.download(s, folder, progress)
                self._found.emit(("progress", f"Saved {path.name}. Scanning..."))
                self._found.emit(("rescan", None))
            except OSError as exc:
                self._found.emit(("progress", f"Download failed: {exc}. GET STARTER resumes it."))
            self._found.emit(("starter_done", None))
        threading.Thread(target=run, daemon=True).start()

    def _import(self) -> None:
        from .importdlg import ImportDialog
        folder = self._folders()[0] if self._folders() else llamacpp.DEFAULT_FOLDER
        dlg = ImportDialog(folder, self)
        dlg.exec()
        if dlg.imported:
            self.status.setText(f"Imported {dlg.imported} model(s). Scanning...")
            self.rescan()

    def _drop(self) -> None:
        p = self.current()
        if p is None or p.source != "saved":
            return
        models.forget_profile(p.name, self._state_path)
        self.status.setText(f"Removed the saved profile for {p.name}.")
        self._rebuild()


def _looped(p) -> bool:
    return bool(getattr(p, "loops", 0) or "loop" in (p.arch or "").lower())


def makes(p) -> str:
    """What goes in and what comes out: 'text → text', 'text → image', 'text → video with
    sound'... so the list says which model is for what."""
    from .. import pictures
    if p.not_chat:
        if "projector" in p.not_chat:
            return "image → text, with the chat model it belongs to (not on its own)"
        if "adapter" in p.not_chat:
            return "changes another model (a LoRA adapter)"
        return pictures.what_kind(p.arch, p.path, getattr(p, "family_hint", ""))
    return "text → text" + (", and reads pictures (image → text)" if p.vision else "")


def _haystack(p) -> str:
    """What the search box looks in: the name, the file, the architecture, what it is."""
    bits = [p.name, getattr(p, "path", "") or "", getattr(p, "arch", "") or "",
            getattr(p, "quant", "") or "", getattr(p, "params", "") or ""]
    if getattr(p, "vision", False):
        bits.append("vision sees pictures")
    if getattr(p, "not_chat", ""):
        bits.append("picture video image")
    return " ".join(bits).lower()

