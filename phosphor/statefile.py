# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The small files Phosphor keeps for itself (what you chose, lists, markers), written and
read so that a power cut, a crash or a full disk can't cost you them (0.21.0).

Writing: the new content goes to a file of its own beside the old one, is forced onto the
disk, and only then takes the old one's place in a single step. Whatever happens, the file
is either the old one or the new one, never half of either or an empty one. (Writing
straight over a file leaves it empty when the power goes at the wrong moment; replacing it
without forcing it to disk first can do the same on XFS, the file system RHEL and Rocky
install on.)

Reading: a file that is missing, empty, cut short, not text, or not what was expected is
treated as missing. Phosphor then starts with its defaults instead of not starting."""
from __future__ import annotations

import contextlib
import errno
import json
import os
import threading
import time
from pathlib import Path

_STALE_S = 3600  # a leftover from a write that was interrupted, older than this, is removed
# Windows won't replace a file that somebody has open at that very moment (another thread of
# Phosphor reading it, an antivirus looking at it): try again for about a second before the
# write counts as failed. Linux replaces a file whoever has it open.
_SWAP_TRIES = 1 if os.name == "posix" else 25


def _fresh(path: Path, private: bool) -> tuple[int, Path]:
    """A new file beside `path` to write into, opened so nobody else can be using it."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    name = f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp = path.with_name(name)
    mode = 0o600 if private else 0o666  # the system's umask still applies
    try:
        return os.open(tmp, flags, mode), tmp
    except FileExistsError:  # left by a write of ours that was interrupted
        tmp.unlink()
        return os.open(tmp, flags, mode), tmp


def _swap(tmp: Path, path: Path) -> None:
    """The finished file takes the old one's place."""
    for attempt in range(_SWAP_TRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt + 1 == _SWAP_TRIES:
                raise
            time.sleep(0.04)


def _sweep(path: Path) -> None:
    """Remove what interrupted writes of this file left behind, once they are old."""
    try:
        for old in path.parent.glob(f".{path.name}.*.tmp"):
            if time.time() - old.stat().st_mtime > _STALE_S:
                old.unlink()
    except OSError:
        pass


def _behind_links(path: Path) -> Path:
    """The file the bytes really go to. A settings file that is a link (kept in a dotfiles
    folder, say) stays a link: the new content is written beside what it points at and
    swapped in there. Swapping it in at the link's own place would turn the link into a
    file and leave the copy it pointed at behind."""
    try:
        if path.is_symlink():
            return Path(os.path.realpath(path))
    except OSError:
        pass
    return path


def _in_place(path: Path, raw: bytes) -> None:
    """The old way, over the file that is there. Only for where beside-and-swap can't be
    done at all (see write): a failure half-way then leaves a damaged file, which readers
    here take for a missing one."""
    with open(path, "r+b") as f:
        f.write(raw)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())


def write(path: Path | str, data: str | bytes, private: bool = False) -> None:
    """Put `data` in `path`, all of it or not at all. `private`: readable by you only
    (pairing keys, tokens). Raises OSError when it can't be written; the old file is then
    still there, untouched.

    Two places can't take a file beside the old one and a swap, and are written over
    instead, as every version before 0.21.0 wrote everything: a file in a folder you may
    not write to, and a file that is a mount of its own (one file handed into a container),
    which nothing can be swapped onto. Never for a full disk or a failing one: there the
    old file staying whole is the point."""
    path = _behind_links(Path(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    try:
        fd, tmp = _fresh(path, private)
    except PermissionError:
        if not path.is_file():
            raise
        _in_place(path, raw)
        return
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if not private:
            with contextlib.suppress(OSError):  # keep the rights the file had
                os.chmod(tmp, path.stat().st_mode & 0o777)
        try:
            _swap(tmp, path)
        except OSError as e:
            if e.errno != errno.EBUSY or not path.is_file():
                raise
            _in_place(path, raw)
            os.unlink(tmp)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    sync_folder(path.parent)
    _sweep(path)


def sync_folder(folder: Path | str) -> None:
    """Make a rename in this folder last through a power cut (Linux; elsewhere nothing)."""
    if os.name != "posix":
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def sync_file(path: Path | str) -> None:
    """Force a finished download onto the disk before it is given its real name: a model
    that only looks complete after a power cut is worse than none."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def write_json(path: Path | str, value, private: bool = False, **how) -> None:
    how.setdefault("indent", 1)
    write(path, json.dumps(value, **how) + "\n", private=private)


def save_json(path: Path | str, value, private: bool = False, **how) -> bool:
    """write_json for a choice that isn't worth stopping for: False when it couldn't be
    kept (a disk that is full or read-only), never an error."""
    try:
        write_json(path, value, private=private, **how)
    except (OSError, TypeError, ValueError):
        return False
    return True


def read_text(path: Path | str, default: str = "") -> str:
    """The file's text; `default` when it is missing, unreadable or not text."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError):  # UnicodeDecodeError is a ValueError
        return default


def read_json(path: Path | str, kind: type = dict):
    """What the file holds, when it holds a `kind` (dict or list); otherwise an empty
    one, as if the file weren't there."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return kind()
    return value if isinstance(value, kind) else kind()


def words(value) -> list[str]:
    """The strings in a list read from a file; [] for anything else (a damaged file can
    hold a number or a word where a list was)."""
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []
