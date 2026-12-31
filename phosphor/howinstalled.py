# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""How this Phosphor was installed (0.19). Several things depend on it:
- where updates come from: the RPM through GNOME Software or dnf, the AppImage from its own
  update button, a copy from the repository through git;
- who fetches llama.cpp and the voice: the RPM and the AppImage on the first start (SET
  UP), install.sh for a copy from the repository;
- the menu entry: the RPM brings its own; Phosphor writes one only for an AppImage.

The RPM's launcher says so in PHOSPHOR_PACKAGE=rpm, the AppImage's in PHOSPHOR_APPIMAGE."""
from __future__ import annotations

import os
from pathlib import Path

RPM, APPIMAGE, SOURCE = "rpm", "appimage", "source"
PACKAGE = "phosphor-local-ai"  # the RPM's name in the Phosphor repository
DESKTOP_ID = "io.github.the_cate_tech.Phosphor"


def kind() -> str:
    if os.environ.get("PHOSPHOR_PACKAGE") == RPM:
        return RPM
    if os.environ.get("PHOSPHOR_APPIMAGE"):
        return APPIMAGE
    return SOURCE


def self_contained() -> bool:
    """Brings its own Python and fetches llama.cpp on the first start (no install.sh)."""
    return kind() in (RPM, APPIMAGE)


def describe() -> str:
    """For bug reports and /version: how it was installed, in words."""
    k = kind()
    if k == RPM:
        return "the RPM from the Phosphor repository"
    if k == APPIMAGE:
        return "the AppImage"
    here = Path(__file__).resolve()
    if ".local/share/phosphor" in str(here) or "site-packages" in str(here):
        return "installed by install.sh"
    return "run from the source folder"


RPM_UPDATES = (f"This Phosphor was installed from the Phosphor repository, so updates come "
               f"through GNOME Software (Updates) or `sudo dnf upgrade {PACKAGE}`, like your "
               f"other apps. Clicking the version in the corner asks the repository whether "
               f"one is ready.")


class RpmCheckError(RuntimeError):
    pass


def read_packagekit(code: int, out: str) -> tuple[bool, str | None]:
    """What `pkcon -p get-updates` said about us: (answered, newer version or None).
    PackageKit is the service behind GNOME Software and KDE Discover. It holds the repository's
    key, so an ordinary account gets a real answer from it (the suite's rule: SOFTWARE-MANAGERS.md
    in The-Cate-Tech/phosphor-packages). It exits with 5 when nothing is waiting, and otherwise
    lists "Kind  name-version-release.arch (repository)". Not answered: dnf gets the question."""
    if code == 5:
        return True, None
    if code != 0:
        return False, None
    for word in out.split():
        if word.startswith(PACKAGE + "-") and word[len(PACKAGE) + 1:len(PACKAGE) + 2].isdigit():
            return True, word[len(PACKAGE) + 1:].split(":")[-1].split("-")[0]
    return True, None


def _ask_packagekit(timeout: int, run=None) -> tuple[bool, str | None]:
    import os
    import shutil
    import subprocess
    if run is None and not shutil.which("pkcon"):
        return False, None
    try:
        p = (run or subprocess.run)(["pkcon", "-p", "get-updates"], capture_output=True, text=True, timeout=timeout,
                                    stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return False, None
    return read_packagekit(p.returncode, p.stdout or "")


def dnf_skipped(err: str) -> bool:
    """dnf run by an ordinary account skips a signed repository whose key isn't in that account's
    cache, and still exits with 0. That must never read as "the newest"."""
    return "GPG" in err or "Ignoring repositories" in err


SKIPPED = "Couldn't check from this account. Your software app shows any update."


def _open_updates_page() -> bool:
    """The software manager's updates page: Discover on KDE, GNOME Software elsewhere, whichever
    of the two is installed."""
    import os
    import shutil
    import subprocess
    gnome, kde = ["gnome-software", "--mode=updates"], ["plasma-discover", "--mode", "update"]
    order = [kde, gnome] if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() else [gnome, kde]
    for cmd in order:
        exe = shutil.which(cmd[0])
        if exe:
            subprocess.Popen([exe, *cmd[1:]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return True
    return False


def _dnf_check(args: list[str], timeout: int) -> tuple[int, str, str]:
    import subprocess
    import os
    p = subprocess.run(["dnf", "-q", "--assumeno", "check-update", *args, PACKAGE],
                       capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                       env={**os.environ, "LC_ALL": "C"})
    return p.returncode, p.stdout, p.stderr


def rpm_newer_version(timeout: int = 120) -> str | None:
    """Is a newer phosphor-local-ai waiting? Asked when the person clicks the version.
    PackageKit is asked first; dnf only where PackageKit isn't running (since 0.20.x; before, dnf
    alone, which skips a signed repository for an ordinary account and still reports success).
    Returns the new version, or None when this is the newest. Needs no password, accepts no
    signing key, installs nothing. --assumeno answers any dnf prompt with no instead of hanging."""
    answered, version = _ask_packagekit(timeout)
    if answered:
        return version
    import shutil
    import subprocess
    if not shutil.which("dnf"):
        raise RpmCheckError("dnf isn't on this system")
    try:
        rc, out, err = _dnf_check(["--refresh", "--disablerepo=*", "--enablerepo=phosphor"], timeout)
        if rc not in (0, 100):
            rc, out, err = _dnf_check(["--refresh"], timeout)
    except subprocess.TimeoutExpired:
        raise RpmCheckError("dnf took too long to answer (is the network up?)") from None
    if dnf_skipped(err or ""):
        raise RpmCheckError(SKIPPED)
    if rc == 0:
        return None
    if rc == 100:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].split(".")[0] == PACKAGE:
                return parts[1].split(":")[-1].rsplit("-", 1)[0]  # 0.19.1-1.el10 -> 0.19.1
        return "a newer version"
    last = (err or out).strip().splitlines()
    raise RpmCheckError(last[-1] if last else f"dnf stopped (exit {rc})")


def open_software_updates() -> bool:
    """Open the software manager on its Updates page; False when none is installed."""
    return _open_updates_page()
