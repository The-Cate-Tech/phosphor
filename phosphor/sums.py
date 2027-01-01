# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Checksums for your models: a SHA256SUMS file in each models folder, and a check that
nothing changed since.

  /manifest, phosphor --manifest     write SHA256SUMS: one line per .gguf, the format
                                     `sha256sum -c SHA256SUMS` reads, so it can be checked
                                     without Phosphor too
  /verify, phosphor --verify         read every file again and compare
  /verify online, --verify --online  also ask Hugging Face for the checksum of the files
                                     whose source is known (downloaded by Phosphor, or a
                                     catalog/starter file name); nothing else is sent

Downloads through Phosphor are checked against Hugging Face's checksum as they arrive and
written to SHA256SUMS straight away. A file the folder watcher sees arrive is not hashed by
itself (a 20 GB file takes a while): /manifest does that when you ask.

Hashes already worked out are remembered by path, size and modification time
(hashes.json), so /manifest only reads files that are new or changed. /verify always
reads everything: that is its point.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import statefile
from .config import DATA_DIR

SUMS = "SHA256SUMS"
CHUNK = 4 << 20
_lock = threading.Lock()


class Stopped(Exception):
    pass


def _cache_path() -> Path:
    return DATA_DIR / "hashes.json"


def _sources_path() -> Path:
    return DATA_DIR / "model-sources.json"


def _load(path: Path) -> dict:
    try:
        j = json.loads(path.read_text())
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: dict) -> None:
    statefile.save_json(path, data, sort_keys=True)


# ------------------------------------------------------------------ hashing

def hash_file(path: Path, progress: Callable[[int, int], None] | None = None,
              cancel=None) -> str:
    h = hashlib.sha256()
    total = path.stat().st_size
    done, last = 0, 0.0
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise Stopped()
            block = f.read(CHUNK)
            if not block:
                break
            h.update(block)
            done += len(block)
            now = time.monotonic()
            if progress and (now - last > 0.5 or done == total):
                last = now
                progress(done, total)
    return h.hexdigest()


def _key(path: Path) -> str:
    st = path.stat()
    return f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}"


def cached_hash(path: Path, progress=None, cancel=None) -> str:
    cache = _load(_cache_path())
    key = _key(path)
    if key in cache:
        return cache[key]
    sha = hash_file(path, progress, cancel)
    remember_hash(path, sha)
    return sha


def remember_hash(path: Path, sha: str) -> None:
    with _lock:
        cache = _load(_cache_path())
        resolved = str(path.resolve())
        cache = {k: v for k, v in cache.items() if not k.startswith(resolved + "|")}
        cache[_key(path)] = sha
        _save(_cache_path(), cache)


# ------------------------------------------------------------------ SHA256SUMS

def read_sums(folder: Path) -> dict[str, str]:
    """{relative path: sha256} from the folder's SHA256SUMS (sha256sum format)."""
    out: dict[str, str] = {}
    try:
        lines = (folder / SUMS).read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "  " not in line:
            continue
        sha, name = line.split("  ", 1)
        name = name.lstrip("*")
        if len(sha) == 64:
            out[name] = sha.lower()
    return out


def write_sums(folder: Path, sums: dict[str, str]) -> Path:
    path = folder / SUMS
    text = ("# SHA-256 of every model in this folder, written by Phosphor (Cate-Tech).\n"
            "# Check them without Phosphor: cd into this folder, then sha256sum -c SHA256SUMS\n"
            + "".join(f"{sha}  {name}\n" for name, sha in sorted(sums.items())))
    statefile.write(path, text)
    return path


def ggufs(folder: Path) -> list[Path]:
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in sorted(files):
            if f.lower().endswith(".gguf") and not f.startswith("."):
                out.append(Path(root) / f)
    return out


def record(path: Path, sha: str, source: dict | None = None) -> None:
    """Add one file (just downloaded or checked) to its folder's SHA256SUMS."""
    folder = path.parent
    with _lock:
        sums = read_sums(folder)
        sums[path.name] = sha
        try:
            write_sums(folder, sums)
        except OSError:
            pass
    remember_hash(path, sha)
    if source:
        with _lock:
            known = _load(_sources_path())
            known[sha] = {**source, "file": source.get("file", path.name),
                          "checked": time.strftime("%Y-%m-%d")}
            _save(_sources_path(), known)


def source_of(sha: str) -> dict | None:
    return _load(_sources_path()).get(sha)


@dataclass
class Result:
    path: Path
    status: str  # ok | changed | new | missing | mismatch | upstream_ok | stopped
    sha: str = ""
    expected: str = ""
    note: str = ""

    @property
    def name(self) -> str:
        return self.path.name


def manifest(folder: Path, progress: Callable[[str, int, int], None] | None = None,
             cancel=None) -> tuple[Path, int, int]:
    """Write SHA256SUMS for every .gguf in `folder`. Returns (file, files, files hashed)."""
    files = ggufs(folder)
    cache = _load(_cache_path())
    sums: dict[str, str] = {}
    hashed = 0
    for f in files:
        rel = f.relative_to(folder).as_posix()  # sha256sum's own separator, on Windows too
        key = _key(f)
        if key in cache:
            sums[rel] = cache[key]
            continue
        sums[rel] = hash_file(f, (lambda d, t, n=rel: progress(n, d, t)) if progress else None,
                              cancel)
        remember_hash(f, sums[rel])
        hashed += 1
    return write_sums(folder, sums), len(files), hashed


def verify(folder: Path, progress: Callable[[str, int, int], None] | None = None,
           cancel=None, online: bool = False) -> list[Result]:
    """Read every .gguf again and compare with SHA256SUMS (and Hugging Face, online)."""
    listed = read_sums(folder)
    results: list[Result] = []
    seen = set()
    for f in ggufs(folder):
        rel = f.relative_to(folder).as_posix()  # sha256sum's own separator, on Windows too
        seen.add(rel)
        try:
            sha = hash_file(f, (lambda d, t, n=rel: progress(n, d, t)) if progress else None,
                            cancel)
        except Stopped:
            results.append(Result(f, "stopped"))
            break
        remember_hash(f, sha)
        want = listed.get(rel, "")
        if not want:
            r = Result(f, "new", sha, note="not in SHA256SUMS yet (/manifest adds it)")
        elif want == sha:
            r = Result(f, "ok", sha, want)
        else:
            r = Result(f, "changed", sha, want,
                       note="differs from SHA256SUMS: the file changed or is damaged")
        if online and r.status in ("ok", "new"):
            src = upstream_for(f, sha)
            if src:
                try:
                    remote = remote_sha256(src["repo"], src["file"])
                except OSError as exc:
                    r.note = f"couldn't ask Hugging Face ({exc})"
                else:
                    if remote is None:
                        r.note = "Hugging Face gave no checksum for it"
                    elif remote == sha:
                        r.status, r.note = "upstream_ok", f"matches {src['repo']}"
                    else:
                        r.status, r.expected = "mismatch", remote
                        r.note = f"differs from {src['repo']}/{src['file']} on Hugging Face"
        results.append(r)
    for rel in listed:
        if rel not in seen and not (cancel is not None and cancel.is_set()):
            results.append(Result(folder / rel, "missing", expected=listed[rel],
                                  note="in SHA256SUMS but not in the folder"))
    return results


def upstream_for(path: Path, sha: str) -> dict | None:
    """Where a file came from, when Phosphor knows: a download it made, or the exact name
    of a catalog or starter file."""
    known = source_of(sha)
    if known and known.get("repo"):
        return known
    from . import catalog, getmodel
    for e in list(catalog.ENTRIES) + list(getmodel.STARTERS):
        if e.filename == path.name:
            return {"repo": e.repo, "file": e.filename}
    return None


# ------------------------------------------------------------------ Hugging Face

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cant_say(code: int) -> str | None:
    """An HTTP answer that means "ask again later", as words for the person, or None for
    any other answer. "Too many requests", a timeout and every error of the server's own
    say nothing about whether a checksum exists. Up to 0.20.0 they were read as "Hugging
    Face publishes none": a model fetched while Hugging Face was refusing requests was
    then used unchecked and said to have no checksum (found when Hugging Face answered
    429 to this project's own tests)."""
    if code == 429:
        return ("Hugging Face answered HTTP 429: too many requests from this address right "
                "now. Wait a few minutes")
    if code in (408, 425) or code >= 500:
        return f"Hugging Face answered HTTP {code}: the fault is at its end. Try again later"
    return None


def remote_sha256(repo: str, filename: str, timeout: float = 20.0) -> str | None:
    """Hugging Face's SHA-256 for a file: the X-Linked-Etag of its download link (the LFS
    object id), else the API's paths-info. None when it publishes none. Raises OSError
    when Hugging Face can't be reached or can't say right now (cant_say)."""
    from .getmodel import HF, USER_AGENT
    url = f"{HF}/{repo}/resolve/main/{urllib.parse.quote(filename)}"
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(_NoRedirect)
    headers = None
    try:
        with opener.open(req, timeout=timeout) as resp:
            headers = resp.headers
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            headers = exc.headers
        elif exc.code in (401, 403, 404):
            raise OSError(f"Hugging Face answered HTTP {exc.code} for {repo}/{filename}") from exc
        elif cant_say(exc.code):
            raise OSError(cant_say(exc.code)) from exc
    except urllib.error.URLError as exc:
        raise OSError(f"could not reach Hugging Face: {exc.reason}") from exc
    tag = (headers.get("X-Linked-Etag") or "") if headers is not None else ""
    tag = tag.strip().strip('"').removeprefix("W/").strip('"').lower()
    if len(tag) == 64 and all(c in "0123456789abcdef" for c in tag):
        return tag
    api = f"{HF}/api/models/{repo}/paths-info/main"
    body = json.dumps({"paths": [filename]}).encode()
    req = urllib.request.Request(api, data=body, headers={
        "User-Agent": USER_AGENT, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            info = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if cant_say(exc.code):
            raise OSError(cant_say(exc.code)) from exc
        return None
    except (urllib.error.URLError, ValueError) as exc:
        raise OSError(f"could not reach Hugging Face: {exc}") from exc
    for item in info if isinstance(info, list) else []:
        oid = ((item or {}).get("lfs") or {}).get("oid", "")
        if len(oid) == 64:
            return oid.lower()
    return None


def git_oid(path: Path) -> str:
    """The git blob id of a file (sha1 of "blob <size>\\0" and its bytes): what Hugging
    Face publishes for a small file it keeps in git rather than in LFS."""
    h = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def remote_git_oid(repo: str, filename: str, timeout: float = 20.0) -> str | None:
    """"git:<sha1>" for a small file Hugging Face keeps in git (no LFS, so no SHA-256),
    from the API's paths-info. None when there is none. Raises OSError when Hugging Face
    can't be reached or can't say right now (cant_say)."""
    from .getmodel import HF, USER_AGENT
    api = f"{HF}/api/models/{repo}/paths-info/main"
    body = json.dumps({"paths": [filename]}).encode()
    req = urllib.request.Request(api, data=body, headers={
        "User-Agent": USER_AGENT, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            info = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if cant_say(exc.code):
            raise OSError(cant_say(exc.code)) from exc
        return None
    except (urllib.error.URLError, ValueError) as exc:
        raise OSError(f"could not reach Hugging Face: {exc}") from exc
    for item in info if isinstance(info, list) else []:
        item = item or {}
        oid = str(item.get("oid", "")).lower()
        if not item.get("lfs") and len(oid) == 40 and all(c in "0123456789abcdef"
                                                          for c in oid):
            return "git:" + oid
    return None
