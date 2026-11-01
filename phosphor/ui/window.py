"""Main window: the CRT on the left, the comms panel on the right."""

from __future__ import annotations

import shutil
import subprocess
import threading

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import __version__
from ..config import DATA_DIR
from ..engine import Callbacks, VoiceEngine
from ..llm import StrataClient
from . import theme
from .scope import Lamps, Oscilloscope
from .terminal import CRTTerminal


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


def _system_info(cfg: dict) -> dict:
    ram = "?"
    try:
        with open("/proc/meminfo") as fh:
            kb = int(fh.readline().split()[1])
        ram = f"{kb // 1024} MB"
    except (OSError, ValueError, IndexError):
        pass
    gpu = "no nvidia-smi"
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=3)
            gpu = out.stdout.strip().splitlines()[0] if out.stdout.strip() else gpu
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
    return {"version": __version__, "ram": ram, "gpu": gpu,
            "stt": f"{cfg['stt']['model']} on {cfg['stt']['device']}",
            "tts": cfg["tts"]["backend"], "url": cfg["strata"]["url"]}


class MainWindow(QMainWindow):
    def __init__(self, cfg: dict, registry) -> None:
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle("Phosphor")
        icon = DATA_DIR / "phosphor.svg"
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        self.resize(1440, 860)

        self.bridge = Bridge()
        b = self.bridge
        cb = Callbacks(
            state=b.state.emit, level=b.level.emit, frame=b.frame.emit,
            user_text=b.user_text.emit, thought=b.thought.emit, answer=b.answer.emit,
            turn_done=b.turn_done.emit, error=b.error.emit, info=b.info.emit,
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

        for err in registry.errors:
            self._note(f"plugin error: {err}", theme.RED)

        self._section = None
        self._server_model = None
        self._poll = QTimer(self, interval=3000, timeout=self._poll_server)
        self._poll.start()
        self._poll_server()
        QApplication.instance().installEventFilter(self)

        self.term.boot(_system_info(cfg), animate=bool(cfg["ui"].get("boot_animation", True)))
        if cfg["voice"]["speak_replies"]:
            self.engine.load_models(need_stt=False)
        if cfg["voice"]["listen_on_start"]:
            self.voice_btn.setChecked(True)

    # ---------------------------------------------------------------- layout
    def _build(self) -> None:
        self.setStyleSheet(theme.STYLESHEET)
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(10, 10, 10, 6)
        split = QSplitter(Qt.Horizontal)
        outer.addWidget(split)

        self.term = CRTTerminal(self.cfg["ui"])
        self.term.process_started.connect(self._update_buttons)
        self.term.process_finished.connect(lambda _c: self._update_buttons())
        split.addWidget(self.term)

        panel = QWidget()
        panel.setMinimumWidth(400)
        col = QVBoxLayout(panel)
        col.setContentsMargins(8, 0, 0, 0)
        col.setSpacing(8)

        col.addWidget(QLabel("◉ SIGNAL", objectName="plate"))
        self.scope = Oscilloscope()
        col.addWidget(self.scope, 2)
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
        grid.addWidget(self.launch_btn, 0, 0)
        grid.addWidget(self.shell_btn, 0, 1)
        grid.addWidget(self.stop_btn, 0, 2)
        grid.addWidget(self.voice_btn, 1, 0)
        grid.addWidget(self.ptt_btn, 1, 1, 1, 2)
        grid.addWidget(self.hush_btn, 2, 0)
        grid.addWidget(self.forget_btn, 2, 1, 1, 2)
        col.addLayout(grid)

        checks = QHBoxLayout()
        v = self.cfg["voice"]
        self.speak_chk = QCheckBox("SPEAK", checked=bool(v["speak_replies"]))
        self.speak_chk.toggled.connect(self._toggle_speak)
        self.thoughts_chk = QCheckBox("READ THOUGHTS", checked=bool(v["speak_thoughts"]))
        self.thoughts_chk.toggled.connect(lambda on: setattr(self.engine, "speak_thoughts", on))
        self.barge_chk = QCheckBox("BARGE-IN", checked=bool(v["barge_in"]))
        self.barge_chk.setToolTip("Talk over the AI to interrupt it. Use headphones, "
                                  "or the speakers will interrupt it too.")
        self.barge_chk.toggled.connect(lambda on: setattr(self.engine, "barge_in", on))
        for c in (self.speak_chk, self.thoughts_chk, self.barge_chk):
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

    # ---------------------------------------------------------------- strata
    def _launch(self) -> None:
        self.term.run(self.cfg["strata"]["command"])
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
            self.server_label.setText(f"SERVER: ONLINE  {model}")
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
        if not text:
            return
        self.input.clear()
        if self._server_model is None:
            self._note("Strata is offline. Press LAUNCH STRATA first.", theme.AMBER)
            return
        self.engine.send_text(text)

    def _forget(self) -> None:
        self.engine.clear_history()
        self._note("Conversation memory cleared.", theme.DIM)

    def _on_state(self, state: str) -> None:
        self.lamps.set_state(state)

    def eventFilter(self, obj, event) -> bool:
        et = event.type()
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

    def _on_user_text(self, text: str) -> None:
        self._append(("\n" if self.log.document().characterCount() > 1 else "") + "YOU › ",
                     theme.AMBER, bold=True)
        self._append(text + "\n", "#ffd89a")
        self._section = None

    def _write(self, kind: str, text: str) -> None:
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
