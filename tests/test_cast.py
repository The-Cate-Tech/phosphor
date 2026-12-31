# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.20.0: CH8 CAST. Twelve characters to pick and talk to, each drawn from plain shapes
and moved a little."""

import json
import re

import pytest

from phosphor import cast, story

from test_commands import app, pump, win  # noqa: E402,F401  (the real window fixture)


def _settle(app):
    pump(app, lambda: False, timeout=0.2)


@pytest.fixture
def home(request, tmp_path, monkeypatch):
    from phosphor.ui import window as window_mod
    monkeypatch.setattr(story, "DATA_DIR", tmp_path)
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    if "win" in request.fixturenames:
        # A first start greets on CH2 a moment (0.3 s) after the window opens. Let it, or it
        # takes the screen back from CH8 in the middle of a test: it did on GitHub's runner
        # with 0.21.0's first push, where the timing fell that way for the first time.
        from PySide6.QtWidgets import QApplication
        assert pump(QApplication.instance(), lambda: (tmp_path / "welcomed").exists(), 10)
    return tmp_path


def test_the_cast_is_six_animals_and_six_people_with_no_clergy():
    assert len(cast.CAST) == 12 and len({m.id for m in cast.CAST}) == 12
    kinds = [m.kind for m in cast.CAST]
    assert kinds.count("animal") == 6 and kinds.count("person") == 6
    words = " ".join(f"{m.name} {m.line} {m.who}" for m in cast.CAST).lower()
    for clergy in ("priest", "pastor", "bishop", "pope", "nun", "imam", "rabbi", "reverend",
                   "father ", "sister ", "vicar", "minister", "deacon", "cardinal"):
        assert clergy not in words
    assert "monk" in words  # a monk is fine
    for m in cast.CAST:
        assert m.opening and m.who and m.voice and m.wants and m.never and m.good_for
        assert len(m.line) <= 34  # it sits under a face


def test_a_member_is_a_card_in_the_chat_mode():
    hoot = cast.find("hoot")
    assert hoot is cast.find("Professor") is cast.find("professor hoot") is cast.BY_ID["hoot"]
    assert cast.find("nobody") is None and cast.find("") is None
    card = hoot.card()
    assert card.mode == "friend" and story.MODES["friend"] == "chat"
    prompt = story.system_prompt(card)
    assert "You are Professor Hoot" in prompt and "first person" in prompt
    assert "the correct and useful answer comes first" in prompt
    assert "played by an AI model" in prompt and "never claim to be a real person" in prompt
    assert "role-play" not in prompt.lower()
    assert story.guard_names(card) == ()
    assert cast.member_of(card) is hoot and cast.member_of(None) is None
    assert cast.member_of(story.Card(name="Professor Hoot", mode="roleplay")) is None
    # and it's a card like any other: it reads back from Markdown
    back, _ = story.parse(story.to_markdown(card))
    assert back == card


def test_every_face_draws_at_every_size_and_moves(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from phosphor.ui import castview
    assert set(castview.FACES) == set(cast.BY_ID) == set(castview.BACKDROP)

    def shot(mid, size, t, talking=False):
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        castview.draw(p, mid, QRectF(0, 0, size, size), castview.pose(t, 0, talking))
        p.end()
        return img

    for m in cast.CAST:
        for size in (16, 38, 120):
            img = shot(m.id, size, 0.6)
            assert img.pixelColor(size // 2, size // 2).alpha() == 255
            assert img.pixelColor(0, 0).alpha() == 0  # a round face: the corners stay clear
        assert shot(m.id, 120, 0.6) != shot(m.id, 120, 1.5)  # it moves
        assert shot(m.id, 120, 0.6) != shot(m.id, 120, 0.6, talking=True)  # its mouth too
    blank = QImage(8, 8, QImage.Format_ARGB32)  # an unknown id draws nothing, and doesn't fail
    blank.fill(0)
    p = QPainter(blank)
    castview.draw(p, "nobody", QRectF(0, 0, 8, 8), castview.pose(0))
    p.end()
    assert blank.pixelColor(4, 4).alpha() == 0


def test_the_picker_chooses_with_the_keys_and_the_mouse(app):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from phosphor.ui.castview import CastPicker
    picker = CastPicker()
    picker.motion = False
    picker.resize(900, 620)
    picker.show()
    _settle(app)
    got, closed = [], []
    picker.chosen.connect(got.append)
    picker.closed.connect(lambda: closed.append(1))
    QTest.keyClick(picker, Qt.Key_Right)
    QTest.keyClick(picker, Qt.Key_Right)
    QTest.keyClick(picker, Qt.Key_Return)
    assert got == ["hoot"]
    QTest.keyClick(picker, Qt.Key_Down)  # down a row, however many columns the font gives
    QTest.keyClick(picker, Qt.Key_Space)
    assert got[-1] == cast.CAST[2 + picker._cols].id
    QTest.keyClick(picker, Qt.Key_End)
    QTest.keyClick(picker, Qt.Key_Right)  # wraps round
    QTest.keyClick(picker, Qt.Key_Enter)
    assert got[-1] == "biscuit"
    picker._place()
    centre = picker._tiles[7].center()
    QTest.mouseClick(picker, Qt.LeftButton, Qt.NoModifier, centre.toPoint())
    assert got[-1] == "marisol" and picker.member_at(QPointF(2, 2)) == -1
    QTest.keyClick(picker, Qt.Key_Escape)
    assert closed == [1]
    # every size it can be given lays out all twelve inside itself
    for w, h in ((496, 316), (640, 480), (1400, 500), (500, 1200)):
        picker.resize(w, h)
        picker._place()
        assert len(picker._tiles) == 12
        assert all(r.left() >= 0 and r.right() <= w and r.bottom() <= h for r in picker._tiles)
    picker.close()


def test_ch8_is_a_channel_with_text_of_its_own(app, win, home):
    from phosphor.ui import terminal
    assert dict(terminal.CHANNELS)["cast"] == "CH8 CAST" and "cast" in terminal.PAGES
    win.set_view("full")
    win._send_text("/cast")
    _settle(app)
    assert win.term.channel == "cast" and win.cast.picker.isVisible()
    text = re.sub(r"\x1b\[[0-9;]*m", "", win.cast.render(80, 30))
    assert "CH8 CAST" in text and all(m.name in text for m in cast.CAST)
    # the eight buttons fit under the screen: shortened to CH1..CH8 when it's narrow
    wide = [label for _n, label, _r in win.term._channel_buttons()]
    assert max(r.right() for _n, _l, r in win.term._channel_buttons()) < win.term.width() - 52
    least = win.term.minimumWidth()
    win.term.width = lambda: least  # as wide as the smallest screen, without resizing it
    try:
        narrow = win.term._channel_buttons()
    finally:
        del win.term.width
    assert [label for _n, label, _r in narrow] == [f"CH{i}" for i in range(1, 9)]
    assert max(r.right() for _n, _l, r in narrow) < least - 52
    assert "CH8 CAST" in wide or wide[-1] == "CH8"
    # the picker covers the glass, and leaves when the channel does
    assert win.cast.picker.geometry() == win.term._inner_rect().toAlignedRect()
    win.term.show_channel("chat")
    _settle(app)
    assert not win.cast.picker.isVisible()


def test_picking_someone_starts_a_conversation_with_them(app, win, home):
    win.set_view("full")
    win.engine.clear_history()
    win.term.show_channel("cast")
    _settle(app)
    win.cast.picker.chosen.emit("biscuit")
    _settle(app)
    biscuit = cast.BY_ID["biscuit"]
    assert win.term.channel == "chat"  # back to the conversation
    assert win.character.name == "Biscuit" and win.cast.member() is biscuit
    assert win.engine.settings["system_prompt"] == story.system_prompt(biscuit.card())
    assert win.engine.history == [{"role": "assistant", "content": biscuit.opening}]
    # an ordinary chat, not a story: the date, the tools and the manual stay
    assert win.engine.story_active is False and win.engine.guard_names == ()
    assert win.engine.settings["sampler"] is None and win.engine.settings["temperature"] == 0.8
    assert json.loads((home / "character.json").read_text()) == {"slug": "biscuit", "cast": "biscuit"}
    # their face is beside the chat, in both views
    assert win.cast_strip.isVisibleTo(win) and "Biscuit" in win.cast_label.text()
    assert {f.member_id for f in win.cast.portraits} == {"biscuit"}
    assert len(win.cast.portraits) == 2 and win.simple.cast_face in win.cast.portraits


def test_the_conversation_is_kept_when_someone_else_is_picked(app, win, home):
    win.engine.clear_history()
    win._send_text("/cast miso")
    _settle(app)
    win.engine.history.append({"role": "user", "content": "hello"})
    win._send_text("/cast Captain")
    _settle(app)
    assert win.cast.member().id == "marisol"
    assert [m["content"] for m in win.engine.history] == [cast.BY_ID["miso"].opening, "hello"]


def test_put_away_gives_the_model_its_own_voice_back(app, win, home):
    win._send_text("/cast fern")
    _settle(app)
    assert win.cast.member().id == "fern"
    win._send_text("/cast off")
    _settle(app)
    assert win.character is None and win.cast.member() is None
    assert not win.cast_strip.isVisibleTo(win)
    assert {f.member_id for f in win.cast.portraits} == {""}
    assert not (home / "character.json").exists()
    assert win.engine.settings["system_prompt"] != story.system_prompt(cast.BY_ID["fern"].card())
    win._send_text("/cast nobody-at-all")
    _settle(app)
    assert win.character is None
    win.set_task(None, say=False)


def test_the_character_is_back_after_a_restart(app, win, home):
    (home / "character.json").write_text(json.dumps({"slug": "nana-jo", "cast": "nanajo"}))
    win.character = None
    win._restore_character()
    assert win.cast.member().id == "nanajo" and win.engine.story_active is False
    win.clear_character(say=False)
    win.set_task(None, say=False)


def test_a_library_card_is_not_mistaken_for_the_cast(app, win, home):
    card = story.Card(name="Ana Ruiz", mode="roleplay", you_name="Marcus")
    win.use_character(card, say=False, opening=False)
    assert win.cast.member() is None and not win.cast_strip.isVisibleTo(win)
    assert win.engine.story_active is True
    win.clear_character(say=False)
    win.set_task(None, say=False)


def test_the_face_talks_while_the_answer_arrives(app, win, home):
    win._send_text("/cast rusty")
    _settle(app)
    win.bridge.answer.emit("Aha")
    _settle(app)
    assert all(f.talking for f in win.cast.portraits)
    pump(app, lambda: not any(f.talking for f in win.cast.portraits), timeout=3)
    assert not any(f.talking for f in win.cast.portraits)
    win.clear_character(say=False)
    win.bridge.answer.emit("plain")  # nobody in use: no face talks
    _settle(app)
    assert not any(f.talking for f in win.cast.portraits)
    win.set_task(None, say=False)


def test_the_simple_view_opens_the_cast_in_a_window(app, win, home):
    from phosphor.ui.castview import CastDialog
    win.set_view("simple")
    _settle(app)
    win.simple.cast_face.clicked.emit()
    _settle(app)
    dlg = win.findChild(CastDialog, "castWindow")
    assert dlg is not None and dlg.isVisible()
    dlg.picker.chosen.emit("astra")
    _settle(app)
    assert win.cast.member().id == "astra" and win.simple.cast_face.member_id == "astra"
    labels = [a.text() for a in win.simple.gear_menu().actions()]
    assert "Talking with Astra: pick someone else…" in labels and "Put Astra away" in labels
    win.clear_character(say=False)
    win.set_task(None, say=False)
    win.set_view("full")


def test_the_faces_can_be_still(app, win, home, monkeypatch):
    from phosphor.ui.castview import CastPortrait
    face = CastPortrait(40)
    face.motion = False
    face.show()
    _settle(app)
    assert not face._timer.isActive()
    face.close()


def test_the_name_and_the_maker_are_on_a_bar_in_both_views(app, win):
    """Asked for on 2026-12-23: the software's name, its version and 'By Dennis Godowsky,
    a.k.a. Cate-Tech', small and out of the way."""
    from phosphor import __version__, brand
    assert brand.credit() == f"Phosphor Local AI {__version__} · By Dennis Godowsky, a.k.a. Cate-Tech"
    win.set_view("full")
    win.resize(1280, 800)
    _settle(app)
    assert win.credit_label.isVisible()
    assert win.credit_label.text() == "Phosphor Local AI · By Dennis Godowsky, a.k.a. Cate-Tech"
    assert win.version_btn.text() == f"v{__version__}"  # the version is beside it
    win.resize(900, 640)
    _settle(app)
    assert not win.credit_label.isVisible() and win.version_btn.isVisible()  # it gives way
    win.resize(1280, 800)
    win.set_view("simple")
    _settle(app)
    assert win.simple.credit.isVisible() and win.simple.credit.text() == brand.credit()
    win.set_view("full")
