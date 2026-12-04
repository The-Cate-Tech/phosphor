# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.16: the Simple view. One conversation, two views of it; switching changes what is on
screen and nothing else."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QColor, QImage  # noqa: E402

from phosphor import llamacpp  # noqa: E402
from phosphor.ui import window as window_mod  # noqa: E402

from test_commands import app, pump, win  # noqa: E402,F401  (the real window fixture)


def bubbles(w, role=None):
    return [b for b in w.simple.bubbles if role is None or b.role == role]


def settle(app):
    for _ in range(5):
        app.processEvents()
    pump(app, lambda: False, timeout=0.15)


def test_a_new_install_starts_full_until_a_view_is_chosen(win):
    assert win.view == "full"  # nothing saved: everyone before 0.16 keeps the panel
    assert window_mod.saved_view() == "full" and not window_mod.saved_view_chosen()
    win.set_view("simple")
    assert window_mod.saved_view() == "simple" and window_mod.saved_view_chosen()
    assert win.views.currentWidget() is win.simple
    assert not win.statusBar().isVisible()
    win.set_view("full")
    assert win.views.currentWidget() is not win.simple and win.statusBar().isVisible()


def test_the_conversation_shows_in_both_views(app, win):
    t = win.term
    win._on_user_text("what is a gguf file?")
    t.chat_event("thought", "The user asks about ")
    t.chat_event("thought", "file formats.")
    t.chat_event("answer", "A **GGUF** file holds ")
    t.chat_event("answer", "a model's weights.")
    t.chat_event("done", "62.1 tok/s · first word 0.4s")
    settle(app)
    you, = [b for b in bubbles(win, "you") if "gguf" in b.text]
    ai = bubbles(win, "ai")[-1]
    assert ai.text == "A **GGUF** file holds a model's weights."
    assert "GGUF" in ai.label.text()  # written out once the stream is flushed
    thought = bubbles(win, "thought")[-1]
    assert thought.text == "The user asks about file formats."
    assert "Thinking (6 words)" in thought.toggle.text()
    assert "62.1 tok/s" in bubbles(win, "stats")[-1].text
    # commands typed in the Simple view are the same commands, answered in both views
    n = len(bubbles(win))
    win.simple.input.setText("/help")
    win.simple._send()
    settle(app)
    assert any(b.role == "print" for b in bubbles(win)[n:])


def test_switching_views_keeps_the_model_and_the_conversation(app, win, monkeypatch):
    stopped = []
    monkeypatch.setattr(llamacpp, "stop_current", lambda *a, **k: stopped.append(1))
    monkeypatch.setattr(win, "unload_model", lambda *a, **k: stopped.append(2))
    pump(app, lambda: False, timeout=2.0)  # the start's own notes arrive first
    win._on_user_text("remember the word lantern")
    win.term.chat_event("answer", "Lantern, noted.")
    win.term.chat_event("done", "")
    settle(app)
    prof, model, session = win.engine.profile, win._server_model, list(win.session)
    history = list(getattr(win.engine, "history", []) or [])
    count = len(win.simple.bubbles)
    for view in ("simple", "full", "simple", "full"):
        win.set_view(view)
        settle(app)
    assert stopped == []  # nothing was stopped or unloaded
    assert win.engine.profile is prof and win._server_model == model
    assert win.session == session
    assert list(getattr(win.engine, "history", []) or []) == history
    assert len(win.simple.bubbles) == count  # no message lost or repeated
    assert win.server_online()


def test_the_mic_is_click_to_talk_click_again_to_send(win, monkeypatch):
    calls = []
    monkeypatch.setattr(win.engine, "ptt_press", lambda: calls.append("press"))
    monkeypatch.setattr(win.engine, "ptt_release", lambda: calls.append("release"))
    win.simple.mic_btn.click()
    assert calls == ["press"] and win.simple.mic_btn.isChecked()
    win.simple.mic_btn.click()
    assert calls == ["press", "release"] and not win.simple.mic_btn.isChecked()


def test_the_model_button_follows_the_panel(win):
    win.model_btn.setText("⌬ MODEL: Qwen4-35B-A3B-UD-IQ4_NL")
    assert win.simple.model_btn.text().startswith("⌬ Qwen4-35B-A3B-UD-IQ4_NL")
    win.model_btn.setText("✕ CANCEL LOAD")
    assert win.simple.model_btn.text() == "✕ CANCEL LOAD"


def test_the_simple_view_takes_the_looks_colors_but_not_its_effects(win):
    for look in ("crt", "modern", "synthwave"):
        win.set_look(look, say=False)
        css = win.simple.styleSheet()
        assert QColor(window_mod.theme.VIEW_BG).name() in css
        assert "scanline" not in css.lower()
    assert win.simple_btn.text() == "▭ SIMPLE VIEW"


def test_image_uses_ch6s_engine_and_shows_the_picture_inline(app, win, tmp_path,
                                                             monkeypatch):
    pics = win.pictures
    model = tmp_path / "z-image-turbo-Q4_K_M.gguf"
    model.write_bytes(b"x")
    prof = type("P", (), {"name": model.stem, "path": str(model), "arch": "lumina2",
                          "family_hint": ""})()
    monkeypatch.setattr(pics, "picture_models", lambda: [prof])
    asked = []

    def fake_draw(prompt, reply=None):
        asked.append(prompt)
        img = QImage(64, 64, QImage.Format_RGB32)
        img.fill(QColor("#336699"))
        out = tmp_path / "pic.png"
        img.save(str(out))
        reply("note", "Done in 3 s: pic.png")
        reply("media", out, 3.0)
    monkeypatch.setattr(pics, "draw", fake_draw)
    win._send_text("/image a lighthouse in a storm")
    settle(app)
    assert asked == ["a lighthouse in a storm"]
    media = bubbles(win, "media")[-1]
    assert media.path.name == "pic.png"
    assert any("Done in 3 s" in b.text for b in bubbles(win))
    # several picture models and none chosen: it asks which, and draws nothing yet
    monkeypatch.setattr(pics, "picture_models", lambda: [prof, prof])
    monkeypatch.setattr(pics, "model", None)
    win._send_text("/image a second one")
    settle(app)
    assert asked == ["a lighthouse in a storm"]
    assert "Which picture model?" in bubbles(win, "print")[-1].text


def test_the_welcome_screen_offers_just_chat_first(app):
    from phosphor.ui.welcomedlg import WelcomeDialog
    d = WelcomeDialog(None, Path("/tmp/phosphor-models"), None, view="simple")
    assert d.simple.isChecked() and d.choice()["view"] == "simple"
    d.full.setChecked(True)
    assert d.choice()["view"] == "full"
    assert WelcomeDialog(None, Path("/tmp/phosphor-models"), None).choice()["view"] is None


@pytest.mark.parametrize("view", ["simple", "full"])
def test_a_saved_view_comes_back(app, tmp_path, monkeypatch, view):
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    window_mod.save_view(view)
    assert window_mod.saved_view() == view


def test_search_command_switches_and_explains(app, win, tmp_path, monkeypatch):
    from phosphor import tools
    monkeypatch.setattr(tools, "_search_path", lambda: tmp_path / "search.json")
    monkeypatch.setattr(tools, "searxng_answers", lambda *a, **k: False)
    win._send_text("/search")
    settle(app)
    def said(text, role="print"):
        return any(text in " ".join(b.text.split()) for b in bubbles(win, role))
    assert said("Web searches go to DuckDuckGo")
    win._send_text("/search searxng")
    settle(app)
    assert tools.search_engine() == ("searxng", tools.SEARXNG_URL)
    assert said("isn't answering yet")
    win._send_text("/search searxng https://searx.example.org")
    settle(app)
    assert said("must run on this computer", "error")
    win._send_text("/search duckduckgo")
    assert tools.search_engine() == ("duckduckgo", "")


def _one_picture_model(win, tmp_path, monkeypatch):
    model = tmp_path / "z-image-turbo-Q4_K_M.gguf"
    model.write_bytes(b"x")
    prof = type("P", (), {"name": model.stem, "path": str(model), "arch": "lumina2",
                          "family_hint": ""})()
    monkeypatch.setattr(win.pictures, "picture_models", lambda: [prof])
    return prof


def test_the_chat_models_picture_tool_draws_with_ch6_after_its_answer(app, win, tmp_path,
                                                                      monkeypatch):
    from phosphor import tools
    _one_picture_model(win, tmp_path, monkeypatch)
    box = win.engine.toolbox
    assert box.ready(tools.IMAGE_TOOL)[0]  # offered: a picture model is in the folder
    drawn = []
    monkeypatch.setattr(win, "draw_in_chat", lambda p: drawn.append(p))
    said = box.all[tools.IMAGE_TOOL].run(prompt="a lighthouse in a storm, oil painting")
    assert "queued" in said and "as soon as this answer ends" in said
    settle(app)
    assert drawn == []  # nothing yet: the model is still answering on that card
    win._on_turn_done({})
    pump(app, lambda: bool(drawn), timeout=2)
    assert drawn == ["a lighthouse in a storm, oil painting"]


def _chat_model(win, monkeypatch):
    from phosphor import models
    prof = models.Profile(name="gemma-4-26B", source="folder", kind="llamacpp",
                          key="gemma.gguf", path="/x/gemma.gguf")
    monkeypatch.setattr(win.engine, "profile", prof)
    return prof


def test_after_a_chat_picture_the_chat_model_comes_back(app, win, monkeypatch):
    prof = _chat_model(win, monkeypatch)
    reloads = []
    monkeypatch.setattr(win, "reload_model", lambda: reloads.append(1))

    def fake_draw(prompt, reply=None):
        win._unloaded = prof  # what CH6 does when the chat model holds the card
        reply("media", __import__("pathlib").Path("/nonexistent/pic.png"), 2.0)
    monkeypatch.setattr(win.pictures, "draw", fake_draw)
    win.draw_in_chat("a red fox")
    assert reloads == [1]  # the same model is loaded again, not another one
    reloads.clear()
    win._unloaded = None

    def failing(prompt, reply=None):
        win._unloaded = prof
        reply("failed", "out of memory")
    monkeypatch.setattr(win.pictures, "draw", failing)
    win.draw_in_chat("a blue fox")
    assert reloads == [1]  # a failed picture brings it back too
    win._unloaded = None


def test_a_failed_switch_says_when_nothing_is_loaded(win, monkeypatch):
    prof = _chat_model(win, monkeypatch)
    win._unloaded = prof
    assert win._staying_on().startswith("nothing: no model is loaded now")
    assert "RELOAD brings back" in win._staying_on()
    win._unloaded = None


def test_waiting_for_the_card_to_let_go(monkeypatch):
    from phosphor import pictures
    calls = []

    def fake_run(cmd, **k):
        calls.append(1)
        return type("R", (), {"stdout": "4242\n" if len(calls) < 3 else ""})()
    monkeypatch.setattr(pictures.subprocess, "run", fake_run)
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/nvidia-smi")
    assert pictures.wait_card_released(4242, timeout=5)
    assert len(calls) == 3  # it waited until the card stopped listing the process
