# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Looks (themes): CRT, MODERN, GLASS, SYNTHWAVE. Switching live, remembering, the first
look for new and old users, the see-through window, the pages' colours and the card."""

import json

import pytest
from PySide6.QtGui import QColor, QImage

from phosphor.ui import theme

from test_pages import HW, app, page, printed, pump, win  # noqa: F401  (fixtures)


def test_every_look_is_complete_and_its_own():
    crt_keys = {k for k in theme.THEMES["crt"] if k.isupper()}
    for name in theme.ORDER:
        assert crt_keys <= set(theme.THEMES[name]), name  # nothing missing
        theme.apply(name)
        assert theme.CURRENT == name and theme.STYLESHEET
        for token in ("PANEL_BG", "DEFAULT_FG", "GREEN", "CASE_TOP", "CARD_TEXT", "TRACE"):
            assert QColor(getattr(theme, token)).isValid(), (name, token)
    theme.apply("modern")
    assert "#33ff8a" not in theme.STYLESHEET  # no CRT green left in the flat look
    assert theme.fx("scanlines", {"scanlines": True}) is False
    theme.apply("crt")
    assert "#33ff8a" in theme.STYLESHEET
    assert theme.fx("scanlines", {"scanlines": False}) is False  # CRT follows the config
    assert theme.fx("scanlines", {"scanlines": True}) is True
    theme.apply("glass")
    assert theme.TRANSLUCENT and "rgba(" in theme.STYLESHEET
    assert theme.next_name("synthwave") == "crt" and theme.next_name("crt") == "modern"
    assert theme.apply("nonsense") == "crt"


def test_the_first_look_is_modern_for_everyone_who_never_chose(tmp_path):
    fresh, old = tmp_path / "fresh", tmp_path / "old"
    fresh.mkdir()
    old.mkdir()
    (old / "models.json").write_text("{}")
    assert theme.resolve({}, path=fresh / "look.json", data_dir=fresh) == "modern"
    assert theme.resolve({}, path=old / "look.json", data_dir=old) == "modern"  # 0.15
    theme.save("crt", old / "look.json")  # a look someone chose stays
    assert theme.resolve({}, path=old / "look.json", data_dir=old) == "crt"
    # the answer is remembered, so it never changes by itself
    (fresh / "bench.csv").write_text("")
    assert theme.resolve({}, path=fresh / "look.json", data_dir=fresh) == "modern"
    # the config's [ui] theme picks the first look when nothing was chosen yet
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    got = theme.resolve({"ui": {"theme": "synthwave"}}, path=cfg_dir / "look.json",
                        data_dir=cfg_dir)
    assert got == "synthwave"
    assert json.loads((cfg_dir / "look.json").read_text()) == {"theme": "synthwave"}


def test_look_button_and_theme_command_switch_live_and_remember(app, win):
    assert win.look == "crt" and win.look_btn.text() == "◑ LOOK: CRT"
    crt_case = win.term.grab().toImage().pixelColor(4, win.term.height() // 2)
    win.look_btn.click()
    assert theme.CURRENT == "modern" and win.look_btn.text() == "◑ LOOK: MODERN"
    assert theme.saved() == "modern"
    assert pump(app, lambda: True, 20)
    modern_case = win.term.grab().toImage().pixelColor(4, win.term.height() // 2)
    assert modern_case != crt_case  # the monitor case was redrawn in the new look
    win._send_text("/theme")
    text = printed(win)
    assert "## LOOKS" in text and "* modern" in text and "synthwave" in text
    win._send_text("/theme synth")
    assert theme.CURRENT == "synthwave" and "Look: SYNTHWAVE" in printed(win)
    win._send_text("/look glass")
    assert theme.CURRENT == "glass"
    assert "starts the next time Phosphor opens" in " ".join(printed(win).split())  # this window is opaque
    win._send_text("/theme beige")
    assert "No look called 'beige'" in printed(win)
    win._send_text("/theme crt")
    assert theme.CURRENT == "crt" and theme.saved() == "crt"


def test_the_pages_colours_follow_the_look(app, win):
    term = win.term
    theme.apply("crt")
    term.restyle()
    assert term._make_color("ffb84a", theme.DEFAULT_FG).name() == "#ffb84a"
    win.set_look("modern", say=False)
    assert term._make_color("ffb84a", theme.DEFAULT_FG).name() == theme.T_HEAD
    assert term._make_color("c8ffd8", theme.DEFAULT_FG).name() == theme.T_VALUE
    assert term._make_color("ffb94a", theme.DEFAULT_FG).name() == theme.T_WARN
    assert term._make_color("123456", theme.DEFAULT_FG).name() == "#123456"  # not a role
    win.set_look("crt", say=False)


@pytest.mark.parametrize("name", ["crt", "modern", "glass", "synthwave"])
def test_the_card_is_drawn_in_each_look(tmp_path, name):
    from phosphor.ui import card
    theme.apply(name)
    path = card.render({"model": "MiniCPM5-2B-Q6_K", "tok_s": 93.7, "engine": "llama.cpp",
                        "gpu": "RTX 4060 Laptop GPU", "cpu": "AMD Ryzen 7 7735HS",
                        "version": "0.8.0", "counts": "server"}, tmp_path / f"{name}.png")
    img = QImage(str(path))
    assert (img.width(), img.height()) == (1200, 630)
    corner = img.pixelColor(5, 5)
    if name != "glass":  # glass paints a colour field there instead
        assert corner.name() == QColor(theme.CARD_FRAME).name()


def test_a_glass_window_is_see_through_and_the_others_are_not(app, tmp_path, monkeypatch):
    from pathlib import Path

    from phosphor import bench, config, models, testlog
    from phosphor.plugins import load_registry
    from phosphor.ui import window as window_mod
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(models, "STATE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(bench, "BENCH_PATH", tmp_path / "bench.csv")
    monkeypatch.setattr(testlog, "PATH", tmp_path / "testlog.csv")
    monkeypatch.setattr(models, "discover_lmstudio", lambda *a, **k: [])
    cfg = config.load(Path("/nonexistent.toml"))
    cfg["strata"]["url"] = cfg["lmstudio"]["url"] = "http://127.0.0.1:9"
    cfg["tts"]["backend"] = "none"
    cfg["ui"]["boot_animation"] = False
    cfg["ui"]["show_hardware"] = False
    cfg["stt"]["preload"] = False
    cfg["models"]["folders"] = [str(tmp_path / "empty")]

    def alpha_of(look):
        theme.save(look)
        w = window_mod.MainWindow(cfg, load_registry(), hw=HW)
        try:
            w.resize(1000, 700)
            w.show()
            pump(app, lambda: False, 0.3)
            img = w.grab().toImage()
            # a grid over the whole window, not one pixel: where each widget lands depends on
            # the fonts the machine has (GitHub's runner put an opaque one under the old
            # single sample), but a see-through look leaves most of the window see-through
            pts = [(img.width() * (i + 0.5) / 40, img.height() * (j + 0.5) / 30)
                   for i in range(40) for j in range(30)]
            alphas = [img.pixelColor(int(x), int(y)).alpha() for x, y in pts]
            see_through = sum(a < 255 for a in alphas) / len(alphas)
            screen = img.pixelColor(img.width() // 4, img.height() // 2).alpha()
            return w._see_through, see_through, screen
        finally:
            w.closeEvent = lambda e: (w.engine.shutdown(), e.accept())
            w.close()

    see, share, screen = alpha_of("glass")
    assert see and share > 0.5 and screen < 255, (share, screen)
    see, share, screen = alpha_of("modern")
    assert not see and share == 0 and screen == 255, (share, screen)


def test_glass_before_the_restart_is_drawn_solid_not_black(app, win):
    assert not win._see_through
    win.set_look("glass", say=False)
    assert "rgba(" not in theme.STYLESHEET  # flattened over the solid panel
    pump(app, lambda: False, 0.2)
    img = win.term.grab().toImage()
    for x, y in ((6, img.height() // 2), (img.width() // 2, img.height() // 2)):
        c = img.pixelColor(x, y)
        assert c.alpha() == 255 and (c.red() + c.green() + c.blue()) > 20, (x, y, c.name())
    win.set_look("crt", say=False)
    assert theme.FLATTEN is True and "#33ff8a" in theme.STYLESHEET


@pytest.mark.parametrize("look", ["crt", "modern"])
def test_the_panel_fits_a_short_screen_without_squashing_buttons(app, win, look):
    """1080p at 125% with a taskbar leaves about 770 logical pixels; 1366x768 leaves less.
    Buttons keep their height, labels shorten instead of being cut off, and on a screen
    shorter still the panel scrolls."""
    from PySide6.QtWidgets import QPushButton
    win.set_look(look, say=False)
    assert win.minimumSizeHint().height() < 560
    for h in (770, 640, 480):
        win.resize(1280, h)
        pump(app, lambda: False, 0.15)
        buttons = [win.voice_btn, win.ptt_btn, win.hush_btn, win.effort_btn, win.forget_btn,
                   win.model_btn, win.tools_btn, win.card_btn, win.look_btn, win.shell_btn,
                   *win.task_btns.values()]
        for b in buttons:
            assert b.height() >= b.fontMetrics().height() + 8, (h, b.text(), b.height())
            shown = QPushButton.text(b)
            assert b.fontMetrics().horizontalAdvance(shown) <= b.width(), (h, shown)
    win.look_btn.setText("◑ LOOK: SYNTHWAVE")
    win.resize(1000, 480)
    pump(app, lambda: False, 0.15)
    assert win.look_btn.text() == "◑ LOOK: SYNTHWAVE"  # the full label is kept
    win.set_look("crt", say=False)
