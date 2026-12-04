# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.13.0: /font. A screen font and an interface font, chosen separately, from fonts that
ship with Phosphor under the SIL Open Font License, applied live and remembered."""

from pathlib import Path

from phosphor import typefaces
from phosphor.ui import theme

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed

ROOT = Path(__file__).resolve().parents[1]


def test_every_font_file_is_there_with_its_licence():
    for table in (typefaces.SCREEN, typefaces.INTERFACE):
        for f in table:
            for name in f.files:
                assert (typefaces.FILES_DIR / name).is_file(), name
            if f.files:
                lic = (typefaces.FILES_DIR / f.licence).read_text()
                assert "SIL Open Font License" in lic or "OFL" in lic, f.licence
    third = (ROOT / "THIRD-PARTY.md").read_text()
    for fam in ("Inter", "JetBrains Mono", "IBM Plex Mono", "Share Tech Mono", "VT323",
                "Creepster", "Nosifer"):
        assert fam in third, f"{fam} missing from THIRD-PARTY.md"


def test_the_fonts_ship_in_the_package():
    text = (ROOT / "pyproject.toml").read_text()
    assert '"fontfiles/*.ttf"' in text and '"fontfiles/*.txt"' in text


def test_qt_finds_each_family_in_its_files(app):
    from phosphor.ui.fontload import load_bundled
    loaded = load_bundled()
    for table in (typefaces.SCREEN, typefaces.INTERFACE):
        for f in table:
            for name in f.files:
                assert f.family in loaded[name], (name, loaded[name])


def test_names_are_found_loosely():
    assert typefaces.find(typefaces.SCREEN, "vt").key == "vt323"
    assert typefaces.find(typefaces.SCREEN, "IBM Plex Mono").key == "ibm-plex-mono"
    assert typefaces.find(typefaces.SCREEN, "nosifer").mono is False
    assert typefaces.find(typefaces.SCREEN, "comic sans") is None
    assert typefaces.find(typefaces.SCREEN, "mono") is None  # more than one: ask, don't guess


def test_a_choice_wins_over_the_config_and_the_config_over_the_default():
    assert typefaces.chosen({})[0].key == "system"
    s, _, size = typefaces.chosen({"font_family": "Hack", "font_size": 14})
    assert s.family == "Hack" and size == 14
    typefaces.save({"screen": "vt323", "size": 99})
    s, u, size = typefaces.chosen({"font_family": "Hack", "font_size": 14})
    assert s.key == "vt323" and u.key == "look" and size == 32  # kept in range


def test_font_command_changes_the_screen_live(app, win):
    win._send_text("/font screen vt323")
    assert win.term.font_.family() == "VT323" and "Screen font: VT323" in printed(win)
    assert typefaces.load()["screen"] == "vt323"
    assert win.term.font_.pointSize() == 17  # VT323 draws small: 12 pt shown as 17
    win._send_text("/font screen jetbrains")
    win._send_text("/font size 16")
    assert win.term.font_.pointSize() == 16


def test_a_bleeding_interface_survives_a_change_of_look(app, win):
    win._send_text("/font ui creepster")
    assert '"Creepster"' in theme.STYLESHEET and "isn't monospaced" in printed(win)
    win.set_look("crt", say=False)
    assert '"Creepster"' in theme.STYLESHEET
    win._send_text("/font reset")
    assert '"Creepster"' not in theme.STYLESHEET and typefaces.load() == {}


def test_unknown_font_and_bad_size_are_explained(app, win):
    win._send_text("/font papyrus")
    win._send_text("/font size 3")
    out = printed(win)
    assert "No screen font called 'papyrus'" in out and "/font size N, from 8 to 32" in out


def test_the_list_marks_what_is_in_use(app, win):
    win._send_text("/font screen nosifer")
    win._send_text("/font")
    out = printed(win)
    assert "* nosifer" in out and "Interface (buttons, labels):" in out
