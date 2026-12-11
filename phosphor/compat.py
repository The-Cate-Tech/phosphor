# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Can the llama.cpp Phosphor has run this .gguf? Answered before you try, where it can be.

GGUF is llama.cpp's own file format, but not every .gguf is a chat model llama.cpp can
run, and a release only knows the model architectures that existed when it was built:

  not a chat model   image and video models (Flux, Qwen-Image, Wan... packed as GGUF for
                     ComfyUI or stable-diffusion.cpp) and vision projectors carry no text
                     tokenizer. llama-server can't chat with them, whatever the build.
  newer than build   the header names an architecture this llama.cpp has never heard of.
                     A newer llama.cpp usually runs it: /llama update.
  failed before      it was tried on this build and crashed or failed (loadfail.py).

How the architecture check works: llama.cpp keeps every architecture name it supports as
a plain string in its library (libllama.so), next to llama-server. If the name in the
header isn't anywhere in that library, this build cannot load it. The check can say "it
probably works" wrongly (a name that also appears inside some other string) but never
"it can't" wrongly, so it only ever warns when it is sure.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
import re
from pathlib import Path

_cache: dict[tuple, bool | None] = {}
BASELINE = (b"llama\0", b"qwen2\0", b"gemma\0")
_blobs: dict[tuple, bytes] = {}
_lock = threading.Lock()


@dataclass
class Verdict:
    kind: str  # "not_chat" | "newer" | "crashed" | "failed" | "unreadable"
    short: str  # for a list row: "needs a newer llama.cpp"
    why: str  # one or two sentences
    blocks: bool = False  # True: loading it can only fail, so Phosphor won't try


def library_of(exe: str | None) -> Path | None:
    """The file that holds llama.cpp's architecture names: libllama.so beside
    llama-server in a release, else llama-server itself (a static build)."""
    if not exe:
        return None
    folder = Path(exe).resolve().parent
    for pattern in ("libllama.so*", "libllama*.so*"):
        for lib in sorted(folder.glob(pattern)):
            if lib.is_file():
                return lib
    real = Path(exe).resolve()
    return real if real.is_file() else None


def _blob(lib: Path) -> bytes:
    st = lib.stat()
    key = (str(lib), st.st_size, int(st.st_mtime))
    with _lock:
        if key not in _blobs:
            _blobs.clear()  # one build at a time is plenty
            _blobs[key] = lib.read_bytes()
        return _blobs[key]


def knows_arch(arch: str, exe: str | None) -> bool | None:
    """True/False when the build's library can be read, None when it can't (say nothing)."""
    if not arch:
        return None
    lib = library_of(exe)
    if lib is None:
        return None
    try:
        st = lib.stat()
    except OSError:
        return None
    key = (str(lib), st.st_size, int(st.st_mtime), arch)
    if key in _cache:
        return _cache[key]
    try:
        blob = _blob(lib)
    except (OSError, MemoryError):
        return None
    # only judge a file that clearly is llama.cpp's architecture list: every build since
    # 2023 names these three. A wrapper script or a different library says nothing.
    if not all(name in blob for name in BASELINE):
        _cache[key] = None
        return None
    found = (arch.encode() + b"\0") in blob
    _cache[key] = found
    return found


# architectures named by another program's own GGUF format, which llama.cpp can't open:
# arch -> (the program, llama.cpp's name for it, what to do instead)
OTHER_FORMATS = {
    "gptoss": ("Ollama", "gpt-oss",
               "The llama.cpp copy of the same model is ggml-org/gpt-oss-20b-GGUF "
               "(gpt-oss-20b-MXFP4.gguf, 12.1 GB, Apache-2.0): /get gpt-oss-20b downloads "
               "it into your models folder. (gpt-oss-120b: ggml-org/gpt-oss-120b-GGUF.)"),
}


def _ggml_lib(exe: str | None) -> Path | None:
    if not exe:
        return None
    folder = Path(exe).resolve().parent
    for pattern in ("libggml-base.so*", "libggml.so*"):
        for lib in sorted(folder.glob(pattern)):
            if lib.is_file():
                return lib
    return None


def knows_quant(name: str, exe: str | None) -> bool | None:
    """Whether the build's ggml knows a quantisation type ('Q2_0'), from the type names
    it carries (q2_0). None when that can't be told."""
    lib = _ggml_lib(exe)
    if lib is None or not name:
        return None
    try:
        blob = _blob(lib)
    except (OSError, MemoryError):
        return None
    if not (b"q4_0\0" in blob and b"q8_0\0" in blob):
        return None
    return (name.lower().encode() + b"\0") in blob


# Strata's own files that go with a model but are not one (0.18.12)
STRATA_PLE = "strata-ple"  # Strata's per-layer lookup table for Qwen 4 (PLE)


def is_chat_model(info) -> bool:
    """A text model carries a tokenizer; image models and projectors don't. Files that
    only go with a model (Strata's PLE table, MTP heads split out) aren't one either."""
    if info.general_type.lower() in ("mmproj", "adapter", "imatrix"):
        return False
    if info.arch == STRATA_PLE or getattr(info, "mtp_only", False):
        return False
    return bool(info.tokenizer)


def what_it_is(info) -> str:
    """For a file that isn't a chat model: what it is instead."""
    if info.general_type.lower() == "mmproj" or info.arch == "clip":
        return "a vision projector (it goes with a chat model, not on its own)"
    if info.general_type.lower() == "adapter":
        return "a LoRA adapter (it changes a model it is loaded with, not on its own)"
    if info.arch == STRATA_PLE:
        return ("Strata's per-layer lookup table (it goes with a Qwen 4 model that Strata "
                "runs, not on its own)")
    if getattr(info, "mtp_only", False):
        return ("the multi-token prediction heads alone (a drafting add-on that goes with "
                "the full model, not on its own)")
    from . import pictures
    kind = pictures.what_kind(info.arch, info.path, getattr(info, "family_hint", ""))
    noun = "a video model" if "video" in kind else "an image model" if "image" in kind \
        else "an image or video model"
    return f"{noun} ({info.arch or 'no architecture named'})"


def check(path: str, exe: str | None, *, arch: str = "", not_chat: str = "",
          header_error: str = "", new_quants: str = "", family_hint: str = "",
          missing_parts: str = "", tokenizer_pre: str = "") -> Verdict | None:
    """Everything known about whether the file at `path` (whose header said `arch`) will
    run on the llama-server `exe`. None: nothing against it."""
    from . import llamacpp, loadfail
    if not path or not os.path.exists(path):
        return None
    build = llamacpp.build_of(exe) if exe else ""
    if header_error:
        return Verdict("unreadable", "can't read its header",
                       f"Phosphor could not read the file's header ({header_error}). It may "
                       "still be copying, be cut short, or not be a GGUF file at all.")
    if not_chat:
        from . import pictures
        fam = pictures.family_of(arch, path, family_hint)
        if fam is not None:
            untested = "" if fam.tested else " Not yet tried on a real card."
            return Verdict("picture", f"{fam.does}: opens in CH6",
                           f"This is {fam.title}: {fam.does}. stable-diffusion.cpp runs it in "
                           "CH6 PICTURES / VIDEO (Alt+6): double-click it here, or /model on "
                           "CH6. It is not a chat model, so no chat speed estimate."
                           + untested, blocks=True)
        if "projector" in not_chat or "adapter" in not_chat:
            return Verdict("not_chat", "not a chat model",
                           f"This is {not_chat}: it has no text tokenizer, so llama.cpp can't "
                           "chat with it.", blocks=True)
        if "Strata's per-layer" in not_chat or "prediction heads alone" in not_chat:
            return Verdict("not_chat", "goes with a model, not one itself",
                           f"This is {not_chat}. Keep it beside the model it belongs to; "
                           "pick that model instead.", blocks=True)
        if re.search(r"rocmfp", Path(path).name, re.I):
            return Verdict("not_chat", "needs a patched engine for AMD cards",
                           f"This is {not_chat}, quantised to ROCmFP: a format of its own that "
                           "only a stable-diffusion.cpp built with its maker's patch reads, "
                           "and that patch targets AMD (ROCm) cards. No stock engine opens it, "
                           "and it won't run on NVIDIA. For LTX-2.5 on NVIDIA use the GGUF "
                           "transformer from vantagewithai/LTX-2.5-GGUF with Lightricks' own "
                           "encoder and VAEs (CH6 names them).", blocks=True)
        piece = pictures.part_of(path)
        if piece is not None:
            fam, part = piece
            return Verdict("not_chat", f"part of {fam.title}: {part.role.replace('_', ' ')}",
                           f"This is a piece of {fam.title}, not a model to pick: {part.title}. "
                           f"It {part.note.split(';')[0].rstrip('.')}. Pick {fam.title} itself "
                           f"in MODEL; CH6 finds this file beside it by name.", blocks=True)
        kind = pictures.what_kind(arch, path, family_hint)
        return Verdict("not_chat", f"{kind}: CH6 can't run it yet",
                       f"This is {not_chat}: {kind}. It doesn't chat. "
                       f"{pictures.why_not(arch, path)} ComfyUI runs it today.", blocks=True)
    if missing_parts:
        return Verdict("missing", "a piece of it is missing",
                       f"This model is split into pieces and these aren't in its folder: "
                       f"{missing_parts}. Put them beside the first piece (same folder, names "
                       "unchanged) and it loads; until then llama.cpp can't open it.",
                       blocks=True)
    failed = loadfail.get(path, build or "?") if exe else None
    if failed:
        crashed = failed.get("crashed")
        return Verdict("crashed" if crashed else "failed", loadfail.label(failed),
                       f"Last time ({failed.get('when', '')}) it "
                       + ("crashed llama-server" if crashed else "did not load")
                       + f" on llama.cpp {failed.get('build', '?')}: "
                       + f"{failed.get('why', '')[:200]} A newer llama.cpp (/llama update) "
                       "gives it a fresh try.")
    unknown = [q.strip() for q in new_quants.split(",")
               if q.strip() and knows_quant(q.strip(), exe) is False]
    if unknown:
        return Verdict("newer", "needs a newer llama.cpp",
                       f"Its weights use {', '.join(unknown)}, a quantisation newer than "
                       f"llama.cpp {build or 'here'}. /llama update fetches the newest "
                       "llama.cpp (the current one is kept; /llama use goes back).")
    other = OTHER_FORMATS.get((arch or "").lower())
    if other is not None:
        return Verdict("other_format", f"made for {other[0]}, not llama.cpp",
                       f"This file was packed for {other[0]}: it names its architecture "
                       f"'{arch}', which llama.cpp calls '{other[1]}', and lays its tensors "
                       f"out {other[0]}'s way, so no llama.cpp build can open it. {other[2]}",
                       blocks=True)
    known = knows_arch(arch, exe)
    if known is False:
        return Verdict("newer", "needs a newer llama.cpp",
                       f"Its architecture, '{arch}', isn't in llama.cpp {build or 'here'}: "
                       "the model is newer than this build. /llama update fetches the newest "
                       "llama.cpp (the current one is kept; /llama use goes back).")
    # the architecture can be known and its tokenizer not: Qwen 4 ran as qwen4exp before
    # llama.cpp learned its 'qwen4' pre-tokenizer (b12969)
    if tokenizer_pre and tokenizer_pre != "default" and knows_arch(tokenizer_pre, exe) is False:
        return Verdict("newer", "needs a newer llama.cpp",
                       f"Its tokenizer, '{tokenizer_pre}', isn't in llama.cpp {build or 'here'}: "
                       "the model is newer than this build, and llama.cpp refuses to load "
                       "it. /llama update fetches the newest release; if that is still too "
                       "old, /llama use with a newer build number (from github.com/ggml-org/"
                       "llama.cpp/releases) fetches that one.", blocks=True)
    return None


def check_file(path: str, exe: str | None) -> Verdict | None:
    from . import gguf_info
    info = gguf_info.read_info(Path(path))
    from .gguf_info import NEW_GGML_TYPES
    return check(path, exe, arch=info.arch, header_error=info.error,
                 not_chat="" if info.error or is_chat_model(info) else what_it_is(info),
                 new_quants=", ".join(NEW_GGML_TYPES.get(t, f"type {t}") for t in info.new_types),
                 family_hint=info.family_hint, tokenizer_pre=info.tokenizer_pre)


def check_profile(profile, exe: str | None) -> Verdict | None:
    if not getattr(profile, "is_folder", False) or not profile.path:
        return None
    return check(profile.path, exe, arch=profile.arch, not_chat=profile.not_chat,
                 header_error=profile.header_error,
                 new_quants=getattr(profile, "new_quants", ""),
                 family_hint=getattr(profile, "family_hint", ""),
                 missing_parts=getattr(profile, "missing_parts", ""),
                 tokenizer_pre=getattr(profile, "tokenizer_pre", ""))
