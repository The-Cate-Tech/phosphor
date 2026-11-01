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

import pyte
from PySide6.QtCore import QObject, QPointF, QRectF, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from . import theme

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
]


class CRTTerminal(QWidget):
    process_started = Signal()
    process_finished = Signal(int)

    BEZEL = 22
    PAD = 12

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
        self.screen = _ReplyScreen(self.cols, self.rows, self.proc.write)
        self.stream = pyte.ByteStream(self.screen)

        self._frame: QImage | None = None
        self._dirty = True
        self._cursor_on = True
        self._repaint = QTimer(self, singleShot=True, interval=16, timeout=self._refresh)
        self._blink = QTimer(self, interval=530, timeout=self._toggle_cursor)
        self._blink.start()
        self._boot_lines: list[str] = []
        self._boot_timer = QTimer(self, interval=70, timeout=self._boot_step)
        self._scan = self._scanline_pixmap()
        self.mode = ui_cfg.get("phosphor", "color")

    # ---------------------------------------------------------------- process
    @property
    def running(self) -> bool:
        return self.proc.running

    def run(self, command: str) -> None:
        if self.proc.running:
            return
        self._boot_timer.stop()
        self.screen.reset()
        self.proc.start(command, self.cols, self.rows)
        self.process_started.emit()
        self._refresh()

    def send(self, data: bytes) -> None:
        self.proc.write(data)

    def terminate(self) -> None:
        self.proc.terminate()

    def _on_output(self, data: bytes) -> None:
        self.stream.feed(data)
        self._dirty = True
        if not self._repaint.isActive():
            self._repaint.start()

    def _on_finished(self, code: int) -> None:
        self.feed_text(f"\r\n\x1b[33m[process exited with code {code}]\x1b[0m\r\n")
        self.process_finished.emit(code)

    def feed_text(self, text: str) -> None:
        self.stream.feed(text.replace("\n", "\r\n").replace("\r\r", "\r").encode())
        self._dirty = True
        self._refresh()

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
            return
        line = self._boot_lines.pop(0)
        self.feed_text(line if line.startswith("\x1b[2J") else line + "\n")

    # ---------------------------------------------------------------- geometry
    def _screen_rect(self) -> QRectF:
        b = self.BEZEL
        return QRectF(b, b, self.width() - 2 * b, self.height() - 2 * b - 10)

    def resizeEvent(self, event) -> None:
        r = self._screen_rect().adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        cols = max(20, int(r.width() // self.cw))
        rows = max(5, int(r.height() // self.ch))
        if (cols, rows) != (self.cols, self.rows):
            self.cols, self.rows = cols, rows
            self.screen.resize(rows, cols)
            self.proc.resize(cols, rows)
        self._frame = None
        self._dirty = True
        super().resizeEvent(event)

    # ---------------------------------------------------------------- input
    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F9:  # reserved for push-to-talk
            event.ignore()
            return
        data = key_to_bytes(event.key(), event.text(), event.modifiers())
        if data and self.proc.running:
            self.proc.write(data)
        else:
            super().keyPressEvent(event)

    def focusNextPrevChild(self, nxt: bool) -> bool:
        return False  # Tab belongs to the terminal program

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        super().mousePressEvent(event)

    # ---------------------------------------------------------------- color
    def _qcolor(self, name: str, default: str, bold: bool = False) -> QColor:
        if name == "default":
            c = QColor(default)
        elif len(name) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in name):
            c = QColor("#" + name)
        else:
            key = name.replace(" ", "")
            if bold and not key.startswith("bright") and default == theme.DEFAULT_FG:
                key = "bright" + key
            c = QColor(theme.ANSI.get(key, default))
        if self.mode in theme.PHOSPHOR:
            p = theme.PHOSPHOR[self.mode]
            lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
            k = 0.12 + 0.88 * lum ** 0.8
            c = QColor.fromRgbF(p.redF() * k, p.greenF() * k, p.blueF() * k)
        return c

    # ---------------------------------------------------------------- paint
    def _toggle_cursor(self) -> None:
        self._cursor_on = not self._cursor_on
        self._dirty = True
        self.update()

    def _refresh(self) -> None:
        self._dirty = True
        self.update()

    def _render_text(self, size) -> QImage:
        dpr = self.devicePixelRatioF()
        img = QImage(int(size.width() * dpr), int(size.height() * dpr),
                     QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        bg_default = QColor(theme.DEFAULT_BG)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.TextAntialiasing)
        cw, ch, asc = self.cw, self.ch, self.ascent
        buf = self.screen.buffer
        for y in range(self.screen.lines):
            row = buf[y]
            top = y * ch
            x = 0
            while x < self.screen.columns:
                cell = row[x]
                fg = self._qcolor(cell.fg, theme.DEFAULT_FG, cell.bold)
                bg = self._qcolor(cell.bg, theme.DEFAULT_BG) if cell.bg != "default" else None
                if cell.reverse:
                    fg, bg = (bg or bg_default), fg
                if cell.bold:
                    fg = fg.lighter(118)
                # gather a run of plain ASCII with the same style
                run = cell.data
                end = x + 1
                if run.isascii():
                    while end < self.screen.columns:
                        nxt = row[end]
                        if (nxt.fg, nxt.bg, nxt.bold, nxt.reverse) != (
                                cell.fg, cell.bg, cell.bold, cell.reverse):
                            break
                        if not nxt.data.isascii():
                            break
                        run += nxt.data
                        end += 1
                left = x * cw
                width = (end - x) * cw
                if bg is not None:
                    p.fillRect(QRectF(left, top, width, ch), bg)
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
                        for i, glyph in enumerate(run):
                            p.drawText(QPointF(left + i * cw, top + asc), glyph)
                x = end
        cur = self.screen.cursor
        if (self._cursor_on and not cur.hidden and self.hasFocus()
                and cur.y < self.screen.lines and cur.x < self.screen.columns):
            col = self._qcolor("default", theme.DEFAULT_FG)
            col.setAlpha(190)
            p.fillRect(QRectF(cur.x * cw, cur.y * ch, cw, ch), col)
        p.end()
        return img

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

    @staticmethod
    def _scanline_pixmap() -> QPixmap:
        pm = QPixmap(4, 3)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.fillRect(0, 2, 4, 1, QColor(0, 0, 0, 95))
        p.end()
        return pm

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # monitor case
        case = QLinearGradient(0, 0, 0, h)
        case.setColorAt(0, QColor("#4a4437"))
        case.setColorAt(0.5, QColor("#35302a"))
        case.setColorAt(1, QColor("#221f1a"))
        p.fillRect(self.rect(), QColor(theme.PANEL_BG))
        p.setBrush(case)
        p.setPen(QPen(QColor("#0b0a08"), 2))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 18, 18)

        # glass
        sr = self._screen_rect()
        glass = QPainterPath()
        glass.addRoundedRect(sr, 26, 26)
        p.fillPath(glass, QColor(theme.DEFAULT_BG))
        p.save()
        p.setClipPath(glass)

        inner = sr.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        if self._dirty or self._frame is None:
            self._frame = self._render_text(inner.size())
            self._dirty = False
        p.drawImage(inner.topLeft(), self._frame)

        if self.ui.get("bloom", True):  # cheap glow: blur by shrinking and enlarging
            small = self._frame.scaled(max(1, self._frame.width() // 5),
                                       max(1, self._frame.height() // 5),
                                       Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            glow = small.scaled(self._frame.size(), Qt.IgnoreAspectRatio,
                                Qt.SmoothTransformation)
            glow.setDevicePixelRatio(self._frame.devicePixelRatio())
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setOpacity(0.55)
            p.drawImage(inner.topLeft(), glow)
            p.setOpacity(1.0)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        if self.ui.get("scanlines", True):
            p.fillRect(sr, QBrush(self._scan))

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

        # badge and power lamp
        p.setPen(QColor("#8c8068"))
        badge = QFont(self.font_)
        badge.setPointSize(8)
        badge.setBold(True)
        badge.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        p.setFont(badge)
        p.drawText(QRectF(0, h - 26, w, 20), Qt.AlignCenter, "P H O S P H O R")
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
        p.end()
