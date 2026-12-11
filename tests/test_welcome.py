# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The welcome screen (where are your models?) and the AppImage's menu entry and command:
written only on a yes, pointed at the AppImage wherever it moves, never touching what
install.sh wrote, and taken out by /menu remove."""

import os
from pathlib import Path

import pytest

from phosphor import desktop, models
from phosphor.ui import welcomedlg, window as window_mod

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed as _printed


def printed(w) -> str:
    """CH2's text with its wrapping undone."""
    return " ".join(_printed(w).split())

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def appimage(tmp_path, monkeypatch):
    """A stand-in AppImage file in a folder with spaces in its name (like Documents/Claude
    Rocky Info), and the share folder the real one carries its icons in."""
    folder = tmp_path / "My AI Stuff"
    folder.mkdir()
    f = folder / "Phosphor-0.12.2-x86_64.AppImage"
    f.write_text("#!/bin/sh\n")
    f.chmod(0o755)
    share = tmp_path / "share"
    share.mkdir()
    for name in ("phosphor.svg", "phosphor-256.png", "phosphor-48.png"):
        (share / name).write_bytes((ROOT / "data" / name).read_bytes())
    monkeypatch.setenv("PHOSPHOR_APPIMAGE", str(f))
    monkeypatch.setenv("PHOSPHOR_SHARE", str(share))
    # the AppImage's SET UP question would wait for a click: record it instead
    monkeypatch.setattr(window_mod.MainWindow, "offer_setup",
                        lambda self, needs: setattr(self, "_offered", needs))
    return f


def _install_sh_entry() -> None:
    """What install.sh writes: its own entry and launcher, which aren't the AppImage's."""
    e = desktop.entry_path()
    e.parent.mkdir(parents=True, exist_ok=True)
    e.write_text("[Desktop Entry]\nType=Application\nName=Phosphor\n"
                 "Exec=/home/x/.local/bin/phosphor\nIcon=phosphor\n")
    c = desktop.command_path()
    c.parent.mkdir(parents=True, exist_ok=True)
    c.write_text("#!/usr/bin/env bash\nexec phosphor\n")


# ------------------------------------------------------------------ the menu entry

def test_exec_is_quoted_so_spaces_and_dollars_still_run():
    assert desktop.exec_arg("/home/w/Documents/My AI Stuff/P.AppImage") == \
        '"/home/w/Documents/My AI Stuff/P.AppImage"'
    # inside quotes $ and " are escaped, then the string escapes double the backslashes
    assert desktop.exec_arg('/a/$HOME "x"/100%.AppImage') == \
        '"/a/\\\\$HOME \\\\"x\\\\"/100%%.AppImage"'
    with pytest.raises(ValueError):
        desktop.exec_arg("/a\nb")


def test_add_writes_only_what_it_says_and_remove_takes_only_that(appimage, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    done = desktop.add_menu(appimage, "0.12.2", hooks=False)
    assert any("phosphor.desktop" in d for d in done)
    text = desktop.entry_path().read_text()
    assert f'Exec="{appimage}"' in text and f"TryExec={appimage}" in text
    assert f'Exec="{appimage}" --launch' in text
    assert all(p.is_file() for p in desktop.icon_paths().values())
    done = desktop.add_command(appimage)
    assert os.readlink(desktop.command_path()) == str(appimage)
    assert any("isn't on your PATH" in d for d in done)
    st = desktop.status()
    assert st.entry_ours and st.entry_points_to == appimage and st.command_ours
    assert st.entry_version == "0.12.2"
    done = desktop.remove(hooks=False)
    assert not desktop.entry_path().exists() and not desktop.command_path().is_symlink()
    assert not any(p.exists() for p in desktop.icon_paths().values())


def test_what_install_sh_wrote_is_never_touched(appimage):
    _install_sh_entry()
    before = desktop.entry_path().read_text(), desktop.command_path().read_text()
    st = desktop.status()
    assert st.menu_taken and st.command_taken
    assert "isn't the AppImage's" in desktop.add_menu(appimage, "0.12.2", hooks=False)[0]
    assert "isn't the AppImage's" in desktop.add_command(appimage)[0]
    assert all("left" in d for d in desktop.remove(hooks=False))
    assert (desktop.entry_path().read_text(), desktop.command_path().read_text()) == before
    assert desktop.refresh(appimage, "9.9.9", hooks=False) == []


def test_a_moved_or_newer_appimage_takes_the_entry_an_older_one_doesnt(appimage, tmp_path):
    desktop.add_menu(appimage, "0.12.2", hooks=False)
    desktop.add_command(appimage)
    older = tmp_path / "Phosphor-0.12.1-x86_64.AppImage"
    older.write_text("#!/bin/sh\n")
    assert desktop.refresh(older, "0.12.1", hooks=False) == []  # run once to compare
    assert desktop.status().entry_points_to == appimage
    moved = tmp_path / "Applications" / appimage.name
    moved.parent.mkdir()
    appimage.rename(moved)
    done = desktop.refresh(moved, "0.12.2", hooks=False)
    assert len(done) == 2 and desktop.status().entry_points_to == moved
    assert os.readlink(desktop.command_path()) == str(moved)
    newer = tmp_path / "Phosphor-0.13.0-x86_64.AppImage"
    newer.write_text("#!/bin/sh\n")
    desktop.refresh(newer, "0.13.0", hooks=False)
    st = desktop.status()
    assert st.entry_points_to == newer and st.entry_version == "0.13.0"
    assert desktop.refresh(newer, "0.13.0", hooks=False) == []  # nothing to do


def test_only_an_appimage_file_counts(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOSPHOR_APPIMAGE", str(tmp_path))  # an extracted AppImage folder
    assert desktop.appimage() is None
    monkeypatch.delenv("PHOSPHOR_APPIMAGE")
    assert desktop.appimage() is None


# ------------------------------------------------------------------ the screen itself

def test_count_models_counts_a_split_model_once_and_skips_eyes(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "Big-Q4_K_M-00001-of-00002.gguf").write_bytes(b"x" * 10)
    (tmp_path / "a" / "Big-Q4_K_M-00002-of-00002.gguf").write_bytes(b"x" * 10)
    (tmp_path / "a" / "mmproj-Big-F16.gguf").write_bytes(b"x" * 5)
    (tmp_path / "Small.gguf").write_bytes(b"x" * 3)
    (tmp_path / "notes.txt").write_text("hi")
    assert welcomedlg.count_models(tmp_path) == (2, 23)
    assert welcomedlg.count_models(tmp_path / "missing") == (0, 0)


def test_it_asks_and_nothing_is_chosen_for_you(app, tmp_path):
    d = welcomedlg.WelcomeDialog(None, tmp_path / "Phosphor" / "models", None)
    assert not d.have.isChecked() and not d.none.isChecked()
    assert not d.go.isEnabled()  # CONTINUE waits for an answer
    assert d.menu is None and d.command is None  # not the AppImage: no menu questions
    folder = tmp_path / "my models"
    folder.mkdir()
    (folder / "One.gguf").write_bytes(b"x")
    d.path.setText(str(folder))
    assert d.have.isChecked() and d.go.isEnabled() and "1 model found" in d.found.text()
    assert d.choice() == {"view": None, "folder": str(folder), "menu": False, "command": False}
    d.path.setText(str(tmp_path / "nowhere"))
    assert not d.go.isEnabled() and "isn't a folder" in d.found.text()
    d.none.setChecked(True)
    assert d.go.isEnabled() and d.choice()["folder"] is None


def test_on_the_appimage_both_boxes_start_unticked_and_name_their_files(app, appimage, tmp_path):
    d = welcomedlg.WelcomeDialog(None, tmp_path / "Phosphor" / "models", appimage)
    assert d.menu is not None and not d.menu.isChecked() and d.menu.isEnabled()
    assert d.command is not None and not d.command.isChecked()
    text = "\n".join(lbl.text() for lbl in d.findChildren(welcomedlg.QLabel))
    assert "phosphor.desktop" in text and desktop.home_short(desktop.command_path()) in text
    _install_sh_entry()
    d2 = welcomedlg.WelcomeDialog(None, tmp_path / "Phosphor" / "models", appimage)
    assert not d2.menu.isEnabled() and not d2.command.isEnabled()
    d2.none.setChecked(True)
    d2.menu.setChecked(True)  # even ticked, a taken entry isn't written
    assert d2.choice() == {"view": None, "folder": None, "menu": False, "command": False}


# ------------------------------------------------------------------ in the window

@pytest.mark.welcome
def test_first_start_asks_where_the_models_are(app, win, tmp_path):
    assert pump(app, lambda: getattr(win, "_welcome", None) is not None
                and win._welcome.isVisible(), 10)
    dlg = win._welcome
    folder = tmp_path / "My AI Stuff" / "LLM"
    folder.mkdir(parents=True)
    (folder / "Mine-Q4_K_M.gguf").write_bytes(b"GGUF")
    dlg.path.setText(str(folder))
    dlg.go.click()
    assert pump(app, lambda: "MODELS: added " + str(folder) in printed(win), 20)
    assert str(folder) in models.load_state().get("folders")
    assert folder in win.model_folders()
    assert desktop.asked()  # answered: not asked again
    assert not desktop.entry_path().exists()  # not the AppImage: no menu entry written


@pytest.mark.welcome
def test_not_now_changes_nothing_and_says_how_to_come_back(app, win):
    assert pump(app, lambda: getattr(win, "_welcome", None) is not None, 20)
    win._welcome.later.click()
    assert pump(app, lambda: "/welcome asks again" in printed(win), 20)
    assert not models.load_state().get("folders") and desktop.asked()


@pytest.mark.welcome
def test_the_appimage_writes_the_menu_entry_only_when_ticked(appimage, app, win):
    assert pump(app, lambda: getattr(win, "_welcome", None) is not None
                and win._welcome.isVisible(), 10)
    dlg = win._welcome
    dlg.none.setChecked(True)
    dlg.menu.setChecked(True)
    dlg.go.click()
    assert pump(app, lambda: "MENU: wrote" in printed(win), 20)
    assert desktop.status().entry_points_to == appimage
    assert not desktop.command_path().exists()  # not ticked: not written
    assert "your models folder is" in printed(win)


def test_slash_menu_and_slash_welcome(appimage, app, win):
    win._send_text("/menu")
    assert "PHOSPHOR ON THIS COMPUTER" in printed(win) and "not there" in printed(win)
    win._send_text("/menu add")
    assert pump(app, lambda: "/menu remove takes them out again" in printed(win), 20)
    st = desktop.status()
    assert st.entry_ours and st.command_ours
    win._send_text("/menu remove")
    assert not desktop.status().entry_exists and not desktop.status().command_exists
    win._send_text("/welcome")
    assert pump(app, lambda: getattr(win, "_welcome", None) is not None
                and win._welcome.isVisible(), 5)
    win._welcome.reject()


def test_slash_menu_on_an_installed_phosphor_points_at_install_sh(app, win):
    win._send_text("/menu add")
    assert "Only the AppImage adds itself" in printed(win)
