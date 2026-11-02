"""Main window: the CRT on the left, the comms panel on the right."""

from __future__ import annotations

import subprocess
import threading

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import __version__, hardware, models
from ..config import DATA_DIR, strata_command
from ..engine import Callbacks, VoiceEngine
from ..llm import StrataClient
from . import theme
from .gauges import HardwarePanel, HardwareSampler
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


def _system_info(cfg: dict, hw: hardware.Hardware) -> dict:
    isa = "AVX-512" if hw.avx512 else ("AVX2" if hw.avx2 else "no AVX2!")
    gpu = " + ".join(f"{g.short} {g.vram_mb / 1024:.0f}GB" for g in hw.gpus) or "no NVIDIA GPU"
    return {"version": __version__, "ram": f"{hw.ram_gb * 1024:.0f} MB",
            "cpu": f"{hw.cpu_short} {hw.physical_cores}c/{hw.threads}t {isa}", "gpu": gpu,
            "stt": f"{cfg['stt']['model']} ({cfg['stt']['device']})",
            "tts": cfg["tts"]["backend"], "url": cfg["strata"]["url"],
            "tools": "web, wikipedia, vatican" if cfg["tools"]["enabled"] else "off"}


class MainWindow(QMainWindow):
    def __init__(self, cfg: dict, registry, hw: hardware.Hardware | None = None,
                 launch: bool = False) -> None:
        super().__init__()
        self.cfg = cfg
        self.hw = hw or hardware.detect()
        self.setWindowTitle("Phosphor")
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
            speech_frame=b.speech_frame.emit,
        )
        self.client = StrataClient(cfg["strata"]["url"], cfg["strata"].get("model", ""))
        self.engine = VoiceEngine(cfg, registry, cb, client=self.client)

        self._build()
        b.state.connect(self._on_state)
        b.level.connect(self.scope.set_level)
        b.frame.connect(self.scope.push)
        b.user_text.connect(self._on_user_text)
        b.thought.connect(lambda t: self._write("thought", t))
        b.answer.connect(lambda t: self._write("answer", t))
        b.turn_done.connect(self._on_turn_done)
        b.error.connect(lambda m: self._note(m, theme.RED))
        b.info.connect(lambda m: self._note(m, theme.DIM))
        b.server.connect(self._on_server)
        b.tool_call.connect(self._on_tool_call)
        b.tool_result.connect(self._on_tool_result)
        b.speech_frame.connect(self.voice_wave.push)
        b.model_ready.connect(self._on_model_ready)
        self._pending_note = None
        self._restore_model()

        for err in registry.errors:
            self._note(f"plugin error: {err}", theme.RED)

        self._section = None
        self._server_model = None
        self._poll = QTimer(self, interval=3000, timeout=self._poll_server)
        self._poll.start()
        self._poll_server()
        QApplication.instance().installEventFilter(self)

        animate = bool(cfg["ui"].get("boot_animation", True))
        self.term.boot(_system_info(cfg, self.hw), animate=animate)
        if self._pending_note:
            QTimer.singleShot(200, lambda: self._note(self._pending_note, theme.DIM))
        # load the voice and Whisper in the background now, so the first time you
        # talk nothing has to wait (set stt.preload = false to load Whisper on demand)
        self.engine.load_models(need_stt=bool(cfg["stt"].get("preload", True)))
        if cfg["voice"]["listen_on_start"]:
            self.voice_btn.setChecked(True)
        if launch:
            QTimer.singleShot(1500 if animate else 100, self._launch)

    # ---------------------------------------------------------------- layout
    def _build(self) -> None:
        self.setStyleSheet(theme.STYLESHEET)
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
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
        self.term.chat_interrupt.connect(lambda: self.engine.cancel())
        lcol.addWidget(self.term, 1)
        self.gauges = HardwarePanel(self.hw)
        self.sampler = HardwareSampler(self.hw, self)
        self.sampler.sampled.connect(self.gauges.update_data)
        if self.cfg["ui"].get("show_hardware", True):
            lcol.addWidget(self.gauges)
            self.sampler.start()
        else:
            self.gauges.hide()
        split.addWidget(left)

        panel = QWidget()
        panel.setMinimumWidth(400)
        col = QVBoxLayout(panel)
        col.setContentsMargins(8, 0, 0, 0)
        col.setSpacing(8)

        col.addWidget(QLabel("◉ MIC", objectName="plate"))
        self.scope = Oscilloscope()
        self.scope.setMinimumHeight(96)
        col.addWidget(self.scope, 2)
        col.addWidget(QLabel("◉ VOICE", objectName="plate"))
        self.voice_wave = VoiceWave()
        col.addWidget(self.voice_wave, 2)
        self.lamps = Lamps()
        col.addWidget(self.lamps)

        col.addWidget(QLabel("◉ TRANSCRIPT", objectName="plate"))
        self.log = QTextBrowser()
        self.log.setOpenLinks(False)
        log_font = QFont(self.term.font_)
        log_font.setPointSize(max(9, self.term.font_.pointSize() - 1))
        self.log.setFont(log_font)
        col.addWidget(self.log, 5)

        self.input = QLineEdit(placeholderText="> type to the model, Enter to send")
        self.input.returnPressed.connect(self._send_typed)
        col.addWidget(self.input)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.launch_btn = QPushButton("▶ LAUNCH STRATA")
        self.launch_btn.clicked.connect(self._launch)
        self.shell_btn = QPushButton("$ SHELL")
        self.shell_btn.clicked.connect(lambda: self.term.run("exec bash -il"))
        self.stop_btn = QPushButton("■ STOP STRATA", objectName="danger")
        self.stop_btn.clicked.connect(self._stop_strata)
        self.voice_btn = QPushButton("◎ VOICE", checkable=True)
        self.voice_btn.toggled.connect(self._toggle_voice)
        self.ptt_btn = QPushButton("● HOLD TO TALK  [F9]")
        self.ptt_btn.pressed.connect(self.engine.ptt_press)
        self.ptt_btn.released.connect(self.engine.ptt_release)
        self.hush_btn = QPushButton("✕ HUSH", objectName="danger")
        self.hush_btn.clicked.connect(self.engine.cancel)
        self.forget_btn = QPushButton("⟲ FORGET")
        self.forget_btn.clicked.connect(self._forget)
        self.effort_btn = QPushButton()
        self.effort_btn.setToolTip("How long the model thinks before answering "
                                   "(Strata's reasoning effort). Click to change.")
        self.effort_btn.clicked.connect(self._cycle_effort)
        grid.addWidget(self.launch_btn, 0, 0)
        grid.addWidget(self.shell_btn, 0, 1)
        grid.addWidget(self.stop_btn, 0, 2)
        grid.addWidget(self.voice_btn, 1, 0)
        grid.addWidget(self.ptt_btn, 1, 1, 1, 2)
        grid.addWidget(self.hush_btn, 2, 0)
        grid.addWidget(self.effort_btn, 2, 1)
        grid.addWidget(self.forget_btn, 2, 2)
        self.model_btn = QPushButton()
        self.model_btn.setToolTip("Choose another model: Strata, or anything in your "
                                  "LM Studio library (uncensored ones included).")
        self.model_btn.clicked.connect(self._pick_model)
        grid.addWidget(self.model_btn, 3, 0, 1, 3)
        col.addLayout(grid)

        checks = QHBoxLayout()
        v = self.cfg["voice"]
        self.speak_chk = QCheckBox("SPEAK", checked=bool(v["speak_replies"]))
        self.speak_chk.toggled.connect(self._toggle_speak)
        self.web_chk = QCheckBox("WEB", checked=bool(self.cfg["tools"]["enabled"]))
        self.web_chk.setToolTip("Let the model search DuckDuckGo, Wikipedia and vatican.va. "
                                "Off = nothing leaves this machine.")
        self.web_chk.toggled.connect(lambda on: setattr(self.engine, "tools_enabled", on))
        self.barge_chk = QCheckBox("BARGE-IN", checked=bool(v["barge_in"]))
        self.barge_chk.setToolTip("Talk over the AI to interrupt it. Use headphones, "
                                  "or the speakers will interrupt it too.")
        self.barge_chk.toggled.connect(lambda on: setattr(self.engine, "barge_in", on))
        for c in (self.speak_chk, self.web_chk, self.barge_chk):
            checks.addWidget(c)
        col.addLayout(checks)

        split.addWidget(panel)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([920, 500])

        self.server_label = QLabel("SERVER: checking...", objectName="status")
        self.stats_label = QLabel("", objectName="status")
        self.statusBar().addWidget(self.server_label, 1)
        self.statusBar().addPermanentWidget(self.stats_label)
        self._update_buttons()
        self._show_model()

    # ---------------------------------------------------------------- strata
    def _launch(self) -> None:
        if self.term.running:
            return
        self.term.run(strata_command(self.cfg, self.hw))
        self.term.setFocus()

    def _stop_strata(self) -> None:
        cmd = self.cfg["strata"].get("stop_command")
        self._note("Stopping Strata...", theme.DIM)

        def run():
            if cmd:
                try:
                    subprocess.run(["bash", "-lc", cmd], capture_output=True, timeout=30)
                except (OSError, subprocess.SubprocessError) as exc:
                    self.bridge.error.emit(f"stop command failed: {exc}")
        threading.Thread(target=run, daemon=True).start()
        # if the monitor is still up a few seconds later, close it
        QTimer.singleShot(4000, lambda: self.term.running and self.term.terminate())

    def _update_buttons(self) -> None:
        running = self.term.running
        self.launch_btn.setEnabled(not running)
        self.shell_btn.setEnabled(not running)

    def _poll_server(self) -> None:
        def run():
            self.bridge.server.emit(self.client.ping())
        threading.Thread(target=run, daemon=True).start()

    def _on_server(self, model) -> None:
        self._server_model = model
        if model is None:
            self.server_label.setText(f"SERVER: offline  ({self.cfg['strata']['url']})")
            self.server_label.setStyleSheet(f"color: {theme.DIM};")
        else:
            prof = self.engine.profile
            shown = prof.name if prof is not None and prof.source != "builtin" else model
            self.server_label.setText(f"SERVER: ONLINE  {shown}")
            self.server_label.setStyleSheet(f"color: {theme.GREEN};")

    # ---------------------------------------------------------------- voice
    def _toggle_voice(self, on: bool) -> None:
        if not self.engine.set_listening(on):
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
        if self._server_model is None:
            prof = self.engine.profile
            if prof is None or prof.source == "builtin":
                self._note("Strata is offline. Press LAUNCH STRATA first.", theme.AMBER)
            else:
                self._note(f"{prof.name} is not answering at {prof.url}. Press MODEL and pick it "
                           "again to start it.", theme.AMBER)
            return
        self.engine.send_text(text)

    def _show_effort(self) -> None:
        prof = self.engine.profile
        if prof is not None and not prof.reasoning:
            self.effort_btn.setText("◐ THINK: n/a")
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
        name = prof.name if prof is not None else "Strata"
        if len(name) > 34:
            name = name[:33] + "…"
        self.model_btn.setText(f"⌬ MODEL: {name}")
        self._show_effort()

    def _restore_model(self) -> None:
        """Come back with the model you used last (nothing is started or loaded yet)."""
        p = models.active_profile(self.cfg)
        if p is not None:
            self._apply_profile(p, p.model)
            self._pending_note = f"Model: {p.name} (press MODEL and pick it to start it)."

    def _pick_model(self) -> None:
        dlg = ModelPicker(self.cfg, self.engine.profile or models.builtin_profile(self.cfg), self)
        if dlg.exec() != ModelPicker.Accepted or dlg.chosen is None:
            return
        self._switch_model(dlg.chosen, dlg.stop_strata)

    def _switch_model(self, profile, stop_strata: bool) -> None:
        self.model_btn.setEnabled(False)
        self._note(f"Switching to {profile.name}...", theme.DIM)
        say = self.bridge.info.emit

        def run():
            try:
                if stop_strata and profile.source != "builtin":
                    cmd = self.cfg["strata"].get("stop_command")
                    if cmd and models.server_ids(self.cfg["strata"]["url"]) is not None:
                        say("Stopping Strata to free GPU memory...")
                        subprocess.run(["bash", "-lc", cmd], capture_output=True, timeout=30)
                model_id = models.prepare(profile, say)
            except Exception as exc:  # a failed switch must leave the old model working
                self.bridge.error.emit(f"could not switch model: {exc}")
                model_id = None
            self.bridge.model_ready.emit(profile, model_id)
        threading.Thread(target=run, daemon=True).start()

    def _on_model_ready(self, profile, model_id) -> None:
        self.model_btn.setEnabled(True)
        if model_id is None:
            self._note(f"{profile.name} is not available; staying on "
                       f"{(self.engine.profile.name if self.engine.profile else 'Strata')}.",
                       theme.AMBER)
            return
        self._apply_profile(profile, model_id)
        models.set_active(profile)
        web = "web search on" if profile.tools else "web search off"
        self._note(f"Now talking to {profile.name} ({web}, temperature "
                   f"{profile.temperature:g}). Conversation memory was cleared.", theme.GREEN)
        self._poll_server()

    def _apply_profile(self, profile, model_id) -> None:
        self.engine.apply_profile(profile, model_id)
        self.client = self.engine.client
        self.web_chk.blockSignals(True)
        self.web_chk.setChecked(bool(profile.tools))
        self.web_chk.blockSignals(False)
        self._show_model()

    def _forget(self) -> None:
        self.engine.clear_history()
        self._note("Conversation memory cleared.", theme.DIM)

    STATUS = {"loading": "loading…", "listening": "listening", "hearing": "hearing you",
              "transcribing": "transcribing…", "thinking": "thinking…",
              "searching": "searching…", "speaking": "speaking"}

    def _on_state(self, state: str) -> None:
        self.lamps.set_state(state)
        self.term.set_chat_status(self.STATUS.get(state, ""))

    def eventFilter(self, obj, event) -> bool:
        et = event.type()
        if (et == QEvent.KeyPress and event.modifiers() & Qt.AltModifier
                and event.key() in (Qt.Key_1, Qt.Key_2)):
            self.term.show_channel("strata" if event.key() == Qt.Key_1 else "chat")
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

    def _note(self, msg: str, color: str) -> None:
        self._append(("\n" if self.log.document().characterCount() > 1 else "") + f"// {msg}\n",
                     color, italic=True)
        self._section = None
        self.term.chat_event("note", msg, color == theme.RED)

    def _on_user_text(self, text: str) -> None:
        self._append(("\n" if self.log.document().characterCount() > 1 else "") + "YOU › ",
                     theme.AMBER, bold=True)
        self._append(text + "\n", "#ffd89a")
        self._section = None
        self.term.chat_event("user", text)
        if self.cfg["ui"].get("crt_follow", True):
            self.term.show_channel("chat")

    def _write(self, kind: str, text: str) -> None:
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
            self._append(text, "#6f8f76", italic=True)
        else:
            self._append(text, "#c8ffd8")

    def _on_tool_call(self, name: str, args) -> None:
        detail = " · ".join(str(v) for v in args.values()) if isinstance(args, dict) else str(args)
        if self._section == "answer":
            self._append("\n", theme.DIM)
        self._append("WEB › ", "#7fd8ff", bold=True)
        self._append(f"{name}: {detail}\n", "#9fdcf5")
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

    def _on_turn_done(self, stats: dict) -> None:
        self._section = None
        parts = []
        if stats.get("approx_tok_s"):
            parts.append(f"~{stats['approx_tok_s']:.1f} tok/s")
        if stats.get("first_token_s") is not None:
            parts.append(f"first word {stats['first_token_s']:.1f}s")
        if parts:
            self._append("\n   " + " · ".join(parts) + "\n", theme.DIM, italic=True)
            self.stats_label.setText("LAST: " + " · ".join(parts))
        else:
            self._append("\n", theme.DIM)
        self.term.chat_event("done", " · ".join(parts))

    # ---------------------------------------------------------------- close
    def closeEvent(self, event) -> None:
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
            if clicked is stop and self.cfg["strata"].get("stop_command"):
                try:
                    subprocess.run(["bash", "-lc", self.cfg["strata"]["stop_command"]],
                                   capture_output=True, timeout=30)
                except (OSError, subprocess.SubprocessError):
                    pass
            self.term.terminate()
        self.engine.shutdown()
        super().closeEvent(event)
