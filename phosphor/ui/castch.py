# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH8 CAST: pick a character to talk to (0.20.0).

The channel is a page like CH3 to CH7, so it has text of its own (the list of the cast,
which a screen reader and /copy get), and over that text sits the picker: the grid of
moving faces from castview.py. Picking one puts that character's card in use (the same
machinery as 🎭 CHARACTER, in the "chat" mode) and goes back to CH2, where the character
says hello. The Simple view has no channels: there the picker opens in a window.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer

from .. import cast
from .castview import CastDialog, CastPicker, CastPortrait


class CastChannel(QObject):
    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.term = win.term
        motion = bool(win.cfg["ui"].get("cast_motion", True))
        self.picker = CastPicker(self.term)
        self.picker.motion = motion
        self.picker.hide()
        self.picker.chosen.connect(self.choose)
        self.picker.put_away.connect(self.put_away)
        self.picker.closed.connect(lambda: self.term.show_channel("chat"))
        self.portraits: list[CastPortrait] = []
        # the mouth moves while the answer arrives or is read out, and stops soon after
        self._quiet = QTimer(self, interval=700, singleShot=True,
                             timeout=lambda: self.set_talking(False))
        win.bridge.answer.connect(lambda _piece: self.heard())
        win.bridge.state.connect(lambda state: self.heard() if state == "speaking" else None)
        self.term.installEventFilter(self)
        self.term.channel_changed.connect(lambda _n: self.place())

    # -- the page under the picker
    def render(self, cols: int, rows: int) -> str:
        from .screens import D, G, H, RESET, V
        now = self.member()
        out = [f"{H}CH8 CAST{RESET}  {D}pick someone to talk to · /cast NAME · /cast off{RESET}", ""]
        for m in cast.CAST:
            mark = " (talking with you now)" if now is not None and now.id == m.id else ""
            out.append(f"  {G}{m.name}{RESET}{V}: {m.line.lower()}{mark}{RESET}")
            out.append(f"      {D}good for {m.good_for}{RESET}")
        out += ["", f"{D}Each is a character played by the model you have loaded. A real "
                    f"question still gets a real answer.{RESET}"]
        return "\n".join(out) + "\n"

    # -- where the picker sits: over the glass, on CH8 only
    def eventFilter(self, obj, event) -> bool:  # noqa: N802  (Qt's name)
        if obj is self.term and event.type() == QEvent.Resize:
            self.place()
        return False

    def place(self) -> None:
        on = self.term.channel == "cast"
        if on:
            self.picker.setFont(self.win.font())
            self.picker.set_current(self._id())
            self.picker.setGeometry(self.term._inner_rect().toAlignedRect())
            self.picker.show()
            self.picker.raise_()
            self.picker.setFocus()
        elif self.picker.isVisible():
            self.picker.hide()
            self.term.setFocus()

    # -- who is in use
    def member(self):
        return cast.member_of(self.win.character)

    def _id(self) -> str:
        m = self.member()
        return m.id if m is not None else ""

    def choose(self, member_id: str) -> None:
        m = cast.BY_ID.get(member_id)
        if m is None:
            return
        self.use(m)
        if self.term.channel == "cast":
            # after the click's own events, so the picker isn't hidden under the mouse
            QTimer.singleShot(0, lambda: self.term.show_channel("chat"))

    def use(self, m) -> None:
        """Talk with this member. The conversation so far is kept, as with any character
        card; in an empty one they say hello first."""
        self.win.use_character(m.card(), say=True, opening=True)

    def put_away(self) -> None:
        self.win.clear_character()
        if self.term.channel == "cast":
            self.picker.set_current("")

    def open(self) -> None:
        """CH8 in the full panel; a window in the Simple view."""
        win = self.win
        if win.view != "simple":
            self.term.show_channel("cast")
            return
        old = win.findChild(CastDialog, "castWindow")
        if old is not None:
            old.raise_()
            old.activateWindow()
            return
        dlg = CastDialog(win)
        dlg.picker.motion = self.picker.motion
        dlg.picker.setFont(win.font())
        dlg.picker.set_current(self._id())

        def chosen(member_id: str) -> None:
            self.choose(member_id)
            dlg.accept()

        def away() -> None:
            self.put_away()
            dlg.accept()
        dlg.picker.chosen.connect(chosen)
        dlg.picker.put_away.connect(away)
        dlg.show()
        dlg.picker.setFocus()

    # -- the small faces beside the chat
    def portrait(self, size: int, parent=None) -> CastPortrait:
        face = CastPortrait(size, parent)
        face.motion = self.picker.motion
        face.clicked.connect(self.open)
        self.portraits.append(face)
        return face

    def refresh(self) -> None:
        """The character in use changed: every small face, and the picker, follow."""
        mid = self._id()
        for face in self.portraits:
            face.set_member(mid)
        if self.picker.isVisible():
            self.picker.set_current(mid)
        if self.term.channel == "cast":
            self.term.refresh_page("cast")

    def heard(self) -> None:
        if self._id():
            self.set_talking(True)
            self._quiet.start()

    def set_talking(self, on: bool) -> None:
        for face in self.portraits:
            face.set_talking(on and bool(face.member_id))
