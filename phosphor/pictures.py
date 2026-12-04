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
USER_AGENT = "Phosphor (local AI front-end)"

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
    return None


def install_engine(backend: str = "vulkan", progress: Callable[[int, int], None] | None = None,
                   cancel: threading.Event | None = None, timeout: float = 60.0) -> Path:
    """Download the pinned sd.cpp release, check its SHA-256, unpack it. Returns sd-server.
    Raises OSError with a readable message."""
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
    part.replace(dest)


def missing_libraries(exe: Path) -> list[str]:
    """System libraries sd-server needs and can't find (ldd says 'not found')."""
    try:
        r = subprocess.run(["ldd", str(exe)], capture_output=True, text=True, timeout=15,
                           env=dict(os.environ, LD_LIBRARY_PATH=str(exe.parent)))
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({ln.split("=>")[0].strip() for ln in r.stdout.splitlines()
                   if "not found" in ln})


# Rocky / Fedora package for each library sd-server may miss
PACKAGES = {"libgomp.so.1": "libgomp", "libvulkan.so.1": "vulkan-loader"}


# ------------------------------------------------------------------ families and parts

@dataclass(frozen=True)
class Part:
    role: str  # llm | vae | t5xxl
    title: str
    repo: str
    filename: str
    size_mb: int
    license: str
    sha256: str
    find: str  # regex (lowercase file name) for a copy already on disk
    note: str = ""
    avoid: str = r"mmproj"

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


@dataclass(frozen=True)
class Family:
    key: str  # sd.cpp's recipe name
    title: str
    kind: str  # image | video
    parts: tuple  # Part, one per role
    defaults: dict = field(default_factory=dict)
    tested: bool = True
    note: str = ""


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

# The SHA-256 prefixes above are what Hugging Face listed when this was written; the
# download itself is checked against the full SHA-256 Hugging Face reports (getmodel).

FAMILIES = {
    "z-image": Family("z-image", "Z-Image", "image", (_QWEN3_4B, _FLUX_AE),
                      {"steps": 20, "cfg": 4.0, "width": 1024, "height": 1024,
                       "sampler": "euler"}),
    "z-image-turbo": Family("z-image-turbo", "Z-Image Turbo", "image", (_QWEN3_4B, _FLUX_AE),
                            {"steps": 9, "cfg": 1.0, "width": 1024, "height": 1024,
                             "sampler": "euler"}),
    "qwen-image-21": Family("qwen-image-21", "Qwen Image 2.1", "image",
                            (_QWEN3VL_8B, _QWEN21_VAE),
                            {"steps": 20, "cfg": 1.0, "width": 1024, "height": 1024,
                             "sampler": "euler"}),
    "qwen-image": Family("qwen-image", "Qwen Image", "image", (_QWEN25VL_7B, _QWEN_VAE),
                         {"steps": 20, "cfg": 4.0, "width": 1024, "height": 1024,
                          "sampler": "euler", "flow_shift": 3.0}),
    "wan22-ti2v-5b": Family("wan22-ti2v-5b", "Wan 2.2 TI2V 5B", "video", (_UMT5, _WAN22_VAE),
                            {"steps": 20, "cfg": 5.0, "width": 832, "height": 480,
                             "sampler": "euler", "flow_shift": 5.0, "frames": 33, "fps": 16},
                            tested=False,
                            note="video: not yet tried on a real card here"),
}


def family_of(arch: str, filename: str) -> Family | None:
    """Which family a picture or video model belongs to, from its header's architecture
    and its file name. None: not one Phosphor knows how to run."""
    a = (arch or "").lower()
    n = Path(filename or "").name.lower()
    turbo = "turbo" in n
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
            lines.append(f"  {p.local_name}  {p.size_mb / 1000:.1f} GB  {p.repo}  [{p.license}]")
            lines.append(f"    {p.note}")
        return "\n".join(lines)


def plan_for(model: Path, arch: str, folders: list[Path]) -> Plan | None:
    fam = family_of(arch, model.name)
    if fam is None:
        return None
    plan = Plan(model=model, family=fam)
    for part in fam.parts:
        got = find_part(part, folders, skip=str(model))
        if got is None:
            plan.missing.append(part)
        else:
            plan.found[part.role] = got
    return plan


def download_part(part: Part, folders: list[Path], progress=None, cancel=None) -> Path:
    from . import getmodel
    return getmodel.download(part, parts_folder(folders), progress=progress, cancel=cancel,
                             local_name=part.local_name)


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
    for part in plan.family.parts:
        got = plan.found.get(part.role)
        if got is not None:
            args += [f"--{part.role}", str(got)]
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
        env["LD_LIBRARY_PATH"] = str(self.exe.parent) + (
            ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
        try:
            self.proc = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, errors="replace", env=env,
                                         cwd=str(self.exe.parent), start_new_session=True)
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
        body.update(video_frames=int(ask.frames or d.get("frames", 33)),
                    fps=int(ask.fps or d.get("fps", 16)), output_format="webm")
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
        ext = ".webm"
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
                        fps=res.get("fps") or body.get("fps"), codec="VP8 in WebM")
    path = save(data, ext, ask.prompt, where, settings)
    return Result(path, fam.kind, secs, settings)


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
        tmp = path.with_name("." + path.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    side = path.with_suffix(path.suffix + ".json")
    side.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return path


# ------------------------------------------------------------------ the gallery

MEDIA = (".png", ".jpg", ".jpeg", ".webp", ".webm", ".mp4", ".mkv", ".gif")
VIDEO = (".webm", ".mp4", ".mkv")


def gallery(where: Path, limit: int = 500) -> list[Path]:
    """Pictures and videos in the folder, newest first."""
    if not where.is_dir():
        return []
    found = [p for p in where.iterdir()
             if p.is_file() and p.suffix.lower() in MEDIA and not p.name.startswith(".")]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found[:limit]


def settings_of(path: Path) -> dict:
    side = path.with_suffix(path.suffix + ".json")
    try:
        return json.loads(side.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def delete(path: Path, trash: bool = True) -> None:
    """Into the desktop's trash when there is one (gio), else removed. The .json too."""
    side = path.with_suffix(path.suffix + ".json")
    for p in (path, side):
        if not p.exists():
            continue
        if trash and shutil.which("gio"):
            r = subprocess.run(["gio", "trash", str(p)], capture_output=True, timeout=15)
            if r.returncode == 0:
                continue
        p.unlink(missing_ok=True)
