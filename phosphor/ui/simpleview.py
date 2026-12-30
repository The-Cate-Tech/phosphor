# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The Simple view: Phosphor as a plain chat window.

A view, not a look. The look (CRT, MODERN, GLASS, SYNTHWAVE) decides colors and fonts;
the view decides the layout. Simple shows the conversation as message bubbles, a small bar
(model, mic, picture, settings, "Open full panel") and a box to type in. Full is the
instrument panel. Any look works in either view.

Nothing here runs a model, a voice or a picture engine. Every chat event already passes
through the CRT terminal (CRTTerminal.chat_event / chat_print / set_chat_status); this
view is one more listener on that same stream (terminal.mirrors). What you type goes to
the window's own _send_text, so commands, tools and the engine are the very same ones.
Switching views changes which widget is on screen, and nothing else: the model stays
loaded and the conversation stays where it was.

Simple uses the look's colors and font, but no scanlines or glow: those stay in the Full
panel, where the CRT is the point. Long chats read better without them.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

from . import theme

VIDEO = {".webm", ".avi", ".mp4", ".mkv", ".mov"}
STREAM_MS = 60  # an answer being written is redrawn at most this often


def _mix(a: str, b: str, t: float) -> str:
    """A colour t of the way from a to b, as #rrggbb (QSS has no mixing of its own)."""
    ca, cb = QColor(a or "#000000"), QColor(b or "#000000")
    return QColor(round(ca.red() + (cb.red() - ca.red()) * t),
                  round(ca.green() + (cb.green() - ca.green()) * t),
                  round(ca.blue() + (cb.blue() - ca.blue()) * t)).name()


def _plain(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setTextFormat(Qt.PlainText)
    lbl.setWordWrap(True)
    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


class Bubble(QFrame):
    """One message. role: you, ai, thought, note, tool, print, media."""

    def __init__(self, role: str, text: str = "") -> None:
        super().__init__(objectName=f"bubble_{role}")
        self.role = role
        self.text = text
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 8, 12, 8)
        col.setSpacing(4)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse
                                           | Qt.LinksAccessibleByMouse)
        self.label.setOpenExternalLinks(True)
        if role == "ai":
            self.label.setTextFormat(Qt.MarkdownText)
        else:
            self.label.setTextFormat(Qt.PlainText)
        if role == "print":
            self.label.setObjectName("monoText")
        col.addWidget(self.label)
        self.show_text()

    def show_text(self) -> None:
        self.label.setText(self.text)

    def append(self, more: str) -> None:
        self.text += more


class ThoughtBubble(QFrame):
    """What the model thought before answering: one line, folded; click to unfold."""

    def __init__(self) -> None:
        super().__init__(objectName="bubble_thought")
        self.role = "thought"
        self.text = ""
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 4, 10, 4)
        col.setSpacing(2)
        self.toggle = QToolButton(objectName="thoughtToggle")
        self.toggle.setCheckable(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.toggled.connect(self._unfold)
        col.addWidget(self.toggle)
        self.label = _plain("")
        self.label.setObjectName("thoughtText")
        self.label.hide()
        col.addWidget(self.label)
        self.show_text()

    def _unfold(self, on: bool) -> None:
        self.label.setVisible(on)
        self.show_text()
        view = self.parent()
        while view is not None and not isinstance(view, SimpleView):
            view = view.parent()
        if view is not None:
            view._size(self)

    def show_text(self) -> None:
        words = len(self.text.split())
        arrow = "▾" if self.toggle.isChecked() else "▸"
        self.toggle.setText(f"{arrow} Thinking ({words:,} words)")
        if self.toggle.isChecked():
            self.label.setText(self.text.strip())

    def append(self, more: str) -> None:
        self.text += more


class MediaBubble(QFrame):
    """A picture or a video Phosphor made: the picture itself, or a button that plays the
    video in your own player. Click a picture to open it."""

    def __init__(self, path: Path, caption: str) -> None:
        super().__init__(objectName="bubble_media")
        self.role = "media"
        self.path = Path(path)
        self.text = str(path)
        col = QVBoxLayout(self)
        col.setContentsMargins(8, 8, 8, 8)
        col.setSpacing(4)
        if self.path.suffix.lower() in VIDEO:
            play = QPushButton(f"▶ Play the video ({self.path.name})")
            play.setCursor(Qt.PointingHandCursor)
            play.clicked.connect(self.open)
            col.addWidget(play)
        else:
            pic = QLabel()
            pix = QPixmap(str(self.path))
            if not pix.isNull():
                pic.setPixmap(pix.scaled(480, 480, Qt.KeepAspectRatio,
                                         Qt.SmoothTransformation))
            else:
                pic.setText(self.path.name)
            pic.setCursor(Qt.PointingHandCursor)
            pic.setToolTip("Click to open it full size.")
            pic.mousePressEvent = lambda _e: self.open()
            col.addWidget(pic)
        cap = _plain(caption)
        cap.setObjectName("caption")
        col.addWidget(cap)

    def open(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))


class SimpleView(QWidget):
    """The chat window. `win` is the MainWindow: everything is done through it."""

    def __init__(self, win) -> None:
        super().__init__(objectName="simpleView")
        self.win = win
        self.bubbles: list = []
        self._open: QFrame | None = None  # the answer or thought being written now
        self._dirty: set = set()
        self._flush_timer = QTimer(self, singleShot=True, interval=STREAM_MS,
                                   timeout=self._flush)
        self._recording = False

        col = QVBoxLayout(self)
        col.setContentsMargins(14, 10, 14, 10)
        col.setSpacing(8)

        # the bar: model, mic, picture, settings ... and the way back to the full panel
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.model_btn = QPushButton(objectName="simpleModel")
        self.model_btn.setToolTip("Choose a model (the same list as MODEL in the full panel).")
        self.model_btn.setCursor(Qt.PointingHandCursor)
        self.model_btn.clicked.connect(win._model_clicked)
        self.mic_btn = QPushButton("🎤", objectName="simpleMic", checkable=True)
        self.mic_btn.setToolTip("Click and talk; click again to send what you said.")
        self.mic_btn.setCursor(Qt.PointingHandCursor)
        self.mic_btn.clicked.connect(self._mic)
        self.pic_btn = QPushButton("🖼", objectName="simplePic")
        self.pic_btn.setToolTip("Make a picture from what you typed, or choose the picture "
                                "model. (/image and a description does the same.)")
        self.pic_btn.setCursor(Qt.PointingHandCursor)
        self.pic_btn.clicked.connect(self._picture_menu)
        self.gear_btn = QPushButton("⚙", objectName="simpleGear")
        self.gear_btn.setToolTip("Settings: view, look, voice, tools, engine.")
        self.gear_btn.setCursor(Qt.PointingHandCursor)
        self.gear_btn.clicked.connect(self._gear_menu)
        self.full_btn = QPushButton("Open full panel", objectName="simpleFull")
        self.full_btn.setToolTip("The instrument panel: channels, gauges, experts, memory, "
                                 "benchmarks. The model and the conversation stay as they are.")
        self.full_btn.setCursor(Qt.PointingHandCursor)
        self.full_btn.clicked.connect(lambda: win.set_view("full"))
        # a face: the character you're talking with, or "pick one" (CH8's cast, 0.20.0)
        self.cast_face = win.cast.portrait(38, self)
        self.cast_face.setToolTip("Talk to a character: a dog, an owl, a sea captain, a "
                                  "monk who keeps bees… (/cast)")
        self.cast_face.setAccessibleName("Talk to a character")
        bar.addWidget(self.cast_face)
        bar.addWidget(self.model_btn, 1)
        for b in (self.mic_btn, self.pic_btn, self.gear_btn):
            b.setFixedWidth(44)
            bar.addWidget(b)
        bar.addWidget(self.full_btn)
        col.addLayout(bar)

        # the conversation
        self.scroll = QScrollArea(objectName="simpleScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget(objectName="simpleBody")
        self.list = QVBoxLayout(self.body)
        self.list.setContentsMargins(4, 4, 4, 4)
        self.list.setSpacing(10)
        self.list.addStretch(1)  # messages gather at the bottom, like any chat
        self.scroll.setWidget(self.body)
        self._follow = True
        bar_v = self.scroll.verticalScrollBar()
        bar_v.valueChanged.connect(
            lambda v: setattr(self, "_follow", v >= bar_v.maximum() - 40))
        bar_v.rangeChanged.connect(
            lambda _lo, hi: bar_v.setValue(hi) if self._follow else None)
        col.addWidget(self.scroll, 1)

        self.status = QLabel("", objectName="simpleStatus")
        col.addWidget(self.status)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.input = QLineEdit(objectName="simpleInput")
        self.input.setPlaceholderText("Message the model… (/help for commands)")
        self.input.returnPressed.connect(self._send)
        self.send_btn = QPushButton("Send", objectName="simpleSend")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self._send)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_btn)
        col.addLayout(row)
        from .. import brand
        self.credit = QLabel(brand.credit(), objectName="simpleCredit")
        self.credit.setAlignment(Qt.AlignCenter)
        col.addWidget(self.credit)

        win.term.mirrors.append(self.receive)
        win.model_btn.label_changed.connect(self._model_label)
        self._model_label(win.model_btn.text())
        self.restyle()

    # ------------------------------------------------------------ the stream
    def receive(self, what: str, *args) -> None:
        """One event from the conversation (terminal.mirrors)."""
        if what == "status":
            self.status.setText(args[0] or "")
            return
        if what == "print":
            text, style = args[0], (args[1] if len(args) > 1 else "note")
            self._close()
            if style == "command":
                self._add(Bubble("you", text.removeprefix("> ")), right=True)
            elif style in ("error", "note"):  # one line about what happened
                self._add(Bubble(style, text))
            else:  # help, tables, explanations: laid out in columns, so monospace
                self._add(Bubble("print", text))
            return
        kind, rest = args[0], args[1:]
        if kind == "user":
            self._close()
            self._add(Bubble("you", rest[0]), right=True)
        elif kind == "answer":
            self._stream("ai", rest[0])
        elif kind == "thought":
            self._stream("thought", rest[0])
        elif kind == "note":
            self._close()
            self._add(Bubble("error" if len(rest) > 1 and rest[1] else "note", rest[0]))
        elif kind == "tool_call":
            self._close()
            name, a = rest[0], rest[1] if len(rest) > 1 else {}
            detail = " · ".join(str(v) for v in a.values()) if isinstance(a, dict) else str(a)
            self._add(Bubble("tool", f"⌕ {name}: {detail}"))
        elif kind == "tool_result":
            self._close()
            failed = len(rest) > 1 and rest[1]
            self._add(Bubble("error" if failed else "tool", f"↳ {rest[0]}"))
        elif kind == "done":
            self._close()
            if rest and rest[0]:
                self._add(Bubble("stats", rest[0]))
        # "picture" carries CRT cells: the real picture arrives through add_media

    def clear(self) -> None:
        """Take every message off the screen (the conversation itself is untouched)."""
        self._close()
        for b in self.bubbles:
            b.hide()  # off the screen now, not whenever Qt gets round to deleting it
            b.setParent(None)
            b.deleteLater()
        self.bubbles = []
        while self.list.count() > 1:
            item = self.list.takeAt(1)
            if item.layout() is not None:
                item.layout().deleteLater()

    def add_media(self, path: Path, caption: str) -> None:
        self._close()
        self._add(MediaBubble(path, caption))

    def _stream(self, role: str, text: str) -> None:
        if self._open is None or self._open.role != role:
            self._close()
            self._open = ThoughtBubble() if role == "thought" else Bubble("ai")
            self._add(self._open)
        self._open.append(text)
        self._dirty.add(self._open)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush(self) -> None:
        for b in list(self._dirty):
            b.show_text()
            self._size(b)
        self._dirty.clear()

    def _close(self) -> None:
        self._flush()
        self._open = None

    def _add(self, bubble: QFrame, right: bool = False, center: bool = False) -> None:
        """Your words on the right at their own width, the model's on the left as wide as
        the view allows, notes and the rest on the left in small print."""
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        if right:
            line.addStretch(1)
            line.addWidget(bubble, 0)
        else:
            line.addWidget(bubble, 0)
            line.addStretch(1)
        self.list.insertLayout(self.list.count(), line)
        bubble.row = line  # its row in the list, taken out with it (see below)
        self.bubbles.append(bubble)
        self._size(bubble)
        extra = len(self.bubbles) - 600  # a very long session stays light
        if extra > 0:
            for old in self.bubbles[:extra]:
                old.hide()
                old.setParent(None)
                old.deleteLater()
                row = getattr(old, "row", None)
                if row is not None:  # the row too: left behind, each kept its spacing
                    self.list.removeItem(row)
                    row.deleteLater()
            self.bubbles = self.bubbles[extra:]

    def _size(self, bubble: QFrame) -> None:
        """Every bubble gets a width of its own: its longest line, up to the limit. Left to
        Qt, a word-wrapped label in a row is either squeezed into a narrow column or cut
        off; with a fixed width its height follows the text."""
        limit = self._bubble_width()
        if bubble.role == "media":
            return
        label = bubble.toggle if bubble.role == "thought" and not bubble.toggle.isChecked() \
            else bubble.label
        text = bubble.toggle.text() if label is not bubble.label else bubble.text
        label.ensurePolished()  # measure in the look's font, not Qt's default
        fm = label.fontMetrics()
        longest = max((fm.horizontalAdvance(ln) for ln in (text or " ").splitlines()),
                      default=0)
        # bold and headings in an answer run wider than plain text: a little room for them
        slack = 1.12 if bubble.role == "ai" else 1.0
        bubble.setFixedWidth(max(60, min(limit, int(longest * slack) + 34)))

    def _bubble_width(self) -> int:
        w = self.scroll.viewport().width() or 900
        return max(320, int(w * 0.82))

    def resizeEvent(self, event) -> None:  # noqa: N802  (Qt's name)
        super().resizeEvent(event)
        for b in self.bubbles:
            self._size(b)

    # ------------------------------------------------------------ the bar
    def _model_label(self, text: str) -> None:
        name = text.split(":", 1)[1].strip() if text.startswith("⌬ MODEL:") else text
        self.model_btn.setText(f"⌬ {name}  ▾" if text.startswith("⌬") else name)

    def _send(self) -> None:
        text = self.input.text().strip()
        self.input.clear()
        if text:
            self.win._send_text(text)

    def _mic(self) -> None:
        """Click to talk, click again to send: the TALK button's press and release."""
        if not self._recording:
            self._recording = True
            self.mic_btn.setChecked(True)
            self.mic_btn.setText("■")
            self.mic_btn.setToolTip("Listening. Click again to send what you said.")
            self.win.engine.ptt_press()
        else:
            self._recording = False
            self.mic_btn.setChecked(False)
            self.mic_btn.setText("🎤")
            self.mic_btn.setToolTip("Click and talk; click again to send what you said.")
            self.win.engine.ptt_release()

    def _picture_menu(self) -> None:
        win = self.win
        menu = QMenu(self)
        typed = self.input.text().strip()
        draw = menu.addAction(f"Draw: “{typed[:40]}{'…' if len(typed) > 40 else ''}”"
                              if typed else "Type a description first, then press 🖼")
        draw.setEnabled(bool(typed))
        if typed:
            draw.triggered.connect(lambda: (self.input.clear(),
                                            win._send_text(f"/image {typed}")))
        menu.addSeparator()
        found = win.pictures.picture_models()
        if not found:
            none = menu.addAction("No picture models in your folders yet (CH6 in the full "
                                  "panel says which to get)")
            none.setEnabled(False)
        else:
            menu.addSection("Picture model")
            current = str(win.pictures.model) if win.pictures.model else ""
            for p in found:
                a = menu.addAction(p.name)
                a.setCheckable(True)
                a.setChecked(p.path == current)
                a.triggered.connect(lambda _c=False, p=p: win.pictures.open_model(
                    p.path, p.arch, getattr(p, "family_hint", ""), show=False))
        menu.exec(self.pic_btn.mapToGlobal(self.pic_btn.rect().bottomLeft()))

    def gear_menu(self) -> QMenu:
        win = self.win
        menu = QMenu(self)
        menu.addAction("Open the full panel", lambda: win.set_view("full"))
        menu.addSeparator()
        looks = menu.addMenu("Look")
        for name in theme.ORDER:
            a = looks.addAction(theme.THEMES[name]["label"])
            a.setCheckable(True)
            a.setChecked(name == theme.CURRENT)
            a.triggered.connect(lambda _c=False, n=name: win.set_look(n))
        menu.addMenu(win.font_menu()).setText("Font")
        speak = menu.addAction("Read answers out loud")
        speak.setCheckable(True)
        speak.setChecked(win.speak_chk.isChecked())
        speak.toggled.connect(win.speak_chk.setChecked)
        from .window import tools_menu
        tools = tools_menu(win)
        tools.setTitle("Web tools")
        menu.addMenu(tools)
        menu.addSeparator()
        ch = win.character
        member = win.cast.member()
        menu.addAction(f"Talking with {member.name}: pick someone else…" if member else
                       "Talk to a character…", win.cast.open)
        if member is not None:
            menu.addAction(f"Put {member.name} away", win.clear_character)
        menu.addAction(f"Character: {ch.name}…" if ch and member is None else
                       "Character cards (stories)…", win.open_characters)
        if ch is not None:
            menu.addAction("Save the story…", lambda: win.commands.cmd_story("save"))
            if ch.mode == "screenplay":
                menu.addAction("Save the screenplay (Fountain)…",
                               lambda: win.commands.cmd_story("screenplay"))
        menu.addAction("New conversation", win._forget)
        menu.addAction("Engine (llama.cpp)…", win.open_engine_settings)
        menu.addAction("Bug report", lambda: win.commands.cmd_bug(""))
        menu.addSeparator()
        menu.addAction("Manual: how everything works", win.open_manual_window)
        return menu

    def _gear_menu(self) -> None:
        self.gear_menu().exec(self.gear_btn.mapToGlobal(self.gear_btn.rect().bottomLeft()))

    # ------------------------------------------------------------ the look
    def restyle(self) -> None:
        """The look's colors and font, without its scanlines and glow."""
        t = theme
        face = t.PANEL_FACE or "#24211b"
        bg = QColor(t.VIEW_BG or "#060a07").name()  # solid even in GLASS: text stays readable
        you = _mix(face, t.ACCENT or "#33ff8a", 0.28)
        self.setStyleSheet(f"""
            #simpleView {{ background: {bg}; }}
            #simpleScroll, #simpleBody {{ background: {bg}; border: none; }}
            #simpleView QLabel {{ font-family: {t.UI_FONT}; font-size: 11pt; }}
            #bubble_ai {{ background: {face}; border: 1px solid {t.PANEL_EDGE};
                          border-radius: 12px; }}
            #bubble_ai QLabel {{ color: {t.LOG_AI or t.GREEN}; }}
            #bubble_you {{ background: {you}; border-radius: 12px; }}
            #bubble_you QLabel {{ color: {t.HOVER_FG or t.LOG_YOU}; }}
            #bubble_thought {{ background: transparent; border-left: 2px solid {t.DIM}; }}
            #thoughtToggle {{ color: {t.DIM}; background: transparent; border: none;
                              font-family: {t.UI_FONT}; font-size: 10pt; padding: 0; }}
            #thoughtText {{ color: {t.LOG_THOUGHT or t.DIM}; font-style: italic; }}
            #bubble_note QLabel, #bubble_stats QLabel {{ color: {t.DIM}; font-size: 9pt; }}
            #bubble_note, #bubble_stats {{ background: transparent; }}
            #bubble_tool QLabel {{ color: {t.LOG_WEB or t.DIM}; font-size: 9pt; }}
            #bubble_tool {{ background: transparent; }}
            #bubble_error {{ background: transparent; border-left: 2px solid {t.RED}; }}
            #bubble_error QLabel {{ color: {t.RED}; }}
            #bubble_print {{ background: {face}; border-radius: 8px; }}
            #bubble_print QLabel {{ color: {t.LABEL}; font-family: "DejaVu Sans Mono",
                                    monospace; font-size: 9pt; }}
            #bubble_media {{ background: {face}; border-radius: 12px; }}
            #bubble_media QLabel#caption {{ color: {t.DIM}; font-size: 9pt; }}
            #simpleStatus {{ color: {t.AMBER}; font-family: {t.UI_FONT}; font-size: 9pt; }}
            #simpleCredit {{ color: {t.DIM}; font-family: {t.UI_FONT}; font-size: 8pt; }}
            #simpleInput {{ padding: 8px 10px; font-size: 11pt; border-radius: 8px; }}
            #simpleMic, #simplePic, #simpleGear {{ font-size: 14pt; padding: 2px; }}
        """)
