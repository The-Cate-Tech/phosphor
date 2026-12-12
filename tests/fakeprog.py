# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A stand-in program the tests can start like a real one, on Linux and on Windows.

Linux: a file starting #!python, made executable. Windows runs no #! files, so there it's
NAME.cmd calling Python, which CreateProcess starts like a program (and stopping its
process group stops the Python under it too)."""

import stat
import sys
from pathlib import Path


def python_program(path: Path, script: Path) -> str:
    """Make `path` run `script` with this Python; returns the path to start it by."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        cmd = path.with_suffix(".cmd")
        cmd.write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        return str(cmd)
    path.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(script)!r}\n"
                    f"runpy.run_path({str(script)!r}, run_name='__main__')\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


LEAKED: list[str] = []  # tests after which a stand-in was still running (Windows report)


def end_leftovers(marker: str, test: str) -> int:
    """Windows: after a test, stand-ins still running whose command line holds `marker`
    (the test's own folder) are noted in LEAKED and ended, so they can't answer the next
    test on the same port. Returns how many there were."""
    if sys.platform != "win32":
        return 0
    try:
        import psutil
    except ImportError:
        return 0
    n = 0
    for p in psutil.process_iter(["cmdline"]):
        cmd = " ".join(p.info.get("cmdline") or [])
        if marker in cmd and ("fake_llama_server" in cmd or "llama-server" in cmd):
            n += 1
            try:
                p.kill()
            except psutil.Error:
                pass
    if n:
        LEAKED.append(f"{test}: {n}")
    return n
