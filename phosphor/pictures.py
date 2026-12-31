# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Pictures and video from your own models, with stable-diffusion.cpp (CH6).

A picture model in your folder (Z-Image, Qwen Image, Wan...) is only the drawing part.
It also needs a text encoder (a small language model that reads the prompt) and a VAE
(turns the result into pixels). This module:

  - says which family a .gguf belongs to, from its header and name (family_of);
  - finds the parts it needs in your model folders, or names the files to download:
    size, source and licence, fetched only when you say yes (parts_for, download_part);
  - installs stable-diffusion.cpp's prebuilt sd-server (pinned release, checked against
    its SHA-256; its licence files are kept next to it) on request (install_engine);
  - runs sd-server on 127.0.0.1 only, on the fastest card that is switched on, and asks
    it for pictures and videos through its own job API (Engine).

Nothing here touches the network unless you asked for a download.

Videos come back as WebM (VP8 video, all key frames), an open, royalty-free format; still
pictures as PNG. Each file gets a .json beside it with the prompt and settings.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


HF = "https://huggingface.co"
from . import statefile
from . import USER_AGENT, oscompat  # noqa: E402  (the one plain User-Agent)

# ------------------------------------------------------------------ the engine

SDCPP_TAG = "master-995-fd21ecf"
SDCPP_PAGE = "https://github.com/leejet/stable-diffusion.cpp"
SDCPP_ASSETS = {
    # backend: (file, bytes, sha256) of the prebuilt Linux release
    "vulkan": ("sd-master-fd21ecf-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip", 36_888_600,
               "e7c6732da6c5d35eae5c592805a9f888cfc1921c3d3f98239e9f36009af6b6a3"),
    "cpu": ("sd-master-fd21ecf-bin-Linux-Ubuntu-24.04-x86_64.zip", 26_564_478,
            "762b83cf6e519c30e788a8447de8fd10dbec3968f8e113da96b3e4112fb48927"),
}
DEFAULT_PORT = 8199


def engines_root() -> Path:
    """~/Phosphor/engines/stable-diffusion.cpp (beside the llama.cpp archive)."""
    return Path(os.path.expanduser(os.environ.get("PHOSPHOR_ENGINES")
                                   or "~/Phosphor/engines")) / "stable-diffusion.cpp"


def engine_dir(backend: str = "vulkan", tag: str = SDCPP_TAG) -> Path:
    return engines_root() / tag / backend


def server_binary(cfg: dict | None = None) -> Path | None:
    """sd-server: [pictures] command in config.toml, else the installed release
    (Vulkan first: it runs on NVIDIA, AMD and Intel cards alike)."""
    want = str(((cfg or {}).get("pictures") or {}).get("command", "") or "").strip()
    if want:
        p = Path(os.path.expanduser(want))
        return p if p.is_file() else None
    for backend in ("vulkan", "cpu"):
        exe = engine_dir(backend) / "sd-server"
        if exe.is_file():
            return exe
    found = shutil.which("sd-server")  # one of your own, or your distribution's
    return Path(found) if found else None


def engine_refused() -> str:
    """Why the picture engine can't be downloaded here ('' when it can): a distribution's
    package fetches no programs."""
    from . import howinstalled
    if howinstalled.fetches_engines():
        return ""
    return (howinstalled.no_downloads_text("stable-diffusion.cpp")
            + "Pictures work with an sd-server of your own: put it on your PATH, or name it "
            "in config.toml, [pictures] command = \"/path/to/sd-server\" "
            f"({SDCPP_PAGE})")


def install_engine(backend: str = "vulkan", progress: Callable[[int, int], None] | None = None,
                   cancel: threading.Event | None = None, timeout: float = 60.0) -> Path:
    """Download the pinned sd.cpp release, check its SHA-256, unpack it. Returns sd-server.
    Raises OSError with a readable message."""
    if engine_refused():
        raise OSError(engine_refused())
    name, size, sha = SDCPP_ASSETS[backend]
    dest = engine_dir(backend)
    dest.mkdir(parents=True, exist_ok=True)
    zpath = dest.parent / name
    url = f"{SDCPP_PAGE}/releases/download/{SDCPP_TAG}/{name}"
    _fetch(url, zpath, sha, size, progress, cancel, timeout)
    try:
        with zipfile.ZipFile(zpath) as z:
            for m in z.infolist():
                target = (dest / m.filename).resolve()
                if not str(target).startswith(str(dest.resolve()) + os.sep):
                    raise OSError(f"the release holds an unsafe path: {m.filename}")
            z.extractall(dest)
    except zipfile.BadZipFile as exc:
        zpath.unlink(missing_ok=True)
        raise OSError(f"the release download is not a zip file: {exc}") from exc
    for f in dest.iterdir():
        if f.name in ("sd-server", "sd-cli", "start-server.sh"):
            f.chmod(0o755)
    zpath.unlink(missing_ok=True)
    exe = dest / "sd-server"
    if not exe.is_file():
        raise OSError("the release has no sd-server in it")
    return exe


def _fetch(url: str, dest: Path, sha256: str, size: int, progress, cancel, timeout: float):
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    h = hashlib.sha256()
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise OSError(f"GitHub answered HTTP {exc.code} for {dest.name}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"could not reach GitHub: {exc.reason}") from exc
    done, last = 0, 0.0
    with resp, open(part, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or size)
        while True:
            if cancel is not None and cancel.is_set():
                part.unlink(missing_ok=True)
                raise OSError("stopped")
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            h.update(chunk)
            done += len(chunk)
            now = time.monotonic()
            if progress is not None and (now - last > 0.5 or done == total):
                last = now
                progress(done, total)
    if h.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise OSError(f"{dest.name} arrived damaged (its SHA-256 doesn't match the pinned "
                      "one), so it was deleted")
    statefile.sync_file(part)
    part.replace(dest)
    statefile.sync_folder(dest.parent)


def missing_libraries(exe: Path) -> list[str]:
    """System libraries sd-server needs and can't find (ldd says 'not found')."""
    try:
        r = subprocess.run(["ldd", str(exe)], capture_output=True, text=True, timeout=15,
                           env=dict(os.environ, LD_LIBRARY_PATH=str(exe.parent)))
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({ln.split("=>")[0].strip() for ln in r.stdout.splitlines()
                   if "not found" in ln})


def install_missing_hint(missing: list[str]) -> str:
    """The command that installs the libraries sd-server misses, for this system's
    package manager (hardware.SYSTEM_PACKAGES names them)."""
    from .hardware import install_hint
    return install_hint(*missing)


# ------------------------------------------------------------------ families and parts

@dataclass(frozen=True)
class Part:
    role: str  # llm | vae | t5xxl | connector | audio_vae (FLAGS has sd-server's flag)
    title: str
    repo: str
    filename: str
    size_mb: int
    license: str
    sha256: str
    find: str  # regex (lowercase file name) for a copy already on disk
    note: str = ""
    avoid: str = r"mmproj"
    gated: bool = False  # Hugging Face wants a (free) account for it: you fetch it yourself

    @property
    def url(self) -> str:
        return f"{HF}/{self.repo}/resolve/main/{self.filename}"

    @property
    def page(self) -> str:
        return f"{HF}/{self.repo}"

    @property
    def local_name(self) -> str:
        return Path(self.filename).name

    @property
    def open_licence(self) -> bool:
        return self.license.lower() in ("apache-2.0", "mit", "bsd-3-clause")


FLAGS = {"llm": "--llm", "vae": "--vae", "t5xxl": "--t5xxl", "audio_vae": "--audio-vae",
         "connector": "--embeddings-connectors"}


@dataclass(frozen=True)
class Family:
    key: str  # sd.cpp's recipe name
    title: str
    kind: str  # image | video
    parts: tuple  # Part, one per role
    defaults: dict = field(default_factory=dict)
    tested: bool = True
    note: str = ""
    does: str = ""  # what goes in and what comes out, for MODEL and CH6
    audio: bool = False  # the video comes with its own soundtrack
    frames: tuple = ()  # (offset, step): the frame counts it accepts are offset + k*step
    licence: str = ""  # the diffusion model's own licence family, when it is known
    # (role, file-name pattern, roles it makes unneeded): a better part that may be on disk
    prefer: tuple = ()


_QWEN3_4B = Part(
    "llm", "Qwen3 4B Instruct 2507 (Q8_0), the text encoder", "unsloth/Qwen3-4B-Instruct-2507-GGUF",
    "Qwen3-4B-Instruct-2507-Q8_0.gguf", 4280, "Apache-2.0",
    "391c1e410fd9f4cf", r"qwen[-_ ]?3[-_ ]?4b(?!.*vl)", "reads your prompt for Z-Image")
_FLUX_AE = Part(
    "vae", "FLUX VAE (ae.safetensors)", "Comfy-Org/Z-Image-Turbo",
    "split_files/vae/ae.safetensors", 335, "Apache-2.0", "afc8e28272cd15db",
    r"^(ae|flux[-_]?ae|z[-_]?image.*vae|flux.*vae)[^/]*\.(safetensors|gguf)$",
    "turns Z-Image's result into pixels")
_QWEN3VL_8B = Part(
    "llm", "Qwen3-VL 8B Instruct (Q4_K_M), the text encoder", "Qwen/Qwen3-VL-8B-Instruct-GGUF",
    "Qwen3VL-8B-Instruct-Q4_K_M.gguf", 5030, "Apache-2.0", "67d1659bfe71b89d",
    r"qwen[-_ ]?3[-_ ]?vl[-_ ]?8b", "reads your prompt for Qwen Image 2.1")
_QWEN21_VAE = Part(
    "vae", "Qwen Image 2.1 VAE (BF16)", "Comfy-Org/Qwen-Image-2.1",
    "vae/qwen_image_2.1_vae_bf16.safetensors", 680, "Qwen research licence",
    "bb21f7473051e1ac", r"qwen[-_ ]?image[-_ ]?2\.?1.*vae",
    "Qwen's research licence: non-commercial use only. Pictures you make for yourself are "
    "fine; selling them or using them in a business is not")
_QWEN25VL_7B = Part(
    "llm", "Qwen2.5-VL 7B Instruct (Q4_K_M), the text encoder",
    "unsloth/Qwen2.5-VL-7B-Instruct-GGUF", "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf", 4680,
    "Apache-2.0", "d16776dcd9a28d42", r"qwen[-_ ]?2\.?5[-_ ]?vl[-_ ]?7b",
    "reads your prompt for Qwen Image")
_QWEN_VAE = Part(
    "vae", "Qwen Image VAE", "Comfy-Org/Qwen-Image_ComfyUI",
    "split_files/vae/qwen_image_vae.safetensors", 254, "Apache-2.0", "a70580f0213e6796",
    r"qwen[-_ ]?image[-_ ]?vae", "turns Qwen Image's result into pixels")
_UMT5 = Part(
    "t5xxl", "UMT5-XXL encoder (Q8_0), the text encoder", "city96/umt5-xxl-encoder-gguf",
    "umt5-xxl-encoder-Q8_0.gguf", 6040, "Apache-2.0", "2521d4de0bf9e1cc",
    r"umt5[-_ ]?xxl", "reads your prompt for Wan")
_WAN22_VAE = Part(
    "vae", "Wan 2.2 VAE", "Comfy-Org/Wan_2.2_ComfyUI_Repackaged",
    "split_files/vae/wan2.2_vae.safetensors", 1410, "Apache-2.0", "e40321bd36b97099",
    r"wan[-_ ]?2\.?2[-_ ]?vae", "turns Wan's result into video frames")

_CLIPPROJ_8B = Part(
    "connector", "ClipProj for Qwen3-VL 8B (v3.1), the prompt bridge", "NicoLab28/ClipProj-MiniMax-H3",
    "mmh3-8b-ClipProj-v3.1.safetensors", 42, "MIT", "df0661849d0fd51d",
    r"mmh3[-_]8b[-_]clipproj", "lets the small Qwen3-VL 8B stand in for MiniMax-H3's 32B "
    "text encoder (a community projection: close to the 32B's results, not identical)",
    avoid="")
_H3_VAE = Part(
    "vae", "MiniMax-H3 video VAE (FP16)", "Comfy-Org/MiniMax-H3",
    "vae/minimax_h3_video_vae_fp16.safetensors", 5210, "MiniMax-H3 Community License",
    "7c1f131492e7", r"minimax[-_]?h3[-_]video[-_]vae",
    "turns MiniMax-H3's result into video frames. MiniMax's community licence: free to "
    "use, with restrictions on some uses and regions; read it on the model's page",
    avoid="")
_H3_AUDIO_VAE = Part(
    "audio_vae", "MiniMax-H3 audio VAE (FP32)", "Comfy-Org/MiniMax-H3",
    "vae/minimax_h3_audio_vae_fp32.safetensors", 605, "MiniMax-H3 Community License",
    "8e505d95dd15", r"minimax[-_]?h3[-_]audio[-_]vae",
    "makes the 32 kHz stereo soundtrack. Same licence as the video VAE", avoid="")

_LTX25_TE = Part(
    "llm", "LTX-2.5's Gemma 4 12B with projection (the text encoder)", "Lightricks/LTX-2.5",
    "text_encoders/gemma4-12b-with-proj-ltx-2.5-bf16.safetensors", 26260,
    "LTX-2 Community License", "ef7243612fda",
    # Lightricks' own name, or a community GGUF of it ("gemma4_12b_ltx25_uncensored"):
    # any file that says both Gemma 4 and LTX is LTX's encoder, never a model to pick
    r"gemma[-_ ]?4.*ltx|ltx.*gemma[-_ ]?4", "reads your prompt for LTX-2.5; Google's own "
    "Gemma 4 can't stand in for it", avoid=r"mmproj|rocmfp", gated=True)
_LTX25_VAE = Part(
    "vae", "LTX-2.5 conv video VAE", "Lightricks/LTX-2.5",
    "vae/ltx-2.5-video-vae-conv-bf16.safetensors", 1450, "LTX-2 Community License",
    "685b06ee3d9b", r"ltx[-_ ]?2\.?5.*video[-_ ]?vae[-_ ]?conv",
    "turns LTX-2.5's result into frames (the conv one: the default VAE isn't supported)",
    avoid=r"rocmfp", gated=True)
_LTX25_AVAE = Part(
    "audio_vae", "LTX-2.5 audio VAE", "Lightricks/LTX-2.5",
    "vae/ltx-2.5-audio-vae-bf16.safetensors", 360, "LTX-2 Community License", "c52733d37f6a",
    r"ltx[-_ ]?2\.?5.*audio[-_ ]?vae", "makes the soundtrack", avoid=r"rocmfp", gated=True)

# The SHA-256 prefixes above are what Hugging Face listed when this was written; the
# download itself is checked against the full SHA-256 Hugging Face reports (getmodel).

FAMILIES = {
    "z-image": Family("z-image", "Z-Image", "image", (_QWEN3_4B, _FLUX_AE),
                      {"steps": 20, "cfg": 4.0, "width": 1024, "height": 1024,
                       "sampler": "euler"}, does="text → image"),
    "z-image-turbo": Family("z-image-turbo", "Z-Image Turbo", "image", (_QWEN3_4B, _FLUX_AE),
                            {"steps": 9, "cfg": 1.0, "width": 1024, "height": 1024,
                             "sampler": "euler"}, does="text → image"),
    "qwen-image-21": Family("qwen-image-21", "Qwen Image 2.1", "image",
                            (_QWEN3VL_8B, _QWEN21_VAE),
                            {"steps": 20, "cfg": 1.0, "width": 1024, "height": 1024,
                             "sampler": "euler"}, does="text → image"),
    "qwen-image": Family("qwen-image", "Qwen Image", "image", (_QWEN25VL_7B, _QWEN_VAE),
                         {"steps": 20, "cfg": 4.0, "width": 1024, "height": 1024,
                          "sampler": "euler", "flow_shift": 3.0}, does="text → image"),
    "wan22-ti2v-5b": Family("wan22-ti2v-5b", "Wan 2.2 TI2V 5B", "video", (_UMT5, _WAN22_VAE),
                            {"steps": 20, "cfg": 5.0, "width": 832, "height": 480,
                             "sampler": "euler", "flow_shift": 5.0, "frames": 33, "fps": 16},
                            tested=False, note="video: not yet tried on a real card here",
                            does="text → video (silent); image → video too"),
    "minimax-h3-fl2va": Family(
        "minimax-h3-fl2va", "MiniMax-H3", "video", (_QWEN3VL_8B, _CLIPPROJ_8B, _H3_VAE,
                                                    _H3_AUDIO_VAE),
        {"steps": 20, "cfg": 1.0, "width": 864, "height": 480, "sampler": "euler",
         "frames": 56, "fps": 24},
        tested=False, note="video with sound: not yet tried on a real card here",
        does="text → video with sound; image → video too (first and last frame)",
        audio=True, frames=(5, 17), licence="MiniMax-H3 Community License",
        prefer=(("llm", r"qwen[-_ ]?3[-_ ]?vl[-_ ]?32b.*(minimax|h3)", ("connector",)),)),
}

FAMILIES["ltx25-dev"] = Family(
    "ltx25-dev", "LTX-2.5", "video", (_LTX25_TE, _LTX25_VAE, _LTX25_AVAE),
    {"steps": 20, "cfg": 3.0, "width": 768, "height": 512, "sampler": "euler",
     "frames": 33, "fps": 24},
    tested=False, note="video with sound: not yet tried on a real card here",
    does="text → video with sound; image → video too (first and last frame)",
    audio=True, frames=(1, 8), licence="LTX-2 Community License")

# What CH6 can't run yet, said plainly in MODEL instead of a bare "not a chat model"
VIDEO_ARCHS = ("wan", "ltx", "ltxv", "hunyuan", "hunyuan_video", "mochi", "cosmos",
               "minimax", "cogvideo", "skyreels")
IMAGE_ARCHS = ("flux", "sd1", "sd2", "sdxl", "sd3", "qwen_image", "lumina2", "hidream",
               "chroma", "aura", "pixart", "kolors", "cosmos_predict2")


def family_of(arch: str, filename: str, hint: str = "") -> Family | None:
    """Which family a picture or video model belongs to, from its header's architecture,
    what its tensors say (`hint`, from gguf_info: files packed for ComfyUI often carry a
    wrong architecture, Sulphur-3 says "wan") and its file name. None: not one Phosphor
    knows how to run."""
    a = (arch or "").lower()
    n = Path(filename or "").name.lower()
    turbo = "turbo" in n
    if re.search(r"ltx[-_ ]?2[._]?5", n) and not re.search(r"gemma|vae|rocmfp", n):
        return FAMILIES["ltx25-dev"]
    if hint == "minimax_h3" or a.startswith("minimax") or re.search(
            r"minimax[-_ ]?h3|sulphur[-_ ]?3|hyperflow[-_ ]?h3", n):
        return FAMILIES["minimax-h3-fl2va"]
    if a in ("qwen_image21", "qwen_image_21", "qwen-image-21") or re.search(
            r"qwen[-_ ]?image[-_ ]?2\.?1", n):
        return FAMILIES["qwen-image-21"]
    if a in ("qwen_image", "qwen-image") or re.search(r"qwen[-_ ]?image", n):
        return FAMILIES["qwen-image"]
    if re.search(r"z[-_ ]?(image|anime)", n) or (a == "lumina2" and "lumina" not in n):
        return FAMILIES["z-image-turbo" if turbo else "z-image"]
    # only the 5B text-and-image-to-video model: the 14B ones need two diffusion models
    if (a.startswith("wan") or "wan" in n) and re.search(r"ti2v|5b", n):
        return FAMILIES["wan22-ti2v-5b"]
    return None


def parts_folder(folders: list[Path]) -> Path:
    """Where downloaded parts go: picture-parts/ in your first models folder."""
    base = folders[0] if folders else Path.home() / "Phosphor" / "models"
    return Path(base) / "picture-parts"


def find_part(part: Part, folders: list[Path], skip: str = "") -> Path | None:
    """A copy of this part already on disk (any name that looks like it), or None."""
    want = re.compile(part.find)
    avoid = re.compile(part.avoid) if part.avoid else None
    roots = [parts_folder(folders)] + [Path(f) for f in folders]
    seen = set()
    for root in roots:
        root = root.expanduser()
        if not root.is_dir() or root in seen:
            continue
        seen.add(root)
        for p in sorted(root.rglob("*")):
            low = p.name.lower()
            if not low.endswith((".gguf", ".safetensors")) or low.endswith(".part"):
                continue
            if str(p) == skip or (avoid and avoid.search(low)):
                continue
            if want.search(low) and p.is_file():
                return p
    return None


@dataclass
class Plan:
    """What it takes to run one picture model."""
    model: Path
    family: Family
    found: dict = field(default_factory=dict)  # role -> Path
    missing: list = field(default_factory=list)  # Part

    @property
    def ready(self) -> bool:
        return not self.missing

    def missing_text(self) -> str:
        """For CH6: each file to download, its size, where from, its licence."""
        if not self.missing:
            return ""
        total = sum(p.size_mb for p in self.missing) / 1000
        lines = [f"{self.family.title} needs {len(self.missing)} more file"
                 f"{'s' if len(self.missing) > 1 else ''} ({total:.1f} GB):"]
        for p in self.missing:
            how = "  (sign in to Hugging Face to fetch it)" if p.gated else ""
            lines.append(f"  {p.local_name}  {p.size_mb / 1000:.1f} GB  {p.repo}  [{p.license}]{how}")
            lines.append(f"    {p.note}")
        return "\n".join(lines)


def what_kind(arch: str, filename: str, hint: str = "") -> str:
    """'text → image', 'text → video with sound'... for any picture or video model, and
    a guess from the architecture for the families CH6 doesn't run yet."""
    fam = family_of(arch, filename, hint)
    if fam is not None:
        return fam.does
    a = (arch or "").lower()
    if a.startswith(VIDEO_ARCHS):
        return "text → video (or image → video)"
    if a.startswith(IMAGE_ARCHS) or a.startswith("sd"):
        return "text → image"
    return "pictures or video"


def part_of(filename: str) -> tuple[Family, Part] | None:
    """(family, part) when this file is a piece of a picture or video model (its text
    encoder, VAE...) rather than a model to pick, else None."""
    low = Path(filename or "").name.lower()
    for fam in FAMILIES.values():
        for part in fam.parts:
            if re.search(part.find, low) and not (part.avoid and re.search(part.avoid, low)):
                return fam, part
    return None


def why_not(arch: str, filename: str) -> str:
    """Why CH6 can't run a picture or video model it recognised the kind of."""
    a = (arch or "").lower()
    n = Path(filename or "").name.lower()
    if a.startswith("wan") and re.search(r"14b|a14b|high|low", n):
        return ("Wan's 14B models come as a high-noise and a low-noise pair that run "
                "together; CH6 doesn't pair them yet.")
    if a.startswith("wan"):
        return ("CH6 runs Wan 2.2 TI2V 5B; this Wan model isn't one it knows. A name with "
                "'ti2v' or '5b' in it is how it tells.")
    return "CH6 doesn't run this family yet."


def plan_for(model: Path, arch: str, folders: list[Path], hint: str = "") -> Plan | None:
    fam = family_of(arch, model.name, hint)
    if fam is None:
        return None
    plan = Plan(model=model, family=fam)
    skip_roles: set = set()
    for role, pattern, drops in fam.prefer:
        better = find_part(Part(role, "", "", "", 0, "", "", pattern), folders, skip=str(model))
        if better is not None:
            plan.found[role] = better
            skip_roles |= {role, *drops}
    for part in fam.parts:
        if part.role in skip_roles:
            continue
        got = find_part(part, folders, skip=str(model))
        if got is None:
            plan.missing.append(part)
        else:
            plan.found[part.role] = got
    return plan


def download_part(part: Part, folders: list[Path], progress=None, cancel=None) -> Path:
    from . import getmodel
    return getmodel.download(part, parts_folder(folders), progress=progress, cancel=cancel,
                             local_name=part.local_name, require=True)


# ------------------------------------------------------------------ ComfyUI-packed files

ORIG_SHAPE = "comfy.gguf.orig_shape."
_FLOAT_TYPES = (0, 1, 30)  # F32, F16, BF16: any shape holds them


def _header(path: Path):
    """Walk a GGUF header without the gguf package: (kv list of (key, raw bytes, value or
    None), tensor list of dicts, data start, alignment, version)."""
    import mmap
    import struct
    with open(path, "rb") as fh:
        mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
    try:
        if mm[:4] != b"GGUF":
            raise ValueError("not a GGUF file")
        version, n_t, n_kv = struct.unpack_from("<IQQ", mm, 4)
        scalar = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?",
                  10: "<Q", 11: "<q", 12: "<d"}

        def string(p):
            (n,) = struct.unpack_from("<Q", mm, p)
            return bytes(mm[p + 8:p + 8 + n]).decode("utf-8", "replace"), p + 8 + n

        def value(t, p):
            if t in scalar:
                return struct.unpack_from(scalar[t], mm, p)[0], p + struct.calcsize(scalar[t])
            if t == 8:
                return string(p)
            if t == 9:
                et, n = struct.unpack_from("<IQ", mm, p)
                p += 12
                out = []
                for _ in range(n):
                    v, p = value(et, p)
                    out.append(v)
                return out, p
            raise ValueError(f"unknown value type {t}")
        pos, kvs = 24, []
        for _ in range(n_kv):
            start = pos
            key, pos = string(pos)
            (t,) = struct.unpack_from("<I", mm, pos)
            v, pos = value(t, pos + 4)
            keep = v if (key.startswith(ORIG_SHAPE) or key == "general.alignment") else None
            kvs.append((key, bytes(mm[start:pos]), keep))
        tensors = []
        for _ in range(n_t):
            start = pos
            name, pos = string(pos)
            (nd,) = struct.unpack_from("<I", mm, pos)
            dims = list(struct.unpack_from(f"<{nd}Q", mm, pos + 4))
            ty, off = struct.unpack_from("<IQ", mm, pos + 4 + 8 * nd)
            pos += 4 + 8 * nd + 12
            tensors.append({"name": name, "dims": dims, "type": ty, "offset": off,
                            "raw": bytes(mm[start:pos])})
        align = next((int(v) for k, _, v in kvs if k == "general.alignment" and v), 32)
        data_start = -(-pos // align) * align
        return kvs, tensors, data_start, align, version
    finally:
        mm.close()


def comfy_folded(path: Path) -> int:
    """How many tensors a file packed for ComfyUI stores flattened, with their real shape
    in comfy.gguf.orig_shape.* (ComfyUI-GGUF reads that; stable-diffusion.cpp doesn't).
    0 for an ordinary file, or one that can't be read."""
    try:
        kvs, *_ = _header(path)
    except (OSError, ValueError):
        return 0
    return sum(k.startswith(ORIG_SHAPE) for k, _, _ in kvs)


def unfold_comfy(path: Path, backup: Path) -> int:
    """Give every flattened tensor its real shape again, in the header only: the weights
    are not touched, and the header keeps its exact length (a padding entry fills what
    the shape keys took), so the file is rewritten in its first few kilobytes. The
    original header is saved to `backup` first; writing it back over the start of the
    file undoes this (`dd if=BACKUP of=FILE conv=notrunc`). ComfyUI reads the result
    too. Returns how many tensors were fixed. Raises ValueError when it can't be done
    exactly (a folded quantised tensor whose rows don't fit its blocks)."""
    import struct

    from .gguf_info import QUANT_SIZES
    kvs, tensors, data_start, align, version = _header(path)
    shapes = {k[len(ORIG_SHAPE):]: list(v) for k, _, v in kvs if k.startswith(ORIG_SHAPE)}
    if not shapes:
        return 0
    out_t = []
    for t in tensors:
        want = shapes.get(t["name"])
        if want is None:
            out_t.append(t["raw"])
            continue
        dims = [int(d) for d in reversed(want)]  # ComfyUI keeps torch's order; GGUF's is reversed
        have = 1
        for d in t["dims"]:
            have *= d
        need = 1
        for d in dims:
            need *= d
        if have != need:
            raise ValueError(f"{t['name']}: {t['dims']} doesn't hold {want}")
        if t["type"] not in _FLOAT_TYPES:
            if t["type"] not in QUANT_SIZES:
                raise ValueError(f"{t['name']}: a tensor type this Phosphor doesn't know "
                                 f"({t['type']})")
            block = QUANT_SIZES[t["type"]][0]
            if dims[0] % block:
                raise ValueError(f"{t['name']}: rows of {dims[0]} don't fit its quant blocks")
        name = t["name"].encode()
        out_t.append(struct.pack("<Q", len(name)) + name + struct.pack("<I", len(dims))
                     + struct.pack(f"<{len(dims)}Q", *dims)
                     + struct.pack("<IQ", t["type"], t["offset"]))
    kept = [raw for k, raw, _ in kvs if not k.startswith(ORIG_SHAPE)]
    body = b"".join(kept)
    infos = b"".join(out_t)
    key = b"phosphor.padding"
    fixed = 24 + len(body) + len(infos) + 8 + len(key) + 4 + 8
    room = data_start - fixed
    if room < 0:
        raise ValueError("the fixed header would be longer than the original")
    pad = struct.pack("<Q", len(key)) + key + struct.pack("<I", 8) + struct.pack("<Q", room) \
        + b" " * room
    head = (b"GGUF" + struct.pack("<IQQ", version, len(tensors), len(kept) + 1)
            + body + pad + infos)
    assert len(head) == data_start, (len(head), data_start)
    with open(path, "rb") as fh:
        original = fh.read(data_start)
    backup.parent.mkdir(parents=True, exist_ok=True)
    with open(backup, "wb") as fh:
        fh.write(original)
        fh.flush()
        os.fsync(fh.fileno())
    with open(path, "r+b") as fh:
        fh.write(head)
        fh.flush()
        os.fsync(fh.fileno())
    return len(shapes)


def comfy_backup_path(model: Path) -> Path:
    return model.with_name(model.name + ".comfy-header")


# ------------------------------------------------------------------ where it runs

def parse_devices(text: str) -> list[tuple[str, str]]:
    """`sd-server --list-devices`: one 'name<TAB>description' per line."""
    out = []
    for ln in text.splitlines():
        if "\t" in ln and not ln.startswith(("load_backend", " ")):
            name, desc = ln.split("\t", 1)
            if name.strip() and name.strip().upper() != "CPU":
                out.append((name.strip(), desc.strip()))
    return out


def list_devices(exe: Path, env: dict | None = None) -> list[tuple[str, str]]:
    try:
        r = subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True,
                           timeout=30, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_devices(r.stdout + "\n" + r.stderr)


def pick_device(devices: list[tuple[str, str]], gpus: list) -> tuple[str, str]:
    """(device name, why): the fastest card that is on. Cards switched off are already
    hidden by GGML_VK_VISIBLE_DEVICES; here the name decides between what is left."""
    from . import cards, learn
    on = cards.usable([g for g in gpus if not g.integrated])
    if not devices:
        return "", "no graphics card found by stable-diffusion.cpp: the CPU draws (slowly)"
    off = {g.short.lower() for g in gpus if g not in on and g.short}
    ok = [d for d in devices if not any(o and o in d[1].lower() for o in off)] or devices

    def speed(d):
        bw = learn.gpu_bandwidth(d[1])
        return (bw is not None, bw or 0.0)
    best = max(ok, key=speed)
    return best[0], f"{best[1]} (the fastest card that is on)"


def command(exe: Path, plan: Plan, port: int, device: str = "", threads: int = 0) -> list[str]:
    args = [str(exe), "--listen-ip", "127.0.0.1", "--listen-port", str(port),
            "--diffusion-model", str(plan.model)]
    for role, got in plan.found.items():
        args += [FLAGS[role], str(got)]
    if device:
        args += ["--backend", device]
    if threads:
        args += ["-t", str(threads)]
    return args


# ------------------------------------------------------------------ the server

class EngineError(RuntimeError):
    pass


class Engine:
    """One sd-server, started for one picture model. Thread-safe enough for one CH6:
    start() and the job calls run on worker threads; stop() from anywhere."""

    def __init__(self, exe: Path, plan: Plan, port: int = DEFAULT_PORT, env: dict | None = None,
                 device: str = "", threads: int = 0, log: Callable[[str], None] | None = None):
        self.exe, self.plan, self.port = exe, plan, port
        self.env = env
        self.device = device
        self.threads = threads
        self.log = log or (lambda _line: None)
        self.proc: subprocess.Popen | None = None
        self.lines: list[str] = []
        self._lock = threading.Lock()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def argv(self) -> list[str]:
        return command(self.exe, self.plan, self.port, self.device, self.threads)

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, timeout: float = 600.0, cancel: threading.Event | None = None) -> None:
        """Start sd-server and wait until it answers. Raises EngineError."""
        env = dict(os.environ)
        env.update(self.env or {})
        if not oscompat.WINDOWS:  # Windows finds the DLLs beside the .exe by itself
            env["LD_LIBRARY_PATH"] = str(self.exe.parent) + (
                ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
        try:
            self.proc = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, errors="replace", env=env,
                                         cwd=str(self.exe.parent), **oscompat.own_group())
        except OSError as exc:
            raise EngineError(f"could not start sd-server: {exc}") from exc
        threading.Thread(target=self._read, daemon=True).start()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cancel is not None and cancel.is_set():
                self.stop()
                raise EngineError("stopped")
            if self.proc.poll() is not None:
                tail = "\n".join(self.lines[-6:])
                raise EngineError(f"sd-server stopped (exit {self.proc.returncode}):\n{tail}")
            try:
                self._get("/sdcpp/v1/capabilities", timeout=3)
                return
            except (OSError, ValueError):
                time.sleep(0.5)
        self.stop()
        raise EngineError(f"sd-server did not answer within {int(timeout)} s")

    def _read(self) -> None:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return
        for line in proc.stdout:
            line = line.rstrip()
            with self._lock:
                self.lines.append(line)
                del self.lines[:-400]
            self.log(line)

    def pid(self) -> int | None:
        return self.proc.pid if self.proc is not None else None

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    # -- http
    def _get(self, path: str, timeout: float = 10.0) -> dict:
        return self._call(path, None, timeout)

    def _call(self, path: str, body: dict | None, timeout: float = 10.0) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data,
                                     method="POST" if body is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read() or b"{}")
                msg = (detail.get("error") or {}).get("message") if isinstance(
                    detail.get("error"), dict) else detail.get("error")
            except (ValueError, OSError):
                msg = ""
            raise EngineError(f"sd-server answered HTTP {exc.code}"
                              + (f": {msg}" if msg else "")) from exc
        except (urllib.error.URLError, OSError) as exc:
            # a dropped connection usually means sd-server itself died mid-job: say why
            why = self.why_stopped(wait=3.0)
            if why:
                raise EngineError(why) from exc
            raise

    def why_stopped(self, wait: float = 0.0) -> str:
        """When sd-server has exited (waiting up to `wait` s for it), why, in words, with
        its last lines; "" while it still runs."""
        proc = self.proc
        end = time.monotonic() + wait
        while proc is not None and proc.poll() is None and time.monotonic() < end:
            time.sleep(0.2)
        if proc is None or proc.poll() is None:
            return ""
        with self._lock:
            tail = [ln for ln in self.lines[-40:] if ln.strip()]
        text = "\n".join(tail)
        if re.search(r"out of memory|cudaMalloc|OutOfDeviceMemory|failed to allocate|"
                     r"CUDA error: out", text, re.I):
            head = ("the picture engine ran out of graphics memory. Try fewer frames or a "
                    "smaller size (CH6: /frames, /size), or a smaller quant of the model")
        else:
            head = f"the picture engine stopped (exit {proc.returncode})"
        return head + (": " + " | ".join(tail[-4:]) if tail else "")

    def submit(self, req: dict, video: bool = False) -> str:
        out = self._call("/sdcpp/v1/vid_gen" if video else "/sdcpp/v1/img_gen", req, 30)
        job = out.get("id")
        if not job:
            raise EngineError(f"sd-server did not take the job: {out}")
        return job

    def job(self, job_id: str) -> dict:
        return self._get(f"/sdcpp/v1/jobs/{job_id}", timeout=30)

    def cancel(self, job_id: str) -> None:
        try:
            self._call(f"/sdcpp/v1/jobs/{job_id}/cancel", {}, 10)
        except (OSError, EngineError):
            pass


# ------------------------------------------------------------------ one request

@dataclass
class Ask:
    prompt: str
    negative: str = ""
    width: int = 0
    height: int = 0
    steps: int = 0
    cfg: float = 0.0
    seed: int = -1
    frames: int = 0  # video only
    fps: int = 0
    preview: str = "none"  # "proj": a rough picture every step, while it draws


def request(fam: Family, ask: Ask) -> dict:
    """The img_gen / vid_gen body: the family's defaults, what you asked on top."""
    d = fam.defaults
    sample = {"sample_method": d.get("sampler", "euler"),
              "sample_steps": int(ask.steps or d.get("steps", 20)),
              "guidance": {"txt_cfg": float(ask.cfg or d.get("cfg", 4.0))}}
    if d.get("flow_shift"):
        sample["flow_shift"] = float(d["flow_shift"])
    body = {"prompt": ask.prompt, "negative_prompt": ask.negative,
            "width": int(ask.width or d.get("width", 1024)),
            "height": int(ask.height or d.get("height", 1024)),
            "seed": int(ask.seed), "batch_count": 1, "sample_params": sample}
    if ask.preview and ask.preview != "none":
        body.update(preview=ask.preview, preview_interval=1)
    if fam.kind == "video":
        body.pop("batch_count")
        frames = int(ask.frames or d.get("frames", 33))
        if fam.frames:  # MiniMax-H3 takes 5, 22, 39, 56...: round up to the next one
            off, step = fam.frames
            frames = off + max(0, -(-(frames - off) // step)) * step
        # a soundtrack only fits stable-diffusion.cpp's own AVI writer (MJPEG and PCM);
        # its WebM writer needs FFmpeg for audio. Phosphor turns the AVI into WebM after.
        body.update(video_frames=frames, fps=int(d.get("fps", 16) if fam.audio
                                                 else ask.fps or d.get("fps", 16)),
                    output_format="avi" if fam.audio else "webm")
    else:
        body["output_format"] = "png"
    return body


@dataclass
class Result:
    path: Path
    kind: str  # image | video
    seconds: float
    settings: dict


def run(engine: Engine, ask: Ask, where: Path, progress=None,
        cancel: threading.Event | None = None, poll: float = 0.5) -> Result:
    """Ask for one picture or video, wait for it, save it with its settings beside it."""
    fam = engine.plan.family
    body = request(fam, ask)
    began = time.monotonic()
    job = engine.submit(body, video=fam.kind == "video")
    while True:
        if cancel is not None and cancel.is_set():
            engine.cancel(job)
            raise EngineError("stopped")
        st = engine.job(job)
        status = st.get("status")
        if progress is not None:
            progress(st)  # the whole job status: progress, and a preview when asked
        if status == "completed":
            break
        if status in ("failed", "cancelled"):
            err = st.get("error") or {}
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise EngineError(f"sd-server: {status}" + (f": {msg}" if msg else ""))
        time.sleep(poll)
    res = st.get("result") or {}
    if fam.kind == "video":
        b64 = res.get("b64_json", "")
        ext = "." + str(body.get("output_format") or "webm")
    else:
        imgs = res.get("images") or [{}]
        b64 = imgs[0].get("b64_json", "")
        ext = "." + str(res.get("output_format") or "png")
    if not b64:
        raise EngineError("sd-server finished with nothing in the result")
    data = base64.b64decode(b64)
    secs = time.monotonic() - began
    settings = {"prompt": ask.prompt, "negative_prompt": ask.negative,
                "model": engine.plan.model.name, "family": fam.key,
                "width": body["width"], "height": body["height"],
                "steps": body["sample_params"]["sample_steps"],
                "cfg": body["sample_params"]["guidance"]["txt_cfg"],
                "seed": ask.seed, "seconds": round(secs, 1),
                "engine": f"stable-diffusion.cpp {SDCPP_TAG}"}
    info = (res.get("images") or [{}])[0].get("generation_info") if fam.kind == "image" \
        else res.get("generation_info")
    if isinstance(info, dict) and "seed" in info:
        settings["seed"] = info["seed"]
    if fam.kind == "video":
        settings.update(frames=res.get("frame_count") or body.get("video_frames"),
                        fps=res.get("fps") or body.get("fps"),
                        codec="MJPEG and PCM sound in AVI" if ext == ".avi" else "VP8 in WebM")
        if ext == ".avi":
            webm = to_webm(data)
            if webm is not None:
                data, ext = webm, ".webm"
                settings["codec"] = "VP9 and Opus sound in WebM"
    path = save(data, ext, ask.prompt, where, settings)
    return Result(path, fam.kind, secs, settings)


def to_webm(avi: bytes, timeout: float = 900.0) -> bytes | None:
    """AVI (MJPEG and PCM: big, but every player reads it) to WebM with VP9 video and
    Opus sound, both open and royalty-free, with the system's ffmpeg. None when there is
    no ffmpeg or it fails: the AVI is kept then."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    import tempfile
    with tempfile.TemporaryDirectory(prefix="phosphor-video-") as tmp:
        src, dst = Path(tmp) / "in.avi", Path(tmp) / "out.webm"
        src.write_bytes(avi)
        try:
            r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i",
                                str(src), "-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0",
                                "-row-mt", "1", "-c:a", "libopus", "-b:a", "160k", str(dst)],
                               capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode != 0 or not dst.is_file() or dst.stat().st_size == 0:
            return None
        return dst.read_bytes()


def save(data: bytes, ext: str, prompt: str, where: Path, settings: dict) -> Path:
    """The picture (or video) and a .json with what made it. A PNG also carries the
    prompt inside (its text chunks), like any other Phosphor picture."""
    from . import images
    if ext == ".png":
        path = images.save(data, prompt, where, settings.get("model", ""))
    else:
        where.mkdir(parents=True, exist_ok=True)
        stem = f"phosphor-{time.strftime('%Y%m%d-%H%M%S')}-{images._slug(prompt)}"
        path = where / f"{stem}{ext}"
        n = 2
        while path.exists():
            path = where / f"{stem}-{n}{ext}"
            n += 1
        statefile.write(path, data)
    side = path.with_suffix(path.suffix + ".json")
    statefile.write_json(side, settings, indent=2)
    return path


# ------------------------------------------------------------------ the gallery

MEDIA = (".png", ".jpg", ".jpeg", ".webp", ".webm", ".mp4", ".mkv", ".avi", ".gif")
VIDEO = (".webm", ".mp4", ".mkv", ".avi")


def gallery(where: Path, limit: int = 500) -> list[Path]:
    """Pictures and videos in the folder, newest first."""
    if not where.is_dir():
        return []
    found = [p for p in where.iterdir()
             if p.is_file() and p.suffix.lower() in MEDIA and not p.name.startswith(".")]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found[:limit]


def settings_of(path: Path) -> dict:
    return statefile.read_json(path.with_suffix(path.suffix + ".json"))


def to_trash(p: Path) -> bool:
    """Move one file into the desktop's trash. Qt does it itself, the same way on GNOME,
    KDE and Windows; gio is asked where Qt can't (a folder with no trash of its own)."""
    try:
        from PySide6.QtCore import QFile
        if QFile.moveToTrash(str(p)) and not p.exists():
            return True
    except (ImportError, RuntimeError):
        pass
    gio = shutil.which("gio")
    if gio and p.exists():
        try:
            r = subprocess.run([gio, "trash", str(p)], capture_output=True, timeout=15,
                               stdin=subprocess.DEVNULL)
        except (subprocess.TimeoutExpired, OSError):
            return False
        return r.returncode == 0 and not p.exists()
    return False


def delete(path: Path, trash: bool = True) -> None:
    """Into the desktop's trash when there is one, else removed. The .json too."""
    side = path.with_suffix(path.suffix + ".json")
    for p in (path, side):
        if not p.exists():
            continue
        if trash and to_trash(p):
            continue
        p.unlink(missing_ok=True)


def wait_card_released(pid: int | None, timeout: float = 10.0) -> bool:
    """After the picture engine stops: wait until the graphics card no longer lists its
    process. A process that has exited can hold its graphics memory a moment longer, and a
    chat model loaded straight after saw a full card and ran out of memory. True when the
    card let go (or there is no nvidia-smi to ask)."""
    import shutil
    import time
    if pid is None or not shutil.which("nvidia-smi"):
        time.sleep(0.5)
        return True
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid",
                                  "--format=csv,noheader"], capture_output=True, text=True,
                                 timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return True
        if str(pid) not in out.split():
            time.sleep(0.3)  # and the memory accounting catches up
            return True
        time.sleep(0.3)
    return False
