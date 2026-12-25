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


def _dnf_check(args: list[str], timeout: int) -> tuple[int, str, str]:
    import subprocess
    p = subprocess.run(["dnf", "-q", "--assumeno", "check-update", *args, PACKAGE],
                       capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return p.returncode, p.stdout, p.stderr


def rpm_newer_version(timeout: int = 120) -> str | None:
    """Ask dnf, when the person clicks the version (0.19.1), whether the Phosphor repository has
    a newer phosphor-local-ai than the one installed. Only the Phosphor repository is asked, so
    a slow or broken third-party repository can't stall the answer; it falls back to every
    enabled repository if this system names the repository differently. Returns the new
    version, or None when this is the newest. Needs no password: dnf reads its own cache and
    refreshes the Phosphor repository's index, nothing is installed. --assumeno answers any
    prompt (a new signing key, say) with no instead of hanging."""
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
    """Open GNOME Software on its Updates page; False when it isn't installed."""
    import shutil
    import subprocess
    exe = shutil.which("gnome-software")
    if not exe:
        return False
    subprocess.Popen([exe, "--mode=updates"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True
