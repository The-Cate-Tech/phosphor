# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Watch the models folders, so a .gguf dropped in registers by itself.

Qt tells us when a folder's contents change (a file appears, goes or is renamed); it does
not say when a big file has finished copying. So a new file is held back until its size
and modification time have stayed the same for two checks in a row, then announced. The
same goes for files that disappear. Sub-folders are watched too, including ones made
after the start (ollama/name/, publisher/repo/...). Hidden folders are left alone.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

MAX_DIRS = 2000  # a folder tree bigger than this is watched only at the top


def _gguf_files(roots: list[Path]) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if name.lower().endswith(".gguf") and not name.startswith("."):
                    full = os.path.join(dirpath, name)
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    out[full] = (st.st_size, st.st_mtime_ns)
    return out


def _dirs(roots: list[Path]) -> list[str]:
    found: list[str] = []
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, _ in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            found.append(dirpath)
            if len(found) >= MAX_DIRS:
                return found
    return found


class FolderWatch(QObject):
    """added(list[str]) when new .gguf files have finished arriving; removed(list[str])
    when files went away."""

    added = Signal(list)
    removed = Signal(list)
    CHECK_MS = 1500

    def __init__(self, folders: Callable[[], list[Path]], parent=None) -> None:
        super().__init__(parent)
        self._folders = folders
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._poke)
        self._timer = QTimer(self, singleShot=True, interval=self.CHECK_MS,
                             timeout=self._check)
        self._known = _gguf_files(self._roots())
        self._pending: dict[str, tuple[int, int]] = {}
        self._rewatch()

    def _roots(self) -> list[Path]:
        return [Path(os.path.expanduser(str(f))) for f in self._folders()]

    def _rewatch(self) -> None:
        have = set(self._watcher.directories())
        want = [d for d in _dirs(self._roots()) if d not in have]
        if want:
            self._watcher.addPaths(want)

    def watched(self) -> list[str]:
        return self._watcher.directories()

    def refresh(self) -> None:
        """The list of folders changed (/folder add): watch the new ones too."""
        self._rewatch()
        self._poke("")

    def _poke(self, _path: str) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def _check(self) -> None:
        now = _gguf_files(self._roots())
        finished, waiting = [], {}
        for path, stamp in now.items():
            if path in self._known:
                continue
            if self._pending.get(path) == stamp:
                finished.append(path)  # unchanged since the last look: it has arrived
            else:
                waiting[path] = stamp
        gone = [p for p in self._known if p not in now]
        for p in finished:
            self._known[p] = now[p]
        for p in gone:
            self._known.pop(p, None)
        self._pending = waiting
        self._rewatch()
        if waiting:  # still copying: look again soon
            self._timer.start()
        if finished:
            self.added.emit(sorted(finished))
        if gone:
            self.removed.emit(sorted(gone))
