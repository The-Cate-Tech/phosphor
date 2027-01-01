# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Main window: the CRT on the left, the comms panel on the right."""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import threading
import time
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QMetaObject, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSplitter,
    QStackedWidget, QTextBrowser, QToolButton,
    QVBoxLayout, QWidget,
)

from .. import howinstalled
from .. import statefile
from .. import __version__, brand, firstrun, gguf_info, hardware, learn, llamacpp, models, placement, \
    testlog
from .. import bench as benchmark
from .. import journal
from ..config import DATA_DIR, strata_command
from ..engine import Callbacks, VoiceEngine
from ..llm import StrataClient
from . import theme
from .commands import Commands, llamacpp_home, transcript_dir, transcript_markdown
from .fitbutton import FitButton
from .gauges import HardwarePanel, HardwareSampler
from . import screens
from .picker import ModelPicker
from .scope import Lamps, Oscilloscope, VoiceWave
from .terminal import CRTTerminal

EFFORTS = ["none", "low", "medium", "high"]


class Bridge(QObject):
    """Moves engine callbacks (from worker threads) onto the GUI thread."""

    state = Signal(str)
    level = Signal(float, float)
    frame = Signal(object)
    user_text = Signal(str)
    thought = Signal(str)
    answer = Signal(str)
    turn_done = Signal(object)
    error = Signal(str)
    info = Signal(str)
    server = Signal(object)
    tool_call = Signal(str, object)
    tool_result = Signal(str, str)
    speech_frame = Signal(object)
    model_ready = Signal(object, object)  # profile, model id (None = could not start)
    models_found = Signal(object)  # LM Studio's library, scanned in the background
    doc_ready = Signal(object, str)  # a file read for /read, or the error
    bench_done = Signal(object)
    strata_stopped = Signal()
    mic_stopped = Signal()
    engine_line = Signal(str)  # a line of llama-server's log, for CH1
    picture = Signal(object)  # images.Picture from the image tool or /image
    call = Signal(object)  # run this callable on the GUI thread


def _system_info(cfg: dict, hw: hardware.Hardware, profile=None, strata: bool = True) -> dict:
    isa = "AVX-512" if hw.avx512 else ("AVX2" if hw.avx2 else "no AVX2!")
    gpu = " + ".join(f"{g.short} {g.mem_text.replace(' ', '')}" for g in hw.gpus) or "no GPU found"
    info = {"author": brand.AUTHOR,
            "links": "".join(" · " + x for x in brand.links()),
            "version": __version__, "ram": f"{hw.ram_gb * 1024:.0f} MB",
            "cpu": f"{hw.cpu_short} {hw.physical_cores}c/{hw.threads}t {isa}", "gpu": gpu,
            "stt": f"{cfg['stt']['model']} ({cfg['stt']['device']})",
            "tts": cfg["tts"]["backend"], "url": cfg["strata"]["url"],
            "tools": "web, wikipedia, vatican" if cfg["tools"]["enabled"] else "off"}
    if profile is None and strata:
        from .. import models as _m
        profile = _m.builtin_profile(cfg)
    info.update(boot_engine_lines(cfg, profile))
    return info


def boot_engine_lines(cfg: dict, profile) -> dict:
    """The boot screen's engine, model and what to do next, for whatever runs the model."""
    B, R = "\x1b[1m", "\x1b[0m"
    exe = llamacpp.server_binary(cfg)
    own = f"phosphor / llama.cpp ({llamacpp.backend_of(exe)} build)" if exe else \
        "phosphor / llama.cpp (not installed: run install.sh)"
    if profile is None:
        return {"engine": own, "model": "none yet",
                "hint1": f"No model yet. On CH2 type {B}/start{R}: it gets you one in a "
                         "few minutes,",
                "hint2": f"or press {B}[MODEL]{R}: GET STARTER, IMPORT, or drop a .gguf "
                         "into ~/Phosphor/models."}
    name = profile.name if len(profile.name) <= 44 else "…" + profile.name[-43:]
    if profile.is_folder:
        auto = bool(cfg.get("llamacpp", {}).get("autostart", True))
        return {"engine": own, "model": name,
                "hint1": "Loading it now (CH1 shows the engine's log)." if auto else
                         f"Press {B}[MODEL]{R} and pick it to load it.",
                "hint2": f"Then type on CH2, or hold {B}[F9]{R} and talk."}
    if profile.source == "builtin" or profile.kind == "strata":
        return {"engine": f"strata @ {cfg['strata']['url']}", "model": "Strata's own",
                "hint1": f"Press {B}[MODEL]{R} and pick Strata to start it,",
                "hint2": f"or {B}[SHELL]{R} for a command line."}
    who = "LM Studio" if profile.is_lmstudio else "server"
    return {"engine": f"{who} @ {profile.url}", "model": name,
            "hint1": f"Press {B}[MODEL]{R} and pick it to load it in {who},",
            "hint2": f"or {B}[MODEL] → ⇄ IMPORT{R} it so Phosphor runs it by itself."}


WHATS_NEW = """## NEW IN PHOSPHOR 0.12: THE FIRST PUBLIC RELEASE
  ⏏ UNLOAD      beside MODEL: frees the model's memory; ↻ RELOAD brings it
                back. /unload, /reload. (0.12.1)
  ENGINE        an update unloads the model first and loads it again after;
                old builds are kept in ~/Phosphor/engines/builds, never
                deleted. /llama lists them (0.12.1)
  LICENCE       Phosphor is free software: GPL-3.0-or-later. Every part it
                ships or fetches was checked: /licence, docs/LICENSING.md
  KOKORO        a far more natural voice (Apache-2.0), still on the
                processor. /voice switches, /voice list has 28, /voice test
                times it. Piper and espeak-ng stay as lighter choices
  SIMPLE VIEW   ▭ SIMPLE VIEW under SYSTEM: a plain chat window with a mic,
                pictures and settings; "Open full panel" comes back. The model
                and the conversation stay as they are (0.16)
  /search       web searches on a SearXNG of your own, on this computer: no
                limits, no account (docs/WEB-TOOLS.md: one Podman command) (0.16)
  CH6 PICTURES  Alt+6 or ▣ PICTURES / VIDEO: draw with Z-Image, Qwen Image
                or Wan from your folder (stable-diffusion.cpp, asked first) (0.14)
  GPU BUTTONS   one per card under MODEL: click to switch a card off or on
                (0.14)
  CH5 VRAM      Alt+5 or /vram: every MB of graphics memory, who holds it,
                and inside the engine the model, the context and buffers.
                PICK FOR ME now leaves out what other programs hold
  VOICES        the old default voice (Lessac) was trained on recordings
                licensed for research only. New installs use Kokoro; if you
                still hear Lessac, /voice kokoro switches
## ALSO IN 0.11
  CHAT WRITE CODE STUDY STORY
                buttons under the input: pick the job, Phosphor sets the
                instructions, temperature, length and thinking. /task
  ⚒ TOOLS       each tool AUTO, ON or OFF. AUTO offers web lookups while you're
                online and pictures while an image server (ComfyUI, Forge)
                answers. /image draws one directly, /tools lists them
  PICK FOR ME   in MODEL: say what you want to do, get three open models that
                suit this computer, download one with a click (checked against
                Hugging Face's SHA-256). /pick from here
  /bench all    every model in your folders, one after another, saved as CSV
                and JSON in Downloads (phosphor --bench-all without a window)
  /manifest     SHA256SUMS for your models; /verify checks nothing changed
  /link         Phosphor Link: your phone (or another computer) uses this Phosphor over
                Tailscale only. /remote uses another Phosphor's models
  /setup        fetches the engine and voice (the AppImage asks on first start)
## ALSO IN 0.10
  ARCHIVE       every llama.cpp release Phosphor downloads is kept, with its
                source code, in ~/Phosphor/engines: switch back or rebuild with
                no internet. /llama archive keeps the build you have now
  ⚙ ENGINE      in MODEL: your builds, the archive, update, go back
  /llama check  on: tells you once a day when a newer llama.cpp is out.
                Off by default; it never installs anything by itself
  licence       MODEL shows each model's licence, and whether it is open
## ALSO IN 0.9
  DROP A MODEL  put any .gguf in ~/Phosphor/models (or drop it on this window):
                it shows up by itself once copied, and Phosphor says up front
                whether it can run it (image models and too-new ones are marked)
  /llama        the llama.cpp build in use; /llama update fetches the newest,
                /llama use goes back. New model types arrive there first
New installs start in MODERN; you keep CRT."""


def ask_save_path(parent, start: Path) -> str:
    """The desktop's own save dialog, opened at `start` (a file name in a folder).
    Returns the chosen path, or '' when cancelled."""
    path, _ = QFileDialog.getSaveFileName(parent, "Save stats image", str(start),
                                          "PNG image (*.png)")
    return path


def ask_run_bench(parent) -> bool:
    answer = QMessageBox.question(
        parent, "Phosphor",
        "There is no benchmark yet to make a stats image from.\n\n"
        "Run a quick one now? It takes about ten seconds; then Phosphor asks where to "
        "save the picture.", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
    return answer == QMessageBox.Yes


def app_link_dialog(parent, app, remote: str, done) -> None:
    """Before a Phosphor app is linked: models make mistakes, the app never acts without a
    yes in its own window, look each time (apps.warning_text). It sits on this window and
    returns at once. done("link"), done("no") or done("manual") when a button is pressed;
    closed by its corner is "Not now", so done("no")."""
    from .. import apps as apps_mod
    box = QMessageBox(parent)
    box.setObjectName("appLinkWarning")
    title = apps_mod.WARNING_TITLE.format(name=app.name)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Warning)
    box.setText(title)
    box.setInformativeText(apps_mod.warning_text(app, remote))
    link = box.addButton(f"Link {app.short}", QMessageBox.AcceptRole)
    manual = box.addButton("Open the manual", QMessageBox.HelpRole)
    no = box.addButton("Not now", QMessageBox.RejectRole)
    box.setDefaultButton(no)  # Enter on a warning must not be a yes
    box.setEscapeButton(no)
    box.setAttribute(Qt.WA_DeleteOnClose, True)

    said = []

    def answered(button) -> None:
        said.append(button)
        if button is link:
            done("link")
        elif button is manual:
            done("manual")
        elif button is no:
            done("no")

    def closed(_result) -> None:
        # The corner's X presses no button. Up to 0.20.0 nobody was told, the window went
        # on believing the warning was open, and no app could be linked until Phosphor
        # was started again. (Qt sends the button first and this after it.)
        if not said:
            done("no")
    box.buttonClicked.connect(answered)
    box.finished.connect(closed)
    box.open()


def web_notice_dialog(parent, names: list[str], yes: str, no: str, done) -> None:
    """What the web tools send, before they are used. It sits on this window and returns
    at once: done(True) or done(False) comes when a button is pressed (Esc is the "no"
    button), done(None) when the box is closed by its corner, which is no answer: it is
    shown again next time."""
    from .. import tools as tools_mod
    box = QMessageBox(parent)
    box.setObjectName("webNotice")
    box.setWindowTitle(tools_mod.WEB_NOTICE_TITLE)
    box.setIcon(QMessageBox.Information)
    box.setText(tools_mod.WEB_NOTICE_TITLE)
    box.setInformativeText(tools_mod.web_notice_text(names))
    ok = box.addButton(yes, QMessageBox.AcceptRole)
    box.addButton(no, QMessageBox.RejectRole)
    box.setAttribute(Qt.WA_DeleteOnClose, True)

    said = []

    def answered(button) -> None:
        role = box.buttonRole(button)
        if role in (QMessageBox.AcceptRole, QMessageBox.RejectRole):
            said.append(button)
            done(button is ok)

    def closed(_result) -> None:
        # Qt sends the button first and this after it, so "said" is set when there was
        # an answer. Without this, whoever opened the notice never learned it was gone.
        if not said:
            done(None)
    box.buttonClicked.connect(answered)
    box.finished.connect(closed)
    box.open()


def _row(*widgets) -> QHBoxLayout:
    line = QHBoxLayout()
    line.setSpacing(6)
    for w in widgets:
        line.addWidget(w, 1)
    return line


def _k(n: int) -> str:
    """1234 -> 1.2K, the way context sizes are usually written."""
    return f"{n / 1024:.1f}K" if n >= 1000 else str(n)


class MainWindow(QMainWindow):
    def __init__(self, cfg: dict, registry, hw: hardware.Hardware | None = None,
                 launch: bool = False) -> None:
        super().__init__()
        self.cfg = cfg
        self.hw = hw or hardware.detect()
        brand.configure(cfg)
        self.setWindowTitle(f"Phosphor · by {brand.AUTHOR}")
        # the look: the one picked last, else MODERN for someone new, CRT for someone who
        # used Phosphor before looks existed. Only GLASS needs a see-through window, and
        # that has to be asked for before the window first shows.
        theme.FLATTEN = False  # the look this window opens in is drawn as it is meant to be
        self.look = theme.apply(theme.resolve(cfg, data_dir=DATA_DIR))
        self._see_through = theme.TRANSLUCENT
        if self._see_through:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        icon = QIcon.fromTheme("phosphor")
        if icon.isNull() and (DATA_DIR / "phosphor.svg").exists():
            icon = QIcon(str(DATA_DIR / "phosphor.svg"))
        self.setWindowIcon(icon)
        self.resize(1440, 900)

        self.bridge = Bridge()
        b = self.bridge
        cb = Callbacks(
            state=b.state.emit, level=b.level.emit, frame=b.frame.emit,
            user_text=b.user_text.emit, thought=b.thought.emit, answer=b.answer.emit,
            turn_done=b.turn_done.emit, error=b.error.emit, info=b.info.emit,
            tool_call=b.tool_call.emit, tool_result=b.tool_result.emit,
            speech_frame=b.speech_frame.emit, bench_done=b.bench_done.emit,
            mic_stopped=b.mic_stopped.emit,
        )
        self.client = StrataClient(cfg["strata"]["url"], cfg["strata"].get("model", ""))
        self.engine = VoiceEngine(cfg, registry, cb, client=self.client)
        self.engine.toolbox.on_picture = b.picture.emit
        self.engine.toolbox.local_pictures = self._local_picture_queue
        from .. import apps as apps_mod  # the other Phosphor apps as tools (0.20.0)
        self.app_links = apps_mod.Links()
        self.app_links.where = self.model_host
        self.engine.toolbox.turn_hooks.append(self.app_links.begin_turn)
        # a web search that failed can go to Phosphor Search (0.21.0); a phone chat's
        # toolbox (linkhost.py) is never given this
        self.engine.toolbox.search_fallback = self._search_through_app
        self._queued_pictures: list[str] = []  # asked for by the model, drawn after its turn
        self._reload_after_picture = None  # the chat model CH6 set aside for a chat picture
        self.task = saved_task()  # CHAT, WRITE... or None: the model's own settings
        self.last_picture = None
        self._drawing = None  # set while /image draws: HUSH stops it
        self._model_hooks: list = []  # called once after the next model load (bench all)
        self._bench_hooks: list = []  # called once after the next bench result
        self.bench_all = None  # a /bench all under way
        self.link_server = None  # Phosphor Link, when on
        self.commands = Commands(self)
        self.session: list[tuple[str, str]] = []  # for /save
        self._answer_open = False
        self._stats = {"questions": 0, "answers": 0, "tok_s": [], "first": [], "tokens": 0,
                       "lookups": 0, "files": 0, "ctx_tokens": 0}
        self._lm_models: list | None = None  # LM Studio's library once scanned
        self._scanning = False
        self._scan_waiters: list = []
        self._ch1_strata = False  # is CH1 running Strata (not a shell)?
        # Strata's state, in words on the status line (strata_status): when it was started,
        # and whether it has answered since
        self._strata_began: float | None = None
        self._strata_answered = False
        self._strata_timer = QTimer(self)
        self._strata_timer.setInterval(1000)
        self._strata_timer.timeout.connect(self._strata_tick)
        self._ch1_shell = False  # is CH1 a shell you opened?
        self._load_cancel = None  # set while a model is loading: the MODEL button cancels it
        self._ch1_engine = False  # is CH1 showing llama-server's log?
        self._strata_model_path = ""
        self._live: dict = {}  # the latest hardware sample
        self._last_turn: dict = {}
        self._last_bench: dict | None = None
        self._infos: dict = {}  # model file -> ModelInfo (headers read once)
        self._reading: set = set()
        self.experts_enabled = bool(cfg["ui"].get("experts_screen", True))
        self.no_model = False  # a fresh install with nothing to run yet
        self.guide = firstrun.Guide(DATA_DIR / "firstrun.json")
        self._comparing = False
        self._compare_cancel = None
        self._turn_chars = {"thought": 0, "answer": 0}
        self.last_card = None
        self._card_after_bench = False  # ⤓ STATS IMAGE ran a bench: ask where when it ends
        self.engine.monitor_factory = lambda: hardware.BenchMonitor(self.hw)

        self.character = None  # story.Card in use (0.18.0), or None
        self._build()
        if self.task:
            self.set_task(self.task, say=False)
        self._restore_character()
        b.state.connect(self._on_state)
        b.level.connect(self.scope.set_level)
        b.frame.connect(self.scope.push)
        b.mic_stopped.connect(self._mic_stopped)
        b.user_text.connect(self._on_user_text)
        b.thought.connect(lambda t: self._write("thought", t))
        b.answer.connect(lambda t: self._write("answer", t))
        b.turn_done.connect(self._on_turn_done)
        b.error.connect(lambda m: self._note(m, theme.RED))
        b.info.connect(lambda m: self._note(m, theme.DIM))
        b.server.connect(self._on_server)
        b.tool_call.connect(self._on_tool_call)
        b.tool_result.connect(self._on_tool_result)
        b.picture.connect(self._on_picture)
        b.speech_frame.connect(self.voice_wave.push)
        b.model_ready.connect(self._on_model_ready)
        b.models_found.connect(self._on_models_found)
        b.doc_ready.connect(self.commands.doc_ready)
        b.bench_done.connect(self.commands.bench_done)
        b.strata_stopped.connect(self._close_strata_monitor)
        b.engine_line.connect(self._on_engine_line)
        b.call.connect(lambda fn: fn())
        self.setAcceptDrops(True)
        self._pending_note = None
        try:
            if models.model_folders(cfg)[0] == llamacpp.DEFAULT_FOLDER:
                llamacpp.ensure_default_folder()  # the folder and its README, always there
        except Exception:
            pass
        reaped = llamacpp.reap_leftover()  # a server a crashed Phosphor left holding VRAM
        if reaped:
            QTimer.singleShot(1500, lambda: self._note(reaped, theme.AMBER))
        # a .gguf dropped into a models folder registers by itself, once it has arrived
        from .folderwatch import FolderWatch
        self.folder_watch = FolderWatch(lambda: models.model_folders(self.cfg), self)
        self.folder_watch.added.connect(self._on_models_added)
        self.folder_watch.removed.connect(self._on_models_removed)
        self._restore_model()

        for err in registry.errors:
            self._note(f"plugin error: {err}", theme.RED)

        self._section = None
        self._server_model = None
        self._poll = QTimer(self, interval=3000, timeout=self._poll_server)
        self._poll.start()
        from .. import llamabuilds
        if llamabuilds.check_due() and howinstalled.fetches_engines():
            # only when you switched the daily check on (and never in a distribution's
            # package: its llama.cpp comes with the system, there is nothing to offer)
            QTimer.singleShot(15000, self.check_llama_release)
        self._poll_server()
        QApplication.instance().installEventFilter(self)

        animate = bool(cfg["ui"].get("boot_animation", True))
        self.term.boot(_system_info(cfg, self.hw, self.engine.profile if not self.no_model
                                    else None, strata=not self.no_model), animate=animate)
        # open on the conversation (CH2) by default: the boot screen still types itself out
        # on CH1, whose lamp lights while it does, and ALT+1 shows it
        start = str(cfg["ui"].get("start_channel") or "chat")
        self.term.show_channel(start if start in ("strata", "chat", "stats", "experts")
                               else "chat")
        if self._pending_note:
            QTimer.singleShot(200, lambda: self._note(self._pending_note, theme.DIM))
        QTimer.singleShot(2000 if animate else 300, self._greet)
        # what the web tools send, once, before they are first used (0.18.10). A timer
        # with a name, so that it can be stopped: the tests ask for the notice themselves
        self._web_notice_timer = QTimer(self)
        self._web_notice_timer.setSingleShot(True)
        self._web_notice_timer.timeout.connect(self._startup_web_notice)
        self._web_notice_timer.start(3500 if animate else 800)
        QTimer.singleShot(1200, self.refresh_apps)
        # load the voice and Whisper in the background now, so the first time you
        # talk nothing has to wait (set stt.preload = false to load Whisper on demand)
        self.engine.load_models(need_stt=bool(cfg["stt"].get("preload", True)),
                                stt_cached_only=True)
        if cfg["voice"]["listen_on_start"]:
            self.voice_btn.setChecked(True)
        if launch:  # phosphor --launch: start with Strata
            QTimer.singleShot(1500 if animate else 100, self._launch)
        elif getattr(self, "_autostart", None) is not None:
            prof = self._autostart
            QTimer.singleShot(2500 if animate else 300,
                              lambda: self.switch_model(prof, free_memory=False))

    # ---------------------------------------------------------------- layout
    def _build(self) -> None:
        from .. import typefaces
        from .fontload import load_bundled
        load_bundled()  # Phosphor's own fonts, for /font
        theme.set_ui_font(typefaces.chosen(self.cfg["ui"])[1].family)
        self.setStyleSheet(theme.STYLESHEET)
        root = QWidget(objectName="root")
        # two views of one Phosphor: the instrument panel (Full) and a plain chat (Simple).
        # Both stay built; switching shows the other and touches nothing else.
        self.views = QStackedWidget(objectName="views")
        self.views.addWidget(root)
        self.setCentralWidget(self.views)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(10, 10, 10, 6)
        split = QSplitter(Qt.Horizontal)
        outer.addWidget(split)

        left = QWidget()
        lcol = QVBoxLayout(left)
        lcol.setContentsMargins(0, 0, 0, 0)
        lcol.setSpacing(6)
        self.term = CRTTerminal(self.cfg["ui"])
        self.term.process_started.connect(self._update_buttons)
        self.term.process_finished.connect(lambda _c: self._update_buttons())
        self.term.chat_submit.connect(self._send_text)
        self.term.chat_interrupt.connect(self.cancel_all)
        self.term.chat_complete.connect(self._complete)
        self.term.copied.connect(lambda n: self.statusBar().showMessage(
            f"Copied {n:,} characters to the clipboard.", 3000))
        self.term.menu_extras = lambda: [
            ("Copy the last answer", lambda: self.commands.handle("/copy")),
            ("Copy the whole conversation (Markdown)", lambda: self.commands.handle("/copy all")),
            None,
            ("Copy the last exchange, raw (for troubleshooting)",
             lambda: self.commands.handle("/copy raw")),
            ("Show the last exchange's tokens", lambda: self.commands.handle("/tokens")),
            None,
            ("Save stats image…", self.save_stats_image),
        ]
        self.term.process_finished.connect(self._on_ch1_finished)
        from .picturech import PictureChannel
        self.pictures = PictureChannel(self)
        self.term.page_render = {"stats": self._render_stats, "experts": self._render_experts,
                                 "vram": self._render_vram, "pictures": self.pictures.render,
                                 "manual": self._render_manual}
        from .castch import CastChannel  # CH8: characters to talk to (0.20.0)
        self.cast = CastChannel(self)
        self.term.page_render["cast"] = self.cast.render
        self._vram_cards: list = []
        self._vram_busy = False
        self.term.channel_changed.connect(self._on_channel)
        lcol.addWidget(self.term, 1)
        self.gauges = HardwarePanel(self.hw)
        self.sampler = HardwareSampler(self.hw, self)
        self.sampler.sampled.connect(self.gauges.update_data)
        self.sampler.sampled.connect(self._on_sample)
        if self.cfg["ui"].get("show_hardware", True):
            lcol.addWidget(self.gauges)
            self.sampler.start()
        else:
            self.gauges.hide()
        # CH3 redraws on this timer while it shows; nothing runs while it is hidden
        refresh = max(1, int(self.cfg["ui"].get("stats_refresh_s", 2) or 2))
        self._page_timer = QTimer(self, interval=refresh * 1000, timeout=self._page_tick)
        split.addWidget(left)

        panel = QWidget(objectName="panel")
        panel.setMinimumWidth(400)
        col = QVBoxLayout(panel)
        col.setContentsMargins(8, 0, 2, 0)
        col.setSpacing(6)

        # The scopes and the transcript give way first when the screen is short; the
        # buttons keep their height (and the panel scrolls before anything is crushed).
        col.addWidget(QLabel("◉ MIC", objectName="plate"))
        self.scope = Oscilloscope()
        self.scope.setMinimumHeight(44)
        col.addWidget(self.scope, 2)
        col.addWidget(QLabel("◉ VOICE", objectName="plate"))
        self.voice_wave = VoiceWave()
        self.voice_wave.setMinimumHeight(36)
        col.addWidget(self.voice_wave, 2)
        self.lamps = Lamps()
        col.addWidget(self.lamps)

        col.addWidget(QLabel("◉ TRANSCRIPT", objectName="plate"))
        self.log = QTextBrowser()
        self.log.setOpenLinks(False)
        self.log.setMinimumHeight(60)
        self.log.document().setMaximumBlockCount(4000)  # a long session stays light
        log_font = QFont(self.term.font_)
        log_font.setPointSize(max(9, self.term.font_.pointSize() - 1))
        self.log.setFont(log_font)
        col.addWidget(self.log, 5)

        self.input = QLineEdit(placeholderText="> type to the model, or /help for commands")
        self.input.returnPressed.connect(self._send_typed)
        col.addWidget(self.input)
        tasks = QHBoxLayout()
        tasks.setSpacing(4)
        self.task_btns: dict[str, QPushButton] = {}
        for key, t in models.TASKS.items():
            b = QPushButton(t["label"], checkable=True, objectName="taskButton")
            b.setToolTip(t["tip"] + ". Press again for the model's own settings. /task")
            b.clicked.connect(lambda on, k=key: self.set_task(k if on else None))
            self.task_btns[key] = b
            tasks.addWidget(b)
        self.character_btn = QPushButton("🎭 CHARACTER", checkable=True, objectName="taskButton")
        self.character_btn.setToolTip("Role-play, co-writing and screenwriting with a character "
                                      "card: who they are, the world, the story so far. "
                                      "/character")
        self.character_btn.clicked.connect(lambda _on: self.open_characters())
        tasks.addWidget(self.character_btn)
        col.addLayout(tasks)
        # who you're talking with, when it's one of CH8's cast: their face, moving
        self.cast_strip = QFrame(objectName="castStrip")
        strip = QHBoxLayout(self.cast_strip)
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(8)
        strip.addWidget(self.cast.portrait(46, self.cast_strip))
        self.cast_label = QLabel("", objectName="castLabel")
        self.cast_label.setWordWrap(True)
        strip.addWidget(self.cast_label, 1)
        away = QPushButton("PUT AWAY", objectName="taskButton")
        away.setToolTip("The model as itself again. The conversation stays. /cast off")
        away.clicked.connect(lambda: self.clear_character())
        strip.addWidget(away)
        self.cast_strip.hide()
        col.addWidget(self.cast_strip)

        self.shell_btn = QPushButton("$ SHELL")
        self.shell_btn.setToolTip("A terminal on CH1 (Alt+1).")
        self.shell_btn.clicked.connect(self._shell)
        self.voice_btn = QPushButton("◎ VOICE", checkable=True)
        self.voice_btn.setToolTip("Listen all the time: talk, and it answers.")
        self.voice_btn.toggled.connect(self._toggle_voice)
        self.ptt_btn = FitButton("● TALK  [F9]", short="● TALK")
        self.ptt_btn.setToolTip("Hold this (or F9) while you talk; let go when you're done.")
        self.ptt_btn.pressed.connect(self.engine.ptt_press)
        self.ptt_btn.released.connect(self.engine.ptt_release)
        self.hush_btn = QPushButton("✕ HUSH", objectName="danger")
        self.hush_btn.setToolTip("Stop everything: the answer, the voice, a picture being drawn.")
        self.hush_btn.clicked.connect(self.cancel_all)
        self.forget_btn = QPushButton("⟲ FORGET")
        self.forget_btn.setToolTip("Start a fresh conversation (the model forgets this one).")
        self.forget_btn.clicked.connect(self._forget)
        self.effort_btn = FitButton()
        self.effort_btn.setToolTip("How long the model thinks before answering "
                                   "(Strata's reasoning effort). Click to change.")
        self.effort_btn.clicked.connect(self._cycle_effort)
        v = self.cfg["voice"]
        self.speak_chk = QCheckBox("SPEAK", checked=bool(v["speak_replies"]))
        self.speak_chk.setToolTip("Read the answers out loud.")
        self.speak_chk.toggled.connect(self._toggle_speak)
        self.barge_chk = QCheckBox("BARGE-IN", checked=bool(v["barge_in"]))
        self.barge_chk.setToolTip("Talk over the AI to interrupt it. Use headphones, "
                                  "or the speakers will interrupt it too.")
        self.barge_chk.toggled.connect(lambda on: setattr(self.engine, "barge_in", on))
        checks = QWidget()
        cl = QVBoxLayout(checks)
        cl.setContentsMargins(6, 0, 0, 0)
        cl.setSpacing(2)
        cl.addWidget(self.speak_chk)
        cl.addWidget(self.barge_chk)
        self.model_btn = FitButton()
        self.model_btn.setToolTip("Choose a model: your Phosphor folder first (GET STARTER, "
                                  "IMPORT from LM Studio or Alpaca), then LM Studio and "
                                  "Strata when you have them.")
        self.model_btn.clicked.connect(self._model_clicked)
        self.unload_btn = FitButton("⏏ UNLOAD", short="⏏")
        self.unload_btn.clicked.connect(self._unload_clicked)
        self._unloaded = None  # the model UNLOAD set aside, for RELOAD
        self._show_unload()
        self.engine_btn = FitButton("⚙ ENGINE", short="⚙")
        self.engine_btn.setToolTip("Phosphor's llama.cpp: which build runs your folder, the "
                                   "archive of every build, update or go back. (/llama)")
        self.engine_btn.clicked.connect(self.open_engine_settings)
        self.bench_btn = FitButton("▶ BENCH", short="▶")
        self.bench_btn.setToolTip("Measure the loaded model: speed, memory, cards used. (/bench)")
        self.bench_btn.clicked.connect(lambda: self.commands.handle("/bench"))
        self.tools_btn = FitButton(objectName="toolsButton")
        self.tools_btn.setToolTip(
            "What the model may use: web search, Wikipedia, vatican.va, reading pages, and "
            "pictures from an image server on this computer (ComfyUI, Forge). AUTO offers "
            "each one when it can work. Off = nothing leaves this machine.")
        self.tools_btn.clicked.connect(self.show_tools_menu)
        self._show_tools()
        self.card_btn = FitButton("⤓ STATS IMAGE", short="⤓ STATS")
        self.card_btn.setToolTip("Save your last benchmark as a picture to share. You "
                                 "choose the folder (Downloads to start with). No benchmark "
                                 "yet? It offers to run a quick one.")
        self.card_btn.clicked.connect(self.save_stats_image)
        self.pictures_btn = FitButton("▣ PICTURES / VIDEO", short="▣ PICTURES")
        self.pictures_btn.setToolTip("CH6 (Alt+6): draw pictures and videos with a picture "
                                     "model from your folder, and browse what you made.")
        self.pictures_btn.clicked.connect(lambda: self.term.show_channel("pictures"))
        self.look_btn = FitButton()
        self.look_btn.setToolTip("Change how Phosphor looks: CRT, MODERN, GLASS or SYNTHWAVE. "
                                 "/theme lists them. Your choice is remembered.")
        self.look_btn.clicked.connect(lambda: self.set_look(theme.next_name()))
        self._show_look()
        self.font_btn = FitButton("Aa FONT", short="Aa")
        self.font_btn.setToolTip("The screen's font, the buttons' font, and the size. (/font)")
        self.font_btn.clicked.connect(self.show_font_menu)
        self.bug_btn = FitButton("⚑ BUG REPORT", short="⚑ BUG")
        self.bug_btn.setToolTip(
            "Something went wrong? This saves a report (what Phosphor is, your hardware, "
            "errors, freezes, the engine's log; no conversation) to ~/Phosphor/bug-reports "
            "and copies it, for you to pass on. Phosphor sends it nowhere. (/bug)")
        self.bug_btn.clicked.connect(lambda: self.commands.cmd_bug(""))
        self.simple_btn = FitButton("▭ SIMPLE VIEW", short="▭ SIMPLE")
        self.simple_btn.setToolTip("A plain chat window: just the conversation, a mic, "
                                   "pictures and settings. The model and the conversation "
                                   "stay as they are; 'Open full panel' brings this back.")
        self.simple_btn.clicked.connect(lambda: self.set_view("simple"))

        # Grouped by job: talking, the model and the cards it runs on, making pictures,
        # and Phosphor itself. Strata has no buttons of its own: MODEL starts it like any
        # other model, and UNLOAD stops it.
        def group(title: str, rows: list) -> None:
            col.addWidget(QLabel(title, objectName="plate"))
            for widgets in rows:
                line = QHBoxLayout()
                line.setSpacing(6)
                for w in widgets:
                    stretch = 1
                    if isinstance(w, tuple):
                        w, stretch = w
                    line.addWidget(w, stretch)
                col.addLayout(line)

        self.gpu_row = QHBoxLayout()
        self.gpu_row.setSpacing(6)
        self.gpu_btns: dict[int, QPushButton] = {}
        self._build_gpu_buttons()
        group("◉ TALK", [[self.voice_btn, self.ptt_btn, self.hush_btn],
                         [checks, self.effort_btn, self.forget_btn]])
        group("◉ MODEL", [[(self.model_btn, 3), self.unload_btn]])
        col.addLayout(self.gpu_row)
        col.addLayout(_row(self.engine_btn, self.bench_btn, self.card_btn))
        group("◉ MAKE", [[(self.pictures_btn, 2), self.tools_btn]])
        group("◉ SYSTEM", [[(self.simple_btn, 2), (self.look_btn, 2)],
                           [self.font_btn, self.shell_btn, self.bug_btn]])
        for b in (self.simple_btn, self.voice_btn, self.ptt_btn, self.hush_btn, self.effort_btn,
                  self.forget_btn, self.model_btn, self.unload_btn, self.tools_btn,
                  self.card_btn, self.engine_btn, self.bench_btn, self.pictures_btn,
                  self.look_btn, self.font_btn, self.shell_btn, self.bug_btn,
                  *self.task_btns.values()):
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # never squashed flat

        # On a screen too short for all of it, the panel scrolls; nothing is squashed.
        scroll = QScrollArea(objectName="panelScroll")
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        panel.setAutoFillBackground(False)
        scroll.setMinimumWidth(410)
        self.panel_scroll = scroll

        split.addWidget(scroll)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([920, 500])

        self.server_label = QLabel("SERVER: checking...", objectName="status")
        self.stats_label = QLabel("", objectName="status")
        self.ctx_label = QLabel("", objectName="status")
        self.ctx_label.setToolTip("How full the model's context window is (an estimate). "
                                  "/explain context")
        self.link_label = QLabel("", objectName="status")
        self.link_label.setToolTip("Phosphor Link: your phone or another computer can use "
                                   "this Phosphor over Tailscale. /link")
        self.statusBar().addWidget(self.server_label, 1)
        self.statusBar().addPermanentWidget(self.link_label)
        self.statusBar().addPermanentWidget(self.ctx_label)
        self.statusBar().addPermanentWidget(self.stats_label)
        # the software's name and who made it, small, beside the version (which is a
        # button); it gives way first when the window is narrow
        from .. import brand
        self.credit_label = QLabel(brand.credit(with_version=False), objectName="credit")
        self.credit_label.setToolTip(brand.credit())
        self.statusBar().addPermanentWidget(self.credit_label)
        self.version_btn = self._version_button()
        self.statusBar().addPermanentWidget(self.version_btn)
        self._update_buttons()
        self._show_model()
        from .simpleview import SimpleView
        self.simple = SimpleView(self)
        self.views.addWidget(self.simple)
        self.view = "full"
        if saved_view() == "simple":
            self.set_view("simple", save=False)

    # ---------------------------------------------------------------- the two views
    def set_view(self, name: str, save: bool = True) -> str:
        """Simple (a plain chat) or Full (the instrument panel). Only what is on screen
        changes: the model stays loaded, the conversation, the voice and any picture being
        drawn carry on (tests/test_simpleview.py checks it)."""
        name = "simple" if name == "simple" else "full"
        self.view = name
        self.views.setCurrentWidget(self.simple if name == "simple" else
                                    self.views.widget(0))
        self.statusBar().setVisible(name == "full")
        if save:
            save_view(name)
        if name == "simple":
            self.simple.input.setFocus()
        else:
            self.term.setFocus()
        return name

    # ---------------------------------------------------------------- strata
    def _launch(self) -> None:
        """Start with Strata (phosphor --launch): the same as picking it under MODEL."""
        self.switch_model(models.builtin_profile(self.cfg))

    def _start_strata_monitor(self) -> str:
        """Run Strata's start command on CH1 (GUI thread). Returns '' when it is running
        there, else why it can't be started. MODEL calls this when you pick Strata and it
        isn't answering yet."""
        if self.term.running and self._ch1_strata:
            return ""  # already starting
        from .picker import strata_installed
        if (self.cfg["strata"].get("command") or "auto") == "auto" and not strata_installed():
            return ("Strata isn't installed on this computer (there is no `strata` command), "
                    "so there is nothing to start. The models in your folder don't need it.")
        if self.term.running:
            return ("CH1 is busy with your shell. Close it (✕ CLOSE SHELL), then pick Strata "
                    "again.")
        self._ch1_engine = False
        self._autostart = None  # you chose Strata: the folder model must not also start
        self._ch1_shell = False
        self._ch1_strata = True
        self._strata_began, self._strata_answered = time.monotonic(), False
        self._strata_timer.start()
        from .. import cards
        env = cards.program_env(self.hw.gpus, vulkan_ids=llamacpp.vulkan_numbers(self.hw.gpus))
        if env:
            self._note("Strata starts without the cards switched off for Phosphor ("
                       + ", ".join(cards.off_names(self.hw.gpus)) + "). /gpu on N brings one "
                       "back.", theme.DIM)
        self.term.run(cards.env_prefix(env) + strata_command(self.cfg, self.hw))
        self.term.setFocus()
        return ""

    # ---------------------------------------------------------------- llama.cpp builds
    def open_engine_settings(self, over=None) -> None:
        """The llama.cpp builds window. From a modal dialog (the model picker), `over` is
        that dialog: the window then opens on top of it as its own modal child. Opened
        beside a modal dialog instead, it would show but take no clicks, not even CLOSE,
        because Qt blocks every window outside the modal one."""
        if not howinstalled.fetches_engines():
            self.commands.cmd_llama("settings")  # says where llama.cpp comes from here
            return
        from .enginedlg import EngineDialog
        if over is not None:
            dlg = EngineDialog(self, parent=over)
            dlg.setWindowModality(Qt.WindowModal)
            dlg.exec()
            dlg.deleteLater()
            return
        dlg = getattr(self, "_engine_dlg", None)
        if dlg is None:
            dlg = self._engine_dlg = EngineDialog(self)
        dlg.refresh()
        dlg.show()
        dlg.raise_()

    def check_llama_release(self, manual: bool = False, listener=None) -> None:
        """Ask github.com which llama.cpp release is the newest and say if it is newer
        than the one in use. Only when you asked (manual) or switched the daily check on.
        Never installs anything."""
        from .. import llamabuilds

        def say(text, color=theme.DIM):
            self._note(text, color)
            if listener is not None:
                listener(text)

        def run():
            try:
                tag = llamabuilds.newest_release()
            except OSError as exc:
                if manual:
                    self.bridge.call.emit(lambda e=exc: say(
                        f"Could not reach github.com to check llama.cpp releases ({e}).",
                        theme.AMBER))
                return
            llamabuilds.set_check(last=time.time(), seen=tag)
            cur = next((b for b in llamabuilds.installed() if b.current), None)
            have = cur.tag if cur else ""

            def tell():
                if llamabuilds.tag_number(tag) > llamabuilds.tag_number(have):
                    say(f"llama.cpp {tag} is out (you run {have or 'none'}). /llama update or "
                        "⚙ ENGINE gets it; the build you have stays in your archive. Nothing "
                        "changes until you do.", theme.AMBER)
                elif manual:
                    say(f"You have the newest llama.cpp: {have}.")
            self.bridge.call.emit(tell)
        threading.Thread(target=run, daemon=True).start()

    # ---------------------------------------------------------------- stats image
    def forget_bench(self) -> None:
        """The last benchmark measured a model that is no longer loaded (or not the same
        way): the stats image, CH3 and the phone must not show its numbers beside the new
        model's name. It stays in bench.csv and on CH3's speed board."""
        self._last_bench = None
        self._last_bench_text = ""
        self._card_after_bench = False

    def save_stats_image(self) -> None:
        """⤓ STATS IMAGE: ask where, then save the last benchmark as a picture. With no
        benchmark yet, offer to run a quick one first and come back here when it ends."""
        from . import card as card_mod
        if not self._last_bench:
            if self.no_model or not self.server_online():
                self._note("Load a model first (MODEL), then ⤓ STATS IMAGE: it benchmarks "
                           "the model that is answering.", theme.AMBER)
                return
            if getattr(self, "_card_after_bench", False):
                self.statusBar().showMessage("The benchmark for the stats image is running; "
                                             "the save dialog opens when it ends.", 5000)
                return
            if not ask_run_bench(self):
                return
            self._card_after_bench = True
            self.term.show_channel("chat")
            self.commands.handle("/bench")
            return
        chosen = ask_save_path(self, card_mod.card_dir() / card_mod.default_name())
        if not chosen:
            self.statusBar().showMessage("Stats image not saved.", 4000)
            return
        path = self.commands.save_card(Path(chosen))
        if path is not None:
            self.statusBar().showMessage(f"Saved the stats image to {path} (and copied it).",
                                         8000)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_settled", False):
            # once the desktop has placed the window (its real screen, scaling and fonts,
            # which some desktops only hand over after the first show), measure and draw
            # the look again: what switching looks used to fix by hand
            self._settled = True
            QTimer.singleShot(400, self._settle)
            from .. import link
            if link.load_state().get("enabled"):  # it was on when Phosphor last closed
                QTimer.singleShot(1500, lambda: self.start_link(say=False))

    def _settle(self) -> None:
        self.term.remeasure()
        self.set_look(theme.CURRENT, say=False)

    # ---------------------------------------------------------------- the look
    def _show_look(self) -> None:
        self.look_btn.setText(f"◑ LOOK: {theme.label()}")

    def set_look(self, name: str, say: bool = True) -> str:
        """Switch the whole interface to another look, live, and remember it."""
        theme.FLATTEN = not self._see_through  # see-through needs a restart; until then solid
        name = theme.apply(name)
        theme.save(name)
        self.look = name
        self.setStyleSheet(theme.STYLESHEET)
        self.term.restyle()
        for w in self.findChildren(QWidget):
            if hasattr(w, "restyle") and w is not self.term:
                w.restyle()
            w.update()
        self._show_look()
        self._update_buttons()
        if say:
            msg = f"Look: {theme.label()} ({theme.THEMES[name]['about']})."
            if theme.TRANSLUCENT and not self._see_through:
                msg += (" The see-through part starts the next time Phosphor opens: the "
                        "window has to be made see-through before it first shows.")
            self.statusBar().showMessage(msg, 8000)
        return name

    # ---------------------------------------------------------------- the GPU row
    def _build_gpu_buttons(self) -> None:
        """One button per graphics card, lit when Phosphor may use it. Clicking one
        switches it off or on everywhere (/gpu off N): its own engine, Strata, Whisper,
        the picture engine."""
        from .. import cards
        while self.gpu_row.count():
            item = self.gpu_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.gpu_btns = {}
        plate = QLabel("GPU", objectName="plate")
        plate.setToolTip("Lit: Phosphor may use the card. Click to switch one off or on.")
        self.gpu_row.addWidget(plate, 0)
        gpus = [g for g in self.hw.gpus if not g.integrated]
        if not gpus:
            self.gpu_row.addWidget(QLabel("no graphics card: models run on the CPU",
                                          objectName="status"), 1)
            return
        for g in gpus:
            b = FitButton(checkable=True, objectName="gpuButton")
            b.setChecked(not cards.is_off(g))
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.toggled.connect(lambda on, g=g: self._gpu_toggled(g, on))
            self.gpu_btns[g.index] = b
            self._show_gpu_button(g)
            self.gpu_row.addWidget(b, 1)

    def _show_gpu_button(self, g) -> None:
        b = self.gpu_btns.get(g.index)
        if b is None:
            return
        on = b.isChecked()
        mark = "●" if on else "○"
        b.setShort(f"{mark} {g.short.split()[-1] if g.short else g.index}")
        b.setText(f"{mark} {g.short} {g.mem_text.replace(' GB', 'G')}")
        b.setToolTip(f"GPU {g.index}: {g.name}, {g.mem_text}. "
                     + ("Phosphor uses it; click to switch it off for Phosphor."
                        if on else "Switched off for Phosphor; click to use it again."))

    def _gpu_toggled(self, g, on: bool) -> None:
        self._show_gpu_button(g)
        self.commands._gpu_switch(not on, [str(g.index)])

    def sync_gpu_buttons(self) -> None:
        """After /gpu off|on typed: the buttons follow."""
        from .. import cards
        for g in self.hw.gpus:
            b = self.gpu_btns.get(g.index)
            if b is not None and b.isChecked() == cards.is_off(g):
                b.blockSignals(True)
                b.setChecked(not cards.is_off(g))
                b.blockSignals(False)
                self._show_gpu_button(g)

    # ---------------------------------------------------------------- fonts
    def show_font_menu(self) -> None:
        self.font_menu().exec(self.font_btn.mapToGlobal(self.font_btn.rect().bottomLeft()))

    def font_menu(self) -> QMenu:
        """The FONT menu (the Simple view's ⚙ menu shows it too)."""
        from .. import typefaces
        cur_screen, cur_ui, cur_size = typefaces.chosen(self.cfg["ui"])
        menu = QMenu(self)
        scr = menu.addMenu("Screen font")
        for f in typefaces.SCREEN:
            a = scr.addAction(f"{f.family or 'System'}  ·  {f.about}")
            a.setCheckable(True)
            a.setChecked(f.key == cur_screen.key)
            a.triggered.connect(lambda _=False, f=f: self.set_fonts(screen=f))
        ui = menu.addMenu("Button font")
        for f in typefaces.INTERFACE:
            a = ui.addAction(f"{f.family or 'The look'}  ·  {f.about}")
            a.setCheckable(True)
            a.setChecked(f.key == cur_ui.key)
            a.triggered.connect(lambda _=False, f=f: self.set_fonts(interface=f))
        menu.addSeparator()
        menu.addAction(f"Larger (now {cur_size})",
                       lambda: self.set_fonts(size=min(36, cur_size + 1)))
        menu.addAction("Smaller", lambda: self.set_fonts(size=max(7, cur_size - 1)))
        menu.addAction("Back to the defaults", lambda: self.commands.handle("/font reset"))
        return menu

    def set_fonts(self, screen=None, interface=None, size: int | None = None) -> tuple:
        """/font: another screen font, interface font or size, live, and remembered.
        Returns (screen face, interface face, size) as they now are."""
        from .. import typefaces
        cur_screen, cur_ui, cur_size = typefaces.chosen(self.cfg["ui"])
        choice = typefaces.load()
        if screen is not None:
            choice["screen"], cur_screen = screen.key, screen
        if interface is not None:
            choice["ui"], cur_ui = interface.key, interface
        if size is not None:
            choice["size"], cur_size = size, size
        typefaces.save(choice)
        self.term.set_screen_font(cur_screen.family, typefaces.drawn_size(cur_screen, cur_size))
        if interface is not None:
            theme.set_ui_font(cur_ui.family)
            self.setStyleSheet(theme.STYLESHEET)
            for w in self.findChildren(QWidget):
                w.update()
        return cur_screen, cur_ui, cur_size

    def _shell(self) -> None:
        if self._ch1_shell and self.term.running:
            self.term.terminate()  # the button reads "CLOSE SHELL" while one is open
            return
        self._ch1_strata = False
        self._ch1_engine = False
        self._ch1_shell = True
        self.term.run("exec bash -il")
        self.term.setFocus()

    def _on_ch1_finished(self, _code: int) -> None:
        if self._ch1_strata and self._strata_began is not None and not self._strata_answered:
            self._note("Strata stopped before it answered: CH1 shows its last words, "
                       "and /bug keeps them.", theme.RED)
        self._ch1_strata = False
        self._strata_began = None
        self._ch1_shell = False

    def _close_strata_monitor(self) -> None:
        """After Strata is stopped, close its monitor on CH1 (never a shell you opened)."""
        if self._ch1_strata:
            QTimer.singleShot(4000, lambda: (self._ch1_strata and self.term.running
                                             and self.term.terminate()))

    def _update_buttons(self) -> None:
        running = self.term.running
        shell_open = running and self._ch1_shell
        self.shell_btn.setText("✕ CLOSE SHELL" if shell_open else "$ SHELL")
        self.shell_btn.setEnabled(not running or shell_open)

    def _poll_server(self) -> None:
        def run():
            self.bridge.server.emit(self.client.ping())
        threading.Thread(target=run, daemon=True).start()

    # ---------------------------------------------------------------- Strata, in words
    def strata_status(self) -> tuple[str, str]:
        """(what the status line says about Strata, its colour), or ('', '') when Strata
        isn't the engine. STARTING (with the time it has taken and the last thing it
        printed on CH1), READY, NOT ANSWERING (running, but stopped answering), STOPPED."""
        prof = self.engine.profile
        if prof is None and not self._ch1_strata and self._server_model is None \
                and (self.no_model or not models.strata_present(self.cfg)):
            # nothing picked, and no Strata on this computer: never send anyone to start an
            # engine they don't have (0.18.11)
            return "NO MODEL YET  (press MODEL, or type /start)", theme.AMBER
        is_strata = (prof is None or prof.kind == "strata") or self._ch1_strata
        if not is_strata:
            return "", ""
        up = self._server_model is not None
        running = self.term.running and self._ch1_strata
        if up:
            return f"STRATA: READY  {self._server_model}", theme.GREEN
        if running and not self._strata_answered and self._strata_began is not None:
            secs = int(time.monotonic() - self._strata_began)
            last = self.term.last_line(70)
            return (f"STRATA: STARTING {secs // 60}:{secs % 60:02d}"
                    + (f"  · {last}" if last else "  · loading its model"), theme.AMBER)
        if running:
            return "STRATA: NOT ANSWERING  (it is running: CH1 shows what it says)", theme.RED
        return "STRATA: STOPPED  (pick it under MODEL to start it)", theme.DIM

    def _show_strata_status(self) -> bool:
        text, color = self.strata_status()
        if not text:
            return False
        self.server_label.setText(text)
        self.server_label.setStyleSheet(f"color: {color};")
        return True

    def _strata_tick(self) -> None:
        """Once a second while Strata is starting or is the engine: the status line
        counts up, and every 5 s Strata is asked whether it answers yet."""
        if not self._show_strata_status():
            self._strata_timer.stop()
            return
        n = getattr(self, "_strata_ticks", 0) + 1
        self._strata_ticks = n
        if n % 5 == 0:
            self._poll_server()

    def _on_server(self, model) -> None:
        self._server_model = model
        if model is not None and self._strata_began is not None and not self._strata_answered:
            self._strata_answered = True
            secs = time.monotonic() - self._strata_began
            self._note(f"Strata is ready ({secs:.0f} s to start).", theme.GREEN)
        prof_ = self.engine.profile
        if (prof_ is None or prof_.kind == "strata") and not self._strata_timer.isActive():
            self._strata_timer.start()
        if model is None:
            self.server_label.setText(f"SERVER: offline  ({self.client.base})")
            self.server_label.setStyleSheet(f"color: {theme.DIM};")
        else:
            prof = self.engine.profile
            shown = prof.name if prof is not None and prof.source != "builtin" else model
            self.server_label.setText(f"SERVER: ONLINE  {shown}")
            self.server_label.setStyleSheet(f"color: {theme.GREEN};")
            if (prof is None or prof.source == "builtin") and not self._strata_model_path \
                    and self.experts_enabled and not getattr(self, "_asked_props", False):
                # Strata is llama.cpp-based: if it answers /props, CH4 can read its file
                self._asked_props = True
                url = self.client.base

                def got(p):
                    path = p.get("model_path") if isinstance(p, dict) else ""
                    if path and os.path.exists(path):
                        self._strata_model_path = path
                self.run_bg(lambda: llamacpp.props(url), got)
        self._show_strata_status()  # Strata's state in words, over the plain SERVER line

    # ---------------------------------------------------------------- voice
    def _toggle_voice(self, on: bool) -> None:
        if not self.engine.set_listening(on):
            self.voice_btn.blockSignals(True)
            self.voice_btn.setChecked(False)
            self.voice_btn.blockSignals(False)

    def _mic_stopped(self) -> None:
        """The recorder ended by itself: VOICE shows off, as it now is."""
        self.voice_btn.blockSignals(True)
        self.voice_btn.setChecked(False)
        self.voice_btn.blockSignals(False)

    def _toggle_speak(self, on: bool) -> None:
        self.engine.speak_replies = on
        if on and self.engine.tts is None:
            self.engine.load_models(need_stt=False)
        if not on:
            self.engine.player.stop()

    def _send_typed(self) -> None:
        text = self.input.text().strip()
        self.input.clear()
        self._send_text(text)

    def _send_text(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if self.commands.handle(text):
            return
        journal.keep_out(text)  # your words: never in a bug report, even repeated back
        if getattr(self, "_comparing", False):
            self._note("A /compare is running; Ctrl+C stops it.", theme.AMBER)
            return
        if self.no_model:
            self._note("No model yet. /start walks you through getting one (two minutes), "
                       "or press MODEL: GET STARTER or IMPORT.", theme.AMBER)
            return
        if self._unloaded is not None:
            self._note(f"{self._unloaded.name} is unloaded (its memory is free). ↻ RELOAD or "
                       "/reload brings it back; MODEL picks another.", theme.AMBER)
            return
        if self._load_cancel is not None:
            # a model is loading (first load, a switch, RELOAD): it used to say the model
            # "is not answering, pick it again", which sent people to load it twice. The
            # words go back on the line, so Enter sends them once it has loaded
            self._note("The model is still loading, so that wasn't sent. It is back on "
                       "your line: press Enter again when it says Loaded (✕ CANCEL LOAD "
                       "stops the load).", theme.AMBER)
            self.term.set_chat_buffer(text)
            return
        if self._server_model is None and getattr(self, "_llama_job", None) is not None:
            self._note("llama.cpp is being updated, so the model is unloaded for now. It "
                       "comes back when the update is done (HUSH stops the update).",
                       theme.AMBER)
            return
        if self._server_model is None:
            prof = self.engine.profile
            if prof is None or prof.source == "builtin":
                self._note("Strata isn't running. Press MODEL and pick Strata to start it.",
                           theme.AMBER)
            else:
                self._note(f"{prof.name} is not answering at {prof.url}. Press MODEL and pick it "
                           "again to start it.", theme.AMBER)
            return
        self.engine.send_text(text)

    def _show_effort(self) -> None:
        prof = self.engine.profile
        if prof is not None and not prof.reasoning:
            if prof.thinks:
                self.effort_btn.setText("◐ THINK: always on")
                self.effort_btn.setToolTip("This model thinks before every answer and its "
                                           "template has no off switch. /explain reasoning")
            else:
                self.effort_btn.setText("◐ THINK: n/a")
                self.effort_btn.setToolTip("This model doesn't think before answering.")
            self.effort_btn.setEnabled(False)
            return
        self.effort_btn.setEnabled(True)
        effort = self.engine.reasoning_effort or "high"
        self.effort_btn.setText(f"◐ THINK: {effort.upper()}")

    def _cycle_effort(self) -> None:
        cur = self.engine.reasoning_effort or "high"
        nxt = EFFORTS[(EFFORTS.index(cur) + 1) % len(EFFORTS)] if cur in EFFORTS else "low"
        self.engine.reasoning_effort = nxt
        self._show_effort()

    # ---------------------------------------------------------------- model picker
    def _show_model(self) -> None:
        prof = self.engine.profile
        name = prof.name if prof is not None else ("none yet" if self.no_model else "Strata")
        if len(name) > 34:
            name = name[:33] + "…"
        self.model_btn.setText(f"⌬ MODEL: {name}")
        self._show_effort()

    def _restore_model(self) -> None:
        """Come back with the model you used last; on a fresh install, the first model in
        your folder. A folder model loads by itself ([llamacpp] autostart); LM Studio and
        Strata wait for you, since they are other programs."""
        self._autostart = None
        try:
            p = models.default_profile(self.cfg)
        except Exception:
            p = None
        if p is None:
            from . import picker
            strata = picker.strata_installed() and "strata" in models.sources(self.cfg)
            if not strata:
                # nothing to run yet: Phosphor's own engine, waiting for a model
                self.no_model = True
                self._show_model()
                self._pending_note = ("No model yet: /start walks you through getting one, "
                                      "or press MODEL.")
            return
        if p.is_lmstudio and not p.api_key:
            p.api_key = self.cfg["lmstudio"].get("api_key", "")
        self._apply_profile(p, p.model)
        if p.is_folder and bool(self.cfg.get("llamacpp", {}).get("autostart", True)):
            self._autostart = p
            self._pending_note = f"Model: {p.name} (Phosphor's own engine), loading..."
        elif p.is_lmstudio:
            self._pending_note = (f"Model: {p.name}, from LM Studio (press MODEL and pick it "
                                  "to load it there, or ⇄ IMPORT it into your folder).")
        else:
            self._pending_note = f"Model: {p.name} (press MODEL and pick it to start it)."

    def _model_clicked(self) -> None:
        if self._load_cancel is not None:  # a load is running: this button is CANCEL LOAD
            self._load_cancel.set()
            self.model_btn.setEnabled(False)
            self.model_btn.setText("… cancelling")
            return
        self._pick_model()

    def _pick_model(self) -> None:
        dlg = ModelPicker(self.cfg, self.engine.profile or models.builtin_profile(self.cfg),
                          self, hw=self.hw, known=self._lm_models,
                          discover=lambda: models.discover_all(self.cfg))
        accepted = dlg.exec() == ModelPicker.Accepted
        if dlg.found_models() is not None:
            self._lm_models = dlg.found_models()
        if not accepted or dlg.chosen is None:
            return
        self.switch_model(dlg.chosen, dlg.free_memory)

    # used by /model and /fit
    def models_scanned(self) -> bool:
        return self._lm_models is not None

    def known_profiles(self) -> list:
        return models.all_profiles(self.cfg, self._lm_models or [])

    def scan_models(self, then=None) -> None:
        if then is not None:
            self._scan_waiters.append(then)
        if self._scanning:
            # the scan under way may have started before what prompted this one (a file
            # that just arrived): run another when it ends, and answer from that
            self._scan_again = True
            return
        self._scanning = True
        self._scan_again = False

        def run():
            self.bridge.models_found.emit(models.discover_all(self.cfg))
        threading.Thread(target=run, daemon=True).start()

    def _on_models_found(self, found) -> None:
        self._lm_models = list(found)
        self._scanning = False
        if getattr(self, "_scan_again", False):
            self.scan_models()  # the waiters get the fresher answer
            return
        if any(p.is_folder for p in self._lm_models):
            self.commands.guide_event("model_found")
        waiters, self._scan_waiters = self._scan_waiters, []
        for then in waiters:
            then()

    # ---------------------------------------------------------------- unload
    def _show_unload(self) -> None:
        if self._unloaded is not None:
            self.unload_btn.setText("↻ RELOAD")
            self.unload_btn.setToolTip(f"Load {self._unloaded.name} again (/reload)")
        else:
            self.unload_btn.setText("⏏ UNLOAD")
            self.unload_btn.setToolTip(
                "Take the model out of memory: its graphics memory and RAM are free for a "
                "game, Resolve or another model. RELOAD brings it back (/unload, /reload).")

    def _unload_clicked(self) -> None:
        if self._unloaded is not None:
            self.reload_model()
        else:
            self.unload_model()

    def unload_model(self, then=None, reason: str = "") -> bool:
        """Free the model's memory and remember it for RELOAD. Phosphor's own engine:
        llama-server stops. LM Studio: its models are unloaded. Strata: its stop command
        runs. Other servers hold their own memory, so this says how to free it there.
        `then(name or None)`
        runs on the GUI thread when it is done. Returns whether anything is unloading."""
        prof = self.engine.profile
        if self._load_cancel is not None:  # loading: stop that instead
            self._load_cancel.set()
            self._note("Load cancelled; nothing is loaded now.", theme.AMBER)
            if then:
                then(None)
            return False
        if self._unloaded is not None:
            self._note(f"{self._unloaded.name} is already unloaded. ↻ RELOAD brings it back.",
                       theme.DIM)
            if then:
                then(None)
            return False
        why = ""
        if prof is None and not self.no_model:
            prof = models.builtin_profile(self.cfg)  # no profile picked yet means Strata
        is_strata = prof is not None and (prof.source == "builtin" or prof.kind == "strata")
        stop_cmd = self.cfg["strata"].get("stop_command")
        if prof is None:
            why = "No model is loaded."
        elif is_strata and self._server_model is None:
            why = "Strata isn't running, so nothing is loaded."
        elif is_strata and not stop_cmd:
            why = ("Phosphor has no command to stop Strata ([strata] stop_command in "
                   "config.toml is empty): stop it where you started it.")
        elif prof.kind == "link":
            why = (f"{prof.name} runs on the other computer, so nothing is loaded here. "
                   "Its own UNLOAD frees it there.")
        elif not (prof.is_folder or prof.is_lmstudio or is_strata):
            why = (f"{prof.name} runs in another program ({prof.url}): unload it there. "
                   "Phosphor only talks to it.")
        elif prof.is_folder and (llamacpp.current is None or not llamacpp.current.running):
            why = f"{prof.name} isn't loaded right now: MODEL loads it."
        if why:
            self._note(why, theme.DIM)
            if then:
                then(None)
            return False
        self.engine.cancel()
        self._unloaded = prof
        self.forget_bench()
        self._show_unload()
        lm, say = self.cfg["lmstudio"], self.bridge.info.emit

        def work():
            if prof.is_folder:
                llamacpp.stop_current()
            elif is_strata:
                done_ = subprocess.run(["bash", "-lc", stop_cmd], capture_output=True,
                                       timeout=60, stdin=subprocess.DEVNULL, text=True)
                if done_.returncode != 0:
                    raise RuntimeError((done_.stderr or done_.stdout or "").strip()[-200:]
                                       or f"the stop command ended with {done_.returncode}")
                self.bridge.strata_stopped.emit()
            else:
                models.unload_all(lm["url"], say, prof.api_key or lm.get("api_key", ""))
            return prof.name

        def done(result):
            self._server_model = None
            self._poll_server()
            self._refresh_pages()
            if isinstance(result, Exception):
                self._unloaded = None
                self._show_unload()
                self._note(f"Unloading {prof.name} failed: {result}", theme.AMBER)
            else:
                self._note(f"Unloaded {prof.name}" + (f" {reason}" if reason else "")
                           + ": its memory is free. ↻ RELOAD (or /reload) brings it back.",
                           theme.GREEN)
            if then:
                then(None if isinstance(result, Exception) else result)
        self.run_bg(work, done)
        return True

    def reload_model(self) -> None:
        prof = self._unloaded
        if prof is None:
            self._note("Nothing was unloaded. MODEL picks a model.", theme.DIM)
            return
        self._unloaded = None
        self._show_unload()
        self.switch_model(prof)

    def switch_model(self, profile, free_memory: bool = True) -> None:
        from .. import pictures
        hint = getattr(profile, "family_hint", "")
        if (profile.is_folder and profile.not_chat
                and pictures.family_of(profile.arch, profile.path, hint) is not None):
            self.pictures.open_model(profile.path, profile.arch, hint)  # a picture model: CH6
            return
        pic_engine = None
        if self.pictures.engine is not None and self.pictures.engine.running():
            # the picture engine would keep its model in graphics memory, and llama.cpp
            # would put the chat model's layers in system RAM around it. It is stopped in
            # the load's own thread, which then waits until the card has really let go:
            # loading straight after the process ended ran out of memory
            pic_engine, self.pictures.engine = self.pictures.engine, None
            self._note("Stopping the picture engine to free the card for the chat model.",
                       theme.DIM)
        lm = self.cfg["lmstudio"]
        if profile.is_lmstudio and not profile.api_key:
            profile.api_key = lm.get("api_key", "")
        cancel = threading.Event()
        self._load_cancel = cancel
        self.model_btn.setText("✕ CANCEL LOAD")
        self.model_btn.setToolTip("Stop loading this model and stay on what you had "
                                  "(also Ctrl+C or HUSH)")
        self._note(f"Switching to {profile.name}...  (CANCEL LOAD stops it)", theme.DIM)
        say = self.bridge.info.emit
        strata = self.cfg["strata"]

        if profile.is_folder and not self.term.running:
            self._ch1_engine = True  # CH1 shows llama-server's log while it loads

        def run():
            model_id = None
            try:
                if pic_engine is not None:
                    pid = pic_engine.pid()
                    pic_engine.stop()
                    if not pictures.wait_card_released(pid):
                        say("The picture engine has stopped but the card hasn't let go of "
                            "its memory yet; loading anyway.")
                if not profile.is_folder and free_memory and llamacpp.stop_current():
                    say("Stopped Phosphor's llama-server to free GPU memory.")
                if profile.source == "builtin":
                    if free_memory and models.server_ids(lm["url"]) is not None:
                        models.unload_all(lm["url"], say, lm.get("api_key", ""))
                    ids = models.server_ids(profile.url)
                    if ids is None:
                        ids = self._start_strata_and_wait(profile, say, cancel)
                    model_id = (models.resolve_model_id(profile, ids) if ids
                                else profile.model if ids is not None else None)
                else:
                    cmd = strata.get("stop_command")
                    if (free_memory and cmd and profile.kind != "link"
                            and profile.url.rstrip("/") != strata["url"].rstrip("/")
                            and models.server_ids(strata["url"]) is not None):
                        say("Stopping Strata to free GPU memory...")
                        subprocess.run(["bash", "-lc", cmd], capture_output=True, timeout=30,
                                       stdin=subprocess.DEVNULL)
                        self.bridge.strata_stopped.emit()
                    if (profile.is_folder and free_memory
                            and models.server_ids(lm["url"]) is not None):
                        models.unload_all(lm["url"], say, lm.get("api_key", ""))
                    model_id = models.prepare(
                        profile, say,
                        unload_others=free_memory and bool(lm.get("unload_others", True)),
                        cfg=self.cfg, hw=self.hw, on_line=self.bridge.engine_line.emit,
                        cancel=cancel)
            except Exception as exc:  # a failed switch must leave the old model working
                self.bridge.error.emit(f"could not switch model: {exc}")
                model_id = None
            self.bridge.model_ready.emit(profile, model_id)
        threading.Thread(target=run, daemon=True).start()

    def _start_strata_and_wait(self, profile, say, cancel) -> list | None:
        """(worker thread) Start Strata on CH1 and wait until it answers. Returns its
        model ids, or None when it didn't start (the reason is said)."""
        asked, answer = threading.Event(), {}

        def start():
            answer["why"] = self._start_strata_monitor()
            asked.set()
        self.bridge.call.emit(start)
        if not asked.wait(15):
            say("Strata could not be started: Phosphor's window didn't answer.")
            return None
        if answer["why"]:
            say(answer["why"])
            return None
        say("Starting Strata (CH1 shows it). The first start loads its model, which can "
            "take a minute or two...")
        limit = float(self.cfg["strata"].get("start_timeout", 600))
        began = time.monotonic()
        next_word = 30.0
        while time.monotonic() - began < limit:
            if cancel.is_set():
                return None
            waited = time.monotonic() - began
            if waited >= next_word:  # say how it is going, every 30 s, in its own words
                next_word += 30.0
                last = self.term.last_line(80)
                say(f"Strata is still starting ({waited:.0f} s)"
                    + (f". It last said: {last}" if last else "; it hasn't printed anything yet."))
            ids = models.server_ids(profile.url)
            if ids is not None:
                return ids
            if time.monotonic() - began > 3 and not self.term.running:
                say("Strata stopped before it was ready: CH1 shows what it said. Is Strata "
                    "installed?")
                return None
            time.sleep(0.5)
        say(f"Strata didn't answer at {profile.url} within {limit:.0f} s.")
        return None

    def _on_model_ready(self, profile, model_id) -> None:
        try:
            self._model_ready(profile, model_id)
        finally:
            hooks, self._model_hooks = self._model_hooks, []
            for hook in hooks:  # /bench all waits for each load
                hook(profile, model_id)

    def _model_ready(self, profile, model_id) -> None:
        was_cancelled = self._load_cancel is not None and self._load_cancel.is_set()
        self._load_cancel = None
        self.model_btn.setEnabled(True)
        self.model_btn.setToolTip("Choose a model: your Phosphor folder first (GET STARTER, "
                                  "IMPORT) and other engines on their tabs")
        self._show_model()
        if model_id is None and was_cancelled:
            self._note(f"Load cancelled. Staying on "
                       f"{self._staying_on()}.",
                       theme.AMBER)
            return
        if model_id is None:
            self._note(f"{profile.name} is not available; staying on "
                       f"{self._staying_on()}.",
                       theme.AMBER)
            return
        self._apply_profile(profile, model_id)
        models.set_active(profile)
        self._unloaded = None
        self._show_unload()
        self._last_turn = {}
        self.forget_bench()  # its numbers were another model's (or another card's)
        if profile.is_folder:
            QTimer.singleShot(0, lambda: self.commands.guide_event("folder_model_ready"))
        self._refresh_pages()
        web = "tools on" if profile.tools else "tools off"
        self._note(f"Now talking to {profile.name} (personality {profile.resolved_persona()}, "
                   f"{web}, temperature {profile.temperature:g}). Conversation memory was "
                   "cleared.", theme.GREEN)
        self._poll_server()

    def _staying_on(self) -> str:
        """What is really answering after a load that didn't happen: the model before it,
        or nothing, if that one was unloaded (for CH6, say) or never loaded."""
        prof = self.engine.profile
        if prof is None:
            return "Strata"
        if self._unloaded is not None or (prof.is_folder and (
                llamacpp.current is None or not llamacpp.current.running)):
            return ("nothing: no model is loaded now (MODEL picks one"
                    + (", ↻ RELOAD brings back " + self._unloaded.name
                       if self._unloaded is not None else "") + ")")
        return prof.name

    def _apply_profile(self, profile, model_id) -> None:
        self.no_model = False
        self.engine.apply_profile(profile, model_id)
        if self.task:  # the job you picked carries over to the new model
            self.set_task(self.task, say=False)
        if self.character is not None:  # and so does the character
            self.use_character(self.character, say=False, opening=False)
        self.client = self.engine.client
        self._show_tools()
        self._stats["ctx_tokens"] = 0
        self._show_ctx()
        self._show_model()

    def cancel_all(self) -> None:
        """Ctrl+C and HUSH: stop the answer, and a /compare if one is running."""
        self.engine.cancel()
        if self._load_cancel is not None:
            self._load_cancel.set()
        if getattr(self, "_llama_job", None) is not None:
            self._llama_job.set()
        if self._comparing and self._compare_cancel is not None:
            self._compare_cancel.set()
        if getattr(self, "_drawing", None) is not None:
            self._drawing.set()
        if getattr(self, "_sums_cancel", None) is not None:
            self._sums_cancel.set()
        if self.bench_all is not None:
            self.bench_all.stop()
        self.pictures.cancel()

    def _forget(self) -> None:
        self.engine.clear_history()
        self._stats["ctx_tokens"] = 0
        self._show_ctx()
        self._note("Conversation memory cleared.", theme.DIM)

    # ---------------------------------------------------------------- helpers for /commands
    def current_model_name(self) -> str:
        prof = self.engine.profile
        if prof is not None and prof.source != "builtin":
            return prof.name
        return self._server_model or self.client.model or ""

    def server_online(self) -> bool:
        return self._server_model is not None

    def engine_name(self) -> str:
        """strata | llamacpp | lmstudio | openai | none: who is serving the model."""
        prof = self.engine.profile
        if prof is None and self.no_model:
            return "none"
        if prof is None or prof.source == "builtin" or prof.kind == "strata":
            return "strata"
        if prof.is_folder:
            return "llamacpp"
        if prof.is_lmstudio:
            return "lmstudio"
        return "openai"

    def device_label(self) -> str:
        prof = self.engine.profile
        srv = llamacpp.current
        if prof is not None and prof.is_folder:
            if srv is not None and srv.running:
                devs = srv.report.devices()
                mtp = " +MTP" if "draft-mtp" in (srv.cmd or []) else ""  # kept in bench.csv
                return (",".join(devs) if devs else "CPU") + mtp
            return llamacpp.describe_device(prof.device, self.hw.gpus)
        return ""

    def model_folders(self) -> list:
        return models.model_folders(self.cfg)

    def run_bg(self, work, then=None) -> None:
        """work() on a thread, then(result) back on the GUI thread."""
        def run():
            try:
                result = work()
            except Exception as exc:
                result = exc
            if then is not None:
                self.bridge.call.emit(lambda: then(result))
        threading.Thread(target=run, daemon=True).start()

    def context_limit(self) -> int:
        """The model's context size in tokens, when it can be known (0 = unknown)."""
        prof = self.engine.profile
        if prof is not None and prof.source != "builtin":
            return int(prof.context or 0)
        m = re.search(r"--context\s+(\d+)\s*([kK]?)\b", strata_command(self.cfg, self.hw))
        return int(m.group(1)) * (1024 if m.group(2) else 1) if m else 0

    def _show_ctx(self) -> None:
        used, limit = self._stats["ctx_tokens"], self.context_limit()
        if not used:
            self.ctx_label.setText("")
            return
        text = f"CTX ≈ {_k(used)}" + (f" / {_k(limit)}" if limit else "")
        full = limit and used > 0.8 * limit
        self.ctx_label.setText(text + ("  (nearly full: /forget)" if full else ""))
        self.ctx_label.setStyleSheet(f"color: {theme.AMBER if full else theme.DIM};")

    def session_stats(self) -> dict:
        st = self._stats
        return {"questions": st["questions"], "answers": st["answers"],
                "avg_tok_s": sum(st["tok_s"]) / len(st["tok_s"]) if st["tok_s"] else None,
                "avg_first": sum(st["first"]) / len(st["first"]) if st["first"] else None,
                "tokens": st["tokens"], "lookups": st["lookups"], "files": st["files"],
                "ctx_tokens": st["ctx_tokens"]}

    def on_document(self, doc) -> None:
        self._stats["files"] += 1
        self.session.append(("file", f"{doc.name} ({doc.words:,} words)"))
        self._append(("\n" if self.log.document().characterCount() > 1 else "")
                     + f"FILE › {doc.name} ({doc.words:,} words) goes with your next "
                       "question\n", theme.AMBER, italic=True)

    def transcript_text(self) -> str:
        if not any(role == "user" for role, _ in self.session):
            return ""
        prof = self.engine.profile
        persona = prof.resolved_persona() if prof is not None else "assistant"
        return transcript_markdown(self.session, self.current_model_name(), persona)

    def save_transcript(self, name: str | None = None) -> Path | None:
        text = self.transcript_text()
        if not text:
            return None
        folder = transcript_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stem = name or datetime.now().strftime("phosphor-%Y-%m-%d-%H%M")
        path = folder / (stem if stem.endswith(".md") else stem + ".md")
        path.write_text(text)
        return path

    def _complete(self, buffer: str) -> None:
        line, options = self.commands.complete(buffer)
        if options:
            self.term.chat_print("  ".join(options[:60]), "note")
        self.term.set_chat_buffer(line)

    def _greet(self) -> None:
        """First run: the guided start on CH2. After an upgrade: what is new, once.
        Every other run: a small tip, and a nudge while the guide has steps left."""
        for problem in self.cfg.get("_problems") or []:
            # a slip in config.toml never stops the start; it is said, in red, once
            self._note(f"Settings: {problem}.", theme.RED)
        marker = DATA_DIR / "welcomed"
        seen = statefile.read_text(marker).strip()
        if not seen:
            self.term.show_channel("chat")
            self.term.chat_print("## WELCOME TO PHOSPHOR\nEverything here runs on this "
                                 "computer. Seven small steps get you from nothing to a model "
                                 "you have measured and understand. /tour explains the parts.",
                                 "help")
            self.commands.cmd_start("")
        elif seen != __version__ and seen.split(".")[:2] != __version__.split(".")[:2]:
            self.term.chat_print(WHATS_NEW, "help")
        elif self.guide.active and self.guide.done:
            step = self.guide.current()
            self.term.chat_print(f"TIP: you are on step {firstrun.STEPS.index(step) + 1} of "
                                 f"/start: {step.title.lower()}.", "note")
        else:
            self.term.chat_print("TIP: " + learn.tip_of_the_day(date.today().toordinal()),
                                 "note")
        if seen != __version__:
            with contextlib.suppress(OSError):
                statefile.write(marker, f"{__version__}\n")
        QTimer.singleShot(1500, self._voice_licence_note)
        QTimer.singleShot(2500, self._offer_searxng)
        from .. import desktop
        app = desktop.appimage()
        if app is not None:  # the menu entry and the link follow the AppImage if it moved
            try:
                moved = desktop.refresh(app, __version__)
            except OSError:
                moved = []
            for line in moved:
                self.term.chat_print("MENU: " + line + ".", "note")
        needs = self.commands.setup_needs()
        # One question at a time at a start: the welcome, then the set-up offer, then the
        # notice about the web tools, which waits while this is set. (Up to 0.20.0 the
        # notice opened on top of the welcome a tenth of a second after it: seen with the
        # packaged app on GNOME's and on KDE's compositor, a first start on each.)
        self._first_questions = True

        def after_welcome() -> None:
            offer = False
            try:
                if not howinstalled.fetches_engines():  # a distribution's package
                    if not llamacpp.server_binary(self.cfg):
                        self._note(howinstalled.engine_hint(), theme.AMBER)
                    offer = bool(needs)  # the voice: a file to read from, not a program
                elif needs and howinstalled.self_contained():  # the RPM and the AppImage
                    offer = True
                elif needs and any(k == "engine" for k, _ in needs):
                    self.term.chat_print("The engine (llama.cpp) isn't here yet: /setup "
                                         "fetches it.", "note")
            finally:
                if offer:  # offer_setup says when it has been answered
                    QTimer.singleShot(300, lambda: self.offer_setup(needs))
                else:
                    self._first_questions = False
        from . import welcomedlg
        if welcomedlg.ENABLED and (not seen or (app is not None and not desktop.asked())):
            # the view question only on a true first start (and /welcome): someone who has
            # used Phosphor already keeps the view they have
            QTimer.singleShot(400, lambda: self.show_welcome(then=after_welcome,
                                                             ask_view=not seen))
        else:
            after_welcome()

    # ---------------------------------------------------------------- the welcome screen
    def show_welcome(self, then=None, ask_view: bool = True) -> None:
        """Where are your models (and, on the AppImage, the menu entry). Not modal for the
        whole app: it opens over the window and the answer arrives in _welcome_done."""
        from .. import desktop
        from .welcomedlg import WelcomeDialog
        old = getattr(self, "_welcome", None)
        if old is not None and old.isVisible():
            old.raise_()
            return
        added = [f for f in models.load_state().get("folders") or []]
        # a new user starts with Just chat picked; /welcome later shows the view in use
        view = getattr(self, "view", "full") if saved_view_chosen() else "simple"
        dlg = self._welcome = WelcomeDialog(self, llamacpp.DEFAULT_FOLDER, desktop.appimage(),
                                            start_in=Path(added[0]) if added else None,
                                            view=view if ask_view else None)
        dlg.finished.connect(lambda result: self._welcome_done(dlg, result, then))
        dlg.open()

    def _welcome_done(self, dlg, result: int, then=None) -> None:
        from .. import desktop
        say = lambda text: self.term.chat_print(text, "note")  # noqa: E731
        if result != QDialog.DialogCode.Accepted.value:
            say("Nothing changed. /welcome asks again; /folder add PATH adds a models folder.")
            desktop.mark_asked({"skipped": True}, __version__)
        else:
            choice = dlg.choice()
            self.apply_welcome(choice)
            desktop.mark_asked(choice, __version__)
            if choice.get("view"):
                self.set_view(choice["view"])
        self._welcome = None
        if then is not None:
            then()

    def apply_welcome(self, choice: dict) -> None:
        from .. import desktop
        say = lambda text: self.term.chat_print(text, "note")  # noqa: E731
        folder = choice.get("folder")
        if folder:
            p = Path(folder)
            if p in self.model_folders():
                say(f"MODELS: {p} is already one of your folders.")
            else:
                models.add_folder(p)
                from .welcomedlg import count_models
                n, size = count_models(p)
                say(f"MODELS: added {p}: {n} model{'s' if n != 1 else ''} "
                    f"({size / 1e9:.1f} GB). MODEL lists them once the scan is done.")
            self._lm_models = None
            self.folder_watch.refresh()
            self.scan_models()
        else:
            llamacpp.ensure_default_folder()
            say(f"MODELS: your models folder is {llamacpp.DEFAULT_FOLDER}. /folder open "
                "shows it; /get fetches a small free model.")
        app = desktop.appimage()
        if app is None:
            return
        lines = []
        try:
            if choice.get("menu"):
                lines += desktop.add_menu(app, __version__)
            if choice.get("command"):
                lines += desktop.add_command(app)
        except OSError as exc:
            lines.append(f"could not write it: {exc}")
        for line in lines:
            say("MENU: " + line + ".")

    def _offer_searxng(self) -> None:
        """Once: a SearXNG is running on this computer and searches still go to DuckDuckGo,
        so say it can be used. Only 127.0.0.1 is asked; nothing is switched by itself."""
        from .. import tools as tools_mod
        marker = DATA_DIR / "searxng-offered"
        if marker.exists() or tools_mod.search_engine()[0] == "searxng":
            return

        def look() -> bool:
            return tools_mod.searxng_answers()

        def told(running) -> None:
            if running is not True:
                return
            with contextlib.suppress(OSError):
                statefile.write(marker, __version__ + "\n")
            self.term.chat_print(f"SEARCH: a SearXNG is running on this computer "
                                 f"({tools_mod.SEARXNG_URL}). /search searxng sends web "
                                 "searches there instead of DuckDuckGo: no limit on how "
                                 "often, and no one engine sees them all.", "note")
        self.run_bg(look, told)

    def _voice_licence_note(self, tries: int = 6) -> None:
        """Say so, once per start, when the voice speaking was trained on recordings that
        aren't free to use (Lessac, the default before 0.12). The voice loads in the
        background, so look again for a while."""
        from .. import voices
        tts = self.engine.tts
        if tts is None:
            if tries > 0 and self.cfg["tts"]["backend"] != "none":
                QTimer.singleShot(3000, lambda: self._voice_licence_note(tries - 1))
            return
        name = getattr(tts, "name", "")
        lic = voices.piper_licence(Path(name + ".onnx")) if name else None
        if lic is not None and not lic.ok:
            self.term.chat_print(f"VOICE: {name} is speaking. {lic.note} /voice kokoro "
                                 "switches to Kokoro (Apache-2.0, free for anything).", "note")

    def offer_setup(self, needs: list) -> None:
        """The AppImage's first start: one question, then everything is fetched."""
        lines = "\n".join(f"• {what}" for _, what in needs)
        box = QMessageBox(self)
        box.setWindowTitle("Set up Phosphor")
        box.setText("Phosphor needs a few things once before it can talk:")
        box.setInformativeText(f"{lines}\n\nNothing else is sent, now or later. Whisper "
                               "fetches its own model the first time you speak.")
        go = box.addButton("SET UP", QMessageBox.AcceptRole)
        box.addButton("LATER", QMessageBox.RejectRole)
        try:
            box.exec()
        finally:
            self._first_questions = False  # the web notice may come now
        if box.clickedButton() is go:
            self.term.show_channel("chat")
            self.commands.cmd_setup("")
        else:
            self.term.chat_print("Later, then: /setup fetches them whenever you like.", "note")

    # ---------------------------------------------------------------- drag and drop
    def dragEnterEvent(self, event) -> None:
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        """A .gguf dropped on the window goes into your models folder; any other file is
        read for the model (/read)."""
        files = [u.toLocalFile() for u in event.mimeData().urls()
                 if isinstance(u, QUrl) and u.isLocalFile()]
        models_in = [f for f in files if f.lower().endswith(".gguf")]
        if models_in:
            self.add_models_to_folder(models_in)
        for path in files:
            if path in models_in:
                continue
            if self.cfg["ui"].get("crt_follow", True):
                self.term.show_channel("chat")
            self.term.chat_print(f"> /read {path}", "command")
            self.commands.read_file(path)

    # ---------------------------------------------------------------- the models folder
    def models_folder(self) -> Path:
        folders = models.model_folders(self.cfg)
        return Path(os.path.expanduser(str(folders[0]))) if folders else llamacpp.DEFAULT_FOLDER

    def add_models_to_folder(self, paths: list[str]) -> None:
        """Put dropped .gguf files into the models folder. A hard link when it is on the
        same drive (instant, no extra space, and deleting the original later is fine),
        else a copy. The folder watch announces them when they have arrived."""
        dest_dir = self.models_folder()
        roots = [Path(os.path.expanduser(str(f))).resolve() for f in models.model_folders(self.cfg)]
        from . import picker
        todo = []
        for p in paths:
            src = Path(p)
            try:
                size = src.stat().st_size
            except OSError as exc:
                self._note(f"Can't add {src.name}: {exc.strerror or exc}.", theme.RED)
                continue
            if any(src.resolve().is_relative_to(r) for r in roots):
                self._note(f"{src.name} is already in your models folder.", theme.DIM)
                continue
            dest = dest_dir / src.name
            if dest.exists() and dest.stat().st_size == size:
                self._note(f"{src.name} is already in your models folder.", theme.DIM)
                continue
            n = 2
            while dest.exists():  # a different file with the same name: never overwrite it
                dest = dest_dir / f"{src.stem}-{n}{src.suffix}"
                n += 1
            todo.append((src, dest))
        if not todo:
            return
        self.term.show_channel("chat")
        self.term.chat_print("Adding to your models folder: "
                             + ", ".join(s.name for s, _ in todo)
                             + f"  → {picker.home_short(dest_dir)}", "note")

        def run():
            for src, dest in todo:
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        os.link(src, dest)
                        how = "linked (same drive: no extra space used)"
                    except OSError:
                        part = dest.with_name("." + dest.name + ".part")
                        total = max(1, src.stat().st_size)
                        done, last = 0, 0.0
                        try:
                            with open(src, "rb") as fi, open(part, "wb") as fo:
                                while True:
                                    chunk = fi.read(8 << 20)
                                    if not chunk:
                                        break
                                    fo.write(chunk)
                                    done += len(chunk)
                                    if time.monotonic() - last > 1.0:
                                        last = time.monotonic()
                                        pct = 100 * done // total
                                        self.bridge.call.emit(
                                            lambda n=src.name, pct=pct:
                                            self.statusBar().showMessage(
                                                f"Copying {n}: {pct}%", 3000))
                            statefile.sync_file(part)
                            os.replace(part, dest)
                        except OSError:
                            # a full disk: don't leave half a model hidden in the folder
                            with contextlib.suppress(OSError):
                                part.unlink()
                            raise
                        how = "copied"
                    self.bridge.call.emit(lambda n=src.name, how=how: self.statusBar()
                                          .showMessage(f"{n} {how} into your models folder.",
                                                       6000))
                except OSError as exc:
                    self.bridge.call.emit(lambda n=src.name, e=exc: self._note(
                        f"Could not add {n}: {e}", theme.RED))
            self.bridge.call.emit(lambda: self.folder_watch.refresh())
        threading.Thread(target=run, daemon=True).start()

    def _on_models_added(self, paths: list) -> None:
        import re as _re
        paths = [p for p in paths if "mmproj" not in Path(p).name.lower()
                 and not (_re.search(r"-(\d{5})-of-\d{5}\.gguf$", p)
                          and not _re.search(r"-00001-of-\d{5}\.gguf$", p))]
        if not paths:
            return

        def announce():
            from .. import compat
            profs = self.known_profiles()
            exe = llamacpp.server_binary(self.cfg)
            lines, ready = [], None
            for path in paths:
                prof = next((p for p in profs if p.path == path), None)
                if prof is None:
                    continue
                verdict = compat.check_profile(prof, exe)
                size = f"{prof.size_gb:.1f} GB" if prof.size_gb else ""
                head = "  ".join(x for x in (prof.name, size, prof.arch) if x)
                if verdict:
                    lines.append(f"  ✗ {head}\n      {verdict.short}: {verdict.why}")
                else:
                    lines.append(f"  ✓ {head}\n      ready: /model {profs.index(prof) + 1} "
                                 "or MODEL loads it")
                    ready = ready or prof
            if not lines:
                return
            self.term.chat_print("## NEW IN YOUR MODELS FOLDER\n" + "\n".join(lines), "help")
            self.statusBar().showMessage(f"{len(lines)} new model(s) in your folder.", 6000)
            if ready is not None and self.no_model:
                self.term.chat_print(f"No model was loaded, so Phosphor loads {ready.name} now.",
                                     "note")
                self.switch_model(ready)
        self.scan_models(then=announce)

    def _on_models_removed(self, paths: list) -> None:
        names = [Path(p).name for p in paths if "mmproj" not in Path(p).name.lower()]
        if names:
            self._note("Gone from your models folder: " + ", ".join(names), theme.DIM)
        self.scan_models()

    STATUS = {"loading": "loading…", "listening": "listening", "hearing": "hearing you",
              "transcribing": "transcribing…", "thinking": "thinking…",
              "searching": "searching…", "speaking": "speaking"}

    def _llama_pid(self) -> int | None:
        srv = llamacpp.current
        proc = getattr(srv, "proc", None) if srv is not None and srv.running else None
        return getattr(proc, "pid", None)

    def _external_engine(self, path: str):
        """The other engine's process (LM Studio, Strata...) that has the model file
        `path`: residency.EngineUse, or None. The last one found; looked for again in the
        background when the model changed or every 10 s, so the window never waits."""
        if not path:
            return None
        from .. import residency
        cached = getattr(self, "_engine_use", None)
        key, when, use = cached if cached else (None, 0.0, None)
        stale = key != path or time.monotonic() - when > 10.0
        if stale and not getattr(self, "_engine_use_busy", False):
            self._engine_use_busy = True
            pid = use.pid if (use is not None and key == path) else None

            def look():
                # the one found last time, if it still has the file: cheap
                if pid is not None:
                    again = residency.uses(pid, path)
                    if again is not None:
                        return again
                return residency.find_engine(path)

            def done(r) -> None:
                self._engine_use_busy = False
                self._engine_use = (path, time.monotonic(),
                                    r if isinstance(r, residency.EngineUse) else None)
            self.run_bg(look, done)
        return use if key == path else None

    def _engine_pid(self) -> int | None:
        """The process answering: Phosphor's own llama-server for a folder model, else the
        other engine's process that has the model file (found in the background)."""
        prof = self.engine.profile
        if prof is not None and prof.is_folder:
            return self._llama_pid()
        use = self._external_engine(self._model_file())
        return use.pid if use is not None else None

    def _on_state(self, state: str) -> None:
        # what the engine reads from the drive while it answers: at "thinking" the count
        # starts, and the answer's end (_on_turn_done) takes the difference
        pid = self._engine_pid()  # for another engine: found ahead of the first answer
        if state in ("thinking", "THINK", "think") and getattr(self, "_io_start", None) is None:
            from .. import residency
            got = residency.read_bytes(pid)
            self._io_start = (pid, got, time.monotonic()) if got is not None else None
        self.lamps.set_state(state)
        self.term.set_chat_status(self.STATUS.get(state, ""))

    def eventFilter(self, obj, event) -> bool:
        et = event.type()
        if (et == QEvent.KeyPress and event.modifiers() & Qt.AltModifier
                and event.key() in (Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4, Qt.Key_5,
                                    Qt.Key_6, Qt.Key_7, Qt.Key_8)):
            self.term.show_channel({Qt.Key_1: "strata", Qt.Key_2: "chat", Qt.Key_3: "stats",
                                    Qt.Key_4: "experts", Qt.Key_5: "vram",
                                    Qt.Key_6: "pictures", Qt.Key_7: "manual",
                                    Qt.Key_8: "cast"}[event.key()])
            return True
        if et in (QEvent.KeyPress, QEvent.KeyRelease) and event.key() == Qt.Key_F9:
            if not event.isAutoRepeat():
                if et == QEvent.KeyPress:
                    self.ptt_btn.setDown(True)
                    self.engine.ptt_press()
                else:
                    self.ptt_btn.setDown(False)
                    self.engine.ptt_release()
            return True
        return super().eventFilter(obj, event)

    # ---------------------------------------------------------------- transcript
    def _append(self, text: str, color: str, italic: bool = False, bold: bool = False) -> None:
        cur = self.log.textCursor()
        cur.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        fmt.setFontItalic(italic)
        fmt.setFontWeight(QFont.Bold if bold else QFont.Normal)
        cur.insertText(text, fmt)
        self.log.setTextCursor(cur)
        self.log.ensureCursorVisible()

    def watch_for_stalls(self) -> None:
        """Record every time this window stops responding for a second or more, with the
        line of code it was stuck on (journal.StallWatch). /bug puts them in its report.
        Started by phosphor's main(); the window's own thread beats four times a second."""
        if getattr(self, "stall_watch", None) is not None:
            return
        told = {"at": 0.0}

        def stalled(rec):  # on the watching thread: say it once the window is back
            if rec["seconds"] < 2 or time.monotonic() - told["at"] < 60:
                return
            told["at"] = time.monotonic()
            self.bridge.call.emit(lambda: self._note(
                f"Phosphor stopped responding for {rec['seconds']:.0f} s just now. ⚑ BUG "
                "REPORT (or /bug) saves what it was doing, so it can be fixed.", theme.AMBER))
        self.stall_watch = journal.StallWatch(on_stall=stalled).start()
        self._beat_timer = QTimer(self)
        self._beat_timer.timeout.connect(self.stall_watch.beat)
        self._beat_timer.start(250)

    def _note(self, msg: str, color: str) -> None:
        journal.add("error" if color == theme.RED else "note", msg)
        self._append(("\n" if self.log.document().characterCount() > 1 else "") + f"// {msg}\n",
                     color, italic=True)
        self._section = None
        self.term.chat_event("note", msg, color == theme.RED)

    def _on_user_text(self, text: str) -> None:
        journal.keep_out(text)  # spoken words too
        self._turn_chars = {"thought": 0, "answer": 0}
        self._stats["questions"] += 1
        self.session.append(("user", text))
        self._answer_open = False
        self._append(("\n" if self.log.document().characterCount() > 1 else "") + "YOU › ",
                     theme.AMBER, bold=True)
        self._append(text + "\n", theme.LOG_YOU)
        self._section = None
        self.term.chat_event("user", text)
        if self.cfg["ui"].get("crt_follow", True):
            self.term.show_channel("chat")

    def _write(self, kind: str, text: str) -> None:
        if kind in self._turn_chars:
            self._turn_chars[kind] += len(text)
        if kind == "answer":
            if self._answer_open and self.session and self.session[-1][0] == "assistant":
                self.session[-1] = ("assistant", self.session[-1][1] + text)
            else:
                self.session.append(("assistant", text))
                self._answer_open = True
        if kind == "answer" or self.cfg["ui"].get("crt_thoughts", True):
            self.term.chat_event(kind, text)
        if self._section != kind:
            if kind == "thought":
                self._append("THINK › ", theme.DIM, bold=True)
            else:
                if self._section == "thought":
                    self._append("\n", theme.DIM)
                self._append("AI › ", theme.GREEN, bold=True)
            self._section = kind
        if kind == "thought":
            self._append(text, theme.LOG_THOUGHT, italic=True)
        else:
            self._append(text, theme.LOG_AI)

    def _on_tool_call(self, name: str, args) -> None:
        detail = " · ".join(str(v) for v in args.values()) if isinstance(args, dict) else str(args)
        self._stats["lookups"] += 1
        self.session.append(("tool", f"{name}: {detail}"))
        self._answer_open = False
        if self._section == "answer":
            self._append("\n", theme.DIM)
        self._append("WEB › ", theme.LOG_WEB, bold=True)
        self._append(f"{name}: {detail}\n", theme.LOG_WEB_DETAIL)
        self._section = None
        self.term.chat_event("tool_call", name, args if isinstance(args, dict) else {"": args})

    def _on_tool_result(self, name: str, result: str) -> None:
        first = next((ln.strip() for ln in result.splitlines() if ln.strip()), "")
        n = sum(1 for ln in result.splitlines() if ln.startswith("["))
        if result.startswith("Error"):
            self._append(f"   ↳ {first}\n", theme.RED, italic=True)
            self.term.chat_event("tool_result", first, True)
        else:
            summary = f"{n} result{'s' if n != 1 else ''} · {first}" if n else first
            self._append(f"   ↳ {summary[:110]}\n", theme.DIM, italic=True)
            self.term.chat_event("tool_result", summary[:160], False)
        self._section = None

    def _on_picture(self, pic) -> None:
        """A picture arrived (the model's generate_image, or /image): a preview on CH2,
        where it was saved in the log."""
        from PySide6.QtGui import QImage
        self.last_picture = pic
        where = str(pic.path).replace(str(Path.home()), "~", 1)
        self._append("IMG › ", theme.LOG_WEB, bold=True)
        self._append(f"{where}\n", theme.LOG_WEB_DETAIL)
        self.session.append(("tool", f"picture: {where}"))
        img = QImage(str(pic.path))
        caption = (f"{pic.server.label}" + (f" · {pic.model}" if pic.model else "")
                   + f" · {pic.seconds:.0f} s · {where}   (/image opens it)")
        self.simple.add_media(pic.path, caption)
        if img.isNull():
            self.term.chat_event("tool_result", caption, False)
            return
        self.term.chat_event("picture", picture_cells(img, 48), caption)

    def _local_picture_queue(self):
        """(any thread) For the model's generate_image: a function that queues a picture
        for CH6's engine, or None when there's no picture model (or CH6 can't choose)."""
        pics = self.pictures
        found = pics.picture_models()
        if pics.model is None and len(found) != 1:
            return None  # none, or several and none chosen yet: the image server, if any

        def queue(prompt: str) -> None:
            self.bridge.call.emit(lambda: self._queued_pictures.append(prompt))
        return queue

    def _draw_queued_picture(self) -> None:
        """After the model's turn: draw what it asked for (one at a time)."""
        if not self._queued_pictures or self.pictures.busy:
            return
        item = self._queued_pictures.pop(0)  # a prompt, or (prompt, phone listener)
        if isinstance(item, tuple):
            self.draw_in_chat(*item)
        else:
            self.draw_in_chat(item)

    def draw_in_chat(self, prompt: str, also=None) -> None:
        """A picture asked for in the chat (/image, 🖼, the model's generate_image): CH6's
        engine draws it, it appears in the chat, and if the chat model had to make room
        on the card, it is loaded again afterwards, so the conversation carries on with the
        same model instead of leaving you on nothing (or another model)."""
        if self.pictures.busy:  # one at a time: this one waits for the one being drawn
            self._queued_pictures.append(prompt if also is None else (prompt, also))
            self.picture_reply("note", "Queued: it is drawn after the picture being drawn now.")
            return
        # the chat model to bring back afterwards: the one loaded now, or, when this is the
        # second of several pictures, the one the first picture already made room for
        before = (self.engine.profile if self._unloaded is None
                  else self._reload_after_picture)
        self._reload_after_picture = before

        def reply(kind, *args):
            self.picture_reply(kind, *args)
            if also is not None:  # a phone chat asked for it (Phosphor Link)
                try:
                    also(kind, *args)
                except Exception:
                    pass
            if kind in ("media", "failed"):
                self._after_chat_picture()
        self.pictures.draw(prompt, reply=reply)

    def _after_chat_picture(self) -> None:
        was, self._reload_after_picture = self._reload_after_picture, None
        if self._queued_pictures:  # the model asked for more than one
            QTimer.singleShot(0, self._draw_queued_picture)
            self._reload_after_picture = was
            return
        if was is not None and self._unloaded is not None and self._unloaded is was:
            self._note(f"Picture done: loading {was.name} again, so the chat carries on "
                       "where it was.", theme.DIM)
            self.reload_model()

    def picture_reply(self, kind: str, *args) -> None:
        """What CH6 says about a picture asked for with /image (or the Simple view's 🖼):
        its notes on CH2, and the finished picture or video inline in both views."""
        if kind == "note":
            self.term.chat_print(f"PICTURE: {args[0]}", "note")
            return
        if kind == "failed":
            return  # its note already said why
        if kind != "media":
            return
        from PySide6.QtGui import QImage
        path, seconds = Path(args[0]), float(args[1] if len(args) > 1 else 0)
        where = str(path).replace(str(Path.home()), "~", 1)
        self.session.append(("tool", f"picture: {where}"))
        model = self.pictures.model.stem if self.pictures.model is not None else ""
        caption = f"{model} · {seconds:.0f} s · {where}"
        self.simple.add_media(path, caption)
        img = QImage(str(path))
        if img.isNull():  # a video: CH6 plays it; here, where it is
            self.term.chat_print(f"PICTURE: the video is at {where} (CH6 plays it).", "note")
            return
        # the CRT's cells for CH2 (the Simple view skips "picture": it has the real one)
        self.term.chat_event("picture", picture_cells(img, 48), caption)

    def set_task(self, name: str | None, say: bool = True) -> None:
        """A task button: instructions, temperature, length and thinking for that job.
        None goes back to the model's own settings."""
        if name is not None and name not in models.TASKS:
            return
        if self.character is not None and getattr(self, "_applying_character", False) is False:
            self.clear_character(say=False, restore=False)
        self.task = name
        save_task(name)
        for key, b in self.task_btns.items():
            b.setChecked(key == name)
        prof = self.engine.profile
        if name is None:
            self.engine.update_settings(sampler=None)  # no story sampling outside a story
            base = self.cfg["strata"]
            if prof is not None:
                self.engine.update_settings(system_prompt=models.persona_prompt(prof, self.cfg),
                                            temperature=prof.temperature,
                                            max_tokens=prof.max_tokens)
            else:
                self.engine.update_settings(system_prompt=base["system_prompt"],
                                            temperature=base["temperature"],
                                            max_tokens=base["max_tokens"])
            if prof is None or prof.reasoning:
                self.engine.reasoning_effort = base.get("reasoning_effort") or None
                self._show_effort()
            if say:
                self._note("Task cleared: the model's own personality and settings again.",
                           theme.DIM)
            return
        t = models.TASKS[name]
        self.engine.update_settings(**models.task_settings(name, self.cfg),
                                    sampler=models.story_sampler(self.engine_name())
                                    if name == "story" else None)
        thinks = prof is None or prof.reasoning
        if thinks:
            self.engine.reasoning_effort = t["effort"]
            self._show_effort()
        if say:
            self._note(f"Task: {t['label']}. {t['tip']} (temperature {t['temperature']:g}"
                       + (f", thinking {t['effort']}" if thinks else "") + "). The "
                       "conversation is kept; /system shows the instructions.", theme.DIM)

    # ---------------------------------------------------------------- characters (0.18.0)
    def use_character(self, card, say: bool = True, opening: bool = True) -> None:
        """Talk with a character card: its instructions replace the personality, the
        STORY task's sampling applies, and the turn guard learns the name you play. The
        conversation is kept (NEW STORY in the dialog starts clean). A card in the chat
        mode (CH8's cast) is an ordinary conversation: CHAT's settings, and the date,
        the tools and the manual stay available."""
        from .. import cast, story
        self.character = card
        friend = card.mode == "friend"
        t = models.TASKS["chat" if friend else "story"]
        self._applying_character = True
        try:
            self.task = None
            save_task(None)
            for b in self.task_btns.values():
                b.setChecked(False)
        finally:
            self._applying_character = False
        self.engine.update_settings(system_prompt=story.system_prompt(card),
                                    temperature=0.8 if friend else t["temperature"],
                                    top_p=t["top_p"], max_tokens=t["max_tokens"],
                                    sampler=None if friend else
                                    models.story_sampler(self.engine_name()))
        self.engine.guard_names = story.guard_names(card)
        self.engine.story_active = not friend
        prof = self.engine.profile
        if prof is None or prof.reasoning:
            self.engine.reasoning_effort = t["effort"]
            self._show_effort()
        member = cast.member_of(card)
        statefile.save_json(DATA_DIR / "character.json",
                            {"slug": card.slug, **({"cast": member.id} if member else {})})
        self._show_character()
        if say:
            if member is not None:
                self._note(f"Talking with {card.name}, {member.line[0].lower()}"
                           f"{member.line[1:]}: a character played by the model you have "
                           "loaded. /cast off gives the model back its own voice.",
                           theme.DIM)
            else:
                self._note(f"Character: {card.name} ({story.MODES[card.mode]}"
                           + (f", you play {card.you_name}" if card.you_name and
                              card.mode == "roleplay" else "") + "). /system shows what the "
                           "model is told; CHARACTER edits it.", theme.DIM)
        if opening and card.opening.strip() and not self.engine.history:
            self.engine.history.append({"role": "assistant", "content": card.opening.strip()})
            self.session.append(("ai", card.opening.strip()))
            self.term.chat_event("answer", card.opening.strip())
            self.term.chat_event("done", "")

    def clear_character(self, say: bool = True, restore: bool = True) -> None:
        if self.character is None:
            return
        name = self.character.name
        self.character = None
        self.engine.guard_names = ()
        self.engine.story_active = False
        try:
            (DATA_DIR / "character.json").unlink(missing_ok=True)
        except OSError:
            pass
        if restore:
            self.set_task(self.task, say=False)
        self._show_character()
        if say:
            self._note(f"{name} put away: the model is itself again (the conversation stays).",
                       theme.DIM)

    def _restore_character(self) -> None:
        from .. import story
        from .. import cast
        saved = statefile.read_json(DATA_DIR / "character.json")
        slug, who = saved.get("slug"), saved.get("cast")
        member = cast.BY_ID.get(who) if isinstance(who, str) else None
        if not isinstance(slug, str):
            slug = ""
        card = member.card() if member is not None else story.find(slug) if slug else None
        if card is not None:
            self.use_character(card, say=False, opening=False)

    def _show_character(self) -> None:
        if getattr(self, "cast", None) is not None:
            self.cast.refresh()
            strip = getattr(self, "cast_strip", None)
            if strip is not None:
                member = self.cast.member()
                strip.setVisible(member is not None)
                if member is not None:
                    self.cast_label.setText(f"{member.name}\n{member.line}")
        btn = getattr(self, "character_btn", None)
        if btn is None:
            return
        c = self.character
        btn.setChecked(c is not None)
        btn.setText(f"🎭 {c.name.upper()[:18]}" if c else "🎭 CHARACTER")

    def open_characters(self) -> None:
        """The library and the card, beside the chat (not modal: a writer keeps the card
        open while the story runs)."""
        from .characterdlg import CharacterDialog
        dlg = getattr(self, "_character_dlg", None)
        if dlg is None or not dlg.isVisible():
            dlg = CharacterDialog(self)
            dlg.finished.connect(lambda _r: self._show_character())
            self._character_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self._show_character()

    def stories_dir(self) -> Path:
        from .commands import transcript_dir
        d = transcript_dir() / "stories"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def story_transcript(self) -> list[tuple[str, str]]:
        return [(m["role"], m["content"]) for m in self.engine.history
                if m.get("role") in ("user", "assistant") and (m.get("content") or "").strip()]

    def save_story(self, path: Path | None = None) -> Path | None:
        """The handoff: the card, the story so far and the whole conversation, as one
        Markdown file (story.py)."""
        from .. import story
        if self.character is None:
            return None
        path = path or self.stories_dir() / story.handoff_name(self.character)
        path = Path(path)
        if path.suffix.lower() not in (".md", ".markdown", ".txt"):
            path = path.with_suffix(".md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(story.handoff(self.character, self.story_transcript()))
        return path

    def save_screenplay(self, path: Path | None = None) -> Path | None:
        """The script so far as a Fountain screenplay (story.fountain), for Beat,
        Highland, Fade In, WriterSolo and the rest to lay out and print."""
        from .. import story
        if self.character is None:
            return None
        path = Path(path or self.stories_dir() / story.fountain_name(self.character))
        if path.suffix.lower() != ".fountain":
            path = path.with_suffix(".fountain")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(story.fountain(self.character, self.story_transcript()))
        return path

    def load_story(self, path: Path) -> int:
        """Continue a saved story: its card in use (and in the library), its conversation
        as the model's memory and on screen. Returns how many messages came back."""
        from .. import story
        card, transcript = story.parse(Path(path).read_text(errors="replace"))
        story.save(card)
        self.engine.clear_history()
        self.term.clear_chat_screen()
        self.simple.clear()
        self.use_character(card, say=False, opening=not transcript)
        for role, text in transcript:
            self.engine.history.append({"role": role, "content": text})
        self._note(f"Story loaded: {card.name}, {len(transcript)} messages. The model "
                   f"keeps the most recent ones; the story so far keeps the rest.", theme.DIM)
        for role, text in transcript[-4:]:  # where it left off, on screen
            if role == "user":
                self.term.chat_print(f"{card.you_label} › {text}", "user")
            else:
                self.term.chat_event("answer", text)
                self.term.chat_event("done", "")
        return len(transcript)

    def remember_story(self, done=None) -> None:
        """Ask the model for an updated "story so far", put it on the card and in the
        library, and use it from the next answer on."""
        from .. import story
        card = self.character
        if card is None or not self.server_online():
            if done:
                done(RuntimeError("no character in use, or no model loaded"))
            return
        client = self.engine.client.clone() if hasattr(self.engine.client, "clone") else self.engine.client
        history = list(self.engine.history)
        settings = dict(self.engine.settings)

        def work():
            return story.remember(client, card, history, settings)

        def finished(note) -> None:
            if isinstance(note, str) and note and self.character is card:
                card.memory = note
                story.save(card)
                self.use_character(card, say=False, opening=False)
                self._note("The story so far is updated (CHARACTER shows it).", theme.DIM)
            if done:
                done(note)
        self.run_bg(work, finished)

    def start_link(self, say: bool = True) -> bool:
        """Phosphor Link on: listen on this computer's Tailscale address only."""
        from .. import link
        from .linkhost import WindowHost
        if self.link_server is not None:
            return True
        lc = self.cfg.get("link", {})
        try:
            self.link_server = link.start(WindowHost(self), port=int(lc.get("port") or 0))
        except link.LinkError as exc:
            if say:
                self._note(f"Phosphor Link: {exc}", theme.AMBER)
            self._show_link()
            return False
        except OSError as exc:
            if say:
                self._note(f"Phosphor Link couldn't listen: {exc}", theme.AMBER)
            self._show_link()
            return False
        state = link.load_state()
        state["enabled"] = True
        link.save_state(state)
        self._show_link()
        if say:
            self._note(f"Phosphor Link is on at {self.link_server.url} (Tailscale only). "
                       "/link pair shows the code for your phone.", theme.GREEN)
        return True

    def stop_link(self) -> None:
        from .. import link
        if self.link_server is not None:
            self.link_server.stop()
            self.link_server = None
        state = link.load_state()
        state["enabled"] = False
        link.save_state(state)
        self._show_link()

    def _show_link(self) -> None:
        srv = self.link_server
        self.link_label.setText(f"LINK: {srv.bind}:{srv.port}" if srv else "")

    def open_pick(self, task: str | None = None) -> None:
        """PICK FOR ME: open models that suit this computer, for the job at hand."""
        from .pickdlg import PickDialog
        dlg = PickDialog(self, task or self.task)
        self._pick_dlg = dlg
        dlg.exec()

    def note_download(self, path, report: dict) -> None:
        where = str(path).replace(str(Path.home()), "~", 1)
        check = ("SHA-256 matches Hugging Face" if report.get("verified")
                 else "no checksum published to check")
        self._note(f"Downloaded {where} ({check}; added to SHA256SUMS).", theme.GREEN)

    def show_tools_menu(self) -> None:
        menu = tools_menu(self)
        menu.exec(self.tools_btn.mapToGlobal(self.tools_btn.rect().bottomLeft()))

    def set_tools_enabled(self, on: bool) -> None:
        if on and not self.engine.tools_enabled:
            unseen = self.unseen_web_tools()
            if unseen:  # what they send, first; tools stay off unless the answer is yes
                self._show_tools()  # the menu's checkbox goes back until then
                self.confirm_web(unseen, lambda: self._enable_tools(True),
                                 yes="Turn tools on", no="Keep them off")
                return
        self._enable_tools(on)

    def _enable_tools(self, on: bool) -> None:
        self.engine.tools_enabled = bool(on)
        self._show_tools()

    # ------------------------------------------------------------------ Phosphor apps (0.20.0)
    def model_host(self) -> str:
        """The other computer the model runs on, or '' when it runs on this one."""
        from .. import tools as tools_mod
        import urllib.parse
        base = getattr(self.engine.client, "base", "") or ""
        if not base or tools_mod.loopback(base):
            return ""
        return urllib.parse.urlsplit(base).hostname or base

    def refresh_apps(self, then=None) -> None:
        """Look for Phosphor apps with a tools file and ask each for its tools (their own
        programs, a few milliseconds each), off the GUI thread. Nothing is called that
        looks at the PC; an app that isn't linked is only listed."""
        from .. import apps as apps_mod
        links = self.app_links
        if not (links.folder or apps_mod.TOOLS_DIR).is_dir():  # no such app on this PC
            links.apps, links.skipped = [], []
            self._attach_app_tools()
            if then is not None:
                then()
            return

        def found(result) -> None:
            if not isinstance(result, Exception):
                links.apps, links.skipped = result
                self._attach_app_tools()
            if then is not None:
                then()
        self.run_bg(lambda: apps_mod.discover(links.folder), found)

    def _attach_app_tools(self) -> None:
        box = self.engine.toolbox
        own = {n for n, t in box.all.items() if t.group != "app"}
        box.set_app_tools(self.app_links.tools(taken=own))
        self._show_tools()

    def link_app(self, app) -> None:
        """Link an app after its warning. Tools must be on for it to matter; that is said,
        not done, so nothing else starts reaching the web by surprise."""
        if getattr(self, "_app_warning_open", False):
            return
        if not app.tools:
            self._note(f"{app.name} can't be linked: {app.problem or 'it lists no tools'}.",
                       theme.AMBER)
            return

        def done(answer: str) -> None:
            self._app_warning_open = False
            if answer == "manual":
                self.commands.cmd_manual(app.short.lower() if app.guide else "apps")
                return
            if answer != "link":
                self._note(f"{app.name} stays unlinked: the model can't use it.", theme.DIM)
                return
            self.app_links.set_linked(app, True)
            self._attach_app_tools()
            names = ", ".join(f"{app.prefix}_{t['name']}" for t in app.tools)
            self._note(
                f"{app.name} is linked: the model can use {names}."
                + (f" One more step, in the app: allow it in its settings, or type  "
                   f"{app.switch_on}  in a terminal." if app.switch_on else "")
                + ("" if self.engine.tools_enabled else
                   " Tools are off for this model: TOOLS, or /tools on, turns them on.")
                + " /apps shows what's linked; TOOLS unlinks.", theme.DIM)
        self._app_warning_open = True
        app_link_dialog(self, app, self.model_host(), done)

    def unlink_app(self, app) -> None:
        self.app_links.set_linked(app, False)
        self._attach_app_tools()
        self._note(f"{app.name} is unlinked: the model can't use it any more. (It may "
                   f"still be allowed inside the app: its settings switch that off.)",
                   theme.DIM)

    # ------------------------------------------------ a web search that failed (0.21.0)
    def _search_through_app(self, query: str, cancel=None):
        """Hand a failed web search to Phosphor Search. Called by tools.web_search on the
        model's thread, and only while the switch is on; None means it can't be asked now
        (not linked, or the model runs on a computer the link wasn't made for)."""
        def announce(app) -> None:
            self.bridge.info.emit(f"The web search didn't answer, so {app.name} is being "
                                  "asked instead. That can take a minute; HUSH stops it.")
        return self.app_links.web_search(query, cancel, announce)

    def set_search_fallback(self, on: bool) -> None:
        """The switch "when a web search fails, ask Phosphor Search". It goes on only while
        that app is linked, and after its notice has been answered once."""
        from .. import tools as tools_mod
        if not on:
            if tools_mod.search_fallback():
                tools_mod.set_search_fallback(False)
            self._note("Phosphor Search isn't asked when a web search fails: a search that "
                       "fails stays failed (Wikipedia's search after DuckDuckGo, as before).",
                       theme.DIM)
            return
        ok, why = self.app_links.search_linked()
        if not ok:
            self._note(f"Not switched on. {why[:1].upper()}{why[1:]}. After that: /search "
                       "fallback on.", theme.AMBER)
            return
        if tools_mod.search_fallback():
            self._note("Already on: when a web search fails, Phosphor Search is asked.",
                       theme.DIM)
            return

        def turn_on() -> None:
            tools_mod.set_search_fallback(True)
            app = self.app_links.search_app()
            now, why_not = self.app_links.search_ready()
            self._note(
                "On: when a web search fails, the same words go to Phosphor Search, and the "
                "answer says so and names the site that answered."
                + (f" Phosphor Search must allow it too:  {app.switch_on}  in a terminal, "
                   "once." if app is not None and app.switch_on else "")
                + ("" if self.engine.tools_enabled else " Tools are off for this model: "
                   "TOOLS, or /tools on.")
                + ("" if now else f" Not used with the model in use, though: {why_not}.")
                + " /search fallback off ends it.", theme.DIM)

        unseen = ([] if tools_mod.FALLBACK in tools_mod.notice_seen()
                  else [tools_mod.FALLBACK])
        self.confirm_web(unseen, turn_on, refuse=lambda: self._note(
            "Left off: a web search that fails stays failed.", theme.DIM),
            yes="Switch it on", no="Leave it off")

    # ------------------------------------------------------------------ /net watch
    def net_extra_pids(self) -> list[int]:
        """The engine Phosphor talks to but didn't start (LM Studio...), when known."""
        cached = getattr(self, "_engine_use", None)
        use = cached[2] if cached else None
        return [use.pid] if use is not None else []

    def start_net_watch(self) -> None:
        from .. import netview
        if getattr(self, "_net_watch", None) is not None:
            self._note("/net watch is already on. /net stop ends it.", theme.DIM)
            return
        self._net_watch = netview.Watch(DATA_DIR / "network-watch.csv")
        self._net_timer = QTimer(self, interval=1000, timeout=self._net_tick)
        self._net_timer.start()
        self._net_tick()
        self.commands.say(
            "Watching the network: every new connection Phosphor, the programs it started "
            "or its engine make is noted here and in "
            f"{llamacpp_home(DATA_DIR / 'network-watch.csv')}. Now ask the model things, "
            "or load the model you want to check. /net stop ends it.")

    # ---------------------------------------------------------------- the manual (0.18.14)
    @staticmethod
    def _render_manual(cols: int, rows: int) -> str:
        from .. import manual
        return manual.render(cols, rows)

    def open_manual_window(self) -> None:
        """The manual in a window of its own (the Simple view has no CH7)."""
        from PySide6.QtWidgets import QDialog, QTextBrowser, QVBoxLayout
        from .. import manual
        old = self.findChild(QDialog, "manualWindow")
        if old is not None:
            old.raise_()
            old.activateWindow()
            return
        dlg = QDialog(self)
        dlg.setObjectName("manualWindow")
        dlg.setWindowTitle("The Phosphor manual")
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.resize(760, 820)
        view = QTextBrowser(dlg)
        view.setObjectName("manualText")
        view.setOpenExternalLinks(False)
        view.setMarkdown(manual.full_text())
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(view)
        dlg.show()

    # ---------------------------------------------------------------- updates (0.18.13)
    # The version in the status bar's corner is the update button: small, and quiet until
    # pressed. Nothing is looked up until it is (or /update): no check on start.
    def resizeEvent(self, event) -> None:  # noqa: N802  (Qt's name)
        super().resizeEvent(event)
        label = getattr(self, "credit_label", None)
        if label is not None:  # the status, the context and the speed come first
            label.setVisible(self.width() >= 1150)

    def _version_button(self) -> QToolButton:
        b = QToolButton(objectName="version")
        b.setText(f"v{__version__}")
        b.setCursor(Qt.PointingHandCursor)
        b.setAutoRaise(True)
        b.setToolTip(f"Phosphor Local AI {__version__}. Click to ask this PC's software "
                     "service whether a newer version is waiting (only when you click); "
                     f"updates install through {howinstalled.software_name()}."
                     if howinstalled.kind() == howinstalled.RPM else
                     f"Phosphor {__version__}. Click to check GitHub for a newer version "
                     "(only when you click; /update does the same).")
        b.clicked.connect(self.version_clicked)
        self._update_state = "idle"  # idle, checking, fresh, downloading, ready
        self._update_check = None
        self._update_cancel = False
        self._rpm_unsure = False  # a package's check couldn't be made: never "newest"
        self._rpm_newer = None
        return b

    def _set_version_text(self, text: str, fresh: bool = False, tip: str = "") -> None:
        b = self.version_btn
        b.setText(text)
        if b.property("fresh") != fresh:
            b.setProperty("fresh", fresh)
            b.style().unpolish(b)
            b.style().polish(b)
        if tip:
            b.setToolTip(tip)

    def version_clicked(self) -> None:
        state = self._update_state
        if state == "fresh":
            self.offer_update()
        elif state == "ready":
            self.offer_restart()
        elif state == "downloading":
            self.commands.say("The update is downloading (the corner shows how far). "
                              "/update cancel stops it.")
        elif state == "idle":
            self.check_for_update()

    def check_for_update(self, then_install: bool = False) -> None:
        from .. import updater
        if self._update_state in ("checking", "downloading"):
            return
        if howinstalled.kind() == howinstalled.RPM:
            # A package updates through the desktop's software app and dnf, like every
            # other app, and nothing here may replace files rpm owns (0.19). The check
            # asks the service those apps use (PackageKit; dnf where it can't be asked),
            # never GitHub, so it says what they will offer, and "couldn't look" is never
            # shown as "newest" (0.21.0, SOFTWARE-MANAGERS.md).
            self._update_state = "checking"
            self._set_version_text("checking…")

            def rpm_work() -> None:
                try:
                    answer, error = howinstalled.check_updates(), ""
                except howinstalled.RpmCheckError as exc:
                    answer, error = None, str(exc)
                except Exception as exc:  # the thread must always answer the button
                    answer, error = None, f"{type(exc).__name__}: {exc}"
                self.bridge.call.emit(lambda: self._rpm_checked(answer, error, then_install))
            threading.Thread(target=rpm_work, daemon=True, name="update-check").start()
            return
        self._update_state = "checking"
        self._set_version_text("checking…")

        def work() -> None:
            try:
                result, error = updater.check(), ""
            except updater.UpdateError as exc:
                result, error = None, str(exc)
            self.bridge.call.emit(lambda: self._checked(result, error, then_install))
        threading.Thread(target=work, daemon=True, name="update-check").start()

    def _checked(self, result, error: str, then_install: bool) -> None:
        if error:
            self._update_state = "idle"
            self._set_version_text(f"v{__version__}")
            self.commands.say(f"Couldn't check for an update: {error}.")
            return
        self._update_check = result
        if not result.newer:
            self._update_state = "idle"
            self._set_version_text("✓ newest")
            QTimer.singleShot(4000, self.version_btn,  # dies with the button
                              lambda: self._update_state == "idle"
                              and self._set_version_text(f"v{__version__}"))
            self.commands.say(f"Phosphor {__version__} is the newest version.")
            return
        self._update_state = "fresh"
        self._set_version_text(f"↑ v{result.latest}", fresh=True,
                               tip=f"Phosphor {result.latest} is out (you have "
                                   f"{__version__}). Click to update.")
        if then_install:
            self.offer_update()
        else:
            self.commands.say(f"Phosphor {result.latest} is out (you have {__version__}). "
                              f"Click ↑ v{result.latest} in the bottom corner, or /update "
                              "now. What changed: "
                              f"https://github.com/The-Cate-Tech/phosphor/releases/tag/"
                              f"v{result.latest}")

    def _rpm_checked(self, answer, error: str, then_install: bool) -> None:
        self._update_state = "idle"
        app = howinstalled.software_name()
        by_hand = f"in a terminal: sudo dnf upgrade {howinstalled.PACKAGE}"
        if error or answer is None:
            # not "newest": nobody could say. The software app knows; it is offered
            self._set_version_text(f"v{__version__}")
            self.commands.say(f"Couldn't check for an update: {error or 'no answer'}. "
                              f"{app}'s updates page shows what is waiting (/update now opens "
                              f"it), or {by_hand}")
            self._rpm_unsure = True
            if then_install:
                self.offer_update()
            return
        self._rpm_unsure = False
        if answer.newer is None:
            self._set_version_text("✓ newest")
            QTimer.singleShot(4000, self.version_btn,
                              lambda: self._update_state == "idle"
                              and self._set_version_text(f"v{__version__}"))
            if answer.asked == "PackageKit":
                age = howinstalled.age_text(answer.age)
                self.commands.say(
                    f"Phosphor Local AI {__version__} is the newest this PC's software "
                    "service knows of" + (f" (it last looked {age}; {app}'s refresh button "
                                          "looks again)." if age else "."))
            else:
                self.commands.say(f"Phosphor Local AI {__version__} is the newest in this "
                                  "PC's repositories (dnf just looked).")
            return
        newer = answer.newer
        self._update_state = "fresh"
        self._update_check = None
        self._rpm_newer = newer
        self._set_version_text(f"↑ v{newer}", fresh=True,
                               tip=f"Phosphor Local AI {newer} is ready (you have {__version__}). "
                                   f"Click to open {app}'s updates page.")
        if then_install:
            self.offer_update()
        else:
            self.commands.say(f"Phosphor Local AI {newer} is ready (you have {__version__}). "
                              f"Click ↑ v{newer} in the corner to open {app}'s updates page, "
                              f"or {by_hand}")

    def offer_update(self) -> None:
        from .. import updater
        if howinstalled.kind() == howinstalled.RPM:
            unsure = self._rpm_unsure
            if self._update_state != "fresh" and not unsure:
                self.check_for_update(then_install=True)
                return
            self._rpm_unsure = False  # one look in the software app per failed check
            opened = howinstalled.open_software_updates()
            if opened and unsure:
                self.commands.say(f"Opened {opened}'s updates page: it shows whether Phosphor "
                                  "Local AI has an update waiting.")
            elif opened:
                self.commands.say(f"Opened {opened}'s updates page: Phosphor Local AI is in "
                                  "the list. Restart Phosphor after it updates.")
            else:
                self.commands.say("Neither Software nor Discover is installed here. In a "
                                  f"terminal: sudo dnf upgrade {howinstalled.PACKAGE}")
            return
        c = self._update_check
        if c is None:
            self.check_for_update(then_install=True)
            return
        if c.appimage is None:
            steps = updater.source_hint()
            self.commands.say(f"Phosphor {c.latest} is out. This copy is installed from the "
                              "repository, not the AppImage, so git updates it; in a "
                              f"terminal:\n  {steps}")
            return
        box = QMessageBox(self)
        box.setObjectName("updateBox")
        box.setWindowTitle("Update Phosphor")
        box.setIcon(QMessageBox.Question)
        box.setText(f"Update to Phosphor {c.latest}?")
        box.setInformativeText(
            f"Phosphor downloads {updater.ASSET} {c.latest} from GitHub, checks its "
            "signature, and puts it in place of this one. This version is kept beside it "
            f"as {c.appimage.name}.old, so you can go back. Your settings, chats and "
            "models aren't touched. Phosphor restarts when you say so.")
        ok = box.addButton("Update", QMessageBox.AcceptRole)
        box.addButton("Not now", QMessageBox.RejectRole)
        box.setAttribute(Qt.WA_DeleteOnClose, True)
        box.buttonClicked.connect(lambda button: button is ok and self.start_update())
        box.open()

    def start_update(self) -> None:
        from .. import updater
        c = self._update_check
        if c is None or c.appimage is None or self._update_state == "downloading":
            return
        self._update_state = "downloading"
        self._update_cancel = False
        self._set_version_text("↓ 0%", fresh=True)
        shown = [-1]

        def progress(done: int, total: int) -> None:
            pct = done * 100 // total if total else -1
            if pct != shown[0]:
                shown[0] = pct
                text = f"↓ {pct}%" if pct >= 0 else f"↓ {done // 1_000_000} MB"
                self.bridge.call.emit(lambda t=text: self._set_version_text(t, fresh=True))

        def work() -> None:
            try:
                how, error = updater.apply(c.latest, c.appimage, progress=progress,
                                           cancelled=lambda: self._update_cancel), ""
            except updater.UpdateError as exc:
                how, error = "", str(exc)
            except OSError as exc:
                how, error = "", f"{exc}: nothing was changed"
            self.bridge.call.emit(lambda: self._updated(how, error))
        threading.Thread(target=work, daemon=True, name="update").start()

    def cancel_update(self) -> bool:
        if self._update_state != "downloading":
            return False
        self._update_cancel = True
        return True

    def _updated(self, how: str, error: str) -> None:
        c = self._update_check
        if error:
            self._update_state = "fresh"
            self._set_version_text(f"↑ v{c.latest}", fresh=True)
            self.commands.say(f"The update stopped: {error}")
            return
        self._update_state = "ready"
        self._set_version_text("↻ restart", fresh=True,
                               tip=f"Phosphor {c.latest} is installed; click to restart "
                                   "into it.")
        self.commands.say(f"Phosphor {c.latest} is installed ({how}). The old one is "
                          f"{c.appimage.name}.old. Restart to use it: click ↻ restart in "
                          "the corner, or quit and start Phosphor again.")
        self.offer_restart()

    def offer_restart(self) -> None:
        c = self._update_check
        box = QMessageBox(self)
        box.setObjectName("restartBox")
        box.setWindowTitle("Update Phosphor")
        box.setIcon(QMessageBox.Information)
        box.setText(f"Phosphor {c.latest} is ready.")
        box.setInformativeText("Restart now? The model is unloaded and loaded again.")
        ok = box.addButton("Restart", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        box.setAttribute(Qt.WA_DeleteOnClose, True)
        box.buttonClicked.connect(lambda button: button is ok and self.restart_into_update())
        box.open()

    def restart_into_update(self) -> None:
        """Close as usual (so the engine is stopped and everything saved), then __main__
        starts the new AppImage in this process's place."""
        from .. import updater
        c = self._update_check
        if c is None or c.appimage is None:
            return
        updater.RESTART_INTO = c.appimage
        self.close()
        if not getattr(self, "_closing", False):  # the close was cancelled
            updater.RESTART_INTO = None

    def _net_tick(self) -> None:
        from .. import netview
        watch = getattr(self, "_net_watch", None)
        if watch is None:
            return
        try:
            new = watch.sample(netview.phosphor_pids(self.net_extra_pids()))
        except OSError:
            return
        for c in new:
            where = f"{c.remote[0]}:{c.remote[1]}"
            who = "Phosphor (a web tool or a download)" if c.pid == os.getpid() else c.program
            color = theme.AMBER if c.outside else theme.DIM
            self._note(f"NET: {who} → {where} ({c.kind}, {c.proto})", color)

    def stop_net_watch(self) -> None:
        watch = getattr(self, "_net_watch", None)
        if watch is None:
            self._note("/net watch isn't on. /net watch starts it.", theme.DIM)
            return
        self._net_timer.stop()
        self._net_watch = None
        minutes = (time.time() - watch.started) / 60
        out = [c for c in watch.found if c.outside]
        others = [c for c in watch.found if not c.outside]
        lines = [f"## NETWORK WATCH: {watch.samples} samples over {minutes:.1f} min"]
        if not watch.found:
            lines.append("  No new connection beyond this computer the whole time.")
        for c in out:
            lines.append(f"  ← {c.program} (pid {c.pid}) to {c.remote[0]}:{c.remote[1]} "
                         f"{c.proto}: {c.kind}")
        for c in others:
            lines.append(f"    {c.program} (pid {c.pid}) to {c.remote[0]}:{c.remote[1]} "
                         f"{c.proto}: {c.kind}")
        if out:
            lines.append("  ← marks a connection that left this computer. Phosphor's own are "
                         "its web tools and downloads; anything from the engine is worth a "
                         "closer look.")
        lines.append(f"  Saved in {llamacpp_home(DATA_DIR / 'network-watch.csv')}.")
        self.commands.out("\n".join(lines))

    def unseen_web_tools(self, names=None) -> list[str]:
        """Web tools that are (or would be) offered and whose notice hasn't been shown."""
        from .. import tools as tools_mod
        box = self.engine.toolbox
        seen = tools_mod.notice_seen()
        pick = names if names is not None else [
            n for n, m in box.modes.items() if m in ("auto", "on")]
        return [n for n in pick if n in tools_mod.WEB_NOTICE and n not in seen]

    def confirm_web(self, names: list[str], then, refuse=None, yes: str = "Turn it on",
                    no: str = "Keep it off") -> None:
        """Show what these web tools send; then() if the answer is yes, refuse() if no.
        Either answer is remembered, so the notice isn't shown for them again."""
        from .. import tools as tools_mod
        if not names:
            then()
            return
        if getattr(self, "_web_notice_open", False):
            return  # one notice at a time

        def done(agreed) -> None:
            self._web_notice_open = False
            if agreed is None:
                # Closed by its corner: not an answer. Nothing is remembered and nothing
                # changes; the notice comes again the next time it is needed. (Up to
                # 0.20.0 the window went on believing a notice was open, and no notice
                # could be shown until Phosphor was started again: switching a web tool
                # on then did nothing at all.)
                return
            tools_mod.mark_notice_seen(names)
            if agreed:
                then()
            elif refuse is not None:
                refuse()
        self._web_notice_open = True
        web_notice_dialog(self, names, yes, no, done)

    def _startup_web_notice(self) -> None:
        """Before the web tools are first used: what they send, once. They stay as they
        are (on) unless the answer is to turn them off."""
        if not self.cfg["ui"].get("web_notice", True):
            return
        if not self.isVisible():  # closed (or never shown) before the timer fired
            return
        if getattr(self, "_first_questions", False):
            # After the welcome and the set-up offer, never on top of them. While one of
            # them is open this waits however long it takes. If none is open for three
            # seconds, nobody is going to say they are done (something went wrong on the
            # way), and the notice must not be lost for that: it is shown.
            waited = getattr(self, "_notice_waits", 0)
            if QApplication.activeModalWidget() is not None:
                waited = 0
            elif waited >= 5:
                self._first_questions = False
            if self._first_questions:
                self._notice_waits = waited + 1
                self._web_notice_timer.start(600)
                return
        unseen = self.unseen_web_tools()
        if not unseen:
            return
        box = self.engine.toolbox

        def turn_off() -> None:
            for n in unseen:
                box.set_mode(n, "off")
            self._show_tools()
            self._note("Web tools off: nothing leaves this computer. TOOLS turns them on "
                       "again, one by one.", theme.DIM)

        self.confirm_web(unseen, lambda: self._note(
            "Web tools stay on. Every lookup is shown as it happens; /net shows what "
            "Phosphor is connected to.", theme.DIM), refuse=turn_off,
            yes="Keep them on", no="Turn them off")

    def _show_tools(self) -> None:
        box = self.engine.toolbox
        state = box.summary() if self.engine.tools_enabled else "OFF"
        self.tools_btn.setText(f"⚒ TOOLS: {state}")

    def _on_turn_done(self, stats: dict) -> None:
        if self._queued_pictures:  # the model asked for a picture: draw it now it is done
            QTimer.singleShot(300, self._draw_queued_picture)
        self._section = None
        self._answer_open = False
        self._last_turn = dict(stats)
        start, self._io_start = getattr(self, "_io_start", None), None
        if start is not None:
            from .. import residency
            pid, before, t0 = start
            after = residency.read_bytes(pid)
            if after is not None and pid == self._engine_pid():
                self._last_turn["disk_read_gb"] = max(0, after - before) / 1e9
                self._last_turn["disk_read_s"] = max(0.001, time.monotonic() - t0)
        self._last_turn["thought_chars"] = self._turn_chars["thought"]
        self._last_turn["answer_chars"] = self._turn_chars["answer"]
        st = self._stats
        st["answers"] += 1
        st["tokens"] += int(stats.get("gen_tokens") or stats.get("pieces") or 0)
        speed = stats.get("gen_tok_s") or stats.get("approx_tok_s")
        if speed:
            st["tok_s"].append(speed)
        if stats.get("first_token_s") is not None:
            st["first"].append(stats["first_token_s"])
        if stats.get("ctx_tokens"):
            st["ctx_tokens"] = int(stats["ctx_tokens"])
            self._show_ctx()
        parts = []
        if stats.get("gen_tok_s"):
            parts.append(f"{stats['gen_tok_s']:.1f} tok/s")
        elif stats.get("approx_tok_s"):
            parts.append(f"~{stats['approx_tok_s']:.1f} tok/s")
        if stats.get("first_token_s") is not None:
            parts.append(f"first word {stats['first_token_s']:.1f}s")
        if stats.get("ctx_tokens"):
            limit = self.context_limit()
            parts.append(f"ctx {_k(stats['ctx_tokens'])}" + (f"/{_k(limit)}" if limit else ""))
        if parts:
            self.session.append(("stats", " · ".join(parts)))
            self._append("\n   " + " · ".join(parts) + "\n", theme.DIM, italic=True)
            self.stats_label.setText("LAST: " + " · ".join(parts[:2]))
        else:
            self._append("\n", theme.DIM)
        self.term.chat_event("done", " · ".join(parts))
        if self.term.channel in ("stats", "experts"):
            self.term.refresh_page(self.term.channel)
        if self._turn_chars["answer"]:
            self.commands.guide_event("answer")

    # ---------------------------------------------------------------- CH3 and CH4
    def _on_channel(self, name: str) -> None:
        if name == "pictures":
            self.pictures.shown_channel()
            if not self.models_scanned():
                self.scan_models(then=lambda *_: self.pictures.refresh())
        else:
            self.pictures.hidden_channel()
        if name in ("stats", "experts", "vram"):
            QTimer.singleShot(0, lambda: self.commands.guide_event(f"{name}_shown"))
            self._page_timer.start()
            if name == "vram":
                self._read_vram()
            elif not self.sampler._timer.isActive():
                self.sampler.poll()
        else:
            self._page_timer.stop()

    def _page_tick(self) -> None:
        if self.term.channel not in ("stats", "experts", "vram"):
            self._page_timer.stop()
            return
        if self.term.channel == "vram":
            self._read_vram()  # redraws when the reading is in
            return
        if not self.sampler._timer.isActive():
            self.sampler.poll()  # the gauges are hidden: sample for the page only
        if self.term.channel == "stats" and not self.term.lines_back:
            self.term.refresh_page("stats")

    # ---------------------------------------------------------------- CH5 VRAM
    def engine_pid(self) -> int | None:
        srv = llamacpp.current
        proc = getattr(srv, "proc", None) if srv is not None and srv.running else None
        return getattr(proc, "pid", None)

    def vram_now(self) -> list:
        """CH5's reading, fresh enough: the last one if CH5 is showing, else read now."""
        from .. import vram
        if self.term.channel == "vram" and self._vram_cards:
            return self._vram_cards
        try:
            return vram.snapshot(self.hw.gpus, self.engine_pid())
        except Exception:
            return []

    def _read_vram(self) -> None:
        """Read every card's memory off the GUI thread (nvidia-smi can take a moment),
        then redraw CH5 if it still shows."""
        if self._vram_busy:
            return
        self._vram_busy = True
        from .. import vram
        pid = self.engine_pid()

        def done(cards):
            self._vram_busy = False
            self._vram_cards = [] if isinstance(cards, Exception) else cards
            if self.term.channel == "vram" and not self.term.lines_back:
                self.term.refresh_page("vram")
        self.run_bg(lambda: vram.snapshot(self.hw.gpus, pid), done)

    def _render_vram(self, cols: int, rows: int) -> str:
        srv = llamacpp.current
        prof = self.engine.profile
        rep = srv.report if (srv is not None and srv.running) else None
        return screens.render_vram({
            "cards": self._vram_cards, "report": rep,
            "engine_model": prof.name if (rep is not None and prof is not None) else "",
            "refresh": self._page_timer.interval() // 1000}, cols, rows)

    def _on_sample(self, data: dict) -> None:
        self._live = data

    def _refresh_pages(self) -> None:
        if self.term.channel in ("stats", "experts", "vram"):
            self.term.refresh_page(self.term.channel)

    def _on_engine_line(self, line: str) -> None:
        """llama-server's log on CH1 while Phosphor runs it (CH1 is free then)."""
        if getattr(self, "_ch1_engine", False) and not self.term.running:
            self.term.feed_text(line + "\n")

    def model_info(self, path: str):
        """The header of a model file, read once on a worker thread. None until read."""
        if not path:
            return None
        try:
            key = (path, os.path.getmtime(path))
        except OSError:
            return None
        if key in self._infos:
            return self._infos[key]
        if key not in self._reading:
            self._reading.add(key)

            def done(info):
                self._reading.discard(key)
                self._infos[key] = info if not isinstance(info, Exception) else None
                self._refresh_pages()
            self.run_bg(lambda: gguf_info.read_info(path), done)
        return None

    def _model_file(self) -> str:
        """The .gguf behind the current model, when Phosphor can find it."""
        prof = self.engine.profile
        if prof is not None and prof.is_folder:
            return prof.path
        if prof is not None and prof.is_lmstudio and prof.path:
            p = Path(prof.path)
            if p.is_absolute() and p.exists():
                return str(p)
            found = models.find_lmstudio_file(prof.path, prof.key, prof.name)
            if found:
                return str(found)
        return getattr(self, "_strata_model_path", "") or ""

    def _model_card(self) -> dict:
        prof = self.engine.profile
        name = self.current_model_name()
        if not name and not self.server_online():
            return {}
        card = {"name": name or "?", "engine": self.engine_name(),
                "device": self.device_label(),
                "context": f"{self.context_limit():,}" if self.context_limit() else "",
                "persona": prof.resolved_persona() if prof is not None else "assistant",
                "temperature": f"{float(self.engine.settings.get('temperature', 0)):g}"}
        if prof is not None:
            if prof.size_gb:
                card["size"] = f"{prof.size_gb:.1f} GB"
            card["quant"] = prof.quant
            card["params"] = prof.params
            if prof.is_folder and prof.cpu_moe:
                card["cpu_moe"] = "all layers" if prof.cpu_moe < 0 else f"first {prof.cpu_moe} layers"
        return card

    def _residency_now(self, info, path: str):
        """The page-cache measurement for the model on screen (residency.py): the last
        one taken, while a fresh one is taken in the background at most every 5 s."""
        from .. import residency
        cached = getattr(self, "_residency", None)
        key, when, res = cached if cached else (None, 0.0, None)
        busy = getattr(self, "_residency_busy", False)
        if not busy and (key != path or time.monotonic() - when > 5.0) and info.layer_ranges:
            self._residency_busy = True
            ranges = info.layer_ranges

            def done(r) -> None:
                self._residency_busy = False
                self._residency = (path, time.monotonic(),
                                   r if isinstance(r, residency.Residency) else None)
            self.run_bg(lambda: residency.measure(ranges), done)
        return res if key == path else None

    def _placement(self):
        """(ModelInfo, Placement or None, LoadReport or None) for the current model."""
        if not self.experts_enabled:
            return None, None, None
        info = self.model_info(self._model_file())
        prof = self.engine.profile
        srv = llamacpp.current
        rep = srv.report if (srv is not None and srv.running and prof is not None
                             and prof.is_folder) else None
        if info is None or info.error or prof is None or not prof.is_folder:
            return info, None, rep
        storage = hardware.storage_of(prof.path)
        res = self._residency_now(info, prof.path) if rep is not None else None
        pl = placement.estimate(info, self.hw.gpus, self.hw.ram_gb, report=rep,
                                cpu_moe=prof.cpu_moe, storage_kind=storage["kind"],
                                device_names=(rep.devices() if rep is not None else []),
                                residency=res)
        pl.drive = storage
        if self._last_turn.get("disk_read_gb") is not None:
            pl.disk_read_gb = self._last_turn["disk_read_gb"]
            pl.disk_read_s = self._last_turn.get("disk_read_s")
        return info, pl, rep

    def _measured_speed(self) -> float | None:
        speed = self._last_turn.get("gen_tok_s") or self._last_turn.get("approx_tok_s")
        if speed:
            return speed
        name = self.current_model_name()
        for b in benchmark.leaderboard(benchmark.machine_name(self.hw)):
            if b["model"] == name:
                return b["tok_s"]
        return None

    def _render_stats(self, cols: int, rows: int) -> str:
        machine = benchmark.machine_name(self.hw)
        info, pl, rep = self._placement() if self.experts_enabled else (None, None, None)
        live = dict(self._live)
        return screens.render_stats({
            "hw": self.hw, "live": live, "model": self._model_card(),
            "last_turn": self._last_turn, "session": self.session_stats(),
            "context_limit": self.context_limit(),
            "bench_rows": benchmark.leaderboard(machine),
            "current_model": self.current_model_name(), "last_bench": self._last_bench,
            "version": __version__, "refresh": self._page_timer.interval() // 1000,
            "tested": testlog.status(machine, self.hw.distro, __version__) or {},
            "placement_line": screens.placement_line(pl, rep)}, cols, rows)

    def _render_experts(self, cols: int, rows: int) -> str:
        if not self.experts_enabled:
            return screens.render_experts({"enabled": False}, cols, rows)
        info, pl, rep = self._placement()
        path = self._model_file()
        notes = screens.experts_notes_for(self.engine_name())
        if not path:
            notes = ["Phosphor can't find this model's file, so it can't show the layout. "
                     "Models in your folder (/folder) always show it."] + notes[:1]
        elif info is None:
            notes = ["Reading the model file's header..."] + notes
        prof = self.engine.profile
        if prof is not None and prof.is_folder and (llamacpp.current is None
                                                    or not llamacpp.current.running):
            notes.append("llama-server is not running this model right now: the placement "
                         "is what the launch settings would do. Pick it with /model to load.")
        return screens.render_experts({
            "enabled": True, "model": self._model_card(), "info": info, "placement": pl,
            "report": rep, "storage": hardware.storage_of(path) if path else {},
            "measured_tok_s": self._measured_speed(), "notes": notes,
            "outside": self._outside_drive(info, path) if pl is None else None},
            cols, rows)

    def _outside_drive(self, info, path: str) -> dict | None:
        """For a model another engine runs (LM Studio, Strata...): what Phosphor can
        measure from outside. Its process, whether it maps the file (then: what of the file
        isn't in memory), and what the last answer read from the drive."""
        prof = self.engine.profile
        if not path or prof is None or prof.is_folder or info is None or info.error:
            return None
        use = self._external_engine(path)
        out = {"engine": self.engine_name(), "searching": use is None
               and getattr(self, "_engine_use_busy", False), "use": use}
        if use is not None and use.mapped:
            from .. import residency
            out["residency"] = residency.summary(self._residency_now(info, path))
        if self._last_turn.get("disk_read_gb") is not None:
            out["read_gb"] = self._last_turn["disk_read_gb"]
            out["read_s"] = self._last_turn.get("disk_read_s")
        return out

    # ---------------------------------------------------------------- close
    def closeEvent(self, event) -> None:
        if getattr(self, "_closing", False):
            super().closeEvent(event)
            return
        stop_strata = False
        if self.term.running:
            box = QMessageBox(self)
            box.setWindowTitle("Phosphor")
            box.setText("The terminal is still running.")
            box.setInformativeText("Stop the Strata server too, or just close the window?")
            stop = box.addButton("Stop Strata and quit", QMessageBox.AcceptRole)
            quit_only = box.addButton("Just quit", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            clicked = box.clickedButton()
            if clicked not in (stop, quit_only):
                event.ignore()
                return
            stop_strata = clicked is stop
            self.term.terminate()
        # Stopping Strata and llama-server can take many seconds. Do it out of sight, on
        # another thread, so the window never freezes: hide it now, leave when it's done.
        self._closing = True
        if self.link_server is not None:
            self.link_server.stop()
            self.link_server = None
        self.pictures.cancel()
        for job in (self._load_cancel, getattr(self, "_llama_job", None)):
            if job is not None:  # a model loading, a download: stop them, nothing half-done
                job.set()
        event.ignore()
        self.hide()
        app = QApplication.instance()
        app.setQuitOnLastWindowClosed(False)
        cmd = self.cfg["strata"].get("stop_command") if stop_strata else ""

        def cleanup():
            try:
                if cmd:
                    try:
                        subprocess.run(["bash", "-lc", cmd], capture_output=True, timeout=20,
                                       stdin=subprocess.DEVNULL)
                    except (OSError, subprocess.SubprocessError):
                        pass
                self.engine.shutdown()
                self.pictures.stop_engine()
                time.sleep(0.3)  # a load that was just cancelled stops its own server first
                llamacpp.stop_current()
            finally:
                QMetaObject.invokeMethod(app, "quit", Qt.QueuedConnection)
        threading.Thread(target=cleanup, daemon=True).start()
        # a stuck cleanup must never leave an invisible Phosphor running
        QTimer.singleShot(45000, lambda: os._exit(0))


def picture_cells(img, width: int = 64) -> list:
    """A picture as rows of (top, bottom) colours, two pixels per character cell, for the
    CH2 preview (drawn with ▀). Characters are about twice as tall as wide, so this keeps
    the picture's shape."""
    from PySide6.QtCore import Qt as _Qt
    w = max(8, min(width, img.width()))
    h = max(2, round(w * img.height() / max(1, img.width())))
    h += h % 2
    small = img.convertToFormat(img.Format.Format_RGB32).scaled(
        w, h, _Qt.IgnoreAspectRatio, _Qt.SmoothTransformation)
    rows = []
    for y in range(0, h, 2):
        row = []
        for x in range(w):
            top, bottom = small.pixelColor(x, y), small.pixelColor(x, min(h - 1, y + 1))
            row.append(((top.red(), top.green(), top.blue()),
                        (bottom.red(), bottom.green(), bottom.blue())))
        rows.append(row)
    return rows


def tools_menu(win):
    """The TOOLS menu: the master switch, AUTO/ON/OFF for each tool, image servers."""
    from PySide6.QtGui import QActionGroup, QDesktopServices
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QMenu

    from .. import images
    box = win.engine.toolbox
    menu = QMenu(win)
    menu.setObjectName("toolsMenu")
    master = menu.addAction("Use tools with this model")
    master.setCheckable(True)
    master.setChecked(bool(win.engine.tools_enabled))
    master.setToolTip("Off: the model answers from what it knows, nothing leaves this machine.")
    master.toggled.connect(win.set_tools_enabled)
    menu.addSeparator()
    for name, tool in box.all.items():
        if tool.group == "app":  # listed by app, below
            continue
        mode = box.modes.get(name, "auto")
        ok, why = box.ready(name)
        offered = name in box.tools
        state = "offered" if offered and win.engine.tools_enabled else "not offered"
        title = f"{tool.label or name}: {mode.upper()}"
        if why:
            title += f"  ({why})"
        sub = menu.addMenu(title)
        sub.setObjectName(f"tool:{name}")
        sub.setToolTipsVisible(True)
        group = QActionGroup(sub)
        explain = {"auto": ("offered when it can work: " + ("an image server answers"
                                                            if name == "generate_image" else
                                                            "this computer is online")),
                   "on": "always offered", "off": "never offered"}
        for m in ("auto", "on", "off"):
            act = sub.addAction(f"{m.upper()} — {explain[m]}")
            act.setCheckable(True)
            act.setChecked(m == mode)
            act.setData(m)
            group.addAction(act)
            act.triggered.connect(lambda _=False, n=name, m=m: win.commands.set_tool(n, m))
        sub.menuAction().setToolTip(f"{tool.label}: {state} right now")
    menu.addSeparator()
    links = win.app_links
    head = menu.addAction("Phosphor apps on this PC" if links.apps else
                          "Phosphor apps on this PC: none that a model can use")
    head.setEnabled(False)
    for app in links.apps:
        linked = links.linked(app)
        ok, why = links.usable(app) if linked else (False, "")
        note = ("" if not app.tools else "linked" if ok else
                f"linked, not offered: {why.split(':')[0]}" if linked else "not linked")
        act = menu.addAction(f"{app.name}" + (f"  ({note})" if note else
                                             f"  (can't be used: {app.problem})"))
        act.setObjectName(f"app:{app.prefix}")
        act.setCheckable(True)
        act.setChecked(linked)
        act.setEnabled(bool(app.tools))
        act.setToolTip((app.about + ". " if app.about else "")
                       + ("Click to unlink it." if linked else
                          "Click to read what linking means, then decide."))
        act.triggered.connect(lambda _=False, a=app, on=linked:
                              win.unlink_app(a) if on else win.link_app(a))
    look = menu.addAction("Look for Phosphor apps again")
    look.triggered.connect(lambda: win.commands.cmd_apps("find"))
    menu.setToolTipsVisible(True)
    menu.addSeparator()
    from .. import tools as tools_mod
    engine, url = tools_mod.search_engine()
    where = menu.addMenu("Web search goes to")
    for key, label in (("duckduckgo", "DuckDuckGo (no account; limits how often you search)"),
                       ("searxng", "SearXNG on this computer (/search explains)")):
        act = where.addAction(label)
        act.setCheckable(True)
        act.setChecked(key == engine)
        act.triggered.connect(lambda _=False, k=key: win.commands.cmd_search(k))
    # the last resort for a search that failed: Phosphor Search, when it is linked (0.21.0)
    ready, why = links.search_ready()
    fallback_on = tools_mod.search_fallback()
    fb = menu.addAction("If a web search fails, ask Phosphor Search"
                        + ("  (not used now)" if fallback_on and not ready else ""))
    fb.setObjectName("searchFallback")
    fb.setCheckable(True)
    fb.setChecked(fallback_on)
    fb.setToolTip(("On" if fallback_on else "Off") + ". When the search you chose fails, the "
                  "same words go to Phosphor Search (Startpage, Brave Search, DuckDuckGo or "
                  "Google), and the answer says so."
                  + ("" if ready else f" {why[:1].upper()}{why[1:]}."))
    fb.triggered.connect(lambda checked=False: win.set_search_fallback(bool(checked)))
    menu.addSeparator()
    reset = menu.addAction("Everything on AUTO")
    reset.triggered.connect(lambda: win.commands.cmd_tools("auto"))
    again = menu.addAction("Look for an image server again")
    again.triggered.connect(lambda: win.commands.cmd_tools("find"))
    folder = images.folder(win.cfg)
    pics = menu.addAction("Open the pictures folder")
    pics.setEnabled(folder.is_dir())
    pics.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
    return menu


def _task_path() -> Path:
    return DATA_DIR / "task.json"


def saved_task() -> str | None:
    name = statefile.read_json(_task_path()).get("task")
    return name if isinstance(name, str) and name in models.TASKS else None


def save_task(name: str | None) -> None:
    statefile.save_json(_task_path(), {"task": name})


def _view_path() -> Path:
    return DATA_DIR / "view.json"


def saved_view_chosen() -> bool:
    """Whether a view was ever chosen (on the welcome screen or with the switch)."""
    return _view_path().exists()


def saved_view() -> str:
    """'simple' or 'full'. Someone who never chose (everyone before 0.16) keeps Full: the
    welcome screen is where a new user picks."""
    name = statefile.read_json(_view_path()).get("view")
    return "simple" if name == "simple" else "full"


def save_view(name: str) -> None:
    statefile.save_json(_view_path(), {"view": name})
