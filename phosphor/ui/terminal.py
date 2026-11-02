"""A real terminal (pty + pyte emulator) drawn as a glowing CRT.

Strata's monitor runs inside it exactly as it would in Konsole: keys are passed
through, the window size is reported to the program, and terminal queries are
answered.
"""

from __future__ import annotations

import errno
import fcntl
import os
import pty
import select
import shutil
import signal
import struct
import subprocess
import termios
import time

import pyte
from PySide6.QtCore import QObject, QPointF, QRectF, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRegion,
)
from PySide6.QtWidgets import QWidget

from . import theme
from .chattape import ChatTape, tail_text

# ------------------------------------------------------------------ process


class PtyProcess(QObject):
    output = Signal(bytes)
    finished = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.pid: int | None = None
        self.fd: int | None = None
        self._notifier: QSocketNotifier | None = None
        self._watch: QTimer | None = None
        self._popen: subprocess.Popen | None = None

    @property
    def running(self) -> bool:
        return self.pid is not None

    def start(self, command: str, cols: int, rows: int) -> None:
        env = dict(os.environ)
        env.update(TERM="xterm-256color", COLORTERM="truecolor", COLUMNS=str(cols),
                   LINES=str(rows))
        local_bin = os.path.expanduser("~/.local/bin")
        if local_bin not in env.get("PATH", "").split(":"):
            env["PATH"] = f"{local_bin}:{env.get('PATH', '')}"
        if shutil.which("setsid"):
            # spawn without forking this (multi-threaded) Python process by hand:
            # `setsid -c` makes the child a session leader with the pty as its terminal
            master, slave = os.openpty()
            self.resize_fd(slave, cols, rows)
            self._popen = subprocess.Popen(
                ["setsid", "-c", "bash", "-lc", command],
                stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True)
            os.close(slave)
            self.pid, self.fd = self._popen.pid, master
        else:
            pid, fd = pty.fork()
            if pid == 0:
                try:
                    os.execvpe("bash", ["bash", "-lc", command], env)
                finally:
                    os._exit(127)
            self.pid, self.fd = pid, fd
            self.resize(cols, rows)
        self._notifier = QSocketNotifier(self.fd, QSocketNotifier.Read, self)
        self._notifier.activated.connect(self._readable)
        # background children can keep the pty open after the program exits,
        # so also watch the process itself
        self._watch = QTimer(self, interval=500, timeout=self._check_exit)
        self._watch.start()

    def _check_exit(self) -> None:
        if self.pid is None:
            return
        if self._popen is not None:
            done = self._popen.poll() is not None
        else:
            try:
                done = os.waitpid(self.pid, os.WNOHANG)[0] != 0
            except ChildProcessError:
                done = True
        if done:
            self._drain()
            self._reap()

    def _drain(self) -> None:
        if self.fd is None:
            return
        while select.select([self.fd], [], [], 0)[0]:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break
            if not data:
                break
            self.output.emit(data)

    def _readable(self) -> None:
        try:
            data = os.read(self.fd, 65536)
        except OSError as exc:
            if exc.errno not in (errno.EIO, errno.EBADF):
                raise
            data = b""
        if data:
            self.output.emit(data)
        else:
            self._reap()

    def _reap(self) -> None:
        if self.pid is None:
            return
        if self._notifier:
            self._notifier.setEnabled(False)
            self._notifier = None
        if self._watch:
            self._watch.stop()
            self._watch = None
        code = 0
        if self._popen is not None:
            code = self._popen.wait()
            if code < 0:  # killed by a signal
                code = 128 - code
        else:
            try:
                _, status = os.waitpid(self.pid, 0)
                code = os.waitstatus_to_exitcode(status)
            except ChildProcessError:
                pass
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        self.pid = self.fd = None
        self._popen = None
        self.finished.emit(code)

    def write(self, data: bytes) -> None:
        if self.fd is not None:
            try:
                os.write(self.fd, data)
            except OSError:
                pass

    def resize(self, cols: int, rows: int) -> None:
        if self.fd is not None:
            self.resize_fd(self.fd, cols, rows)

    @staticmethod
    def resize_fd(fd: int, cols: int, rows: int) -> None:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def terminate(self) -> None:
        if self.pid:
            try:
                os.killpg(self.pid, signal.SIGHUP)
            except ProcessLookupError:
                pass


class _ReplyScreen(pyte.Screen):
    """pyte screen that answers terminal queries (cursor position, device attrs)."""

    def __init__(self, cols, rows, reply):
        super().__init__(cols, rows)
        self._reply = reply

    def write_process_input(self, data: str) -> None:
        self._reply(data.encode())


# ------------------------------------------------------------------ keys

_KEYS = {
    Qt.Key_Return: b"\r", Qt.Key_Enter: b"\r", Qt.Key_Backspace: b"\x7f",
    Qt.Key_Tab: b"\t", Qt.Key_Escape: b"\x1b", Qt.Key_Up: b"\x1b[A", Qt.Key_Down: b"\x1b[B",
    Qt.Key_Right: b"\x1b[C", Qt.Key_Left: b"\x1b[D", Qt.Key_Home: b"\x1b[H",
    Qt.Key_End: b"\x1b[F", Qt.Key_PageUp: b"\x1b[5~", Qt.Key_PageDown: b"\x1b[6~",
    Qt.Key_Insert: b"\x1b[2~", Qt.Key_Delete: b"\x1b[3~", Qt.Key_Backtab: b"\x1b[Z",
    Qt.Key_F1: b"\x1bOP", Qt.Key_F2: b"\x1bOQ", Qt.Key_F3: b"\x1bOR", Qt.Key_F4: b"\x1bOS",
    Qt.Key_F5: b"\x1b[15~", Qt.Key_F6: b"\x1b[17~", Qt.Key_F7: b"\x1b[18~",
    Qt.Key_F8: b"\x1b[19~", Qt.Key_F10: b"\x1b[21~", Qt.Key_F11: b"\x1b[23~",
}


def key_to_bytes(key: int, text: str, modifiers) -> bytes | None:
    if modifiers & Qt.ControlModifier and Qt.Key_A <= key <= Qt.Key_Z:
        return bytes([key - Qt.Key_A + 1])
    if key in _KEYS:
        return _KEYS[key]
    if text:
        return text.encode()
    return None


# ------------------------------------------------------------------ widget

_BLOCKS = {  # block elements drawn as exact rectangles so bars line up
    "█": (0, 0, 1, 1), "▀": (0, 0, 1, .5), "▄": (0, .5, 1, .5), "▌": (0, 0, .5, 1),
    "▐": (.5, 0, .5, 1), "▁": (0, 7 / 8, 1, 1 / 8), "▂": (0, 6 / 8, 1, 2 / 8),
    "▃": (0, 5 / 8, 1, 3 / 8), "▅": (0, 3 / 8, 1, 5 / 8), "▆": (0, 2 / 8, 1, 6 / 8),
    "▇": (0, 1 / 8, 1, 7 / 8), "▉": (0, 0, 7 / 8, 1), "▊": (0, 0, 6 / 8, 1),
    "▋": (0, 0, 5 / 8, 1), "▍": (0, 0, 3 / 8, 1), "▎": (0, 0, 2 / 8, 1),
    "▏": (0, 0, 1 / 8, 1),
}
_SHADES = {"░": 0.25, "▒": 0.5, "▓": 0.75}

# box-drawing lines drawn as real strokes: (left, right, up, down), 1 = light, 2 = heavy
_L, _H = 1, 2
_BOX = {
    "─": (_L, _L, 0, 0), "│": (0, 0, _L, _L), "┌": (0, _L, 0, _L), "┐": (_L, 0, 0, _L),
    "└": (0, _L, _L, 0), "┘": (_L, 0, _L, 0), "├": (0, _L, _L, _L), "┤": (_L, 0, _L, _L),
    "┬": (_L, _L, 0, _L), "┴": (_L, _L, _L, 0), "┼": (_L, _L, _L, _L),
    "╭": (0, _L, 0, _L), "╮": (_L, 0, 0, _L), "╰": (0, _L, _L, 0), "╯": (_L, 0, _L, 0),
    "━": (_H, _H, 0, 0), "┃": (0, 0, _H, _H), "┏": (0, _H, 0, _H), "┓": (_H, 0, 0, _H),
    "┗": (0, _H, _H, 0), "┛": (_H, 0, _H, 0), "┣": (0, _H, _H, _H), "┫": (_H, 0, _H, _H),
    "┳": (_H, _H, 0, _H), "┻": (_H, _H, _H, 0), "╋": (_H, _H, _H, _H),
    "═": (_H, _H, 0, 0), "║": (0, 0, _H, _H), "╔": (0, _H, 0, _H), "╗": (_H, 0, 0, _H),
    "╚": (0, _H, _H, 0), "╝": (_H, 0, _H, 0), "╠": (0, _H, _H, _H), "╣": (_H, 0, _H, _H),
    "╦": (_H, _H, 0, _H), "╩": (_H, _H, _H, 0), "╬": (_H, _H, _H, _H),
    "╴": (_L, 0, 0, 0), "╶": (0, _L, 0, 0), "╵": (0, 0, _L, 0), "╷": (0, 0, 0, _L),
}

BOOT_TEXT = [
    "\x1b[2J\x1b[H",
    "\x1b[1mPHOSPHOR\x1b[0m terminal interface  v{version}",
    "(c) the operator. all rights reserved.",
    "",
    "PROCESSOR .......................... {cpu}",
    "MEMORY TEST ........................ {ram} OK",
    "GRAPHICS ........................... {gpu}",
    "SPEECH IN .......................... whisper / {stt}",
    "SPEECH OUT ......................... {tts}",
    "LOOKUPS ............................ {tools}",
    "INFERENCE ENGINE ................... strata @ {url}",
    "",
    "\x1b[32mREADY.\x1b[0m",
    "",
    "Press \x1b[1m[LAUNCH STRATA]\x1b[0m to bring the model online,",
    "or \x1b[1m[SHELL]\x1b[0m for a command line.",
    "",
    "\x1b[2mCH1 = this screen.  CH2 = chat terminal (ALT+2, or click CH2 below).\x1b[0m",
    "\x1b[2mOn CH2, type /help for commands or /tour if you are new to this.\x1b[0m",
    "",
]


class CRTTerminal(QWidget):
    """Two channels on one CRT: CH1 runs a real program (Strata's monitor or a
    shell) in a pty; CH2 is the conversation as a terminal session, with a prompt
    you can type into.

    Drawing is layered and cached so the CRT costs little CPU (Strata needs the CPU
    for its experts): the case and the glass effects are pictures made once per
    size, only the text lines that changed are drawn again, the glow is rebuilt at
    most ten times a second, and the cursor and the prompt are drawn on top.
    """

    process_started = Signal()
    process_finished = Signal(int)
    chat_submit = Signal(str)
    chat_interrupt = Signal()
    chat_complete = Signal(str)  # Tab on CH2: the window answers with complete_chat()
    channel_changed = Signal(str)

    BEZEL = 22
    PAD = 12
    GLOW_MS = 100  # the glow trails the text by up to this long, like phosphor persistence

    def __init__(self, ui_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self.ui = ui_cfg
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setMinimumSize(520, 360)

        family = ui_cfg.get("font_family") or ""
        self.font_ = QFont(family) if family else QFontDatabase.systemFont(
            QFontDatabase.FixedFont)
        self.font_.setStyleHint(QFont.Monospace)
        self.font_.setPointSize(int(ui_cfg.get("font_size", 12)))
        self.bold_font = QFont(self.font_)
        self.bold_font.setBold(True)
        fm = QFontMetricsF(self.font_)
        self.cw = fm.horizontalAdvance("M")
        self.ch = fm.height()
        self.ascent = fm.ascent()

        self.cols, self.rows = 80, 24
        self.proc = PtyProcess(self)
        self.proc.output.connect(self._on_output)
        self.proc.finished.connect(self._on_finished)
        self.term_screen = _ReplyScreen(self.cols, self.rows, self.proc.write)
        self.stream = pyte.ByteStream(self.term_screen)
        self.chat_screen = pyte.Screen(self.cols, self.rows - 1)
        self.chat_stream = pyte.Stream(self.chat_screen)
        self.tape = ChatTape(self.cols, thought_cap=int(ui_cfg.get("crt_thoughts_max", 600)),
                             cps=int(ui_cfg.get("crt_type_cps", 160)))
        self.channel = "strata"
        self.chat_buffer = ""
        self.chat_status = ""
        self._chat_history: list[str] = []
        self._hist_pos = 0
        self._activity = {"strata": False, "chat": False}
        self._type_timer = QTimer(self, interval=33, timeout=self._type_tick)
        self._last_tick = 0.0
        self._relayout_timer = QTimer(self, singleShot=True, interval=120,
                                      timeout=self._relayout_chat)

        # caches (see the class docstring)
        self._styles: dict = {}
        self._colors: dict = {}
        self._frame: QImage | None = None  # text of the shown channel, transparent
        self._frame_channel: str | None = None
        self._full = True  # the whole text layer must be drawn again
        self._glow: QImage | None = None
        self._glow_rows: set[int] = set()
        self._glow_timer = QTimer(self, singleShot=True, interval=self.GLOW_MS,
                                  timeout=self._rebuild_glow)
        self._chrome: QPixmap | None = None  # case and glass background
        self._overlay: QPixmap | None = None  # scanlines, vignette, shine, glass rim
        self._static_key = None
        self._cursor_rect: QRectF | None = None  # where the cursor was last drawn

        self._cursor_on = True
        self._repaint = QTimer(self, singleShot=True, interval=16, timeout=self._schedule_dirty)
        self._blink = QTimer(self, interval=530, timeout=self._toggle_cursor)
        self._blink.start()
        self._boot_lines: list[str] = []
        self._boot_timer = QTimer(self, interval=70, timeout=self._boot_step)
        self._mode = ui_cfg.get("phosphor", "color")

    # ---------------------------------------------------------------- channels
    @property
    def screen(self):
        return self.chat_screen if self.channel == "chat" else self.term_screen

    def show_channel(self, name: str) -> None:
        if name not in ("strata", "chat") or name == self.channel:
            return
        self.channel = name
        self._activity[name] = False
        self._full = True
        self.channel_changed.emit(name)
        self.update()

    def chat_event(self, kind: str, *args) -> None:
        self.tape.add(kind, *args)
        if kind == "done":
            self.tape.flush()
        if self.channel != "chat" and not self._activity["chat"]:
            self._activity["chat"] = True
            self._update_buttons()
        if not self._type_timer.isActive():
            self._last_tick = time.monotonic()
            self._type_timer.start()

    def chat_print(self, text: str, style: str = "note") -> None:
        """Print lines on CH2 straight away (command output, help, explanations)."""
        self.tape.add("print", text, style)
        if not self._type_timer.isActive():
            self._last_tick = time.monotonic()
            self._type_timer.start()

    def set_chat_status(self, text: str) -> None:
        if text == self.chat_status:
            return
        self.chat_status = text
        if self.channel == "chat":
            self.update(self._prompt_rect().toAlignedRect())

    def _type_tick(self) -> None:
        now = time.monotonic()
        dt, self._last_tick = now - self._last_tick, now
        text = self.tape.take(dt)
        if text:
            self.chat_stream.feed(text)
            if self.channel == "chat":
                self._schedule_dirty()
        if not self.tape.busy:
            self._type_timer.stop()

    # ---------------------------------------------------------------- process
    @property
    def running(self) -> bool:
        return self.proc.running

    def run(self, command: str) -> None:
        if self.proc.running:
            return
        self._boot_timer.stop()
        self.term_screen.reset()
        self.show_channel("strata")
        self.proc.start(command, self.cols, self.rows)
        self.process_started.emit()
        self._full = True
        self.update()

    def send(self, data: bytes) -> None:
        self.proc.write(data)

    def terminate(self) -> None:
        self.proc.terminate()

    def _on_output(self, data: bytes) -> None:
        self.stream.feed(data)
        if self.channel != "strata":
            if not self._activity["strata"]:
                self._activity["strata"] = True
                self._update_buttons()
            return
        if not self._repaint.isActive():  # gather bursts of output into one redraw
            self._repaint.start()

    def _on_finished(self, code: int) -> None:
        self.feed_text(f"\r\n\x1b[33m[process exited with code {code}]\x1b[0m\r\n")
        self.process_finished.emit(code)
        self._update_buttons()

    def feed_text(self, text: str) -> None:
        self.stream.feed(text.replace("\n", "\r\n").replace("\r\r", "\r").encode())
        if self.channel == "strata":
            self._schedule_dirty()

    # ---------------------------------------------------------------- boot
    def boot(self, info: dict, animate: bool = True) -> None:
        lines = [line.format(**info) for line in BOOT_TEXT]
        if not animate:
            self.feed_text("\n".join(lines))
            return
        self._boot_lines = lines
        self._boot_timer.start()

    def _boot_step(self) -> None:
        if not self._boot_lines or self.proc.running:
            self._boot_timer.stop()
            self._update_buttons()
            return
        line = self._boot_lines.pop(0)
        self.feed_text(line if line.startswith("\x1b[2J") else line + "\n")

    # ---------------------------------------------------------------- geometry
    def _screen_rect(self) -> QRectF:
        b = self.BEZEL
        return QRectF(b, b, self.width() - 2 * b, self.height() - 2 * b - 10)

    def _inner_rect(self) -> QRectF:
        return self._screen_rect().adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)

    def _row_rect(self, y: int, margin: float = 2.0) -> QRectF:
        inner = self._inner_rect()
        return QRectF(inner.left(), inner.top() + y * self.ch - margin, inner.width(),
                      self.ch + 2 * margin)

    def _prompt_rect(self) -> QRectF:
        return self._row_rect(self.rows - 1)

    def resizeEvent(self, event) -> None:
        r = self._inner_rect()
        cols = max(20, int(r.width() // self.cw))
        rows = max(5, int(r.height() // self.ch))
        if (cols, rows) != (self.cols, self.rows):
            self.cols, self.rows = cols, rows
            self.term_screen.resize(rows, cols)
            self.proc.resize(cols, rows)
            # CH2: one row is the prompt. Laying the whole conversation out again is
            # the slow part, so it waits until the window stops changing size.
            self.chat_screen.resize(rows - 1, cols)
            self._relayout_timer.start()
        self._frame = None
        self._full = True
        super().resizeEvent(event)

    def _relayout_chat(self) -> None:
        chunks = self.tape.relayout(self.cols)
        self.chat_screen.reset()
        self.chat_stream.feed(tail_text(chunks, self.rows * 3))
        if self.channel == "chat":
            self._full = True
            self.update()

    # ---------------------------------------------------------------- input
    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F9:  # reserved for push-to-talk
            event.ignore()
            return
        if event.modifiers() & Qt.AltModifier and event.key() in (Qt.Key_1, Qt.Key_2):
            self.show_channel("strata" if event.key() == Qt.Key_1 else "chat")
            return
        if self.channel == "chat":
            self._chat_key(event)
            return
        data = key_to_bytes(event.key(), event.text(), event.modifiers())
        if data and self.proc.running:
            self.proc.write(data)
        else:
            super().keyPressEvent(event)

    def _chat_key(self, event) -> None:
        key, mods, text = event.key(), event.modifiers(), event.text()
        ctrl = bool(mods & Qt.ControlModifier)
        if key in (Qt.Key_Return, Qt.Key_Enter):
            line = self.chat_buffer.strip()
            self.chat_buffer = ""
            if line:
                if not self._chat_history or self._chat_history[-1] != line:
                    self._chat_history.append(line)
                self._hist_pos = len(self._chat_history)
                self.chat_submit.emit(line)
        elif key == Qt.Key_Tab:
            self.chat_complete.emit(self.chat_buffer)
        elif key == Qt.Key_Backspace:
            self.chat_buffer = self.chat_buffer[:-1]
        elif key == Qt.Key_Escape or (ctrl and key == Qt.Key_U):
            self.chat_buffer = ""
        elif ctrl and key == Qt.Key_C:
            self.chat_buffer = ""
            self.chat_interrupt.emit()
        elif ctrl and key == Qt.Key_L:
            self.clear_chat_screen()
        elif ctrl and key == Qt.Key_V:
            from PySide6.QtWidgets import QApplication
            clip = QApplication.clipboard().text().replace("\n", " ")
            self.chat_buffer += clip
        elif key == Qt.Key_Up and self._chat_history:
            self._hist_pos = max(0, self._hist_pos - 1)
            self.chat_buffer = self._chat_history[self._hist_pos]
        elif key == Qt.Key_Down and self._chat_history:
            self._hist_pos = min(len(self._chat_history), self._hist_pos + 1)
            self.chat_buffer = (self._chat_history[self._hist_pos]
                                if self._hist_pos < len(self._chat_history) else "")
        elif text and text.isprintable() and not ctrl:
            self.chat_buffer += text
        else:
            return
        self._cursor_on = True
        self.update(self._prompt_rect().toAlignedRect())

    def set_chat_buffer(self, text: str) -> None:
        self.chat_buffer = text
        self.update(self._prompt_rect().toAlignedRect())

    def clear_chat_screen(self) -> None:
        """Ctrl+L: wipe CH2 (the conversation itself is kept)."""
        self.tape.clear()
        self.chat_screen.reset()
        if self.channel == "chat":
            self._full = True
            self.update()

    def focusNextPrevChild(self, nxt: bool) -> bool:
        return False  # Tab belongs to the terminal program

    def focusInEvent(self, event) -> None:
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self.update()
        super().focusOutEvent(event)

    def _channel_buttons(self) -> list[tuple[str, str, QRectF]]:
        h = self.height()
        return [("strata", "CH1 STRATA", QRectF(40, h - 27, 92, 18)),
                ("chat", "CH2 CHAT", QRectF(138, h - 27, 82, 18))]

    def _update_buttons(self) -> None:
        h, w = self.height(), self.width()
        self.update(QRectF(30, h - 30, 200, 24).toAlignedRect())
        self.update(QRectF(w - 52, h - 28, 24, 24).toAlignedRect())

    def mousePressEvent(self, event) -> None:
        for name, _label, rect in self._channel_buttons():
            if rect.contains(event.position()):
                self.show_channel(name)
                break
        self.setFocus()
        super().mousePressEvent(event)

    # ---------------------------------------------------------------- color
    @property
    def mode(self) -> str:
        return self._mode

    @mode.setter
    def mode(self, value: str) -> None:
        self._mode = value
        self._styles.clear()
        self._colors.clear()
        self._full = True
        self.update()

    def _make_color(self, name: str, default: str, bold: bool = False) -> QColor:
        if name == "default":
            c = QColor(default)
        elif len(name) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in name):
            c = QColor("#" + name)
        else:
            key = name.replace(" ", "")
            if bold and not key.startswith("bright") and default == theme.DEFAULT_FG:
                key = "bright" + key
            c = QColor(theme.ANSI.get(key, default))
        if self._mode in theme.PHOSPHOR:
            p = theme.PHOSPHOR[self._mode]
            lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
            k = 0.12 + 0.88 * lum ** 0.8
            c = QColor.fromRgbF(p.redF() * k, p.greenF() * k, p.blueF() * k)
        return c

    def _qcolor(self, name: str, default: str, bold: bool = False,
                alpha: int | None = None) -> QColor:
        """A colour mapped to the phosphor mode. A fresh copy when alpha is given."""
        key = (name, default, bold)
        c = self._colors.get(key)
        if c is None:
            c = self._colors[key] = self._make_color(name, default, bold)
        if alpha is None:
            return c
        c = QColor(c)
        c.setAlpha(alpha)
        return c

    def _style(self, fg_name: str, bg_name: str, bold: bool, reverse: bool):
        key = (fg_name, bg_name, bold, reverse)
        st = self._styles.get(key)
        if st is None:
            fg = self._make_color(fg_name, theme.DEFAULT_FG, bold)
            bg = self._make_color(bg_name, theme.DEFAULT_BG) if bg_name != "default" else None
            if reverse:
                fg, bg = (bg or QColor(theme.DEFAULT_BG)), fg
            if bold:
                fg = fg.lighter(118)
            st = self._styles[key] = (fg, bg)
        return st

    # ---------------------------------------------------------------- text layer
    def _toggle_cursor(self) -> None:
        self._cursor_on = not self._cursor_on
        if self.channel == "chat":
            self.update(self._prompt_rect().toAlignedRect())
        elif self._cursor_rect is not None:
            self.update(self._cursor_rect.toAlignedRect())
        else:
            self._update_cursor_region()
        if self._activity["strata"] or self._activity["chat"] or self._boot_timer.isActive():
            self._update_buttons()

    def _update_cursor_region(self) -> None:
        rect = self._current_cursor_rect()
        if rect is not None:
            self.update(rect.toAlignedRect())

    def _current_cursor_rect(self) -> QRectF | None:
        if self.channel != "strata":
            return None
        scr = self.term_screen
        cur = scr.cursor
        if cur.hidden or cur.y >= scr.lines or cur.x >= scr.columns:
            return None
        inner = self._inner_rect()
        return QRectF(inner.left() + cur.x * self.cw - 1, inner.top() + cur.y * self.ch - 1,
                      self.cw + 2, self.ch + 2)

    def _schedule_dirty(self) -> None:
        """Ask Qt to repaint only the rows that changed, plus where the cursor was."""
        if self._frame is None or self._full or self._frame_channel != self.channel:
            self.update()
            return
        scr = self.screen
        region = QRegion()
        for y in scr.dirty:
            if y < scr.lines:
                region += self._row_rect(y).toAlignedRect()
        if self.channel == "strata":
            for rect in (self._cursor_rect, self._current_cursor_rect()):
                if rect is not None:
                    region += rect.toAlignedRect()
        if not region.isEmpty():
            self.update(region)

    def _sync_frame(self) -> None:
        """Bring the text layer up to date: everything, or just the changed rows."""
        scr = self.screen
        inner = self._inner_rect()
        dpr = self.devicePixelRatioF()
        want = (int(inner.width() * dpr), int(inner.height() * dpr))
        if (self._frame is None or self._full or self._frame_channel != self.channel
                or (self._frame.width(), self._frame.height()) != want):
            self._frame = QImage(want[0], want[1], QImage.Format_ARGB32_Premultiplied)
            self._frame.setDevicePixelRatio(dpr)
            self._frame.fill(Qt.transparent)
            p = QPainter(self._frame)
            p.setRenderHint(QPainter.TextAntialiasing)
            for y in range(scr.lines):
                p.setClipRect(self._band(y))
                self._draw_line(p, scr, y)
            p.end()
            scr.dirty.clear()
            self._full = False
            self._frame_channel = self.channel
            self._glow_rows.clear()
            self._rebuild_glow(update=False)
            return
        rows = sorted(y for y in scr.dirty if y < scr.lines)
        scr.dirty.clear()
        if not rows:
            return
        p = QPainter(self._frame)
        p.setRenderHint(QPainter.TextAntialiasing)
        for y in rows:
            band = self._band(y)
            p.setClipRect(band)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(band, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            self._draw_line(p, scr, y)
        p.end()
        self._glow_rows.update(rows)
        if self.ui.get("bloom", True) and not self._glow_timer.isActive():
            self._glow_timer.start()

    def _band(self, y: int) -> QRectF:
        """Row y's strip of the text layer, on whole device pixels. Each pixel belongs
        to exactly one row, so redrawing one row never disturbs its neighbours."""
        dpr = self.devicePixelRatioF()
        top = int(y * self.ch * dpr) / dpr
        bottom = int((y + 1) * self.ch * dpr) / dpr
        width = self._frame.width() / dpr if self._frame is not None else 10_000
        return QRectF(0, top, width, bottom - top)

    def _rebuild_glow(self, update: bool = True) -> None:
        """Cheap bloom: shrink the text to a fifth and blow it back up."""
        if not self.ui.get("bloom", True) or self._frame is None:
            self._glow = None
            return
        f = self._frame
        small = f.scaled(max(1, f.width() // 5), max(1, f.height() // 5),
                         Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self._glow = small.scaled(f.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self._glow.setDevicePixelRatio(f.devicePixelRatio())
        if update and self._glow_rows:
            region = QRegion()
            for y in self._glow_rows:
                region += self._row_rect(y, margin=14).toAlignedRect()
            self._glow_rows.clear()
            self.update(region)

    def _draw_line(self, p: QPainter, scr, y: int) -> None:
        cw, ch, asc = self.cw, self.ch, self.ascent
        top = y * ch
        row = scr.buffer[y]
        cols = scr.columns
        xs = sorted(k for k in row.keys() if k < cols)
        n, i = len(xs), 0
        while i < n:
            x = xs[i]
            cell = row[x]
            style = (cell.fg, cell.bg, cell.bold, cell.reverse)
            fg, bg = self._style(*style)
            run = cell.data
            j = i + 1
            if len(run) == 1 and run.isascii():  # gather a run of plain ASCII, same style
                while j < n and xs[j] == x + (j - i):
                    nxt = row[xs[j]]
                    if ((nxt.fg, nxt.bg, nxt.bold, nxt.reverse) != style
                            or len(nxt.data) != 1 or not nxt.data.isascii()):
                        break
                    run += nxt.data
                    j += 1
            left = x * cw
            if bg is not None:
                p.fillRect(QRectF(left, top, (j - i) * cw, ch), bg)
            char = run[0] if run else " "
            if len(run) == 1 and char in _BLOCKS:
                bx, by, bw, bh = _BLOCKS[char]
                p.fillRect(QRectF(left + bx * cw, top + by * ch, bw * cw, bh * ch), fg)
            elif len(run) == 1 and char in _BOX:
                self._draw_box(p, char, left, top, fg)
            elif len(run) == 1 and char in _SHADES:
                shade = QColor(fg)
                shade.setAlphaF(_SHADES[char])
                p.fillRect(QRectF(left, top, cw, ch), shade)
            elif run.strip():
                p.setFont(self.bold_font if cell.bold else self.font_)
                p.setPen(fg)
                if run.isascii():
                    p.drawText(QPointF(left, top + asc), run)
                else:
                    for k, glyph in enumerate(run):
                        p.drawText(QPointF(left + k * cw, top + asc), glyph)
            i = j

    def _draw_live(self, p: QPainter, inner: QRectF) -> None:
        """The parts that change most: CH1's cursor, or CH2's command line."""
        if self.channel == "strata":
            rect = self._current_cursor_rect()
            self._cursor_rect = rect
            if rect is not None and self._cursor_on and self.hasFocus():
                p.fillRect(rect.adjusted(1, 1, -1, -1),
                           self._qcolor("default", theme.DEFAULT_FG, alpha=190))
            return
        p.save()
        p.translate(inner.topLeft())
        self._draw_prompt(p)
        p.restore()

    def _draw_prompt(self, p: QPainter) -> None:
        """CH2's bottom row: a command line you can type into, plus what the AI is doing."""
        cw, ch, asc = self.cw, self.ch, self.ascent
        y = (self.rows - 1) * ch
        p.fillRect(QRectF(0, y, self.cols * cw, 1),
                   self._qcolor("brightblack", theme.DEFAULT_FG, alpha=120))
        status = self.chat_status.upper()
        room = self.cols - 3 - (len(status) + 2 if status else 0)
        shown = self.chat_buffer[-room:] if room > 0 else ""
        p.setFont(self.bold_font)
        p.setPen(self._qcolor("brightbrown", theme.DEFAULT_FG))
        p.drawText(QPointF(0, y + asc), ">")
        p.setFont(self.font_)
        command = shown.startswith("/")
        p.setPen(self._qcolor("7fd8ff" if command else "ffd89a", theme.DEFAULT_FG))
        p.drawText(QPointF(2 * cw, y + asc), shown)
        if self._cursor_on and self.hasFocus():
            p.fillRect(QRectF((2 + len(shown)) * cw, y + 1, cw, ch - 1),
                       self._qcolor("brightbrown", theme.DEFAULT_FG, alpha=200))
        if status:
            p.setPen(self._qcolor("brightblack", theme.DEFAULT_FG))
            p.drawText(QPointF((self.cols - len(status)) * cw, y + asc), status)

    def _draw_box(self, p: QPainter, char: str, left: float, top: float, color: QColor) -> None:
        cw, ch = self.cw, self.ch
        cx, cy = left + cw / 2, top + ch / 2
        light = max(1.0, round(ch / 14))
        for (weight, x0, y0, x1, y1) in zip(
                _BOX[char],
                (left, cx, cx, cx), (cy, cy, top, cy),
                (cx, left + cw, cx, cx), (cy, cy, cy, top + ch)):
            if not weight:
                continue
            t = light * (2 if weight == _H else 1)
            if y0 == y1:  # horizontal stroke, overlap the centre so corners join
                p.fillRect(QRectF(min(x0, x1) - t / 2, y0 - t / 2, abs(x1 - x0) + t, t), color)
            else:
                p.fillRect(QRectF(x0 - t / 2, min(y0, y1) - t / 2, t, abs(y1 - y0) + t), color)

    # ---------------------------------------------------------------- static layers
    @staticmethod
    def _scanline_pixmap() -> QPixmap:
        pm = QPixmap(4, 3)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.fillRect(0, 2, 4, 1, QColor(0, 0, 0, 95))
        p.end()
        return pm

    def _ensure_static(self) -> None:
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr, self.ui.get("scanlines", True))
        if key == self._static_key:
            return
        self._static_key = key
        w, h = self.width(), self.height()

        def canvas() -> tuple[QPixmap, QPainter]:
            pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.transparent)
            painter = QPainter(pm)
            painter.setRenderHint(QPainter.Antialiasing)
            return pm, painter

        sr = self._screen_rect()
        glass = QPainterPath()
        glass.addRoundedRect(sr, 26, 26)

        # the monitor case, the dark glass and the badge
        self._chrome, p = canvas()
        case = QLinearGradient(0, 0, 0, h)
        case.setColorAt(0, QColor("#4a4437"))
        case.setColorAt(0.5, QColor("#35302a"))
        case.setColorAt(1, QColor("#221f1a"))
        p.fillRect(QRectF(0, 0, w, h), QColor(theme.PANEL_BG))
        p.setBrush(case)
        p.setPen(QPen(QColor("#0b0a08"), 2))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 18, 18)
        p.fillPath(glass, QColor(theme.DEFAULT_BG))
        p.setPen(QColor("#8c8068"))
        badge = QFont(self.font_)
        badge.setPointSize(8)
        badge.setBold(True)
        badge.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        p.setFont(badge)
        p.drawText(QRectF(0, h - 26, w, 20), Qt.AlignCenter, "P H O S P H O R")
        p.end()

        # what sits on the glass: scanlines, vignette, a little shine, the rim
        self._overlay, p = canvas()
        p.save()
        p.setClipPath(glass)
        if self.ui.get("scanlines", True):
            p.fillRect(sr, QBrush(self._scanline_pixmap()))
        vignette = QRadialGradient(sr.center(), max(sr.width(), sr.height()) * 0.75)
        vignette.setColorAt(0.55, QColor(0, 0, 0, 0))
        vignette.setColorAt(1.0, QColor(0, 0, 0, 170))
        p.fillRect(sr, vignette)
        shine = QLinearGradient(sr.topLeft(), sr.bottomLeft())
        shine.setColorAt(0, QColor(255, 255, 255, 22))
        shine.setColorAt(0.25, QColor(255, 255, 255, 0))
        p.fillRect(sr, shine)
        p.restore()
        p.setPen(QPen(QColor("#0b0a08"), 3))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(sr, 26, 26)
        p.end()

    # ---------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:
        self._ensure_static()
        self._sync_frame()
        inner = self._inner_rect()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._chrome)
        p.drawImage(inner.topLeft(), self._frame)
        if self._glow is not None and self.ui.get("bloom", True):
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setOpacity(0.55)
            p.drawImage(inner.topLeft(), self._glow)
            p.setOpacity(1.0)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.TextAntialiasing)
        self._draw_live(p, inner)
        p.drawPixmap(0, 0, self._overlay)
        p.setRenderHint(QPainter.Antialiasing)
        self._draw_controls(p)
        p.end()

    def _draw_controls(self, p: QPainter) -> None:
        """Channel buttons and the power lamp on the bezel."""
        w, h = self.width(), self.height()
        small = QFont(self.font_)
        small.setPointSize(7)
        small.setBold(True)
        p.setFont(small)
        blink = self._cursor_on
        for name, label, rect in self._channel_buttons():
            active = name == self.channel
            p.setPen(QPen(QColor("#0b0a08"), 1.2))
            p.setBrush(QColor("#1b1915") if active else QColor("#2e2a23"))
            p.drawRoundedRect(rect, 4, 4)
            led = QColor(theme.GREEN if active else
                         theme.AMBER if (self._activity[name] and blink) else "#3a352b")
            p.setPen(Qt.NoPen)
            p.setBrush(led)
            p.drawEllipse(QPointF(rect.left() + 9, rect.center().y()), 3, 3)
            p.setPen(QColor(theme.GREEN if active else "#8c8068"))
            p.drawText(rect.adjusted(16, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

        lamp = QColor(theme.GREEN if self.proc.running else
                      (theme.AMBER if self._boot_timer.isActive() else "#3a2a20"))
        if self.hasFocus() and self.proc.running:
            lamp = lamp.lighter(130)
        glow = QRadialGradient(QPointF(w - 40, h - 16), 9)
        glow.setColorAt(0, lamp)
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(w - 40, h - 16), 9, 9)
        p.setBrush(lamp)
        p.drawEllipse(QPointF(w - 40, h - 16), 3.5, 3.5)
