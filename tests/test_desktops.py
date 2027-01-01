# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Whatever opens another program has an answer on GNOME, on KDE, and a plain one where
neither desktop's helpers are installed (0.21.0; the suite's SOFTWARE-MANAGERS.md)."""
import os
import subprocess
from pathlib import Path

import pytest

from phosphor import oscompat, pictures

ROOT = Path(__file__).resolve().parent.parent
posix_only = pytest.mark.skipif(os.name != "posix", reason="Linux desktops")


def _only(monkeypatch, module, *names):
    monkeypatch.setattr(module.shutil, "which",
                        lambda n: f"/usr/bin/{n}" if n in names else None)


@posix_only
def test_open_path_uses_whatever_opener_is_installed(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(oscompat.subprocess, "Popen",
                        lambda cmd, **kw: started.append((cmd, kw)))
    for desktop in ("GNOME", "KDE"):  # xdg-open first on both: it knows each desktop
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
        _only(monkeypatch, oscompat, "xdg-open", "gio", "kde-open")
        assert oscompat.open_path(tmp_path) is True
        assert started[-1][0] == ["/usr/bin/xdg-open", str(tmp_path)]
        assert started[-1][1]["stdin"] == subprocess.DEVNULL  # it can't wait on a question
    # Without xdg-utils, the running desktop's own opener. Both are installed here, as on
    # a PC with both desktops, and gio is on every system anyway.
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    _only(monkeypatch, oscompat, "gio", "kde-open")
    assert oscompat.open_path(tmp_path) is True
    assert started[-1][0] == ["/usr/bin/gio", "open", str(tmp_path)]
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert oscompat.open_path(tmp_path) is True
    assert started[-1][0] == ["/usr/bin/kde-open", str(tmp_path)]
    _only(monkeypatch, oscompat, "gio")  # KDE with neither xdg-utils nor KDE's own opener
    assert oscompat.open_path(tmp_path) is True
    assert started[-1][0] == ["/usr/bin/gio", "open", str(tmp_path)]
    monkeypatch.delenv("XDG_CURRENT_DESKTOP")  # a bare session: still an answer
    _only(monkeypatch, oscompat, "kde-open5")
    assert oscompat.open_path(tmp_path) is True
    assert started[-1][0] == ["/usr/bin/kde-open5", str(tmp_path)]


@posix_only
def test_open_path_says_so_when_nothing_can_open_it(monkeypatch, tmp_path):
    """No opener at all: False, never an exception, so the caller can show the path."""
    from PySide6.QtGui import QDesktopServices
    asked = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: asked.append(url) or False)
    _only(monkeypatch, oscompat)
    assert oscompat.open_path(tmp_path) is False

    def broken(cmd, **kw):
        raise OSError(8, "Exec format error")

    monkeypatch.setattr(oscompat.subprocess, "Popen", broken)
    _only(monkeypatch, oscompat, "xdg-open")  # there, but it can't be started
    assert oscompat.open_path(tmp_path) is False


@posix_only
def test_a_deleted_picture_goes_to_the_trash_without_gio(monkeypatch, tmp_path):
    """Qt moves it to the trash itself, the same way on GNOME and on KDE: nothing is asked
    of gio, and the picture must not just vanish."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    _only(monkeypatch, pictures)  # no gio on this system
    pic = tmp_path / "pics" / "a.png"
    pic.parent.mkdir()
    pic.write_bytes(b"png")
    side = pic.with_suffix(".png.json")
    side.write_text("{}")
    pictures.delete(pic)
    assert not pic.exists() and not side.exists()
    trashed = list((tmp_path / "data" / "Trash" / "files").glob("a.png*"))
    if trashed:  # where this filesystem has a trash, both went into it
        assert {t.name for t in trashed} == {"a.png", "a.png.json"}


def test_delete_removes_when_nothing_can_trash(monkeypatch, tmp_path):
    monkeypatch.setattr(pictures, "to_trash", lambda p: False)
    pic = tmp_path / "a.png"
    pic.write_bytes(b"png")
    pictures.delete(pic)
    assert not pic.exists()
    pic.write_bytes(b"png")
    pictures.delete(pic, trash=False)
    assert not pic.exists()
    pictures.delete(pic)  # already gone: nothing to do, no error


def test_nothing_in_the_app_asks_for_a_password_or_runs_a_package_manager():
    """Looking never needs rights: no pkexec, no sudo, no `dnf install` started by the app.
    (The words may appear in text shown to the person; they must not be in a command.)"""
    import ast
    bad = []
    for f in sorted((ROOT / "phosphor").rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.List | ast.Tuple) or not node.elts:
                continue
            first = node.elts[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str) and \
                    first.value.rsplit("/", 1)[-1] in ("sudo", "pkexec", "su", "doas"):
                bad.append(f"{f.relative_to(ROOT)}:{node.lineno}")
    assert not bad, bad
    how = (ROOT / "phosphor/howinstalled.py").read_text()
    for never in ('"-y"', "--assumeyes", '"install"', '"upgrade"', '"refresh"'):
        assert never not in how, never
