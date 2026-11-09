# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Pictures from an image generator already running on this computer.

Phosphor doesn't draw pictures itself. When one of these answers, the model gets a
generate_image tool (TOOLS: AUTO) and /image draws one directly:

  comfyui   ComfyUI                          http://127.0.0.1:8188
  a1111     Automatic1111, Forge, SD.Next    http://127.0.0.1:7860  (started with --api)
  openai    anything with the OpenAI images API: stable-diffusion.cpp's sd-server,
            LocalAI, ...                     only where you list it in [images] servers

Prompts go only to the servers listed in [images] servers (this computer, unless you
list another one yourself), never through a proxy. Checking for a server is a single
local request with a short timeout; a server that isn't running is noticed at once.

ComfyUI needs a workflow. Without one of your own, Phosphor builds the standard
text-to-image graph around a checkpoint in ComfyUI's models/checkpoints (SD 1.5, SDXL,
Pony, Illustrious...). Flux, Qwen-Image and other GGUF image models need loaders that
graph doesn't have: build it in ComfyUI, save it with Workflow > Export (API), and set
[images] comfy_workflow to that file. Phosphor fills in the prompt (the text of the node
wired to the sampler's "positive" input, or wherever you wrote {{prompt}}) and a new seed.
"""

from __future__ import annotations

import base64
import json
import random
import re
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .config import DATA_DIR

KINDS = {"comfyui": "ComfyUI", "a1111": "Automatic1111/Forge", "openai": "OpenAI-style server"}
DEFAULT_SERVERS = ["comfyui http://127.0.0.1:8188", "a1111 http://127.0.0.1:7860"]
NEGATIVE = "blurry, low quality, deformed, watermark, signature, text"
CACHE_S = 15.0  # how long "found it" / "nothing there" is believed
_FAST = ("turbo", "lightning", "hyper", "lcm", "schnell")
_BIG = ("xl", "pony", "illustrious", "noob", "juggernaut", "flux", "sd3")

# never through a proxy: prompts stay between Phosphor and the server you listed
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ImageError(Exception):
    pass


@dataclass(frozen=True)
class Server:
    kind: str
    url: str

    @property
    def label(self) -> str:
        return KINDS.get(self.kind, self.kind)


@dataclass
class Picture:
    path: Path
    server: Server
    model: str = ""
    prompt: str = ""
    seconds: float = 0.0
    width: int = 0
    height: int = 0
    extra: dict = field(default_factory=dict)


def servers(cfg: dict) -> list[Server]:
    """[images] servers: "kind url" strings (or {kind, url} tables), in the order tried."""
    raw = (cfg.get("images") or {}).get("servers", DEFAULT_SERVERS)
    out: list[Server] = []
    for item in raw or []:
        if isinstance(item, dict):
            kind, url = str(item.get("kind", "")), str(item.get("url", ""))
        else:
            kind, _, url = str(item).strip().partition(" ")
        kind, url = kind.strip().lower(), url.strip().rstrip("/")
        if kind in ("forge", "sdnext", "automatic1111", "webui"):
            kind = "a1111"
        if kind in KINDS and url.startswith(("http://", "https://")):
            out.append(Server(kind, url))
    return out


def folder(cfg: dict) -> Path:
    """Where pictures are saved: [images] folder, else ~/Pictures/Phosphor, else
    Phosphor's data folder when there is no Pictures folder."""
    want = str((cfg.get("images") or {}).get("folder", "") or "").strip()
    if want:
        return Path(want).expanduser()
    pictures = Path.home() / "Pictures"
    return pictures / "Phosphor" if pictures.is_dir() else DATA_DIR / "images"


# ------------------------------------------------------------------ http

def _request(url: str, data: dict | None = None, timeout: float = 10.0,
             method: str | None = None) -> bytes:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Content-Type": "application/json", "Accept": "application/json, image/*"})
    try:
        with _opener.open(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise ImageError(_explain_http(exc.code, detail)) from exc
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ImageError(f"can't reach {urllib.parse.urlsplit(url).netloc} ({reason})") from exc


def _explain_http(code: int, body: str) -> str:
    try:
        j = json.loads(body)
    except ValueError:
        return f"the server said HTTP {code}: {body.strip()[:200]}"
    err = j.get("error") if isinstance(j, dict) else None
    msg = ""
    if isinstance(err, dict):
        msg = err.get("message", "") or err.get("type", "")
    elif isinstance(err, str):
        msg = err
    nodes = j.get("node_errors") if isinstance(j, dict) else None
    if isinstance(nodes, dict):
        for node in nodes.values():
            for e in node.get("errors", [])[:2]:
                msg += f" · {e.get('message', '')}: {e.get('details', '')}"
    if not msg and isinstance(j, dict):
        msg = j.get("detail") or j.get("message") or ""
    return f"the server said HTTP {code}: {str(msg).strip()[:300] or body.strip()[:200]}"


def _json(url: str, data: dict | None = None, timeout: float = 10.0):
    raw = _request(url, data, timeout)
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ImageError(f"{url} did not answer with JSON") from exc


# ------------------------------------------------------------------ finding one

def probe(server: Server, timeout: float = 0.8) -> bool:
    """Is this server up and the kind it says it is? One local GET."""
    try:
        if server.kind == "comfyui":
            j = _json(server.url + "/system_stats", timeout=timeout)
            return isinstance(j, dict) and "system" in j
        if server.kind == "a1111":
            j = _json(server.url + "/sdapi/v1/sd-models", timeout=timeout)
            return isinstance(j, list)
        try:  # openai-style: any HTTP answer from the server counts (paths differ)
            _request(server.url + "/v1/models", timeout=timeout)
        except ImageError as exc:
            return "HTTP" in str(exc)
        return True
    except ImageError:
        return False


_found: dict[tuple, tuple[float, Server | None]] = {}
_found_lock = threading.Lock()


def find(cfg: dict, fresh: bool = False) -> Server | None:
    """The first listed server that answers (remembered for CACHE_S seconds)."""
    listed = tuple(servers(cfg))
    now = time.monotonic()
    with _found_lock:
        hit = _found.get(listed)
        if hit and not fresh and now - hit[0] < CACHE_S:
            return hit[1]
    got = next((s for s in listed if probe(s)), None)
    with _found_lock:
        _found[listed] = (time.monotonic(), got)
    return got


def forget() -> None:
    with _found_lock:
        _found.clear()


# ------------------------------------------------------------------ settings

def _settings(cfg: dict, model: str) -> dict:
    c = cfg.get("images") or {}
    name = model.lower()
    fast = any(k in name for k in _FAST)
    big = any(k in name for k in _BIG)
    side = 1024 if big else 512
    return {
        "width": int(c.get("width", 0) or side),
        "height": int(c.get("height", 0) or side),
        "steps": int(c.get("steps", 0) or (6 if fast else 25)),
        "cfg_scale": float(c.get("cfg_scale", 0) or (1.5 if fast else 6.5)),
        "negative": str(c.get("negative", NEGATIVE)),
        "checkpoint": str(c.get("checkpoint", "") or ""),
        "timeout": float(c.get("timeout_s", 300) or 300),
    }


def _size(text: str, s: dict) -> None:
    """'portrait' / 'landscape' / '768x512' from the model, kept within the default area."""
    t = (text or "").lower().strip()
    m = re.fullmatch(r"(\d{3,4})\s*[x×]\s*(\d{3,4})", t)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        area = s["width"] * s["height"]
        scale = min(1.0, (area / (w * h)) ** 0.5)
        s["width"], s["height"] = [max(256, int(v * scale) // 64 * 64) for v in (w, h)]
    elif t in ("portrait", "tall", "vertical"):
        s["width"], s["height"] = s["width"] * 3 // 4 // 64 * 64, s["height"] * 4 // 3 // 64 * 64
    elif t in ("landscape", "wide", "horizontal"):
        s["width"], s["height"] = s["width"] * 4 // 3 // 64 * 64, s["height"] * 3 // 4 // 64 * 64


# ------------------------------------------------------------------ the three kinds

def _wait(fn, cancel, timeout: float, interrupt):
    """Run a blocking call on a thread so HUSH can stop it (and tell the server)."""
    box: dict = {}

    def run():
        try:
            box["ok"] = fn()
        except BaseException as exc:  # handed back below
            box["err"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    end = time.monotonic() + timeout
    while t.is_alive():
        t.join(0.2)
        if cancel is not None and cancel.is_set():
            try:
                interrupt()
            except Exception:
                pass
            raise ImageError("stopped")
        if time.monotonic() > end:
            try:
                interrupt()
            except Exception:
                pass
            raise ImageError(f"no picture after {int(timeout)} s (the server may still be "
                             "loading its model; try again in a moment)")
    if "err" in box:
        raise box["err"]
    return box["ok"]


def _for(cfg: dict, model: str, size: str) -> dict:
    s = _settings(cfg, model)
    _size(size, s)
    return s


def _a1111(server: Server, prompt: str, size: str, cfg: dict, cancel) -> tuple[bytes, str]:
    model = str((cfg.get("images") or {}).get("checkpoint", "") or "")
    if not model:
        try:
            opts = _json(server.url + "/sdapi/v1/options", timeout=5)
            model = str(opts.get("sd_model_checkpoint", "")) if isinstance(opts, dict) else ""
        except ImageError:
            pass
    s = _for(cfg, model, size)
    payload = {"prompt": prompt, "negative_prompt": s["negative"], "steps": s["steps"],
               "width": s["width"], "height": s["height"], "cfg_scale": s["cfg_scale"],
               "seed": -1, "batch_size": 1, "n_iter": 1}
    if s["checkpoint"]:
        payload["override_settings"] = {"sd_model_checkpoint": s["checkpoint"]}
        model = s["checkpoint"]
    j = _wait(lambda: _json(server.url + "/sdapi/v1/txt2img", payload, timeout=s["timeout"]),
              cancel, s["timeout"],
              lambda: _request(server.url + "/sdapi/v1/interrupt", {}, timeout=3))
    images = j.get("images") if isinstance(j, dict) else None
    if not images:
        raise ImageError("the server answered without a picture")
    return base64.b64decode(images[0].split(",", 1)[-1]), model


def _openai(server: Server, prompt: str, size: str, cfg: dict, cancel) -> tuple[bytes, str]:
    s = _for(cfg, str((cfg.get("images") or {}).get("checkpoint", "") or ""), size)
    payload = {"prompt": prompt, "n": 1, "size": f"{s['width']}x{s['height']}",
               "response_format": "b64_json"}
    if s["checkpoint"]:
        payload["model"] = s["checkpoint"]
    if s["negative"]:
        payload["negative_prompt"] = s["negative"]
    j = _wait(lambda: _json(server.url + "/v1/images/generations", payload,
                            timeout=s["timeout"]), cancel, s["timeout"], lambda: None)
    data = (j.get("data") or [{}])[0] if isinstance(j, dict) else {}
    if data.get("b64_json"):
        return base64.b64decode(data["b64_json"]), s["checkpoint"]
    url = data.get("url", "")
    if url.startswith("data:"):
        return base64.b64decode(url.split(",", 1)[-1]), s["checkpoint"]
    if url:  # only from the server we asked
        if urllib.parse.urlsplit(url).netloc not in ("", urllib.parse.urlsplit(server.url).netloc):
            raise ImageError("the server pointed at a picture on another host; not fetched")
        return _request(urllib.parse.urljoin(server.url + "/", url), timeout=30), s["checkpoint"]
    raise ImageError("the server answered without a picture")


def comfy_checkpoints(server: Server) -> list[str]:
    j = _json(server.url + "/object_info/CheckpointLoaderSimple", timeout=5)
    try:
        return list(j["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0])
    except (KeyError, IndexError, TypeError):
        return []


def comfy_default_workflow(ckpt: str, prompt: str, s: dict, seed: int) -> dict:
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": s["negative"], "clip": ["4", 1]}},
        "5": {"class_type": "EmptyLatentImage",
              "inputs": {"width": s["width"], "height": s["height"], "batch_size": 1}},
        "3": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": s["steps"], "cfg": s["cfg_scale"],
            "sampler_name": "euler", "scheduler": "normal" if s["steps"] > 8 else "sgm_uniform",
            "denoise": 1.0, "model": ["4", 0], "positive": ["6", 0],
            "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "phosphor",
                                                    "images": ["8", 0]}},
    }


def fill_workflow(wf: dict, prompt: str, s: dict, seed: int) -> dict:
    """Your exported (API format) workflow with the prompt and a fresh seed put in."""
    wf = json.loads(json.dumps(wf))
    marks = {"{{prompt}}": prompt, "{{negative}}": s["negative"], "{{seed}}": seed,
             "{{width}}": s["width"], "{{height}}": s["height"], "{{steps}}": s["steps"]}
    templated = False
    for node in wf.values():
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        for k, v in list(inputs.items()):
            if isinstance(v, str) and v in marks:
                inputs[k] = marks[v]
                templated = templated or v == "{{prompt}}"
            elif isinstance(v, str) and "{{prompt}}" in v:
                inputs[k] = v.replace("{{prompt}}", prompt)
                templated = True
    for node in wf.values():  # a new seed every time, unless you templated it
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        for k in ("seed", "noise_seed"):
            if isinstance(inputs.get(k), int):
                inputs[k] = seed
    if not templated:  # the text wired into a sampler's "positive" input
        for node in wf.values():
            inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
            ref = inputs.get("positive") or inputs.get("conditioning")
            target = wf.get(str(ref[0])) if isinstance(ref, list) and ref else None
            # Flux guidance nodes sit between the sampler and the text encoder
            for _ in range(3):
                if not isinstance(target, dict):
                    break
                tin = target.get("inputs", {})
                for key in ("text", "prompt", "clip_l", "t5xxl"):
                    if isinstance(tin.get(key), str):
                        tin[key] = prompt
                        templated = True
                if templated:
                    break
                nxt = tin.get("conditioning")
                target = wf.get(str(nxt[0])) if isinstance(nxt, list) and nxt else None
            if templated:
                break
    if not templated:
        raise ImageError("Phosphor couldn't find where the prompt goes in your workflow: "
                         "type {{prompt}} into its positive prompt box and export it again")
    return wf


def _comfy(server: Server, prompt: str, size: str, cfg: dict, cancel) -> tuple[bytes, str]:
    seed = random.randrange(2**31)
    c = cfg.get("images") or {}
    own = str(c.get("comfy_workflow", "") or "").strip()
    if own:
        s = _for(cfg, Path(own).stem, size)
        path = Path(own).expanduser()
        try:
            wf = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise ImageError(f"can't read your ComfyUI workflow {path.name}: {exc}") from exc
        if isinstance(wf, dict) and "nodes" in wf and "links" in wf:
            raise ImageError(f"{path.name} is ComfyUI's editor format; save it with "
                             "Workflow > Export (API) instead")
        wf = fill_workflow(wf, prompt, s, seed)
        model = path.stem
    else:
        ckpts = comfy_checkpoints(server)
        want = str(c.get("checkpoint", "") or "")
        ckpt = want if want in ckpts else (ckpts[0] if ckpts else "")
        if not ckpt:
            raise ImageError("ComfyUI has no checkpoint in its models/checkpoints folder. "
                             "Flux, Qwen-Image and other GGUF image models need a workflow "
                             "of your own: [images] comfy_workflow")
        s = _for(cfg, ckpt, size)
        wf = comfy_default_workflow(ckpt, prompt, s, seed)
        model = ckpt.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    client = uuid.uuid4().hex
    j = _json(server.url + "/prompt", {"prompt": wf, "client_id": client}, timeout=15)
    pid = j.get("prompt_id") if isinstance(j, dict) else None
    if not pid:
        raise ImageError("ComfyUI didn't take the job")

    def poll():
        while True:
            h = _json(server.url + "/history/" + urllib.parse.quote(pid), timeout=10)
            entry = h.get(pid) if isinstance(h, dict) else None
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    msgs = [m[1].get("exception_message", "") for m in status.get("messages", [])
                            if isinstance(m, list) and len(m) > 1 and m[0] == "execution_error"]
                    raise ImageError("ComfyUI failed: " + (msgs[0].strip()[:300] if msgs
                                                           else "see its console"))
                found = []
                for out in (entry.get("outputs") or {}).values():
                    found += out.get("images", [])
                if found:
                    best = next((i for i in found if i.get("type") == "output"), found[0])
                    q = urllib.parse.urlencode({"filename": best.get("filename", ""),
                                                "subfolder": best.get("subfolder", ""),
                                                "type": best.get("type", "output")})
                    return _request(server.url + "/view?" + q, timeout=30)
                if status.get("completed"):
                    raise ImageError("ComfyUI finished without a picture (does the "
                                     "workflow end in Save Image or Preview Image?)")
            time.sleep(0.5)

    data = _wait(poll, cancel, s["timeout"],
                 lambda: _request(server.url + "/interrupt", {}, timeout=3))
    return data, model


# ------------------------------------------------------------------ saving

def _png_text(data: bytes, items: dict) -> bytes:
    """Put tEXt chunks (the prompt) into a PNG, after IHDR, without any image library."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 33:
        return data
    chunks = b""
    for key, value in items.items():
        body = key.encode("latin-1") + b"\0" + str(value).encode("latin-1", "replace")
        chunks += (struct.pack(">I", len(body)) + b"tEXt" + body
                   + struct.pack(">I", zlib.crc32(b"tEXt" + body) & 0xffffffff))
    return data[:33] + chunks + data[33:]


def _ext(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    raise ImageError("the server sent something that isn't a picture")


def _slug(prompt: str) -> str:
    words = re.findall(r"[a-z0-9]+", prompt.lower())[:6]
    return "-".join(words)[:48] or "picture"


def save(data: bytes, prompt: str, where: Path, model: str = "") -> Path:
    ext = _ext(data)
    if ext == ".png":
        data = _png_text(data, {"Description": prompt, "Software": "Phosphor (Cate-Tech)",
                                **({"Model": model} if model else {})})
    where.mkdir(parents=True, exist_ok=True)
    stem = f"phosphor-{time.strftime('%Y%m%d-%H%M%S')}-{_slug(prompt)}"
    path = where / f"{stem}{ext}"
    n = 2
    while path.exists():
        path = where / f"{stem}-{n}{ext}"
        n += 1
    tmp = path.with_name("." + path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path


def _dims(data: bytes) -> tuple[int, int]:
    if data.startswith(b"\x89PNG") and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    return 0, 0


def generate(cfg: dict, prompt: str, *, size: str = "", server: Server | None = None,
             cancel=None) -> Picture:
    prompt = (prompt or "").strip()
    if not prompt:
        raise ImageError("say what the picture should show")
    server = server or find(cfg, fresh=True)
    if server is None:
        listed = ", ".join(f"{s.label} at {s.url}" for s in servers(cfg)) or "none listed"
        raise ImageError(f"no image server is running (looked for {listed}). Start ComfyUI, "
                         "or Forge/Automatic1111 with --api, then ask again")
    started = time.monotonic()
    make = {"comfyui": _comfy, "a1111": _a1111}.get(server.kind, _openai)
    data, model = make(server, prompt, size, cfg, cancel)
    path = save(data, prompt, folder(cfg), model)
    w, h = _dims(data)
    return Picture(path, server, model, prompt, time.monotonic() - started, w, h)
