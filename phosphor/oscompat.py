# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What differs between Linux and Windows, in one place (0.19 Windows port, stage 1).

Phosphor began on Linux: it starts helper programs in their own session and stops them with
process-group signals, reads /proc, and finds its folders by the XDG rules. Windows has none
of those, and a few Linux habits are harmful there: os.kill(pid, 0), which on Linux only
asks "are you alive?", *ends* the process on Windows. Code that starts, checks or stops a
program goes through here, so each system gets its own right way.

On Windows, psutil does the process work (it's a Windows-only dependency); Linux keeps the
standard library it has always used.
"""
from __future__ import annotations

import os
import signal
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
EXE = ".exe" if WINDOWS else ""  # what a program's file name ends in


# ---------------------------------------------------------------- folders
def config_dir() -> Path:
    """Settings: ~/.config/phosphor on Linux, %APPDATA%\\Phosphor on Windows."""
    if WINDOWS:
        base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
        return Path(base) / "Phosphor"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "phosphor"


def data_dir() -> Path:
    """Phosphor's own data: ~/.local/share/phosphor, or %LOCALAPPDATA%\\Phosphor."""
    if WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(base) / "Phosphor"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") \
        / "phosphor"


# ---------------------------------------------------------------- starting programs
def own_group() -> dict:
    """Popen arguments that start a helper in its own process group: so Ctrl+C in the
    terminal Phosphor runs from doesn't reach it, and stop() can end it with its children.
    On Windows also no console window popping up for it."""
    if WINDOWS:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flags}
    return {"start_new_session": True}


def no_window() -> dict:
    """Popen arguments for a quick command that mustn't flash a console window on Windows."""
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if WINDOWS else {}


# ---------------------------------------------------------------- stopping programs
_SIGKILL = getattr(signal, "SIGKILL", 9)  # Windows' signal module has no SIGKILL
def _psutil():
    import psutil  # Windows only; Linux never gets here
    return psutil


def stop_group(pid: int, hard: bool = False) -> bool:
    """Ask a helper started with own_group() and its children to stop (hard: make them).
    Returns False when it was already gone."""
    if WINDOWS:
        ps = _psutil()
        try:
            parent = ps.Process(pid)
        except ps.NoSuchProcess:
            return False
        procs = parent.children(recursive=True) + [parent]
        for p in procs:
            try:
                p.kill() if hard else p.terminate()
            except ps.NoSuchProcess:
                pass
        return True
    try:
        os.killpg(pid, _SIGKILL if hard else signal.SIGTERM)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        try:
            os.kill(pid, _SIGKILL if hard else signal.SIGTERM)
            return True
        except (ProcessLookupError, PermissionError):
            return False


def alive(pid: int) -> bool:
    """Is a process with this id running? (Never os.kill(pid, 0) on Windows: it kills.)"""
    if pid <= 0:
        return False
    if WINDOWS:
        return _psutil().pid_exists(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def command_line(pid: int) -> list[str]:
    """A running program's command line ([] when it can't be read)."""
    if WINDOWS:
        ps = _psutil()
        try:
            return ps.Process(pid).cmdline()
        except (ps.NoSuchProcess, ps.AccessDenied):
            return []
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [c.decode(errors="replace") for c in raw.split(b"\0") if c]


def stopped_by_us(code: int | None) -> bool:
    """Did a helper end because Phosphor (or someone) stopped it, rather than by itself?"""
    if code is None:
        return False
    if WINDOWS:
        return code in (1, 9, 15, 0xC000013A)  # terminate()/kill(), Ctrl+Break
    return code < 0 and -code in (signal.SIGTERM, _SIGKILL)


def crashed(code: int | None) -> bool:
    """Did a helper fall over (a segfault, an abort) rather than exit or get stopped?"""
    if code is None:
        return False
    if WINDOWS:
        # NTSTATUS crash codes (access violation 0xC0000005, stack overflow, …)
        return code >= 0xC0000000 and code != 0xC000013A
    return code < 0 and -code not in (signal.SIGTERM, _SIGKILL)


def uid() -> int:
    """The user's id on Linux; 0 stands in on Windows, which has none."""
    return os.getuid() if hasattr(os, "getuid") else 0


def openers() -> tuple:
    """What opens a file in the desktop's own program for it, in the order to try.
    xdg-open hands over to GNOME's or KDE's opener by itself. The others are for a system
    without xdg-utils, and there the running desktop's own opener comes first: gio is on
    every system, a KDE one too, and follows GNOME's choice of program, so on KDE kde-open
    is asked before it (0.21.0; a KDE desktop from EPEL doesn't bring xdg-utils)."""
    kde = "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    own, gio = (["kde-open"], ["kde-open5"]), (["gio", "open"],)
    return (["xdg-open"], *(own + gio if kde else gio + own), ["exo-open"])


def open_path(path: str | Path) -> bool:
    """Open a file or folder in the desktop's own program for it. False when nothing on
    this system could be started for it (the caller then shows the path instead)."""
    if WINDOWS:
        try:
            os.startfile(str(path))  # noqa: S606 (the user's own file, by their click)
        except OSError:
            return False
        return True
    for cmd in openers():
        exe = shutil.which(cmd[0])
        if not exe:
            continue
        try:
            subprocess.Popen([exe, *cmd[1:], str(path)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            continue
        return True
    try:  # last: Qt's own way (it needs a running app, which the window is)
        from PySide6.QtCore import QCoreApplication, QUrl
        from PySide6.QtGui import QDesktopServices
        if QCoreApplication.instance() is not None:
            return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
    except ImportError:
        pass
    return False


def quiet_consoles() -> None:
    """Windows: a windowed program that starts a console program (nvidia-smi, the engine)
    makes a black console window flash up each time. Called once at start, this gives every
    program Phosphor starts CREATE_NO_WINDOW unless it asks for something else."""
    if not WINDOWS or getattr(subprocess.Popen, "_phosphor_quiet", False):
        return
    flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        if not kwargs.get("creationflags"):
            kwargs["creationflags"] = flag
        original(self, *args, **kwargs)
    subprocess.Popen.__init__ = init
    subprocess.Popen._phosphor_quiet = True
