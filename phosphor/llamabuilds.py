# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Which llama.cpp builds Phosphor has, and switching between them (/llama).

llama.cpp publishes a new release almost every day, and support for a new model
architecture arrives in one of them. Phosphor pins the release it was tested with;
/llama update fetches the newest one instead (with the same backend: CUDA, Vulkan...),
and /llama use goes back. The work is done by get-llama.sh, the same script the installer
runs, which keeps the build in use and the one before it and remembers the choice.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import statefile
from . import USER_AGENT
from . import oscompat
from .config import DATA_DIR


@dataclass
class Build:
    tag: str  # b12017
    backend: str  # cuda-13.4, vulkan, cpu...
    path: Path  # the folder with llama-server
    current: bool = False

    @property
    def label(self) -> str:
        return f"{self.tag} ({self.backend})"


def script_path(data_dir: Path | None = None) -> Path | None:
    """The get-llama.sh that belongs to this Phosphor: the RPM's or AppImage's own, else
    the installer's copy, else the one in a source checkout. Its own comes first (0.19.3):
    a copy install.sh left in the data folder is older, pins an older llama.cpp and
    doesn't have this version's checksums."""
    from . import howinstalled
    # the Phosphor repository's launcher names the folder; a distribution's package (one
    # built to fetch llama.cpp itself, which Fedora's isn't) names it in build.json
    share = os.environ.get("PHOSPHOR_SHARE") or howinstalled.build().get("share")
    for p in (*([Path(str(share)) / "get-llama.sh"] if share else []),
              (data_dir or DATA_DIR) / "get-llama.sh",
              Path(__file__).resolve().parents[1] / "scripts" / "get-llama.sh"):
        if p.is_file():
            return p
    return None


def pinned(data_dir: Path | None = None) -> str:
    """The release this Phosphor was tested with (PINNED= in get-llama.sh)."""
    script = script_path(data_dir)
    try:
        m = re.search(r'^PINNED="([^"]+)"', script.read_text(), re.M) if script else None
    except OSError:
        m = None
    return m.group(1) if m else ""


def chosen(data_dir: Path | None = None) -> str:
    try:
        return ((data_dir or DATA_DIR) / "llama.cpp" / "chosen-tag").read_text().strip()
    except OSError:
        return ""


def installed(data_dir: Path | None = None) -> list[Build]:
    root = (data_dir or DATA_DIR) / "llama.cpp"
    try:
        cur = (root / "current").resolve()
    except OSError:
        cur = None
    out = []
    for d in sorted(root.glob("*/")) if root.is_dir() else []:
        if d.name == "current" or not (d / f"llama-server{oscompat.EXE}").exists():
            continue
        m = re.match(r"^([bv][0-9][0-9.]*)-(.+)$", d.name)
        if not m:
            continue
        out.append(Build(m.group(1), m.group(2), d, current=(d.resolve() == cur)))
    return out


def builds_root() -> Path:
    """Where older installed builds are set aside, whole and ready to run
    (~/Phosphor/engines/builds). get-llama.sh moves them there instead of deleting them,
    and moves one back for /llama use."""
    return archive_root().parent / "builds"


@dataclass
class KeptBuild:
    tag: str
    backend: str
    path: Path
    bytes: int

    @property
    def label(self) -> str:
        return f"{self.tag} ({self.backend})"

    @property
    def size_text(self) -> str:
        return f"{self.bytes / 1e9:.1f} GB" if self.bytes >= 1e8 else f"{self.bytes / 1e6:.0f} MB"


def kept_builds(root: Path | None = None) -> list[KeptBuild]:
    """Installed builds set aside in builds_root(), newest release first."""
    root = root or builds_root()
    out = []
    for d in root.glob("*/") if root.is_dir() else []:
        m = re.match(r"^([bv][0-9][0-9.]*)-(.+)$", d.name)
        if not m or not (d / f"llama-server{oscompat.EXE}").exists():
            continue
        size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file() and not f.is_symlink())
        out.append(KeptBuild(m.group(1), m.group(2), d, size))
    return sorted(out, key=lambda k: tag_number(k.tag), reverse=True)


def backend_arg(build: Build | None) -> str:
    """What to ask get-llama.sh for so an update keeps the same kind of build."""
    if build is None:
        return "auto"
    b = build.backend
    return "cuda" if b.startswith("cuda") else b if b in ("vulkan", "rocm", "cpu") else "auto"


def archive_root() -> Path:
    """Where every downloaded llama.cpp release is kept (~/Phosphor/engines/llama.cpp).
    To keep it on a NAS or another drive, make ~/Phosphor/engines a link to it."""
    return Path(os.path.expanduser(os.environ.get("PHOSPHOR_ENGINES")
                                   or "~/Phosphor/engines")) / "llama.cpp"


@dataclass
class Kept:
    tag: str
    backends: list  # cuda-13.4, vulkan, cpu ... (the prebuilt files kept)
    source: bool  # the source code is kept too
    bytes: int
    path: Path

    @property
    def size_text(self) -> str:
        return f"{self.bytes / 1e9:.1f} GB" if self.bytes >= 1e8 else f"{self.bytes / 1e6:.0f} MB"


def archived(root: Path | None = None) -> list[Kept]:
    root = root or archive_root()
    out = []
    for d in sorted(root.glob("*/")) if root.is_dir() else []:
        if not re.match(r"^[bv][0-9][0-9.]*$", d.name):
            continue
        backends, size, source = [], 0, False
        for f in d.iterdir():
            if not f.is_file():
                continue
            size += f.stat().st_size
            m = re.match(rf"^llama-{re.escape(d.name)}-bin-ubuntu-(.+)-(?:x64|arm64)\.tar\.gz$",
                         f.name)
            if m:
                backends.append(m.group(1))
            elif re.match(rf"^llama-{re.escape(d.name)}-bin-ubuntu-(?:x64|arm64)\.tar\.gz$",
                          f.name):
                backends.append("cpu")
            elif f.name.endswith("-source.tar.gz"):
                source = True
        if backends or source:
            out.append(Kept(d.name, sorted(backends), source, size, d))
    return out


def tag_number(tag: str) -> int:
    """For ordering releases: b12017 is build 12017. Since v1.0.0 llama.cpp names its
    releases by version (v1.1.0), and every one of those is newer than every b-number."""
    m = re.match(r"^b(\d+)$", tag or "")
    if m:
        return int(m.group(1))
    m = re.match(r"^v(\d+)\.(\d+)\.(\d+)$", tag or "")
    if m:
        return 100_000_000 + int(m.group(1)) * 1_000_000 + int(m.group(2)) * 1_000 + int(m.group(3))
    return -1


def newest_release(timeout: float = 15.0) -> str:
    """The newest llama.cpp release tag, from where GitHub's releases/latest page sends a
    browser. Raises OSError when github.com can't be reached."""
    import urllib.request
    req = urllib.request.Request("https://github.com/ggml-org/llama.cpp/releases/latest",
                                 method="HEAD", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        final = r.geturl()
    tag = final.rstrip("/").rsplit("/", 1)[-1]
    if not re.match(r"^[bv][0-9][0-9.]*$", tag):
        raise OSError(f"unexpected answer from GitHub: {final}")
    if tag.startswith("v"):
        tag = build_of_version(tag, timeout)
    return tag


def build_of_version(version: str, timeout: float = 15.0) -> str:
    """v1.1.0 -> b12774. llama.cpp's versioned releases carry no programs, only
    nightly-tag.txt naming the numbered build that has them; Phosphor installs and
    compares by that build number. Raises OSError when it can't be told."""
    import urllib.error
    import urllib.request
    url = (f"https://github.com/ggml-org/llama.cpp/releases/download/{version}/"
           "nightly-tag.txt")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read(64).decode("ascii", "replace").strip()
    except (urllib.error.URLError, ValueError) as exc:
        raise OSError(f"could not find which build llama.cpp {version} is: {exc}") from exc
    if not re.match(r"^b\d+$", text):
        raise OSError(f"llama.cpp {version} names no build (got {text[:20]!r})")
    return text


# ---- the optional "a newer llama.cpp is out" check: off unless you switch it on
def _check_path(data_dir: Path | None = None) -> Path:
    return (data_dir or DATA_DIR) / "llama-check.json"


def check_state(data_dir: Path | None = None) -> dict:
    import json
    try:
        data = json.loads(_check_path(data_dir).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def set_check(enabled: bool | None = None, data_dir: Path | None = None, **fields) -> dict:
    state = check_state(data_dir)
    if enabled is not None:
        state["enabled"] = bool(enabled)
    state.update(fields)
    statefile.save_json(_check_path(data_dir), state)
    return state


def check_due(data_dir: Path | None = None, hours: float = 20.0) -> bool:
    import time
    state = check_state(data_dir)
    return bool(state.get("enabled")) and time.time() - float(state.get("last", 0)) > hours * 3600


def run(tag: str, backend: str, on_line: Callable[[str], None],
        cancel: threading.Event | None = None, data_dir: Path | None = None,
        archive_only: bool = False) -> int:
    """Run get-llama.sh for `tag` ("latest", "pinned" or bNNNNN). Output goes to on_line a
    line at a time (download progress is thinned out). Returns its exit code.
    archive_only: keep that release (and its source) in the archive, install nothing."""
    script = script_path(data_dir)
    if script is None:
        on_line("get-llama.sh is missing: run Phosphor's install.sh again.")
        return 2
    env = dict(os.environ, PHOSPHOR_LLAMA_TAG=tag, PHOSPHOR_DATA=str(data_dir or DATA_DIR),
               PHOSPHOR_LLAMA_NOFALLBACK="1", PHOSPHOR_ENGINES=str(archive_root().parent))
    if archive_only:
        env["PHOSPHOR_LLAMA_ARCHIVE_ONLY"] = "1"
    try:
        proc = subprocess.Popen(["bash", str(script), backend], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env,
                                start_new_session=True)
    except OSError as exc:
        on_line(f"could not run get-llama.sh: {exc}")
        return 2
    buf, last_pct = b"", -10
    while True:
        if cancel is not None and cancel.is_set():
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
            proc.wait()
            on_line("stopped; the build you had is still in use")
            return 130
        chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
        if not chunk:
            break
        buf += chunk
        # curl draws its progress bar with carriage returns: show a line every 10%
        parts = re.split(rb"[\r\n]", buf)
        buf = parts.pop()
        for raw in parts:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            pct = re.search(r"(\d{1,3}(?:\.\d)?)%", line)
            if pct and "#" in line:
                p = float(pct.group(1))
                if p - last_pct < 10 and p < 100:
                    continue
                last_pct = p
                line = f"downloading... {p:.0f}%"
            on_line(line)
    if buf.strip():
        on_line(buf.decode("utf-8", "replace").strip())
    return proc.wait()
