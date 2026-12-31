# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Bring models from LM Studio and Ollama (which Alpaca runs inside it) into your
Phosphor models folder, so Phosphor's own engine runs them and no other app is needed.

LM Studio keeps plain .gguf files (publisher/repo/file.gguf); they keep that layout.
Ollama keeps each model as a "blob" named by its checksum plus a small manifest that
says which blob is the model. The model blob *is* a .gguf file, so it only needs a
proper name: ollama/<model>-<tag>/<model>-<tag>.gguf. A vision model's projector
comes along as mmproj-<model>-<tag>.gguf.

Three ways to bring them over:

  move  the files leave the other app (it no longer has them); instant on the same drive
  link  a hard link: the same file appears in both places, using no extra space, and
        both apps keep working (same drive only)
  copy  a full second copy

Every import is written to a log first, so `phosphor --import-undo` (or /import undo)
puts the last one back exactly as it was. Nothing is ever overwritten.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import statefile
from .config import DATA_DIR

LOG_PATH = DATA_DIR / "imports.jsonl"
MODES = ("move", "link", "copy")
SOURCES = ("lmstudio", "ollama")
MODEL_TYPE = "application/vnd.ollama.image.model"
PROJECTOR_TYPE = "application/vnd.ollama.image.projector"
_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)


@dataclass
class Found:
    """One model somewhere else, and where it would go in your folder."""
    source: str  # lmstudio | ollama
    name: str  # what it is called in that app
    files: list[Path]  # the model (all shards) and any vision projector
    dest: list[str]  # one relative destination per file, inside your models folder
    size: int = 0
    manifests: list[Path] = field(default_factory=list)  # Ollama: the tags that point here
    note: str = ""  # why it can't be imported, when it can't

    @property
    def ok(self) -> bool:
        return not self.note

    @property
    def label(self) -> str:
        return f"{self.name}  ({self.size / 1e9:.1f} GB, {SOURCE_LABEL[self.source]})"


SOURCE_LABEL = {"lmstudio": "LM Studio", "ollama": "Ollama/Alpaca"}


# ------------------------------------------------------------------ finding them

def lmstudio_roots(home: Path | None = None) -> list[Path]:
    from .models import lmstudio_roots as roots
    return roots(home)


def ollama_roots(home: Path | None = None) -> list[Path]:
    """Where Ollama keeps models: $OLLAMA_MODELS, your own install, Alpaca's Flatpak
    (which runs its own Ollama), and the system service's folder."""
    home = home or Path.home()
    cands = []
    env = os.environ.get("OLLAMA_MODELS")
    if env:
        cands.append(Path(os.path.expanduser(env)))
    cands += [home / ".ollama" / "models",
              home / ".var" / "app" / "com.jeffser.Alpaca" / "data" / ".ollama" / "models",
              home / ".local" / "share" / "ollama" / "models",
              Path("/usr/share/ollama/.ollama/models"),
              Path("/var/lib/ollama/.ollama/models"),
              Path("/var/lib/ollama/models")]
    out, seen = [], set()
    for c in cands:
        try:
            ok = (c / "manifests").is_dir() and (c / "blobs").is_dir()
        except OSError:  # a folder we may not read (the system service's)
            ok = False
        if ok and c.resolve() not in seen:
            seen.add(c.resolve())
            out.append(c)
    return out


def _is_gguf(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"GGUF"
    except OSError:
        return False


def find_lmstudio(roots: list[Path] | None = None) -> list[Found]:
    roots = lmstudio_roots() if roots is None else roots
    out: list[Found] = []
    seen: set[Path] = set()
    for root in roots:
        for gguf in sorted(root.rglob("*.gguf")):
            if gguf in seen or "mmproj" in gguf.name.lower():
                continue
            shard = _SHARD.search(gguf.name)
            if shard and shard.group(1) != "00001":
                continue
            files = [gguf]
            if shard:
                base = _SHARD.sub("", gguf.name)
                files = sorted(gguf.parent.glob(base + "-*-of-*.gguf"))
            # a vision projector in the same folder belongs to the model
            files += sorted(p for p in gguf.parent.glob("*.gguf") if "mmproj" in p.name.lower())
            seen.update(files)
            rel = gguf.relative_to(root)
            parts = rel.parts
            name = "/".join(parts[-3:-1] + (_SHARD.sub(".gguf", gguf.name),)) \
                if len(parts) >= 3 else _SHARD.sub(".gguf", gguf.name)
            dest = [p.relative_to(root).as_posix() for p in files]
            out.append(Found("lmstudio", re.sub(r"\.gguf$", "", name, flags=re.I), files, dest,
                             size=sum(_size(p) for p in files)))
    return out


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._+-]+", "-", text).strip("-.") or "model"


def ollama_name(manifest: Path, root: Path) -> tuple[str, str]:
    """(file name, display name). manifests/registry.ollama.ai/library/qwen3/8b gives
    ('qwen3-8b', 'qwen3:8b'); manifests/hf.co/user/Repo-GGUF/Q4_K_M gives
    ('Repo-GGUF-Q4_K_M', 'Repo-GGUF:Q4_K_M')."""
    parts = manifest.relative_to(root / "manifests").parts
    tag = parts[-1]
    model = parts[-2] if len(parts) >= 2 else "model"
    space = parts[-3] if len(parts) >= 3 else ""
    host = parts[0] if len(parts) >= 4 else ""
    plain = (host == "registry.ollama.ai" and space == "library") or not space \
        or host.startswith(("hf.co", "huggingface.co"))
    name = model if plain else f"{space}/{model}"
    return _safe(f"{name}-{tag}"), f"{name}:{tag}"


def find_ollama(roots: list[Path] | None = None) -> list[Found]:
    roots = ollama_roots() if roots is None else roots
    out: list[Found] = []
    for root in roots:
        by_blob: dict[str, Found] = {}
        for mf in sorted((root / "manifests").rglob("*")):
            if not mf.is_file():
                continue
            try:
                data = json.loads(mf.read_text())
            except (OSError, ValueError):
                continue
            layers = data.get("layers") or []
            model = next((l for l in layers if l.get("mediaType") == MODEL_TYPE), None)
            if not model or not str(model.get("digest", "")).startswith("sha256:"):
                continue
            digest = model["digest"]
            if digest in by_blob:  # another tag of the same model (latest and 8b...)
                by_blob[digest].manifests.append(mf)
                continue
            name, display = ollama_name(mf, root)
            blob = root / "blobs" / digest.replace(":", "-")
            files, dest = [blob], [f"ollama/{name}/{name}.gguf"]
            proj = next((l for l in layers if l.get("mediaType") == PROJECTOR_TYPE), None)
            if proj and str(proj.get("digest", "")).startswith("sha256:"):
                pb = root / "blobs" / proj["digest"].replace(":", "-")
                if pb.exists():
                    files.append(pb)
                    dest.append(f"ollama/{name}/mmproj-{name}.gguf")
            note = ""
            if not blob.exists():
                note = "the model file is missing (a download that never finished?)"
            elif not _is_gguf(blob):
                note = "not a .gguf file (a format only Ollama itself runs)"
            f = Found("ollama", display, files, dest, size=sum(_size(p) for p in files),
                      manifests=[mf], note=note)
            by_blob[digest] = f
        out += list(by_blob.values())
    return out


def find(source: str = "all") -> list[Found]:
    found: list[Found] = []
    if source in ("all", "lmstudio"):
        found += find_lmstudio()
    if source in ("all", "ollama", "alpaca"):
        found += find_ollama()
    return found


# ------------------------------------------------------------------ the plan

@dataclass
class Step:
    src: Path
    dst: Path
    kind: str  # model | manifest
    skip: str = ""  # why this file is left alone


@dataclass
class Plan:
    mode: str
    folder: Path
    items: list[tuple[Found, list[Step]]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def bytes_moving(self) -> int:
        return sum(_size(s.src) for _, steps in self.items for s in steps
                   if s.kind == "model" and not s.skip)

    @property
    def count(self) -> int:
        return sum(1 for f, steps in self.items
                   if f.ok and any(s.kind == "model" and not s.skip for s in steps))


def same_drive(a: Path, b: Path) -> bool:
    def dev(p: Path) -> int | None:
        while not p.exists():
            if p.parent == p:
                return None
            p = p.parent
        return p.stat().st_dev
    da, db = dev(a), dev(b)
    return da is not None and da == db


def plan(found: list[Found], folder: Path, mode: str = "move") -> Plan:
    """What would happen, file by file, without touching anything."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    folder = Path(os.path.expanduser(str(folder)))
    pl = Plan(mode, folder)
    backup = folder / ".imported-manifests"
    coming: set[Path] = set()  # destinations an earlier model in this plan already brings
    for f in found:
        steps: list[Step] = []
        for src, rel in zip(f.files, f.dest):
            dst = folder / rel
            skip = f.note
            if not skip and dst in coming:
                # e.g. two quantizations of one repo share a single mmproj (vision) file
                skip = "shared: it comes along with another model above"
            elif not skip:
                coming.add(dst)
            if not skip and dst.exists():
                skip = ("already in your folder" if _size(dst) == _size(src)
                        else f"a different file already has the name {dst.name}")
            if not skip and mode == "link" and not same_drive(src, folder):
                skip = "on another drive (a hard link needs the same drive): use move or copy"
            steps.append(Step(src, dst, "model", skip))
        if f.source == "ollama" and mode == "move" and f.ok:
            # moved: the tags would point at nothing, so they go into a backup folder too
            # (that keeps Alpaca from listing a model that is gone, and undo restores them)
            for mf in f.manifests:
                steps.append(Step(mf, backup / _manifest_rel(mf), "manifest"))
        pl.items.append((f, steps))
    need = pl.bytes_moving
    cross = any(not same_drive(s.src, folder) for _, st in pl.items for s in st
                if s.kind == "model" and not s.skip)
    if mode == "copy" or (mode == "move" and cross):
        free = _free_bytes(folder)
        if free is not None and need > free:
            pl.problems.append(f"needs {need / 1e9:.1f} GB free in {folder}, "
                               f"there are {free / 1e9:.1f} GB")
    return pl


def _manifest_rel(mf: Path) -> Path:
    parts = mf.parts
    i = len(parts) - 1 - parts[::-1].index("manifests")
    return Path(*parts[i + 1:])


def _free_bytes(folder: Path) -> int | None:
    p = folder
    while not p.exists():
        if p.parent == p:
            return None
        p = p.parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def describe(pl: Plan) -> list[str]:
    """The plan as lines for a terminal."""
    verb = {"move": "move", "link": "hard-link", "copy": "copy"}[pl.mode]
    lines = []
    for f, steps in pl.items:
        models = [s for s in steps if s.kind == "model"]
        doing = [s for s in models if not s.skip]
        if not doing:
            why = models[0].skip if models else f.note
            lines.append(f"  skip  {f.label}: {why}")
            continue
        lines.append(f"  {verb:<5} {f.label}")
        for s in doing:
            lines.append(f"          -> {s.dst}")
    lines.append(f"{pl.count} model(s), {pl.bytes_moving / 1e9:.1f} GB to {verb} into "
                 f"{pl.folder}")
    lines += [f"  problem: {p}" for p in pl.problems]
    return lines


# ------------------------------------------------------------------ doing it

def run(pl: Plan, progress: Callable[[str], None] | None = None,
        log_path: Path | None = None) -> dict:
    """Carry out a plan. Each file is logged before it is touched, so undo always
    knows where everything went. Returns {"done": n, "failed": [...], "batch": id}."""
    say = progress or (lambda _m: None)
    if pl.problems:
        raise OSError("; ".join(pl.problems))
    log_path = log_path or LOG_PATH
    log_path.parent.mkdir(parents=True, exist_ok=True)
    batch = time.strftime("%Y%m%d-%H%M%S")
    done, failed = 0, []
    with open(log_path, "a") as log:
        for f, steps in pl.items:
            doing = [s for s in steps if not s.skip]
            if not any(s.kind == "model" for s in doing):
                continue
            say(f"{pl.mode} {f.name}...")
            ok = True
            for s in doing:
                if s.dst.exists():
                    failed.append(f"{s.dst} appeared while importing; left alone")
                    ok = False
                    continue
                s.dst.parent.mkdir(parents=True, exist_ok=True)
                mode = "move" if s.kind == "manifest" else pl.mode
                log.write(json.dumps({"batch": batch, "mode": mode, "src": str(s.src),
                                      "dst": str(s.dst), "kind": s.kind,
                                      "source": f.source}) + "\n")
                log.flush()
                with contextlib.suppress(OSError):
                    os.fsync(log.fileno())  # on disk before the file moves: undo's memory
                try:
                    _transfer(s.src, s.dst, mode)
                except OSError as exc:
                    failed.append(f"{s.src.name}: {exc}")
                    ok = False
            if pl.mode == "move" and f.source == "lmstudio":
                _prune_empty(f.files[0].parent)
            if ok:
                done += 1
    return {"done": done, "failed": failed, "batch": batch}


def _transfer(src: Path, dst: Path, mode: str) -> None:
    """Move, hard-link or copy one file so that `dst` is never half a model. On the same
    drive a move is one step. Across drives (and for a copy) the bytes go to a hidden
    .part beside `dst` first and take its name only when they are all there and on the
    disk; only then is a moved file's original removed. A power cut or a full disk leaves
    the original where it was and, at worst, a .part that Phosphor ignores (0.21.0: it
    used to leave a cut-off file under the model's own name)."""
    if mode == "link":
        os.link(src, dst)
        return
    if mode == "move":
        try:
            os.rename(src, dst)
            return
        except OSError as exc:
            if exc.errno != errno.EXDEV:  # anything but "another drive" is a real problem
                raise
    part = dst.with_name(f".{dst.name}.part")
    try:
        shutil.copyfile(src, part)
        shutil.copystat(src, part)
        statefile.sync_file(part)
        os.replace(part, dst)
    except BaseException:
        with contextlib.suppress(OSError):
            part.unlink()
        raise
    statefile.sync_folder(dst.parent)
    if mode == "move":
        src.unlink()


def _prune_empty(folder: Path, levels: int = 2) -> None:
    """Remove the now-empty publisher/repo folders a move left behind (never files)."""
    for _ in range(levels):
        try:
            folder.rmdir()  # only succeeds when empty
        except OSError:
            return
        folder = folder.parent


def last_batch(log_path: Path | None = None) -> tuple[str, list[dict]]:
    log_path = log_path or LOG_PATH
    rows = [r for r in _log_rows(log_path) if not r.get("undone")]
    if not rows:
        return "", []
    batch = rows[-1]["batch"]
    return batch, [r for r in rows if r["batch"] == batch]


def _log_rows(log_path: Path) -> list[dict]:
    """The import log's entries. A line that isn't one (the last line of a log that a
    power cut ended mid-write, exactly when undo matters most) is passed over instead of
    costing every entry before it."""
    rows = []
    for line in statefile.read_text(log_path).splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k]
                                       for k in ("batch", "mode", "src", "dst")):
            rows.append(r)
    return rows


def undo(log_path: Path | None = None, progress: Callable[[str], None] | None = None) -> dict:
    """Put the last import back: moved files return, links and copies are removed
    (only when they are still the same size, so nothing of yours is deleted)."""
    say = progress or (lambda _m: None)
    log_path = log_path or LOG_PATH
    batch, rows = last_batch(log_path)
    if not rows:
        return {"batch": "", "restored": 0, "failed": []}
    restored, failed = 0, []
    for r in reversed(rows):
        src, dst = Path(r["src"]), Path(r["dst"])
        try:
            if r["mode"] == "move":
                if dst.exists() and not src.exists():
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(src))
                    restored += r.get("kind") == "model"
                elif not dst.exists():
                    failed.append(f"{dst.name} is no longer in your folder")
            else:  # link or copy: the original never moved
                if dst.exists() and src.exists() and _size(dst) == _size(src):
                    dst.unlink()
                    restored += 1
            _prune_empty(dst.parent, levels=3)
        except OSError as exc:
            failed.append(f"{dst.name}: {exc}")
    say(f"undid import {batch}")
    _mark_undone(log_path, batch)
    return {"batch": batch, "restored": restored, "failed": failed}


def _mark_undone(log_path: Path, batch: str) -> None:
    lines = []
    for r in _log_rows(log_path):
        if r["batch"] == batch:
            r["undone"] = True
        lines.append(json.dumps(r))
    statefile.write(log_path, "\n".join(lines) + "\n")
