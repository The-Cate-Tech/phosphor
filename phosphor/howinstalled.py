# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""How this Phosphor was installed (0.19). Several things depend on it:
- where updates come from: a package through the desktop's software app or dnf, the
  AppImage from its own update button, a copy from the repository through git;
- who brings llama.cpp: the Phosphor repository's RPM and the AppImage fetch it on the first
  start (SET UP), a distribution's own package uses the distribution's llama.cpp and
  downloads nothing that runs, install.sh fetches it for a copy from the repository;
- the menu entry: a package brings its own; Phosphor writes one only for an AppImage.

There are two RPMs (0.21.0, docs/PACKAGING.md):
- the one in the Phosphor repository, for RHEL and Rocky 10, carries its own Python and Qt.
  Its launcher says so in PHOSPHOR_PACKAGE=rpm;
- the one built the distribution's way (Fedora) uses the system's Python, Qt and llama.cpp.
  It has no launcher of its own, so its package writes build.json beside this file.
The AppImage says so in PHOSPHOR_APPIMAGE.

The update check follows the suite's rule (SOFTWARE-MANAGERS.md in phosphor-packages): ask
the service the software apps themselves use, never dnf alone, and never turn "couldn't
look" into "you have the newest"."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

RPM, APPIMAGE, SOURCE = "rpm", "appimage", "source"
PACKAGE = "phosphor-local-ai"  # the RPM's name, in the Phosphor repository and in Fedora's
DESKTOP_ID = "io.github.the_cate_tech.Phosphor"
BUILD_FILE = Path(__file__).with_name("build.json")


@lru_cache(maxsize=1)
def build() -> dict:
    """What the package that installed this copy says about itself ({} for any other copy):
    {"package": "rpm", "flavour": "system", "engine_downloads": false, "for": "Fedora 45"}."""
    try:
        data = json.loads(BUILD_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def kind() -> str:
    if os.environ.get("PHOSPHOR_PACKAGE") == RPM:
        return RPM
    if os.environ.get("PHOSPHOR_APPIMAGE"):
        return APPIMAGE
    if build().get("package") == RPM:
        return RPM
    return SOURCE


def system_build() -> bool:
    """Packaged the distribution's way: the system's own Python, Qt and llama.cpp."""
    return (kind() == RPM and os.environ.get("PHOSPHOR_PACKAGE") != RPM
            and build().get("flavour") == "system")


def self_contained() -> bool:
    """Brings its own Python and fetches llama.cpp on the first start (no install.sh)."""
    return kind() in (RPM, APPIMAGE) and not system_build()


def fetches_engines() -> bool:
    """May this copy download programs (llama.cpp, the picture engine) and run them? A
    distribution's build doesn't, unless its packager decided otherwise: a distribution
    ships what it built itself, and would take such a download out."""
    return bool(build().get("engine_downloads")) if system_build() else True


def engine_package() -> str:
    """The distribution's package that brings llama-server, for a system build."""
    return str(build().get("engine_package") or "llama-cpp")


def distribution() -> str:
    """Who built this package, in a sentence's words: 'Fedora 45', or 'your distribution'."""
    return str(build().get("for") or "your distribution")


def engine_hint() -> str:
    """For a distribution's build with no llama-server on the system: how to get it."""
    return (f"llama.cpp isn't installed. This Phosphor uses {distribution()}'s own: "
            f"sudo dnf install {engine_package()}  (it is large: it brings AMD's ROCm "
            "libraries with it). A llama-server of your own works too: name it in "
            "config.toml, [llamacpp] command = \"/path/to/llama-server\"")


def engine_fix() -> str:
    """What brings llama-server when it is missing, for this kind of install, in a few
    words for a status line."""
    if not fetches_engines():
        return f"sudo dnf install {engine_package()}"
    return "/setup fetches it" if self_contained() else "run install.sh again"


def no_downloads_text(what: str = "llama.cpp") -> str:
    """Why this copy won't fetch a program, and what does instead."""
    return (f"This Phosphor was packaged for {distribution()}, which ships programs it built "
            f"itself, so Phosphor doesn't download {what} here. ")


def describe() -> str:
    """For bug reports and /version: how it was installed, in words."""
    k = kind()
    if system_build():
        made_for = str(build().get("for") or "this distribution")
        return f"the RPM built for {made_for} (the system's Python, Qt and llama.cpp)"
    if k == RPM:
        return "the RPM from the Phosphor repository"
    if k == APPIMAGE:
        return "the AppImage"
    here = Path(__file__).resolve()
    if ".local/share/phosphor" in str(here) or "site-packages" in str(here):
        return "installed by install.sh"
    return "run from the source folder"


# ------------------------------------------------------------------ the software app
def desktop_is_kde() -> bool:
    return "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()


def software_manager() -> tuple[str, list[str]] | None:
    """(its name, the command for its updates page) of this desktop's software app:
    Discover on KDE, Software elsewhere, and the other one when only that is installed.
    None when neither is."""
    apps = [("Software", ["gnome-software", "--mode=updates"]),
            ("Discover", ["plasma-discover", "--mode", "update"])]
    if desktop_is_kde():
        apps.reverse()
    for name, cmd in apps:
        exe = shutil.which(cmd[0])
        if exe:
            return name, [exe, *cmd[1:]]
    return None


def software_name() -> str:
    """What to call the software app in a sentence, installed or not."""
    found = software_manager()
    return found[0] if found else ("Discover" if desktop_is_kde() else "Software")


def updates_text() -> str:
    return (f"This Phosphor was installed as a package, so updates come through "
            f"{software_name()} (its updates page) or `sudo dnf upgrade {PACKAGE}`, like your "
            f"other apps. Clicking the version in the corner asks this PC's software service "
            f"whether one is ready.")


def open_software_updates() -> str:
    """Open the software app on its updates page. Returns its name, or '' when neither
    Software nor Discover is installed."""
    found = software_manager()
    if not found:
        return ""
    name, cmd = found
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return ""
    return name


# ------------------------------------------------------------------ is an update waiting?
class RpmCheckError(RuntimeError):
    """Nobody could be asked, or the answer can't be trusted. Never shown as 'newest'."""


@dataclass
class Answer:
    newer: str | None  # the version that is waiting; None: this is the newest known
    asked: str  # "PackageKit" or "dnf"
    age: float | None = None  # seconds since PackageKit last refreshed its lists, if known


_VERSION = re.compile(rf"(?<![\w.+-]){re.escape(PACKAGE)}-(?:\d+:)?(\d[\w.~^+]*)-[\w.~^+]+")


def _run(argv: list[str], timeout: float) -> subprocess.CompletedProcess:
    # C messages, so they can be read; nothing on the input, so a question can't wait
    env = {**os.environ, "LC_ALL": "C", "LANG": "C", "LANGUAGE": "C"}
    return subprocess.run(argv, capture_output=True, text=True, errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL, env=env)


def version_in(text: str) -> str | None:
    """Our package's version in a list of updates, PackageKit's or dnf's:
    'Available  phosphor-local-ai-0.21.0-1.el10.x86_64 (phosphor)' -> '0.21.0'."""
    m = _VERSION.search(text)
    return m.group(1) if m else None


def _packagekit_age(exe: str) -> float | None:
    """How long ago PackageKit last refreshed its lists (it answers from them)."""
    try:
        p = _run([exe, "-p", "get-time", "refresh-cache"], 15)
    except (subprocess.TimeoutExpired, OSError):
        return None
    m = re.search(r"Time since:\s*(\d+)\s*s\b", p.stdout)  # "Time since: 5123s"
    return float(m.group(1)) if m else None


# pkcon's exit code can't be trusted: it ends with 0 when the service can't be reached, and
# with 5 ("nothing useful") both for "no updates" and for a repository it couldn't read
# (seen on Rocky 10.3, PackageKit 1.2.8). So its words are read as well.
_PK_FAILED = re.compile(r"Fatal error|Failed to contact|Failed to get|Error:|"
                        r"not complete|cannot|could not", re.I)
_PK_DONE = re.compile(r"^Status:\s+Finished\s*$", re.M)


def from_packagekit(timeout: float = 90) -> Answer | None:
    """Ask PackageKit, the service behind Software and Discover: it holds the repositories'
    keys, needs no password to look, and doesn't care which repository a package came
    from. None when it can't be asked here (not installed, or it doesn't answer), or when
    its answer isn't a clear one."""
    exe = shutil.which("pkcon")
    if not exe:
        return None
    try:
        p = _run([exe, "-p", "get-updates"], timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    said = f"{p.stdout}\n{p.stderr}"
    newer = version_in(p.stdout)
    if newer:  # it names our package among the updates: that is an answer whatever else
        return Answer(newer, "PackageKit", _packagekit_age(exe))
    if p.returncode not in (0, 5) or _PK_FAILED.search(said) or not _PK_DONE.search(said):
        return None
    return Answer(None, "PackageKit", _packagekit_age(exe))


# What dnf says when it leaves a repository out and carries on (it still ends with 0, as if
# nothing were waiting). Seen with dnf 4.20 on Rocky 10.3, as an ordinary account:
#   a signed repository whose key this account's cache doesn't have:
#     Importing GPG key 0x…  /  Error: Failed to download metadata for repo 'phosphor':
#     repomd.xml GPG signature verification error: Signing key not found  /
#     Ignoring repositories: phosphor
#   a repository that can't be reached:
#     Errors during downloading metadata for repository 'phosphor':  /  Error: Failed to
#     download metadata for repo 'phosphor': Cannot download repomd.xml…  /
#     Ignoring repositories: phosphor
# With -q the "Ignoring repositories" line isn't printed at all, so dnf is run without it.
# dnf 5 (5.4 on Fedora 45) says less: it marks each thing that went wrong with ">>>", names
# no repository, ends with "Repositories loaded." and 0 all the same:
#   >>> repomd.xml GPG signature verification error: Signing key not found
#   >>> Curl error (7): Could not connect to server for http://…/repodata/repomd.xml
#   >>> Usable URL not found
# So any ">>>" line counts as a repository that wasn't read.
_IGNORED = re.compile(r"^Ignoring repositories:\s*(.+)$", re.M)
_REPO_FAILED = re.compile(r"(?:for|of) repo(?:sitory)? ['\"]?([\w.:+@-]+)['\"]?", re.I)
_KEY_TROUBLE = re.compile(r"GPG|OpenPGP|signature|signing key", re.I)
_SKIPPED = re.compile(r"Ignoring repositories|Failed to download metadata|"
                      r"Errors during downloading metadata|Importing (?:GPG|OpenPGP) key|"
                      r"Failed to (?:synchronize|expire|load) |repomd\.xml.*(?:GPG|signature)|"
                      r"Cannot download repomd|skipping (?:the )?repo|^\s*>>> |"
                      r"Usable URL not found|Curl error", re.I | re.M)


def left_out(messages: str) -> list[str]:
    """The repositories dnf's messages say it couldn't read, by id ('?' when it left one
    out without naming it)."""
    ids: list[str] = []
    for m in _IGNORED.finditer(messages):
        ids += [w.strip() for w in m.group(1).split(",") if w.strip()]
    for line in messages.splitlines():
        if _SKIPPED.search(line):
            m = _REPO_FAILED.search(line)
            if m:
                ids.append(m.group(1))
    if not ids and _SKIPPED.search(messages):
        ids = ["?"]
    return sorted(set(ids))


def came_from(exe: str) -> str:
    """The id of the repository the installed package came from ('' when dnf can't say)."""
    try:
        p = _run([exe, "repoquery", "--installed", "--qf", "%{from_repo}\n", PACKAGE], 30)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    for line in p.stdout.splitlines():
        word = line.strip().lstrip("@")
        if p.returncode == 0 and re.fullmatch(r"[\w.:+-]+", word) and word not in (
                "System", "commandline", "anaconda"):
            return word
    return ""


def from_dnf(timeout: float = 180) -> Answer:
    """Ask dnf, where PackageKit can't be asked. An ordinary account has its own dnf cache
    without the repositories' keys; dnf then leaves a signed repository out and still ends
    with 'nothing to update'. So its messages are read: when the repository this package
    came from was left out (or dnf doesn't say which were), the answer is 'could not
    check', never 'newest'."""
    exe = shutil.which("dnf")
    if not exe:
        raise RpmCheckError("neither PackageKit nor dnf is on this system")
    try:
        p = _run([exe, "--assumeno", "check-update", "--refresh", PACKAGE], timeout)
    except subprocess.TimeoutExpired:
        raise RpmCheckError("dnf took too long to answer (is the network up?)") from None
    except OSError as exc:
        raise RpmCheckError(f"dnf couldn't be started ({exc.strerror or exc})") from None
    said = f"{p.stdout}\n{p.stderr}"
    newer = _dnf_version(p.stdout) if p.returncode == 100 else None
    if newer:  # it names our package: an answer, whatever else went wrong
        return Answer(newer, "dnf", 0.0)
    skipped = left_out(said)
    if skipped:
        ours = came_from(exe)
        if not ours or "?" in skipped or ours in skipped:
            named = ", ".join(r for r in skipped if r != "?")
            why = ("this account doesn't have its signing key" if _KEY_TROUBLE.search(said)
                   else "it couldn't be reached (is the network up?)")
            raise RpmCheckError((f"dnf left out the repository {named}" if named else
                                 "dnf couldn't read one of this PC's repositories")
                                + f": {why}")
    if p.returncode in (0, 100):  # 100 without our package: updates for other things only
        return Answer(None, "dnf", 0.0)
    last = [ln for ln in said.strip().splitlines() if ln.strip()]
    raise RpmCheckError(last[-1].strip() if last else f"dnf stopped (exit {p.returncode})")


def _dnf_version(out: str) -> str | None:
    """'phosphor-local-ai.x86_64  0.21.0-1.el10  phosphor' -> '0.21.0' (dnf 4 and 5)."""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].rsplit(".", 1)[0] == PACKAGE:
            return parts[1].split(":")[-1].rsplit("-", 1)[0] or None
    return None


def check_updates() -> Answer:
    """Is a newer package waiting? PackageKit first, dnf where it can't be asked. Looking
    never asks for a password, accepts a key or installs anything. Raises RpmCheckError
    when nobody could say."""
    answer = from_packagekit()
    return answer if answer is not None else from_dnf()


def age_text(seconds: float | None) -> str:
    """'3 hours ago' for how old PackageKit's lists are; '' when unknown or under an hour."""
    if seconds is None or seconds < 3600:
        return ""
    if seconds < 2 * 86400:
        n = round(seconds / 3600)
        return f"{n} hour{'s' if n != 1 else ''} ago"
    return f"{round(seconds / 86400)} days ago"
