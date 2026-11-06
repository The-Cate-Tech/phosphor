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
    """The installer's copy of get-llama.sh, else the one in a source checkout."""
    for p in ((data_dir or DATA_DIR) / "get-llama.sh",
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
        if d.name == "current" or not (d / "llama-server").exists():
            continue
        m = re.match(r"^([bv][0-9][0-9.]*)-(.+)$", d.name)
        if not m:
            continue
        out.append(Build(m.group(1), m.group(2), d, current=(d.resolve() == cur)))
    return out


def backend_arg(build: Build | None) -> str:
    """What to ask get-llama.sh for so an update keeps the same kind of build."""
    if build is None:
        return "auto"
    b = build.backend
    return "cuda" if b.startswith("cuda") else b if b in ("vulkan", "rocm", "cpu") else "auto"


def run(tag: str, backend: str, on_line: Callable[[str], None],
        cancel: threading.Event | None = None, data_dir: Path | None = None) -> int:
    """Run get-llama.sh for `tag` ("latest", "pinned" or bNNNNN). Output goes to on_line a
    line at a time (download progress is thinned out). Returns its exit code."""
    script = script_path(data_dir)
    if script is None:
        on_line("get-llama.sh is missing: run Phosphor's install.sh again.")
        return 2
    env = dict(os.environ, PHOSPHOR_LLAMA_TAG=tag, PHOSPHOR_DATA=str(data_dir or DATA_DIR),
               PHOSPHOR_LLAMA_NOFALLBACK="1")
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
