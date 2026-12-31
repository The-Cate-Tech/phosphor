# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A real terminal (pty + pyte emulator) drawn as a glowing CRT.

Strata's monitor runs inside it exactly as it would in Konsole: keys are passed
through, the window size is reported to the program, and terminal queries are
answered.
"""

from __future__ import annotations

import errno
import os
import select
import shutil
import signal
import struct
import subprocess
import time

try:  # the shell channel's pseudo-terminal is Linux's; Windows has none (yet)
    import fcntl
    import pty
    import termios
except ImportError:
    fcntl = pty = termios = None

import pyte
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QClipboard, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QKeySequence,
    QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRegion,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from . import theme
from .chattape import ChatTape, tail_text

# ------------------------------------------------------------------ process

# What a terminal sends the programs in it: a hang-up when its window closes, Ctrl+C, Ctrl+\.
_TERMINAL_SIGNALS = ("SIGHUP", "SIGINT", "SIGQUIT")


def ignored_here() -> list[int]:
    """The terminal's signals that Phosphor itself was started ignoring."""
    numbers = [getattr(signal, name) for name in _TERMINAL_SIGNALS if hasattr(signal, name)]
    return [n for n in numbers if signal.getsignal(n) is signal.SIG_IGN]


def _heard_and_left(signum, frame) -> None:
    pass


def _spawn_hearing_the_terminal(spawn):
    """Run spawn(), which starts a program, so that the program hears what a terminal sends
    even when Phosphor doesn't. Phosphor started with `nohup phosphor &` ignores hang-ups,
    and started with `phosphor &` from a script it ignores Ctrl+C; every program on CH1 then
    did too. CLOSE SHELL, which hangs up the way a closed terminal window does, stopped
    nothing, what ran there outlived Phosphor, and Ctrl+C did nothing (0.21.0). bash can't
    undo that for itself ("signals ignored upon entry to the shell cannot be trapped or
    reset"). An ignored signal stays ignored in a new program, a caught one goes back to
    its default: so for the moment of the start Phosphor catches them (and does nothing
    with them) instead of ignoring them. Only the main thread may do that; from any other,
    the program starts as before."""
    deaf = ignored_here()
    try:
        for number in deaf:
            signal.signal(number, _heard_and_left)
    except ValueError:
        return spawn()
    try:
        return spawn()
    finally:
        for number in deaf:
            signal.signal(number, signal.SIG_IGN)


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
            self._popen = _spawn_hearing_the_terminal(lambda: subprocess.Popen(
                ["setsid", "-c", "bash", "-lc", command],
                stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True))
            os.close(slave)
            self.pid, self.fd = self._popen.pid, master
        else:
            pid, fd = pty.fork()
            if pid == 0:
                try:
                    for number in ignored_here():  # as _spawn_hearing_the_terminal
                        signal.signal(number, signal.SIG_DFL)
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
        """Hang up, as closing a terminal window does: the program and what it started."""
        if self.pid and hasattr(os, "killpg"):
            try:
                os.killpg(self.pid, signal.SIGHUP)
            except ProcessLookupError:
                # started this instant and not yet a group of its own: the program itself,
                # or it would run on with nobody left to stop it
                try:
                    os.kill(self.pid, signal.SIGHUP)
                except ProcessLookupError:
                    pass


HISTORY_LINES = 1000  # scrollback per channel
PAGE_HISTORY = {"manual": 12000}  # a page longer than the usual scrollback (CH7's manual)


def _history_screen_init(screen, rows: int) -> None:
    """One prev_page()/next_page() call moves exactly one line."""
    screen.history = screen.history._replace(ratio=1 / max(1, rows))


class _ReplyScreen(pyte.HistoryScreen):
    """pyte screen with scrollback that answers terminal queries (cursor position,
    device attributes)."""

    def __init__(self, cols, rows, reply):
        super().__init__(cols, rows, history=HISTORY_LINES)
        _history_screen_init(self, rows)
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

CHANNEL_KEYS = {Qt.Key_1: "strata", Qt.Key_2: "chat", Qt.Key_3: "stats", Qt.Key_4: "experts",
                Qt.Key_5: "vram", Qt.Key_6: "pictures", Qt.Key_7: "manual",
                Qt.Key_8: "cast"}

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
    "made by {author}{links}",
    "",
    "PROCESSOR .......................... {cpu}",
    "MEMORY TEST ........................ {ram} OK",
    "GRAPHICS ........................... {gpu}",
    "SPEECH IN .......................... whisper / {stt}",
    "SPEECH OUT ......................... {tts}",
    "LOOKUPS ............................ {tools}",
    "INFERENCE ENGINE ................... {engine}",
    "MODEL .............................. {model}",
    "",
    "\x1b[32mREADY.\x1b[0m",
    "",
    "{hint1}",
    "{hint2}",
    "",
    "\x1b[2mCH1 = this screen.  CH2 = chat terminal (ALT+2, or click CH2 below).\x1b[0m",
    "\x1b[2mCH3 = stats and benchmarks.  CH4 = where the model's experts live.\x1b[0m",
    "\x1b[2mOn CH2: /start walks you through it, /help lists every command.\x1b[0m",
    "",
]


CHANNELS = [("strata", "CH1 ENGINE"), ("chat", "CH2 CHAT"), ("stats", "CH3 STATS"),
            ("experts", "CH4 EXPERTS"), ("vram", "CH5 VRAM"), ("pictures", "CH6 PICTURES"),
            ("manual", "CH7 MANUAL"), ("cast", "CH8 CAST")]
PAGES = ("stats", "experts", "vram", "pictures", "manual", "cast")  # drawn from data by the window
PIC_TEXT_ROWS = 8  # CH6: the bottom rows are text (info and the prompt), the rest is the picture


class CRTTerminal(QWidget):
    """Four channels on one CRT: CH1 runs a real program (Strata's monitor or a
    shell) in a pty; CH2 is the conversation as a terminal session, with a prompt
    you can type into; CH3 and CH4 are pages (statistics, expert placement) the
    window renders as text whenever they show or their data changes.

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
    copied = Signal(int)  # characters put on the clipboard
    picture_submit = Signal(str)  # Enter on CH6: draw this
    picture_key = Signal(int, int)  # CH6's other keys (Qt key, modifiers): browse, delete...

    BEZEL = 22
    PAD = 12
    GLOW_MS = 100  # the glow trails the text by up to this long, like phosphor persistence
    RELAYOUT_LINES = 400  # how much of a long conversation to lay out again after a resize

    def __init__(self, ui_cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self.ui = ui_cfg
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent, not theme.TRANSLUCENT)
        self.setCursor(Qt.IBeamCursor)
        self.setMinimumSize(520, 360)

        from .. import typefaces
        face, _, size = typefaces.chosen(ui_cfg)
        self._grid_fonts: dict = {}
        self._set_font_objects(face.family, typefaces.drawn_size(face, size))
        self._measure()

        self.cols, self.rows = 80, 24
        self.proc = PtyProcess(self)
        self.proc.output.connect(self._on_output)
        self.proc.finished.connect(self._on_finished)
        self.term_screen = _ReplyScreen(self.cols, self.rows, self.proc.write)
        self.stream = pyte.ByteStream(self.term_screen)
        self.chat_screen = pyte.HistoryScreen(self.cols, self.rows - 1, history=HISTORY_LINES)
        _history_screen_init(self.chat_screen, self.rows - 1)
        self.chat_stream = pyte.Stream(self.chat_screen)
        self.page_screens = {name: pyte.HistoryScreen(self.cols, self.rows,
                                                      history=PAGE_HISTORY.get(name, HISTORY_LINES))
                             for name in PAGES}
        for scr in self.page_screens.values():
            _history_screen_init(scr, self.rows)
        self.page_streams = {name: pyte.Stream(scr) for name, scr in self.page_screens.items()}
        self.page_render: dict = {}  # name -> callable(cols, rows) -> text, set by the window
        self._page_jump: dict = {}  # name -> the line to show at the top on the next drawing
        self._page_seen: dict = {}
        self.mirrors: list = []  # other views of the conversation (the Simple view)
        self.tape = ChatTape(self.cols, thought_cap=int(ui_cfg.get("crt_thoughts_max", 600)),
                             cps=int(ui_cfg.get("crt_type_cps", 160)))
        self.channel = "strata"
        self.chat_buffer = ""
        self.chat_status = ""
        self._chat_history: list[str] = []
        self._hist_pos = 0
        self._activity = {name: False for name, _ in CHANNELS}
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

        # mouse selection, in visible-screen cells: (row, col)
        self._sel_anchor: tuple[int, int] | None = None
        self._sel_end: tuple[int, int] | None = None
        self._sel_text = ""  # what was selected, captured when the mouse let go
        self._selecting = False
        self._last_dclick = 0.0
        # scrolling (0.18.14): wheel and touchpad remainders, the spin speed-up, the bar
        self._wheel_units = 0.0  # angle (1/8 degree) not yet turned into lines
        self._wheel_px = 0.0  # touchpad pixels not yet turned into lines
        self._wheel_last = (0.0, 0)  # time and direction of the last wheel notch
        self._wheel_streak = 0
        self._bar_drag: float | None = None  # where on the thumb it was grabbed (0..1)
        # what came in while you read back: shown when you come back down, so new text
        # doesn't pull the page out from under you
        self._held_chat = ""
        self._held_term: list[bytes] = []
        self.menu_extras = lambda: []  # the window adds its own items to the right-click menu

        self._cursor_on = True
        self._repaint = QTimer(self, singleShot=True, interval=16, timeout=self._schedule_dirty)
        self._blink = QTimer(self, interval=530, timeout=self._toggle_cursor)
        self._blink.start()
        self._boot_lines: list[str] = []
        self._boot_timer = QTimer(self, interval=70, timeout=self._boot_step)
        self._mode = ui_cfg.get("phosphor", "color")
        # CH6: the picture (or the video's current frame) and its own command line
        self.picture: QImage | None = None
        self.picture_buffer = ""
        self.picture_status = ""

    # ---------------------------------------------------------------- channels
    @property
    def screen(self):
        if self.channel == "chat":
            return self.chat_screen
        if self.channel in self.page_screens:
            return self.page_screens[self.channel]
        return self.term_screen

    @property
    def is_page(self) -> bool:
        return self.channel in PAGES

    def show_channel(self, name: str) -> None:
        if name not in dict(CHANNELS) or name == self.channel:
            return
        self.channel = name
        self._activity[name] = False
        self._full = True
        self._clear_selection()
        if name in PAGES:
            self.refresh_page(name)
        self.channel_changed.emit(name)
        self.update()

    def channel_label(self, name: str | None = None) -> str:
        label = dict(CHANNELS).get(name or self.channel, "")
        return label.split(" ")[0] if label else ""

    def refresh_page(self, name: str) -> None:
        """Draw a page again from its renderer (only costs anything while it shows)."""
        render = self.page_render.get(name)
        if render is None or name not in self.page_screens:
            return
        try:
            text = render(self.cols, self.rows)
        except Exception as exc:  # a page must never take the CRT down
            text = f"\x1b[2J\x1b[H{name} page failed: {type(exc).__name__}: {exc}"
        scr = self.page_screens[name]
        # a page reads from the top: keep the reader where they were, counted from the top
        down = len(scr.history.top) if self._page_seen.get(name) else 0
        scr.reset()
        _history_screen_init(scr, self.rows)
        self.page_streams[name].feed(text.replace("\n", "\r\n").replace("\r\r", "\r"))
        self._page_seen[name] = True
        self._page_scroll(scr, -10**7)
        jump = self._page_jump.pop(name, None)
        if jump is not None:
            down = jump
        if down:
            self._page_scroll(scr, down)
        if self.channel == name:
            self._full = True
            self.update()

    @staticmethod
    def _page_scroll(scr, n: int) -> int:
        """Move a screen n lines (negative: back). Whole pages at a time where it can, so
        a jump across thousands of lines (the manual's) costs little. Returns how far."""
        moved = 0
        rows = max(1, scr.lines)
        line, page = scr.history.ratio, 1.0
        step = scr.prev_page if n < 0 else scr.next_page
        left = abs(n)
        try:
            while left > 0:
                big = left >= rows
                scr.history = scr.history._replace(ratio=page if big else line)
                before = scr.history.position
                step()
                went = abs(scr.history.position - before)
                if not went:
                    break
                moved += went
                left -= went
        finally:
            scr.history = scr.history._replace(ratio=line)
        return moved

    def jump_page(self, name: str, line: int) -> None:
        """Show page `name` with its line `line` at the top (CH7: /manual TOPIC)."""
        self._page_jump[name] = max(0, line)
        if self.channel == name:
            self.refresh_page(name)
        else:
            self.show_channel(name)
        self.update()

    def set_page_text(self, name: str, text: str) -> None:
        """A page from ready-made text (tests, or a one-off message)."""
        self.page_render[name] = lambda cols, rows, t=text: t
        self.refresh_page(name)

    def _mirror(self, *what) -> None:
        """Hand a chat event to every other view of the conversation (the Simple view):
        one stream, shown twice, so switching views loses nothing."""
        for fn in getattr(self, "mirrors", ()):
            try:
                fn(*what)
            except Exception:  # a view's fault must never stop the conversation
                import traceback
                traceback.print_exc()

    def chat_event(self, kind: str, *args) -> None:
        self._mirror("event", kind, *args)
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
        self._mirror("print", text, style)
        self.tape.add("print", text, style)
        if not self._type_timer.isActive():
            self._last_tick = time.monotonic()
            self._type_timer.start()

    def chat_tokens(self, pieces: list) -> None:
        """Show streamed pieces in alternating colours on CH2 (/tokens)."""
        self.tape.add("tokens", pieces)
        if not self._type_timer.isActive():
            self._last_tick = time.monotonic()
            self._type_timer.start()

    def set_chat_status(self, text: str) -> None:
        if text == self.chat_status:
            return
        self.chat_status = text
        self._mirror("status", text)
        if self.channel == "chat":
            self.update(self._prompt_rect().toAlignedRect())

    def _type_tick(self) -> None:
        now = time.monotonic()
        dt, self._last_tick = now - self._last_tick, now
        text = self.tape.take(dt)
        if text:
            if self._back(self.chat_screen):
                self._held_chat += text  # you are reading back: it waits below
                if self.channel == "chat":
                    self.update(self._badge_rect().toAlignedRect())
            else:
                self._flush_held(self.chat_screen)
                self.chat_stream.feed(text)
                if self.channel == "chat":
                    self._schedule_dirty()
        if not self.tape.busy:
            self._type_timer.stop()

    # ---------------------------------------------------------------- process
    @property
    def running(self) -> bool:
        return self.proc.running

    def last_line(self, width: int = 90) -> str:
        """The last line CH1's program printed (empty when nothing yet), cut to width."""
        try:
            lines = [ln.rstrip() for ln in self.term_screen.display if ln.strip()]
        except Exception:
            return ""
        if not lines:
            return ""
        text = " ".join(lines[-1].split())
        return text if len(text) <= width else text[:width - 1] + "…"

    def run(self, command: str) -> None:
        if self.proc.running:
            return
        self._boot_timer.stop()
        self.term_screen.reset()
        self.show_channel("strata")
        if pty is None:  # Windows: no pseudo-terminal to run a shell in
            self.feed_text("CH1's shell (and Strata) run on Linux for now: on Windows this "
                           "channel shows the engine's log.\n")
            return
        self.proc.start(command, self.cols, self.rows)
        self.process_started.emit()
        self._full = True
        self.update()

    def send(self, data: bytes) -> None:
        self.proc.write(data)

    def terminate(self) -> None:
        self.proc.terminate()

    HOLD_LIMIT = 2_000_000  # bytes of CH1 output kept back while you read; then it follows

    def _on_output(self, data: bytes) -> None:
        if self._back(self.term_screen):
            self._held_term.append(data)
            if sum(map(len, self._held_term)) > self.HOLD_LIMIT:
                self._flush_held(self.term_screen, force=True)
            elif self.channel == "strata":
                self.update(self._badge_rect().toAlignedRect())
            return
        self._flush_held(self.term_screen)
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
        data = text.replace("\n", "\r\n").replace("\r\r", "\r").encode()
        if self._back(self.term_screen):
            self._held_term.append(data)
            return
        self._flush_held(self.term_screen)
        self.stream.feed(data)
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

    # ---------------------------------------------------------------- the letter grid
    def _measure(self) -> bool:
        """Cell size from the font as this widget's screen draws it. Returns whether it
        changed. Measured against the widget itself (its screen, its DPI), not a default
        screen, so the grid matches what is drawn."""
        fm = QFontMetricsF(self.font_, self)
        cw, ch, asc = fm.horizontalAdvance("M"), fm.height(), fm.ascent()
        changed = (cw, ch, asc) != (getattr(self, "cw", None), getattr(self, "ch", None),
                                    getattr(self, "ascent", None))
        self.cw, self.ch, self.ascent = cw, ch, asc
        # where an underscore goes: some fonts draw it below the cell, where the row's
        # clipping would hide it, so it is drawn as a line inside the cell instead
        self.underline_y = min(self.ascent + max(1.0, fm.underlinePos()), self.ch - 1.5)
        self._grid_fonts = {}
        return changed

    def _set_font_objects(self, family: str, size: int) -> None:
        self.font_ = QFont(family) if family else QFontDatabase.systemFont(
            QFontDatabase.FixedFont)
        self.font_.setStyleHint(QFont.Monospace)
        self.font_.setPointSize(int(size))
        self.bold_font = QFont(self.font_)
        self.bold_font.setBold(True)
        self._grid_fonts = {}

    def set_screen_font(self, family: str, size: int) -> None:
        """Another font for the screen (/font), live: new grid, everything redrawn."""
        self._set_font_objects(family, size)
        self.remeasure()

    def _grid_font(self, bold: bool, device) -> QFont:
        """The font to draw with on `device`, nudged so every letter advances exactly one
        cell. A font can render a fraction of a pixel wider or narrower than it measured
        (hinting, fractional scaling, a font swapped in by the desktop after start); over a
        line that adds up to letters running into each other. This keeps them on the grid."""
        key = (bold, round(device.devicePixelRatioF(), 3), device.logicalDpiX())
        f = self._grid_fonts.get(key)
        if f is None:
            f = QFont(self.bold_font if bold else self.font_)
            adv = QFontMetricsF(f, device).horizontalAdvance("M")
            if adv > 0 and abs(adv - self.cw) > 0.001:
                f.setLetterSpacing(QFont.AbsoluteSpacing, self.cw - adv)
            self._grid_fonts[key] = f
        return f

    def remeasure(self) -> None:
        """The font, the screen or its scaling changed: new grid, everything redrawn."""
        if self._measure():
            self.resizeEvent(None)
        self._grid_fonts = {}
        self._static_key = None
        self._frame = None
        self._full = True
        self.update()

    def event(self, ev) -> bool:
        kinds = {QEvent.FontChange, QEvent.ApplicationFontChange, QEvent.StyleChange,
                 QEvent.ScreenChangeInternal}
        dpr_change = getattr(QEvent, "DevicePixelRatioChange", None)
        if dpr_change is not None:
            kinds.add(dpr_change)
        if ev.type() in kinds:
            QTimer.singleShot(0, self.remeasure)
        return super().event(ev)

    def resizeEvent(self, event) -> None:
        r = self._inner_rect()
        cols = max(20, int(r.width() // self.cw))
        rows = max(5, int(r.height() // self.ch))
        if (cols, rows) != (self.cols, self.rows):
            self.cols, self.rows = cols, rows
            self.term_screen.resize(rows, cols)
            _history_screen_init(self.term_screen, rows)
            self.proc.resize(cols, rows)
            # CH2: one row is the prompt. Laying the whole conversation out again is
            # the slow part, so it waits until the window stops changing size.
            self.chat_screen.resize(rows - 1, cols)
            _history_screen_init(self.chat_screen, rows - 1)
            for scr in list(self.page_screens.values()):  # a page can be added meanwhile
                scr.resize(rows, cols)
                _history_screen_init(scr, rows)
            self._clear_selection()
            self._relayout_timer.start()
        self._frame = None
        self._full = True
        if event is not None:
            super().resizeEvent(event)

    def _relayout_chat(self) -> None:
        self._held_chat = ""  # the tape lays out everything it has given, held text too
        chunks = self.tape.relayout(self.cols)
        self.chat_screen.reset()
        _history_screen_init(self.chat_screen, self.rows - 1)
        self.chat_stream.feed(tail_text(chunks, self.RELAYOUT_LINES))
        if self.channel == "chat":
            self._full = True
            self.update()
        if self.channel in PAGES:
            self.refresh_page(self.channel)

    # ---------------------------------------------------------------- input
    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F9:  # reserved for push-to-talk
            event.ignore()
            return
        mods = event.modifiers()
        if mods & Qt.AltModifier and event.key() in CHANNEL_KEYS:
            self.show_channel(CHANNEL_KEYS[event.key()])
            return
        # the usual terminal keys: Ctrl+C on its own still interrupts
        if mods & Qt.ControlModifier and mods & Qt.ShiftModifier:
            if event.key() == Qt.Key_C:
                self.copy_selection()
                return
            if event.key() == Qt.Key_V:
                self.paste(QApplication.clipboard().text())
                return
        if mods & Qt.ShiftModifier and event.key() in (Qt.Key_PageUp, Qt.Key_PageDown):
            page = max(1, self.screen.lines - 1)
            self.scroll_lines(-page if event.key() == Qt.Key_PageUp else page)
            return
        if mods & Qt.ShiftModifier and event.key() in (Qt.Key_Home, Qt.Key_End):
            # the oldest line kept, or back to the newest
            self.scroll_lines(-10**7 if event.key() == Qt.Key_Home else 10**7)
            return
        if self.channel == "chat":
            self._chat_key(event)
            return
        if self.channel == "pictures" and self._picture_key(event):
            return
        if self.is_page:
            if event.key() in (Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Up, Qt.Key_Down,
                               Qt.Key_Home, Qt.Key_End):
                page = max(1, self.screen.lines - 1)
                step = {Qt.Key_PageUp: -page, Qt.Key_PageDown: page, Qt.Key_Up: -1,
                        Qt.Key_Down: 1, Qt.Key_Home: -10**7, Qt.Key_End: 10**7}
                self.scroll_lines(step[event.key()])
            elif event.key() in (Qt.Key_R, Qt.Key_F5):
                self.refresh_page(self.channel)
            else:
                super().keyPressEvent(event)
            return
        data = key_to_bytes(event.key(), event.text(), event.modifiers())
        if data and self.proc.running:
            self.proc.write(data)
        else:
            super().keyPressEvent(event)

    def _picture_key(self, event) -> bool:
        """CH6: typing writes a prompt, Enter draws it. With nothing typed, ← → browse,
        Delete deletes; F5 draws the shown one again (new seed); Ctrl+O opens it, Ctrl+F
        its folder; Esc clears the line or stops a drawing. True: the key was used."""
        key, mods, text = event.key(), event.modifiers(), event.text()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            line, self.picture_buffer = self.picture_buffer.strip(), ""
            if line:
                self.picture_submit.emit(line)
            self.update()
            return True
        if key == Qt.Key_Backspace:
            self.picture_buffer = self.picture_buffer[:-1]
            self.update()
            return True
        if key == Qt.Key_Escape and self.picture_buffer:
            self.picture_buffer = ""
            self.update()
            return True
        empty = not self.picture_buffer
        if (key in (Qt.Key_Escape, Qt.Key_F5)
                or (empty and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Delete))
                or (mods & Qt.ControlModifier and key in (Qt.Key_O, Qt.Key_F, Qt.Key_S))):
            self.picture_key.emit(int(key), int(mods.value if hasattr(mods, "value") else mods))
            return True
        if text and text.isprintable() and not mods & (Qt.ControlModifier | Qt.AltModifier):
            self.picture_buffer += text
            self.update()
            return True
        return False

    def set_picture(self, image: QImage | None) -> None:
        self.picture = image
        if self.channel == "pictures":
            self.update()

    def set_picture_status(self, text: str) -> None:
        self.picture_status = text
        if self.channel == "pictures":
            self.update()

    def picture_rect(self) -> QRectF:
        """Where CH6's picture goes: the glass above the text rows."""
        inner = self._inner_rect()
        text_h = min(self.rows, PIC_TEXT_ROWS) * self.ch
        return QRectF(inner.left(), inner.top(), inner.width(),
                      max(0.0, inner.height() - text_h - 4))

    def _draw_picture(self, p: QPainter) -> None:
        area = self.picture_rect()
        img = self.picture
        if img is None or img.isNull() or area.height() < 8:
            return
        scale = min(area.width() / img.width(), area.height() / img.height())
        w, h = img.width() * scale, img.height() * scale
        target = QRectF(area.left() + (area.width() - w) / 2, area.top() + (area.height() - h) / 2,
                        w, h)
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(target, img)
        if self._mode == "mono":  # a monochrome tube shows it in its own phosphor
            p.setCompositionMode(QPainter.CompositionMode_Multiply)
            p.fillRect(target, theme.color(theme.GREEN))
        p.restore()

    def _chat_key(self, event) -> None:
        key, mods, text = event.key(), event.modifiers(), event.text()
        ctrl = bool(mods & Qt.ControlModifier)
        if key not in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            self.scroll_to_bottom()  # typing brings you back to the live screen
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
            self.chat_buffer += QApplication.clipboard().text().replace("\n", " ")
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
        self._held_chat = ""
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

    BTN_PAD, BTN_GAP = 18, 4  # eight buttons: a little tighter than seven were

    def _channel_buttons(self) -> list[tuple[str, str, QRectF]]:
        """The bezel's buttons: (channel, label, where). With eight channels the full
        labels need about 630 pixels; on a narrower screen they shorten to CH1..CH8 (each
        channel's own heading still says which it is)."""
        h = self.height()
        if not hasattr(self, "_btn_widths"):
            small = QFont(self.font_)
            small.setPointSize(7)
            small.setBold(True)
            fm = QFontMetricsF(small)
            self._btn_widths = [self.BTN_PAD + fm.horizontalAdvance(label)
                                for _, label in CHANNELS]
            self._btn_short = [self.BTN_PAD + fm.horizontalAdvance(label.split(" ")[0])
                               for _, label in CHANNELS]
        full = 40 + sum(self._btn_widths) + self.BTN_GAP * (len(CHANNELS) - 1)
        short = full > self.width() - 64  # the lamp is at the right
        out, x = [], 40.0
        for (name, label), wide, narrow in zip(CHANNELS, self._btn_widths, self._btn_short):
            width = narrow if short else wide
            out.append((name, label.split(" ")[0] if short else label,
                        QRectF(x, h - 27, width, 18)))
            x += width + self.BTN_GAP
        return out

    def _update_buttons(self) -> None:
        h, w = self.height(), self.width()
        right = max((r.right() for _, _, r in self._channel_buttons()), default=440)
        self.update(QRectF(30, h - 30, right - 20, 24).toAlignedRect())
        self.update(QRectF(w - 52, h - 28, 24, 24).toAlignedRect())

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        for name, _label, rect in self._channel_buttons():
            if rect.contains(pos):
                self.show_channel(name)
                self.setFocus()
                return
        self.setFocus()
        if event.button() == Qt.LeftButton and self._bar_hit(pos):
            thumb = self._thumb_rect()
            # on the thumb: drag it from where it was taken; on the track: jump there
            grab = ((pos.y() - thumb.top()) / thumb.height()
                    if thumb.top() <= pos.y() <= thumb.bottom() else 0.5)
            self._bar_drag = grab
            self._bar_jump(pos.y(), grab)
            return
        if event.button() == Qt.RightButton:
            self._show_menu(event.globalPosition().toPoint())
            return
        if event.button() == Qt.MiddleButton:  # the X11/Wayland way to paste a selection
            clip = QApplication.clipboard()
            if clip.supportsSelection():
                self.paste(clip.text(QClipboard.Selection))
            return
        if event.button() == Qt.LeftButton:
            cell = self._cell_at(pos)
            if cell is None:
                self._clear_selection()
                return
            if time.monotonic() - self._last_dclick < QApplication.doubleClickInterval() / 1000:
                self._last_dclick = 0.0  # third click: the whole line
                self._select_span(cell[0], 0, self.screen.columns - 1)
                return
            self._clear_selection()
            self._sel_anchor = self._sel_end = cell
            self._selecting = True
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._bar_drag is not None:
            self._bar_jump(event.position().y(), self._bar_drag)
            return
        if self._selecting:
            cell = self._cell_at(event.position(), clamp=True)
            if cell is not None and cell != self._sel_end:
                old = self._sel_rows()
                self._sel_end = cell
                self._update_rows(old | self._sel_rows())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._bar_drag is not None and event.button() == Qt.LeftButton:
            self._bar_drag = None
            self.update(self._bar_rect().adjusted(-2, -2, 2, 2).toAlignedRect())
            return
        if self._selecting and event.button() == Qt.LeftButton:
            self._selecting = False
            if self._sel_anchor == self._sel_end:
                self._clear_selection()  # only a click
            else:
                self._finish_selection()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        cell = self._cell_at(event.position())
        if event.button() == Qt.LeftButton and cell is not None:
            self._selecting = False
            self._last_dclick = time.monotonic()
            row, col = cell
            line = self.screen.display[row]
            if col < len(line) and not line[col].isspace():
                a = b = col
                while a > 0 and not line[a - 1].isspace():
                    a -= 1
                while b + 1 < len(line) and not line[b + 1].isspace():
                    b += 1
                self._select_span(row, a, b)

    WHEEL_LINES = 3  # per notch of a mouse wheel turned slowly
    WHEEL_FAST = 0.12  # seconds: notches closer than this are a spin
    WHEEL_MAX = 5  # a fast spin moves up to this many times as far per notch

    def wheelEvent(self, event) -> None:
        """A notch moves 3 lines; spinning the wheel speeds up (to 15 a notch); Shift
        moves a page a notch. A touchpad scrolls as far as the fingers move, line by line,
        and the small pieces add up instead of each moving a line."""
        page = max(1, self.screen.lines - 1)
        px = event.pixelDelta().y()
        if px and not event.modifiers() & Qt.ShiftModifier:
            self._wheel_px += px
            lines = int(self._wheel_px / self.ch)
            self._wheel_px -= lines * self.ch
        else:
            units = event.angleDelta().y() or event.angleDelta().x()
            if not units:
                event.accept()
                return
            now, way = time.monotonic(), (1 if units > 0 else -1)
            last, last_way = self._wheel_last
            if way == last_way and now - last < self.WHEEL_FAST:
                self._wheel_streak += 1
            else:
                self._wheel_streak = 0
                self._wheel_units = 0.0  # turned the other way: drop the remainder
            self._wheel_last = (now, way)
            if event.modifiers() & Qt.ShiftModifier:
                per = page
            else:
                per = self.WHEEL_LINES * min(self.WHEEL_MAX, 1 + self._wheel_streak // 3)
            self._wheel_units += units * per / 120
            lines = int(self._wheel_units)
            self._wheel_units -= lines
        if lines:
            self.scroll_lines(-lines)
        event.accept()

    # ---------------------------------------------------------------- selection
    def _cell_at(self, pos, clamp: bool = False) -> tuple[int, int] | None:
        inner = self._inner_rect()
        scr = self.screen
        x, y = pos.x() - inner.left(), pos.y() - inner.top()
        if not clamp and (x < 0 or y < 0 or x >= inner.width() or y >= scr.lines * self.ch):
            return None
        col = min(max(0, int(x // self.cw)), scr.columns - 1)
        row = min(max(0, int(y // self.ch)), scr.lines - 1)
        return row, col

    def _ordered(self) -> tuple[tuple[int, int], tuple[int, int]]:
        a, b = self._sel_anchor, self._sel_end
        return (a, b) if a <= b else (b, a)

    def _sel_rows(self) -> set[int]:
        if self._sel_anchor is None:
            return set()
        (r0, _), (r1, _) = self._ordered()
        return set(range(r0, r1 + 1))

    def _update_rows(self, rows: set[int]) -> None:
        region = QRegion()
        for y in rows:
            region += self._row_rect(y).toAlignedRect()
        if not region.isEmpty():
            self.update(region)

    def _select_span(self, row: int, a: int, b: int) -> None:
        self._clear_selection()
        self._sel_anchor, self._sel_end = (row, a), (row, b)
        self._finish_selection()

    def _finish_selection(self) -> None:
        self._sel_text = self.selected_text()
        clip = QApplication.clipboard()
        if self._sel_text and clip.supportsSelection():
            clip.setText(self._sel_text, QClipboard.Selection)
        self._update_rows(self._sel_rows())

    def _clear_selection(self) -> None:
        rows = self._sel_rows()
        self._sel_anchor = self._sel_end = None
        self._sel_text = ""
        self._selecting = False
        self._update_rows(rows)

    def selected_text(self) -> str:
        """The selected cells as text, a line break at the end of each row."""
        if self._sel_anchor is None:
            return ""
        (r0, c0), (r1, c1) = self._ordered()
        disp = self.screen.display
        lines = []
        for r in range(r0, r1 + 1):
            line = disp[r]
            a = c0 if r == r0 else 0
            b = c1 + 1 if r == r1 else len(line)
            lines.append(line[a:b].rstrip())
        return "\n".join(lines).strip("\n")

    def copy_selection(self) -> bool:
        text = self._sel_text or self.selected_text()
        if not text:
            return False
        return self.copy_text(text)

    def copy_text(self, text: str) -> bool:
        if not text:
            return False
        QApplication.clipboard().setText(text)
        self.copied.emit(len(text))
        return True

    def paste(self, text: str) -> None:
        if not text:
            return
        if self.channel == "chat":
            self.scroll_to_bottom()
            self.chat_buffer += text.replace("\r\n", "\n").replace("\n", " ")
            self.update(self._prompt_rect().toAlignedRect())
            return
        if self.channel == "pictures":
            self.picture_buffer += text.replace("\r\n", "\n").replace("\n", " ")
            self.update()
            return
        if self.is_page or not self.proc.running:
            return
        data = text.replace("\r\n", "\n").replace("\n", "\r")
        if (2004 << 5) in self.term_screen.mode:  # the program asked for bracketed paste
            data = f"\x1b[200~{data}\x1b[201~"
        self.proc.write(data.encode())

    def screen_text(self, with_history: bool = True) -> str:
        """Everything on the shown channel as text, scrollback included."""
        scr = self.screen
        cols = scr.columns

        def text(line) -> str:
            return "".join(line[x].data for x in range(cols)).rstrip()
        lines = [text(line) for line in scr.history.top] if with_history else []
        lines += [ln.rstrip() for ln in scr.display]
        if with_history:
            lines += [text(line) for line in scr.history.bottom]
        return "\n".join(lines).strip("\n")

    # ---------------------------------------------------------------- scrollback
    @property
    def lines_back(self) -> int:
        h = self.screen.history
        return max(0, h.size - h.position)

    @staticmethod
    def _back(scr) -> int:
        """How many lines back from the newest this screen is scrolled."""
        h = scr.history
        return max(0, h.size - h.position)

    def scroll_lines(self, n: int) -> None:
        """Negative: back into the scrollback. Positive: toward the live screen. Coming
        all the way down shows what arrived meanwhile."""
        scr = self.screen
        moved = self._page_scroll(scr, n)
        if n > 0 and not self._back(scr):
            moved += self._flush_held(scr)
        if moved:
            self._clear_selection()
            self._schedule_dirty()
            self.update(self._bar_rect().adjusted(-2, -2, 2, 2).toAlignedRect())
            self.update(self._badge_rect().toAlignedRect())

    def _flush_held(self, scr, force: bool = False) -> int:
        """Show what came in while you read back. Returns whether anything did."""
        if scr is self.chat_screen and self._held_chat:
            if force:
                self._page_scroll(scr, HISTORY_LINES)
            text, self._held_chat = self._held_chat, ""
            self.chat_stream.feed(text)
            return 1
        if scr is self.term_screen and self._held_term:
            if force:
                self._page_scroll(scr, HISTORY_LINES)
            data, self._held_term = b"".join(self._held_term), []
            self.stream.feed(data)
            if force and self.channel == "strata":
                self._full = True
                self.update()
            return 1
        return 0

    @property
    def held(self) -> bool:
        """Has new text come in below while this channel is scrolled back?"""
        scr = self.screen
        return bool((scr is self.chat_screen and self._held_chat)
                    or (scr is self.term_screen and self._held_term))

    # ---------------------------------------------------------------- the scroll bar
    BAR_W = 4  # in the screen's right margin, outside the letters

    def _scroll_span(self) -> tuple[int, int, int]:
        """(lines above the screen, lines on it, lines in all) for the shown channel."""
        scr = self.screen
        above, below = len(scr.history.top), len(scr.history.bottom)
        return above, scr.lines, above + scr.lines + below

    def _bar_rect(self) -> QRectF:
        inner = self._inner_rect()
        return QRectF(inner.right() + (self.PAD - self.BAR_W) / 2, inner.top(),
                      self.BAR_W, max(1.0, self.screen.lines * self.ch))

    def _bar_shown(self) -> bool:
        if self.channel in ("pictures", "cast"):  # the glass shows a picture, or the cast
            return False
        above, shown, total = self._scroll_span()
        return total > shown

    def _thumb_rect(self) -> QRectF:
        bar = self._bar_rect()
        above, shown, total = self._scroll_span()
        h = max(self.ch, bar.height() * shown / max(1, total))
        y = bar.top() + (bar.height() - h) * above / max(1, total - shown)
        return QRectF(bar.left(), y, bar.width(), h)

    def _bar_hit(self, pos) -> bool:
        if not self._bar_shown():
            return False
        bar = self._bar_rect()
        return (bar.left() - 6 <= pos.x() <= bar.right() + 6
                and bar.top() <= pos.y() <= bar.bottom())

    def _bar_jump(self, y: float, grab: float) -> None:
        """Scroll so the thumb's grabbed point (0 top .. 1 bottom) sits at y."""
        bar = self._bar_rect()
        above, shown, total = self._scroll_span()
        thumb = self._thumb_rect()
        free = bar.height() - thumb.height()
        if free <= 0:
            return
        frac = (y - grab * thumb.height() - bar.top()) / free
        want = round(min(1.0, max(0.0, frac)) * (total - shown))
        if want != above:
            self.scroll_lines(want - above)

    def _draw_scroll_bar(self, p: QPainter) -> None:
        if not self._bar_shown():
            return
        p.fillRect(self._bar_rect(), self._qcolor("default", theme.DEFAULT_FG, alpha=28))
        alpha = 200 if self._bar_drag is not None else 120
        p.fillRect(self._thumb_rect(), self._qcolor("default", theme.DEFAULT_FG, alpha=alpha))

    def scroll_to_bottom(self) -> None:
        if self.lines_back or self.held:
            self.scroll_lines(max(1, self.lines_back))

    def _show_menu(self, where) -> None:
        self.build_menu().exec(where)

    def build_menu(self) -> QMenu:
        """The right-click menu: copy and paste, then whatever the window adds."""
        menu = QMenu(self)
        copy = menu.addAction("Copy", self.copy_selection)
        copy.setShortcut(QKeySequence("Ctrl+Shift+C"))
        copy.setEnabled(bool(self._sel_text))
        paste = menu.addAction("Paste", lambda: self.paste(QApplication.clipboard().text()))
        paste.setShortcut(QKeySequence("Ctrl+Shift+V"))
        menu.addSeparator()
        label = self.channel_label()
        menu.addAction(f"Copy everything on {label} (with scrollback)",
                       lambda: self.copy_text(self.screen_text()))
        if self.is_page:
            menu.addAction(f"Redraw {label} now (R)", lambda: self.refresh_page(self.channel))
        extras = self.menu_extras()
        if extras:
            menu.addSeparator()
            for item in extras:
                if item is None:
                    menu.addSeparator()
                else:
                    menu.addAction(item[0], item[1])
        if self.channel == "chat":
            menu.addSeparator()
            clear = menu.addAction("Clear CH2", self.clear_chat_screen)
            clear.setShortcut(QKeySequence("Ctrl+L"))
        return menu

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

    def restyle(self) -> None:
        """The look changed: rebuild the case, the glass, the colours and the glow."""
        self.setAttribute(Qt.WA_OpaquePaintEvent, not theme.TRANSLUCENT)
        self._static_key = None
        self._glow = None
        self._glow_rows.clear()
        self.mode = self._mode

    def _make_color(self, name: str, default: str, bold: bool = False) -> QColor:
        if name == "default":
            c = QColor(default)
        elif len(name) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in name):
            c = QColor(theme.semantic(name) or "#" + name)
        else:
            key = name.replace(" ", "")
            if bold and not key.startswith("bright") and default == theme.DEFAULT_FG:
                key = "bright" + key
            c = QColor(theme.ANSI.get(key, default))
        if self._mode in theme.PHOSPHOR and theme.CURRENT == "crt":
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
        if any(self._activity.values()) or self._boot_timer.isActive():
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
        if cur.hidden or cur.y >= scr.lines or cur.x >= scr.columns or self.lines_back:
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
            # the same DPI as the widget, so a 12 pt letter is the same size in both
            self._frame.setDotsPerMeterX(round(self.logicalDpiX() / 0.0254))
            self._frame.setDotsPerMeterY(round(self.logicalDpiY() / 0.0254))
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
        if theme.fx("bloom", self.ui) and not self._glow_timer.isActive():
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
        if not theme.fx("bloom", self.ui) or self._frame is None:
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
        # fills use the row's band (whole device pixels, see _band), so a background
        # reaches exactly to the next row's and no seam shows between rows
        dpr = p.device().devicePixelRatioF() if p.device() is not None else 1.0
        ftop, bottom = int(top * dpr) / dpr, int((y + 1) * ch * dpr) / dpr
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
            right = (x + 1) * cw
            # edges come from the grid itself, so neighbouring cells share them exactly
            # and no seam of background shows between rows (pictures, block graphics)
            if bg is not None:
                p.fillRect(QRectF(QPointF(left, ftop), QPointF((x + j - i) * cw, bottom)), bg)
            char = run[0] if run else " "
            if len(run) == 1 and char in _BLOCKS:
                bx, by, bw, bh = _BLOCKS[char]
                p.fillRect(QRectF(
                    QPointF(left + bx * cw if bx else left, top + by * ch if by else ftop),
                    QPointF(right if bx + bw >= 1 else left + (bx + bw) * cw,
                            bottom if by + bh >= 1 else top + (by + bh) * ch)), fg)
            elif len(run) == 1 and char in _BOX:
                self._draw_box(p, char, left, top, fg)
            elif len(run) == 1 and char in _SHADES:
                shade = QColor(fg)
                shade.setAlphaF(_SHADES[char])
                p.fillRect(QRectF(left, top, cw, ch), shade)
            elif run.strip():
                p.setFont(self._grid_font(cell.bold, p.device()))
                p.setPen(fg)
                if run.isascii():
                    p.drawText(QPointF(left, top + asc), run)
                else:
                    for k, glyph in enumerate(run):
                        p.drawText(QPointF(left + k * cw, top + asc), glyph)
                if "_" in run:
                    thick = max(1.0, round(ch / 16))
                    for k, glyph in enumerate(run):
                        if glyph == "_":
                            p.fillRect(QRectF(left + k * cw, top + self.underline_y,
                                              cw, thick), fg)
            i = j

    def _draw_selection(self, p: QPainter, inner: QRectF) -> None:
        if self._sel_anchor is None:
            return
        (r0, c0), (r1, c1) = self._ordered()
        cw, ch = self.cw, self.ch
        color = self._qcolor("default", theme.DEFAULT_FG, alpha=80)
        for r in range(r0, r1 + 1):
            a = c0 if r == r0 else 0
            b = c1 if r == r1 else self.screen.columns - 1
            p.fillRect(QRectF(inner.left() + a * cw, inner.top() + r * ch,
                              (b - a + 1) * cw, ch), color)

    def _badge_text(self) -> str:
        back = self.lines_back
        if not back:
            return ""
        if self.is_page:
            return f" ▼ {back} more line{'s' if back != 1 else ''} · PgDn "
        if self.held:
            return f" ▲ {back} lines back · new text below · Shift+End "
        return f" ▲ {back} lines back · Shift+End "

    def _badge_rect(self, text: str | None = None) -> QRectF:
        inner = self._inner_rect()
        text = self._badge_text() if text is None else text
        w = max(len(text), 52) * self.cw  # wide enough for any badge, so updates cover it
        row = self.screen.lines - 1 if self.is_page else 0
        return QRectF(inner.right() - w, inner.top() + row * self.ch, w, self.ch)

    def _draw_scrollback_badge(self, p: QPainter, inner: QRectF) -> None:
        self._draw_scroll_bar(p)
        text = self._badge_text()
        if not text:
            return
        rect = self._badge_rect(text)
        rect.setLeft(rect.right() - len(text) * self.cw)
        p.fillRect(rect, QColor(0, 0, 0, 200))
        p.setFont(self._grid_font(False, p.device()))
        p.setPen(self._qcolor("brightbrown", theme.DEFAULT_FG))
        p.drawText(QPointF(rect.left(), rect.top() + self.ascent), text)

    def _draw_live(self, p: QPainter, inner: QRectF) -> None:
        """The parts that change most: the selection, CH1's cursor, CH2's command line."""
        self._draw_selection(p, inner)
        self._draw_scrollback_badge(p, inner)
        if self.channel == "strata":
            rect = self._current_cursor_rect()
            self._cursor_rect = rect
            if rect is not None and self._cursor_on and self.hasFocus():
                p.fillRect(rect.adjusted(1, 1, -1, -1),
                           self._qcolor("default", theme.DEFAULT_FG, alpha=190))
            return
        if self.channel == "pictures":
            self._draw_picture(p)
            p.save()
            p.translate(inner.topLeft())
            self._draw_prompt(p, self.picture_buffer, self.picture_status)
            p.restore()
            return
        if self.is_page:
            return
        p.save()
        p.translate(inner.topLeft())
        self._draw_prompt(p)
        p.restore()

    def _draw_prompt(self, p: QPainter, buffer: str | None = None,
                     status: str | None = None) -> None:
        """CH2's bottom row (CH6's too): a command line you can type into, plus what the
        AI (or the picture engine) is doing."""
        cw, ch, asc = self.cw, self.ch, self.ascent
        y = (self.rows - 1) * ch
        p.fillRect(QRectF(0, y, self.cols * cw, 1),
                   self._qcolor("brightblack", theme.DEFAULT_FG, alpha=120))
        status = (self.chat_status if status is None else status).upper()
        buffer = self.chat_buffer if buffer is None else buffer
        room = self.cols - 3 - (len(status) + 2 if status else 0)
        shown = buffer[-room:] if room > 0 else ""
        p.setFont(self._grid_font(True, p.device()))
        p.setPen(self._qcolor("brightbrown", theme.DEFAULT_FG))
        p.drawText(QPointF(0, y + asc), ">")
        p.setFont(self._grid_font(False, p.device()))
        command = shown.startswith("/")
        p.setPen(self._qcolor((theme.LOG_WEB if command else theme.LOG_YOU).lstrip("#")[-6:],
                              theme.DEFAULT_FG))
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
        scan = bool(theme.fx("scanlines", self.ui))
        key = (self.width(), self.height(), dpr, scan, theme.CURRENT)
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
        style = theme.CASE
        radius = 26 if style in ("crt", "neon") else 14
        glass = QPainterPath()
        glass.addRoundedRect(sr, radius, radius)

        # the monitor case, the screen and the badge
        self._chrome, p = canvas()
        if not theme.TRANSLUCENT:  # see-through looks let the panel behind show instead
            p.fillRect(QRectF(0, 0, w, h), theme.color(theme.PANEL_BG))
        if style in ("crt", "neon"):
            case = QLinearGradient(0, 0, 0, h)
            case.setColorAt(0, theme.color(theme.CASE_TOP))
            case.setColorAt(0.5, theme.color(theme.CASE_MID))
            case.setColorAt(1, theme.color(theme.CASE_BOT))
            p.setBrush(case)
            p.setPen(QPen(theme.color(theme.SHADOW), 2))
            p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 18, 18)
        else:  # flat and glass: a plain rounded panel with a hairline edge
            p.setBrush(theme.color(theme.CASE_MID))
            p.setPen(QPen(theme.color(theme.RIM), 1))
            p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), 14, 14)
        p.fillPath(glass, theme.color(theme.DEFAULT_BG))
        p.setPen(theme.color(theme.BADGE))
        badge = QFont(self.font_)
        badge.setPointSize(8)
        badge.setBold(True)
        # the badge sits centred in the room between the channel buttons and the lamp:
        # spaced out where the look has it and it fits, plain where it doesn't, and left
        # out when there's no room at all (the channel buttons matter more)
        left = self._channel_buttons()[-1][2].right() + 14
        room = w - 58 - left
        choices = ([("P H O S P H O R", 3)] if style in ("crt", "neon") else []) + [("PHOSPHOR", 2)]
        for words, spacing in choices:
            badge.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
            if QFontMetricsF(badge).horizontalAdvance(words) <= room:
                p.setFont(badge)
                p.drawText(QRectF(left, h - 26, room, 20), Qt.AlignCenter, words)
                break
        p.end()

        # what sits on the glass: scanlines, vignette, a little shine, the rim
        self._overlay, p = canvas()
        p.save()
        p.setClipPath(glass)
        if scan:
            p.fillRect(sr, QBrush(self._scanline_pixmap()))
        vig = int(theme.fx("vignette") or 0)
        if vig:
            vignette = QRadialGradient(sr.center(), max(sr.width(), sr.height()) * 0.75)
            vignette.setColorAt(0.55, QColor(0, 0, 0, 0))
            vignette.setColorAt(1.0, QColor(0, 0, 0, vig))
            p.fillRect(sr, vignette)
        shine_a = int(theme.fx("shine") or 0)
        if shine_a:
            shine = QLinearGradient(sr.topLeft(), sr.bottomLeft())
            shine.setColorAt(0, QColor(255, 255, 255, shine_a))
            shine.setColorAt(0.25, QColor(255, 255, 255, 0))
            p.fillRect(sr, shine)
        p.restore()
        p.setBrush(Qt.NoBrush)
        if style == "neon":  # a soft neon line around the tube
            for width, alpha in ((7, 40), (4, 80), (1.5, 230)):
                p.setPen(QPen(theme.color(theme.RIM, alpha), width))
                p.drawRoundedRect(sr, radius, radius)
        elif style == "crt":
            p.setPen(QPen(theme.color(theme.RIM), 3))
            p.drawRoundedRect(sr, radius, radius)
        else:
            p.setPen(QPen(theme.color(theme.RIM), 1))
            p.drawRoundedRect(sr, radius, radius)
        p.end()

    # ---------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:
        self._ensure_static()
        self._sync_frame()
        inner = self._inner_rect()
        p = QPainter(self)
        if theme.TRANSLUCENT:
            if self.window().testAttribute(Qt.WA_TranslucentBackground):
                # nothing of the last frame may show through the glass
                p.setCompositionMode(QPainter.CompositionMode_Clear)
                p.fillRect(event.rect(), Qt.transparent)
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            else:  # GLASS before the restart that makes the window see-through
                p.fillRect(event.rect(), theme.color(theme.PANEL_SOLID))
        p.drawPixmap(0, 0, self._chrome)
        p.drawImage(inner.topLeft(), self._frame)
        if self._glow is not None and theme.fx("bloom", self.ui):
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
            p.setPen(QPen(theme.color(theme.SHADOW if theme.CASE in ("crt", "neon")
                                      else theme.PANEL_EDGE), 1.2))
            p.setBrush(theme.color(theme.CH_ON if active else theme.CH_OFF))
            p.drawRoundedRect(rect, 4, 4)
            led = theme.color(theme.ACCENT if active else
                              theme.AMBER if (self._activity[name] and blink) else theme.LED_OFF)
            p.setPen(Qt.NoPen)
            p.setBrush(led)
            p.drawEllipse(QPointF(rect.left() + 9, rect.center().y()), 3, 3)
            p.setPen(theme.color(theme.ACCENT if active else theme.BADGE))
            p.drawText(rect.adjusted(15, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

        lamp = theme.color(theme.GREEN if self.proc.running else
                           (theme.AMBER if self._boot_timer.isActive() else theme.LAMP_OFF))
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
