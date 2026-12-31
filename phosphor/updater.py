# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Updating the AppImage from GitHub (0.18.13).

Nothing here runs unless you ask: the version label in the status bar, or /update. A check
is one request to github.com, asking where /releases/latest points; no sign-in, no token,
and nothing about you or your computer is sent (the User-Agent names Phosphor only).

An update downloads the new AppImage beside the one you run, checks it, then swaps the two
and keeps the old one as NAME.old, so a bad release is one rename away from undone.

The check is a signature, not just a checksum. SHA256SUMS comes from the same GitHub
release as the AppImage, so it catches a broken download but not a stolen GitHub account:
whoever could upload a bad AppImage could upload a matching checksum. So each release is
also signed on the maintainer's own computer, with a key that never goes to GitHub
(scripts/sign-release.sh), and Phosphor checks that signature against the public key it
ships with (phosphor/release.pub). The signature is minisign's format: anyone can check a
download by hand with `minisign -Vm Phosphor-x86_64.AppImage -P <the key>`.

A Phosphor that carries a key refuses an unsigned or wrongly signed release. One built
before the key existed (no release.pub) can only check the checksum, and says so.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import statefile
from . import USER_AGENT, __version__

REPO = "The-Cate-Tech/phosphor"
ASSET = "Phosphor-x86_64.AppImage"
KEY_FILE = Path(__file__).with_name("release.pub")
RELEASES = f"https://github.com/{REPO}/releases"


class UpdateError(Exception):
    """Something a person should read: why the update stopped. Nothing was changed."""


# ---------------------------------------------------------------- versions
def version_tuple(v: str) -> tuple[int, ...]:
    """'v0.18.13' -> (0, 18, 13). Anything else after the numbers is ignored."""
    m = re.match(r"^v?(\d+(?:\.\d+)*)", v.strip())
    if not m:
        raise ValueError(f"not a version: {v!r}")
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest: str, current: str = __version__) -> bool:
    return version_tuple(latest) > version_tuple(current)


def _open(url: str, timeout: float, method: str = "GET"):
    import urllib.request
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def latest_version(timeout: float = 15.0) -> str:
    """The newest release's version ('0.18.13'), from where github.com sends a browser
    asking for /releases/latest. Raises UpdateError when it can't be told."""
    try:
        with _open(f"{RELEASES}/latest", timeout, "HEAD") as r:
            final = r.geturl()
    except OSError as exc:
        raise UpdateError(f"couldn't reach github.com: {_reason(exc)}") from exc
    tag = final.rstrip("/").rsplit("/", 1)[-1]
    if not re.match(r"^v\d+(\.\d+)+$", tag):
        raise UpdateError(f"GitHub answered something unexpected: {final}")
    return tag[1:]


def _reason(exc: BaseException) -> str:
    return str(getattr(exc, "reason", None) or exc)


# ---------------------------------------------------------------- what is running
def running_appimage() -> Path | None:
    """The AppImage file this Phosphor runs from, or None when it runs from an install
    (install.sh, a git copy). The AppImage runtime sets $APPIMAGE to the file's real path."""
    p = os.environ.get("APPIMAGE")
    if not p:
        return None
    path = Path(p)
    return path if path.is_file() else None


@dataclass
class Check:
    current: str
    latest: str
    appimage: Path | None  # None: an install from source, which git updates

    @property
    def newer(self) -> bool:
        return is_newer(self.latest, self.current)


def check(timeout: float = 15.0) -> Check:
    return Check(__version__, latest_version(timeout), running_appimage())


SOURCE_STEPS = ("cd ~/Documents/phosphor-repo && git pull --ff-only origin main "
                "&& ./install.sh")


def source_hint(repo: Path | None = None) -> str:
    """How to update a copy installed from the repository (the AppImage updates itself)."""
    here = repo or Path(__file__).resolve().parent.parent
    if (here / ".git").exists() and (here / "install.sh").exists():
        return f"cd {_short(here)} && git pull --ff-only origin main && ./install.sh"
    return "in your copy of the repository: git pull --ff-only origin main && ./install.sh"


def _short(p: Path) -> str:
    home = str(Path.home())
    s = str(p)
    return "~" + s[len(home):] if s == home or s.startswith(home + os.sep) else s


# ---------------------------------------------------------------- minisign signatures
@dataclass
class PublicKey:
    key_id: bytes  # 8 bytes
    key: bytes  # 32 bytes, Ed25519


def load_key(path: Path | None = None) -> PublicKey | None:
    """The release key this Phosphor ships with, or None when it has none yet."""
    try:
        text = (path or KEY_FILE).read_text()
    except OSError:
        return None
    return parse_public_key(text) if text.strip() else None


def parse_public_key(text: str) -> PublicKey:
    """minisign's public key: an optional 'untrusted comment:' line, then base64 of
    'Ed' + 8-byte key id + 32-byte key."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if lines and lines[0].startswith("untrusted comment:"):
        lines = lines[1:]
    try:
        raw = base64.b64decode(lines[0], validate=True)
    except (IndexError, ValueError) as exc:
        raise UpdateError("the release key isn't a minisign public key") from exc
    if len(raw) != 42 or raw[:2] != b"Ed":
        raise UpdateError("the release key isn't a minisign Ed25519 public key")
    return PublicKey(raw[2:10], raw[10:])


def file_hash(path: Path) -> bytes:
    """BLAKE2b-512 of the file: what a minisign 'ED' (prehashed) signature signs."""
    h = hashlib.blake2b(digest_size=64)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.digest()


def verify_signature(path: Path, sig_text: str, key: PublicKey) -> str:
    """Check a minisign signature of the file at path. Returns its trusted comment (which
    the signer wrote and the signature covers). Raises UpdateError when anything is off."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    lines = sig_text.replace("\r\n", "\n").split("\n")
    if len(lines) < 4 or not lines[0].startswith("untrusted comment:") \
            or not lines[2].startswith("trusted comment: "):
        raise UpdateError("the signature file isn't in minisign's format")
    try:
        sig = base64.b64decode(lines[1].strip(), validate=True)
        global_sig = base64.b64decode(lines[3].strip(), validate=True)
    except ValueError as exc:
        raise UpdateError("the signature file is damaged") from exc
    if len(sig) != 74 or len(global_sig) != 64:
        raise UpdateError("the signature file is damaged")
    if sig[:2] != b"ED":
        # 'Ed' signs the file itself, unhashed: legacy, and never what this project makes
        raise UpdateError("the signature isn't the kind Phosphor's releases are signed with")
    if sig[2:10] != key.key_id:
        raise UpdateError("the release was signed with a different key than this "
                          "Phosphor trusts")
    trusted = lines[2][len("trusted comment: "):]
    pk = Ed25519PublicKey.from_public_bytes(key.key)
    try:
        pk.verify(sig[10:], file_hash(path))
        pk.verify(global_sig, sig[10:] + trusted.encode())
    except InvalidSignature as exc:
        raise UpdateError("the signature doesn't match the download: it was changed "
                          "after it was signed, or signed by someone else") from exc
    return trusted


def trusted_fields(trusted: str) -> dict[str, str]:
    """'timestamp:1765500000\tfile:X\tversion:0.18.13' -> a dict."""
    out = {}
    for part in trusted.split("\t"):
        k, sep, v = part.partition(":")
        if sep:
            out[k.strip()] = v.strip()
    return out


def check_sha256(path: Path, sums: str, name: str = ASSET) -> None:
    want = None
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            want = parts[0].lower()
    if not want:
        raise UpdateError(f"SHA256SUMS doesn't list {name}")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != want:
        raise UpdateError("the download doesn't match its checksum (a broken download): "
                          "nothing was changed; try again")


# ---------------------------------------------------------------- downloading
Progress = Callable[[int, int], None]  # bytes done, bytes in all (0 when unknown)


def _fetch_text(url: str, timeout: float, missing: str) -> str:
    import urllib.error
    try:
        with _open(url, timeout) as r:
            return r.read(1 << 16).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError(missing) from exc
        raise UpdateError(f"GitHub refused the download ({exc.code})") from exc
    except OSError as exc:
        raise UpdateError(f"couldn't reach github.com: {_reason(exc)}") from exc


def _download(url: str, dest: Path, progress: Progress | None, cancelled: Callable[[], bool],
              timeout: float) -> None:
    try:
        with _open(url, timeout) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancelled():
                    raise UpdateError("update cancelled: nothing was changed")
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
            if total and done != total:
                raise UpdateError("the download stopped early: nothing was changed; "
                                  "try again")
    except UpdateError:
        raise
    except OSError as exc:
        raise UpdateError(f"the download failed: {_reason(exc)}: nothing was changed")


def apply(version: str, target: Path, *, progress: Progress | None = None,
          cancelled: Callable[[], bool] = lambda: False, key: PublicKey | None = None,
          use_key: bool = True, timeout: float = 30.0) -> str:
    """Download release `version`, check it, and put it where `target` (the running
    AppImage) is, keeping the old file as TARGET.old. Returns a line on how it was checked.
    Raises UpdateError, leaving target untouched, when anything fails."""
    from . import howinstalled
    if howinstalled.kind() == howinstalled.RPM:
        # nothing here may replace files a package owns: the window never asks for this
        # in a package, and if anything else ever does, it is refused here too
        raise UpdateError("this Phosphor was installed as a package: it updates through "
                          "your software app or dnf, never by downloading itself")
    if use_key and key is None:
        key = load_key()
    base = f"{RELEASES}/download/v{version}"
    if not os.access(target.parent, os.W_OK):
        raise UpdateError(f"Phosphor can't write to {_short(target.parent)}: move the "
                          "AppImage to a folder of yours (such as ~/Applications) and "
                          "update from there")
    sig_text = None
    if key is not None:
        # fetched first: a release that isn't signed yet is refused before 300 MB come down
        sig_text = _fetch_text(f"{base}/{ASSET}.minisig", timeout,
                               f"version {version} isn't signed yet (it is signed a few "
                               "minutes after it's built): try again later")
    sums = _fetch_text(f"{base}/SHA256SUMS", timeout,
                       f"version {version} has no SHA256SUMS: nothing was changed")
    new = target.with_name(target.name + ".new")
    try:
        _download(f"{base}/{ASSET}", new, progress, cancelled, timeout)
        check_sha256(new, sums)
        how = "checksum matched"
        if key is not None:
            fields = trusted_fields(verify_signature(new, sig_text, key))
            if fields.get("version") != version or fields.get("file") != ASSET:
                # a real signature, but for another release: refuse being handed an old one
                raise UpdateError(f"the signature is for {fields.get('file', '?')} "
                                  f"{fields.get('version', '?')}, not {ASSET} {version}")
            how = "signature and checksum matched"
        else:
            how += "; this Phosphor has no release key, so no signature was checked"
        new.chmod(0o755)
        statefile.sync_file(new)  # on the disk before it takes the running file's place
        old = target.with_name(target.name + ".old")
        try:
            # the old file gets its second name first, so the swap is one step and there
            # is no moment (a power cut, a crash) with nothing at the AppImage's place
            old.unlink(missing_ok=True)
            os.link(target, old)
            linked = True
        except OSError:  # a file system without links (a USB stick): the two-step way
            linked = False
        if linked:
            os.replace(new, target)
        else:
            os.replace(target, old)
            try:
                os.replace(new, target)
            except OSError:
                os.replace(old, target)
                raise
        statefile.sync_folder(target.parent)
    except BaseException:
        new.unlink(missing_ok=True)
        raise
    return how


RESTART_INTO: Path | None = None  # set by the window; __main__ restarts into it on exit


def restart(target: Path) -> None:
    """Start the new AppImage in this process's place."""
    os.execv(str(target), [str(target), *sys.argv[1:]])
