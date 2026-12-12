# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The AppImage on this computer: an app menu entry and a `phosphor` command, written only
when you say yes on the welcome screen (or /menu add), and taken out again by /menu remove.

What it writes, and nothing else:
  ~/.local/share/applications/phosphor.desktop       the menu entry
  ~/.local/share/icons/hicolor/*/apps/phosphor.*     its icon
  ~/.local/bin/phosphor                              a link to the AppImage

Each of those is marked as the AppImage's (the entry carries X-Phosphor-AppImage=, the
command is a link to an .AppImage file). Anything else at those paths, such as the entry
and launcher install.sh writes, belongs to someone else and is never touched.

The entry and the link point at the AppImage file itself. When you move the file, or run
a newer version, the next start points them at it again (refresh). TryExec hides the entry
from the menu meanwhile, rather than leaving one that does nothing."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import oscompat
from .config import DATA_DIR

MARK = "X-Phosphor-AppImage"
VERSION_KEY = "X-Phosphor-Version"
WELCOME_PATH = DATA_DIR / "welcome.json"


# ------------------------------------------------------------------ where things go

def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def entry_path() -> Path:
    return _data_home() / "applications" / "phosphor.desktop"


def command_path() -> Path:
    return Path.home() / ".local" / "bin" / "phosphor"


def icon_paths() -> dict[str, Path]:
    """Source icon name -> where it goes."""
    icons = _data_home() / "icons" / "hicolor"
    return {"phosphor.svg": icons / "scalable" / "apps" / "phosphor.svg",
            "phosphor-256.png": icons / "256x256" / "apps" / "phosphor.png",
            "phosphor-48.png": icons / "48x48" / "apps" / "phosphor.png"}


def appimage() -> Path | None:
    """The AppImage file this Phosphor runs from, or None (install.sh, the source, or an
    extracted AppImage folder, which has no single file to point a menu at)."""
    raw = os.environ.get("PHOSPHOR_APPIMAGE") or ""
    p = Path(raw) if raw else None
    return p if p is not None and p.is_file() else None


def home_short(path: Path | str) -> str:
    """~/... for display: Phosphor never puts your user name on screen when it can help it."""
    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + "/") else text


# ------------------------------------------------------------------ reading what is there

@dataclass
class Status:
    entry: Path
    entry_exists: bool
    entry_ours: bool
    entry_points_to: Path | None
    entry_version: str
    command: Path
    command_exists: bool
    command_ours: bool
    command_points_to: Path | None

    @property
    def menu_taken(self) -> bool:
        """A menu entry that isn't the AppImage's (install.sh's, say) is already there."""
        return self.entry_exists and not self.entry_ours

    @property
    def command_taken(self) -> bool:
        return self.command_exists and not self.command_ours


def _read_entry(path: Path) -> dict[str, str]:
    keys: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return keys
    for line in text.splitlines():
        if line.startswith("[") and keys:
            break  # only the [Desktop Entry] group
        k, sep, v = line.partition("=")
        if sep and k.strip() not in keys:
            keys[k.strip()] = v.strip()
    return keys


def _unescape(value: str) -> str:
    out, i = [], 0
    while i < len(value):
        c = value[i]
        if c == "\\" and i + 1 < len(value):
            out.append({"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}.get(
                value[i + 1], value[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def status() -> Status:
    entry, cmd = entry_path(), command_path()
    keys = _read_entry(entry) if entry.is_file() else {}
    ours = MARK in keys
    points = Path(_unescape(keys[MARK])) if ours and keys[MARK] else None
    cmd_exists = cmd.is_symlink() or cmd.exists()
    cmd_ours, cmd_to = False, None
    if cmd.is_symlink():
        try:
            target = Path(os.readlink(cmd))
        except OSError:
            target = None
        if target is not None:
            if not target.is_absolute():
                target = cmd.parent / target
            cmd_ours = target.name.lower().endswith(".appimage")
            cmd_to = target
    return Status(entry, entry.is_file(), ours, points, keys.get(VERSION_KEY, ""),
                  cmd, cmd_exists, cmd_ours, cmd_to)


# ------------------------------------------------------------------ writing

def _string(value: str) -> str:
    """A desktop-entry string value (the spec's escapes)."""
    return (value.replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t")
            .replace("\r", "\\r"))


def exec_arg(path: Path | str) -> str:
    """One argument for Exec=, quoted the way the desktop entry spec asks, so a path with
    spaces ("My AI Stuff") or a $ in it still runs."""
    text = str(path)
    if "\n" in text:
        raise ValueError("a path with a line break can't go in a menu entry")
    quoted = '"' + "".join("\\" + c if c in '"`$\\' else c for c in text) + '"'
    return _string(quoted).replace("%", "%%")


def entry_text(app: Path, version: str, strata: bool | None = None) -> str:
    """The menu entry. Its right-click "Start with Strata" only where Strata is installed:
    someone without it shouldn't be offered it (0.18.11)."""
    run = exec_arg(app)
    if strata is None:
        from . import models
        strata = models.strata_installed()
    actions = "Actions=launch;\n" if strata else ""
    action = (f"\n[Desktop Action launch]\nName=Start with Strata\nExec={run} --launch\n"
              if strata else "")
    return f"""[Desktop Entry]
Type=Application
Name=Phosphor
GenericName=Voice chat for local AI
Comment=Chat and talk with AI models on your own computer (by Cate-Tech)
TryExec={_string(str(app))}
Exec={run}
Icon=phosphor
Terminal=false
Categories=Utility;Development;
Keywords=AI;LLM;Strata;llama.cpp;GGUF;voice;whisper;chat;benchmark;
StartupNotify=true
StartupWMClass=phosphor
{actions}{MARK}={_string(str(app))}
{VERSION_KEY}={version}
{action}"""


def _share_dir() -> Path | None:
    raw = os.environ.get("PHOSPHOR_SHARE")
    return Path(raw) if raw else None


def _hooks() -> None:
    """Tell the desktop the menu changed (each is optional; none is waited for)."""
    apps = str(entry_path().parent)
    icons = str(_data_home() / "icons" / "hicolor")
    for cmd in (["update-desktop-database", apps], ["gtk-update-icon-cache", "-q", "-t", icons],
                ["kbuildsycoca6"], ["kbuildsycoca5"]):  # Plasma 6, Plasma 5 (Debian 12)
        if shutil.which(cmd[0]):
            try:
                subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, **oscompat.own_group())
            except OSError:
                pass


def add_menu(app: Path, version: str, icons_from: Path | None = None,
             hooks: bool = True) -> list[str]:
    """Write the menu entry and its icon. Returns what was done, line by line."""
    st = status()
    if st.menu_taken:
        return [(f"left {home_short(st.entry)} as it is: it isn't the AppImage's "
                 "(install.sh wrote it)")]
    done = []
    st.entry.parent.mkdir(parents=True, exist_ok=True)
    tmp = st.entry.with_suffix(".desktop.tmp")
    tmp.write_text(entry_text(app, version), encoding="utf-8")
    tmp.replace(st.entry)
    done.append(f"wrote {home_short(st.entry)} (the menu entry, for {home_short(app)})")
    src = icons_from or _share_dir()
    if src is not None:
        for name, dest in icon_paths().items():
            if (src / name).is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src / name, dest)
        if (src / "phosphor.svg").is_file():
            done.append(f"wrote its icon in {home_short(_data_home() / 'icons' / 'hicolor')}")
    if hooks:
        _hooks()
    return done


def add_command(app: Path) -> list[str]:
    st = status()
    if st.command_taken:
        return [(f"left {home_short(st.command)} as it is: it isn't the AppImage's "
                 "(install.sh's launcher, or your own)")]
    st.command.parent.mkdir(parents=True, exist_ok=True)
    if st.command.is_symlink():
        st.command.unlink()
    os.symlink(app, st.command)
    done = [f"linked {home_short(st.command)} to {home_short(app)}"]
    bins = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if st.command.parent not in bins:
        done.append(f"{home_short(st.command.parent)} isn't on your PATH, so `phosphor` "
                    "won't run yet in a terminal. Add this line to ~/.bashrc: "
                    'export PATH="$HOME/.local/bin:$PATH"')
    return done


def remove(hooks: bool = True) -> list[str]:
    """Take out what the AppImage wrote. Anything else is left alone."""
    st = status()
    done = []
    if st.entry_ours:
        st.entry.unlink(missing_ok=True)
        done.append(f"removed {home_short(st.entry)}")
        for dest in icon_paths().values():
            if dest.is_file():
                dest.unlink()
        done.append("removed its icon")
    elif st.entry_exists:
        done.append(f"left {home_short(st.entry)}: install.sh wrote it, not the AppImage")
    if st.command_ours:
        st.command.unlink()
        done.append(f"removed {home_short(st.command)}")
    elif st.command_exists:
        done.append(f"left {home_short(st.command)}: it isn't the AppImage's")
    if hooks and st.entry_ours:
        _hooks()
    return done


# ------------------------------------------------------------------ keeping it pointed right

def _version(text: str) -> tuple:
    out = []
    for part in (text or "0").split("."):
        digits = "".join(c for c in part if c.isdigit())
        out.append(int(digits or 0))
    return tuple(out)


def refresh(app: Path, version: str, hooks: bool = True) -> list[str]:
    """Each AppImage start: if the entry or the link points at another AppImage, point
    them at this one when that one is gone or this one is the same version or newer.
    (Running an old AppImage once, to compare, doesn't take over the menu.)"""
    st = status()
    done = []
    if st.entry_ours and st.entry_points_to != app:
        gone = st.entry_points_to is None or not st.entry_points_to.is_file()
        if gone or _version(version) >= _version(st.entry_version):
            add_menu(app, version, hooks=hooks)
            done.append(f"the menu entry now starts {home_short(app)}")
    if st.command_ours and st.command_points_to != app:
        gone = st.command_points_to is None or not st.command_points_to.is_file()
        if gone or not st.entry_ours or _version(version) >= _version(st.entry_version):
            st.command.unlink()
            os.symlink(app, st.command)
            done.append(f"`phosphor` now starts {home_short(app)}")
    return done


# ------------------------------------------------------------------ the welcome screen, once

def asked(path: Path | None = None) -> bool:
    try:
        return bool(json.loads((path or WELCOME_PATH).read_text()).get("answered"))
    except (OSError, ValueError, AttributeError):
        return False


def mark_asked(choice: dict, version: str, path: Path | None = None) -> None:
    path = path or WELCOME_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"answered": version, **choice}, indent=1) + "\n")
    except OSError:
        pass
