# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What Phosphor did and what went wrong, kept for a bug report (/bug).

Three things are kept, all on this computer and nowhere else:

  * a short journal in memory: Phosphor's own messages, the names of the commands typed,
    and errors. Never what you said to a model or what it answered; and where one of
    Phosphor's messages repeats your words, the report strikes them out (keep_out).
  * crashes.log: errors nothing caught, with where in the code they happened.
  * stalls.log: each time the window stopped responding for a second or more, and the
    exact line of code it was stuck on (StallWatch). Written the moment the freeze is
    noticed, so a freeze that never ends is still on disk for the next start.

/bug puts these in a report, scrubbed (phosphor.privacy), for you to pass on yourself.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback
from collections import deque
from pathlib import Path
from typing import Callable

from .config import DATA_DIR

CRASH_PATH = DATA_DIR / "crashes.log"
STALL_PATH = DATA_DIR / "stalls.log"
MAX_FILE = 256 * 1024

_events: deque = deque(maxlen=400)
_lock = threading.Lock()


def add(kind: str, text: str) -> None:
    """kind: note | error | cmd | job | crash | stall."""
    with _lock:
        _events.append((time.time(), kind, str(text)[:4000]))


def recent(n: int = 200) -> list[tuple[float, str, str]]:
    with _lock:
        return list(_events)[-n:]


def clear() -> None:
    with _lock:
        _events.clear()
        _yours.clear()


# What you typed or said, remembered only to strike it out of a report: Phosphor's own
# messages sometimes repeat your words ("Personality 'a pirate'."), now or a while later.
_yours: deque = deque(maxlen=120)


def keep_out(text: str) -> None:
    """These are your words (a chat line, or what followed a command like /persona): if
    they turn up in the journal, /bug strikes them out."""
    text = (text or "").strip()
    if len(text) >= 4:
        with _lock:
            _yours.append(text)


def strike_out(report: str) -> str:
    """Replace every remembered piece of your own words with [your words]. A long piece
    is matched by its opening, and struck to the end of its line, so one a message cut
    short ("a pirate who kn…") goes too."""
    import re
    with _lock:
        yours = sorted(set(_yours), key=len, reverse=True)
    for text in yours:
        first = text.splitlines()[0]
        if len(first) > 24:
            pattern = re.escape(first[:24]) + r"[^\n]*"
        else:
            pattern = re.escape(first)
        report = re.sub(pattern, "[your words]", report, flags=re.IGNORECASE)
    return report


def append_file(path: Path, text: str) -> None:
    """Add to a log, keeping it small: past MAX_FILE the older half is dropped."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > MAX_FILE:
            data = path.read_bytes()[-MAX_FILE // 2:]
            cut = data.find(b"\n")
            path.write_bytes(data[cut + 1:] if cut >= 0 else data)
        with open(path, "a", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")
    except OSError:
        pass


def tail_file(path: Path, max_bytes: int = 12000) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError:
        return ""
    text = data.decode("utf-8", "replace")
    if size > max_bytes:
        text = text[text.find("\n") + 1:]
    return text.strip()


def stamp(t: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t or time.time()))


# ------------------------------------------------------------------ errors nothing caught

def _record_crash(where: str, exc_type, exc, tb) -> None:
    text = "".join(traceback.format_exception(exc_type, exc, tb)).rstrip()
    add("crash", f"{where}: {text}")
    append_file(CRASH_PATH, f"--- {stamp()}  {where}\n{text}\n")


def install_hooks() -> None:
    """Keep a record of errors nothing caught (they still print as before)."""
    old_sys, old_thread = sys.excepthook, threading.excepthook

    def on_sys(exc_type, exc, tb):
        if not issubclass(exc_type, KeyboardInterrupt):
            _record_crash("in the window's thread", exc_type, exc, tb)
        old_sys(exc_type, exc, tb)

    def on_thread(args):
        if args.exc_type is not SystemExit:
            name = args.thread.name if args.thread is not None else "?"
            _record_crash(f"in a background thread ({name})", args.exc_type, args.exc_value,
                          args.exc_traceback)
        old_thread(args)
    sys.excepthook, threading.excepthook = on_sys, on_thread


# ------------------------------------------------------------------ the window stopped responding

def _short(path: str) -> str:
    """phosphor/ui/window.py, not the whole path (and no home folder in it)."""
    for mark in ("/phosphor/", "/site-packages/", "/lib/python"):
        i = path.rfind(mark)
        if i >= 0:
            return path[i + 1:] if mark == "/phosphor/" else "…" + path[i:]
    return os.path.basename(path)


def stack_of(ident: int, limit: int = 14) -> list[str]:
    """Where a thread is right now: 'phosphor/ui/enginedlg.py:108 refresh', innermost
    last."""
    frame = sys._current_frames().get(ident)
    if frame is None:
        return []
    out = [f"{_short(fs.filename)}:{fs.lineno} {fs.name}"
           for fs in traceback.extract_stack(frame)]
    return out[-limit:]


class StallWatch:
    """Notices when a thread (the window's) stops for `threshold` seconds, and records
    what it was doing. The watched thread calls beat() several times a second (a QTimer);
    a second thread checks the time since the last beat."""

    def __init__(self, threshold: float = 1.0, interval: float = 0.25,
                 path: Path | None = None, ident: int | None = None,
                 on_stall: Callable[[dict], None] | None = None) -> None:
        self.threshold = threshold
        self.interval = interval
        self.path = path or STALL_PATH
        self.ident = ident if ident is not None else threading.get_ident()
        self.on_stall = on_stall
        self.records: deque = deque(maxlen=30)
        self._beat = time.monotonic()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def beat(self) -> None:
        self._beat = time.monotonic()

    def start(self) -> "StallWatch":
        self._beat = time.monotonic()
        self._thread = threading.Thread(target=self._loop, name="stall-watch", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        open_rec: dict | None = None
        while not self._stop.wait(self.interval):
            gap = time.monotonic() - self._beat
            if open_rec is None:
                if gap >= self.threshold:
                    open_rec = {"when": time.time(), "stack": stack_of(self.ident),
                                "later": [], "seconds": gap}
                    append_file(self.path, f"--- {stamp(open_rec['when'])}  the window "
                                f"stopped responding; it was here (innermost last):\n  "
                                + "\n  ".join(open_rec["stack"] or ["(unknown)"]))
                continue
            if gap >= self.threshold:  # still stuck: look again every few seconds
                open_rec["seconds"] = gap
                if gap >= 5 * (len(open_rec["later"]) + 1):
                    now = stack_of(self.ident)
                    open_rec["later"].append(now)
                    if now and now[-1] != (open_rec["stack"] or [""])[-1]:
                        append_file(self.path, f"    after {gap:.0f} s it was at: {now[-1]}")
                    else:
                        append_file(self.path, f"    still there after {gap:.0f} s")
                continue
            rec, open_rec = open_rec, None  # it answers again
            self.records.append(rec)
            append_file(self.path, f"    responding again after {rec['seconds']:.1f} s")
            add("stall", f"stopped responding for {rec['seconds']:.1f} s at "
                + (rec["stack"][-1] if rec["stack"] else "?"))
            if self.on_stall is not None:
                try:
                    self.on_stall(rec)
                except Exception:
                    pass


def describe_stall(rec: dict) -> str:
    lines = [f"{stamp(rec['when'])}  stopped responding for {rec['seconds']:.1f} s; it was "
             "here (innermost last):"]
    lines += ["  " + s for s in (rec["stack"] or ["(unknown)"])]
    return "\n".join(lines)
