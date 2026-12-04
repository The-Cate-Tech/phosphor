#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Gather everything Phosphor would otherwise download, so it installs and runs on a
computer with no internet at all.

    python3 scripts/offline_packs.py fetch PACK DEST     download one pack into DEST/offline
    python3 scripts/offline_packs.py fetch PACK DEST TEXT   only files whose name has TEXT
    python3 scripts/offline_packs.py parts DEST OUT NAME VERSION   cut into <2 GB tar parts
    python3 scripts/offline_packs.py list                what each pack holds

Packs (each unpacks into the same phosphor-<version>/ folder; install.sh uses whatever
is there):

    core      Kokoro (every ONNX variant, every voice), the Piper voice, Whisper tiny.en,
              base.en and small.en. The Python packages come from `wheels` (below).
    whisper   every other Whisper model: tiny, base, small, medium(.en), large-v3,
              large-v3-turbo, distil-large-v3
    engines   llama.cpp (CUDA 13 and 12 with NVIDIA's runtime, Vulkan, ROCm, CPU, and its
              source) and stable-diffusion.cpp (Vulkan, CPU, and its source)
    pictures  the text encoders and VAEs for Z-Image, Qwen Image 2.1 and MiniMax-H3
    wheels    every Python package (Python 3.12 and 3.13), Whisper's GPU libraries too
    starter   a first chat model: Gemma 4 E4B heretic (5.3 GB) with its vision file

Every file is checked against its publisher's SHA-256 (Hugging Face's LFS hash, or a
hash taken here and written to SHA256SUMS for GitHub downloads). MANIFEST.tsv in each
pack folder lists file, size, SHA-256, source and licence.

Licences: everything is free to share except where MANIFEST says otherwise. NVIDIA's
CUDA runtime (engines) may be passed on with the software that uses it under NVIDIA's
terms; Qwen Image 2.1's VAE is research-only (non-commercial); MiniMax-H3's VAEs carry
MiniMax's community licence. Keep those packs to your own machines unless you have read
the terms.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HF = "https://huggingface.co"
GH = "https://github.com"
UA = {"User-Agent": "Phosphor (offline pack builder)"}

LLAMA_BUILD = "b12977"  # the build get-llama.sh pins (Qwen 4 needs b12969 or newer)
SDCPP_TAG = "master-995-fd21ecf"

WHISPER = {  # name -> Hugging Face repo (faster-whisper's own table)
    "tiny.en": "Systran/faster-whisper-tiny.en", "base.en": "Systran/faster-whisper-base.en",
    "small.en": "Systran/faster-whisper-small.en", "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base", "small": "Systran/faster-whisper-small",
    "medium.en": "Systran/faster-whisper-medium.en", "medium": "Systran/faster-whisper-medium",
    "large-v3": "Systran/faster-whisper-large-v3",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
}
CORE_WHISPER = ("tiny.en", "base.en", "small.en")


def hf_files(repo: str) -> list[dict]:
    req = urllib.request.Request(f"{HF}/api/models/{repo}?blobs=true", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    return [{"name": s["rfilename"], "size": s.get("size") or 0,
             "sha256": (s.get("lfs") or {}).get("sha256", "")} for s in data["siblings"]]


def fetch(url: str, dest: Path, sha256: str = "", tries: int = 4) -> str:
    """Download url to dest (resuming), check sha256 when given; return the SHA-256."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and sha256 and _sha(dest) == sha256:
        return sha256
    part = dest.with_name(dest.name + ".part")
    for attempt in range(tries):
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(url, headers={**UA, **({"Range": f"bytes={have}-"}
                                                            if have else {})})
        try:
            with urllib.request.urlopen(req, timeout=120) as r, \
                    open(part, "ab" if have and r.status == 206 else "wb") as fh:
                while True:
                    chunk = r.read(8 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
            break
        except OSError as exc:
            print(f"  retry {attempt + 1} for {dest.name}: {exc}", flush=True)
            time.sleep(5 * (attempt + 1))
    else:
        raise OSError(f"could not download {url}")
    got = _sha(part)
    if sha256 and got != sha256:
        part.unlink()
        raise OSError(f"{dest.name}: checksum doesn't match ({got} != {sha256})")
    part.replace(dest)
    return got


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(16 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Pack:
    def __init__(self, root: Path):
        self.root = root  # phosphor-<version>/offline
        self.rows: list[tuple] = []

    def hf(self, repo: str, want, to: str, licence: str) -> None:
        """Files of a Hugging Face repo; want(name) -> local name under `to`, or None."""
        for f in hf_files(repo):
            local = want(f["name"])
            if not local:
                continue
            dest = self.root / to / local
            print(f"  {repo}/{f['name']}  ({f['size'] / 1e6:.0f} MB)", flush=True)
            sha = fetch(f"{HF}/{repo}/resolve/main/{f['name']}", dest, f["sha256"])
            self.rows.append((dest.relative_to(self.root), f["size"] or dest.stat().st_size,
                              sha, f"{HF}/{repo}", licence))

    def url(self, url: str, to: str, licence: str) -> Path:
        dest = self.root / to
        print(f"  {url}", flush=True)
        sha = fetch(url, dest)
        self.rows.append((dest.relative_to(self.root), dest.stat().st_size, sha, url, licence))
        return dest

    def git_source(self, repo: str, tag: str, to: str, licence: str) -> None:
        """A release's source code, made with git (works where GitHub's archive links don't)."""
        import tempfile
        dest = self.root / to
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", tag,
                            f"{GH}/{repo}", tmp + "/src"], check=True)
            prefix = Path(to).name.replace("-source.tar.gz", "") + "/"
            with open(dest, "wb") as out:
                subprocess.run(["git", "-C", tmp + "/src", "archive", "--format=tar.gz",
                                f"--prefix={prefix}", "HEAD"], check=True, stdout=out)
        self.rows.append((dest.relative_to(self.root), dest.stat().st_size, _sha(dest),
                          f"{GH}/{repo}/tree/{tag}", licence))

    def write(self, name: str) -> None:
        with open(self.root / f"MANIFEST-{name}.tsv", "w") as fh:
            fh.write("file\tbytes\tsha256\tsource\tlicence\n")
            for row in self.rows:
                fh.write("\t".join(str(x) for x in row) + "\n")


def whisper_files(name: str):
    keep = {"model.bin", "config.json", "tokenizer.json", "vocabulary.txt",
            "vocabulary.json", "preprocessor_config.json"}
    return lambda f: f"{name}/{f}" if f in keep else None


def pack_core(p: Pack) -> None:
    p.hf("onnx-community/Kokoro-82M-v1.0-ONNX",
         lambda f: f"kokoro/{Path(f).name}" if f.startswith("onnx/")
         else f"kokoro/voices/{Path(f).name}" if f.startswith("voices/") else None,
         "voices", "Apache-2.0")
    p.hf("rhasspy/piper-voices",
         lambda f: Path(f).name if f.startswith("en/en_US/libritts_r/medium/")
         and f.endswith((".onnx", ".onnx.json")) else None, "voices", "MIT (voice: CC BY 4.0)")
    for name in CORE_WHISPER:
        p.hf(WHISPER[name], whisper_files(name), "whisper", "MIT")


def pack_whisper(p: Pack) -> None:
    for name, repo in WHISPER.items():
        if name not in CORE_WHISPER:
            p.hf(repo, whisper_files(name), "whisper", "MIT")


def pack_engines(p: Pack) -> None:
    b, rel = LLAMA_BUILD, f"{GH}/ggml-org/llama.cpp/releases/download/{LLAMA_BUILD}"
    for name in (f"llama-{b}-bin-ubuntu-cuda-13.5-x64.tar.gz",
                 f"cudart-llama-{b}-bin-ubuntu-cuda-13.5-x64.tar.gz",
                 f"llama-{b}-bin-ubuntu-cuda-12.8-x64.tar.gz",
                 f"cudart-llama-{b}-bin-ubuntu-cuda-12.8-x64.tar.gz",
                 f"llama-{b}-bin-ubuntu-vulkan-x64.tar.gz",
                 f"llama-{b}-bin-ubuntu-rocm-10.0-x64.tar.gz",
                 f"llama-{b}-bin-ubuntu-x64.tar.gz"):
        p.url(f"{rel}/{name}", f"llama.cpp/{b}/{name}",
              "NVIDIA CUDA runtime terms" if name.startswith("cudart") else "MIT")
    p.git_source("ggml-org/llama.cpp", b, f"llama.cpp/{b}/llama.cpp-{b}-source.tar.gz", "MIT")
    _sums(p.root / "llama.cpp" / b)
    srel = f"{GH}/leejet/stable-diffusion.cpp/releases/download/{SDCPP_TAG}"
    for name in ("sd-master-fd21ecf-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip",
                 "sd-master-fd21ecf-bin-Linux-Ubuntu-24.04-x86_64.zip"):
        p.url(f"{srel}/{name}", f"stable-diffusion.cpp/{SDCPP_TAG}/{name}", "MIT")
    p.git_source("leejet/stable-diffusion.cpp", SDCPP_TAG,
                 f"stable-diffusion.cpp/{SDCPP_TAG}/stable-diffusion.cpp-{SDCPP_TAG}-source.tar.gz",
                 "MIT")


def _sums(folder: Path) -> None:
    lines = [f"{_sha(f)}  {f.name}" for f in sorted(folder.iterdir())
             if f.is_file() and f.name != "SHA256SUMS"]
    (folder / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def pack_pictures(p: Pack) -> None:
    one = lambda wanted: (lambda f: Path(f).name if f == wanted else None)  # noqa: E731
    p.hf("unsloth/Qwen3-4B-Instruct-2507-GGUF", one("Qwen3-4B-Instruct-2507-Q8_0.gguf"),
         "picture-parts", "Apache-2.0")
    p.hf("Comfy-Org/Z-Image-Turbo", one("split_files/vae/ae.safetensors"), "picture-parts",
         "Apache-2.0")
    p.hf("Qwen/Qwen3-VL-8B-Instruct-GGUF", one("Qwen3VL-8B-Instruct-Q4_K_M.gguf"),
         "picture-parts", "Apache-2.0")
    p.hf("Comfy-Org/Qwen-Image-2.1", one("vae/qwen_image_2.1_vae_bf16.safetensors"),
         "picture-parts", "Qwen research licence (non-commercial)")
    p.hf("NicoLab28/ClipProj-MiniMax-H3", one("mmh3-8b-ClipProj-v3.1.safetensors"),
         "picture-parts", "MIT")
    for f in ("vae/minimax_h3_video_vae_fp16.safetensors",
              "vae/minimax_h3_audio_vae_fp32.safetensors"):
        p.hf("Comfy-Org/MiniMax-H3", one(f), "picture-parts", "MiniMax-H3 Community License")


# Gemma 4 E4B with its refusals removed (heretic): 5.3 GB, fast on an 8 GB card or a
# processor alone, sees pictures (the mmproj file). Apache-2.0, like Gemma 4 itself.
STARTER_REPO = "llmfan46/gemma-4-E4B-it-ultra-uncensored-heretic-GGUF"
STARTER_FILES = ("gemma-4-E4B-it-ultra-uncensored-heretic-Q4_K_M.gguf",
                 "gemma-4-E4B-it-mmproj-BF16.gguf")


def pack_starter(p: Pack) -> None:
    stem = "gemma-4-E4B-heretic"
    p.hf(STARTER_REPO, lambda f: f"{stem}/{f}" if f in STARTER_FILES else None,
         "models", "Apache-2.0")


PYTHONS = ("3.12", "3.13")  # Rocky/RHEL 10 and Debian/Ubuntu/Fedora of 2026
PLATFORMS = ("manylinux_2_39_x86_64", "manylinux_2_35_x86_64", "manylinux_2_34_x86_64",
             "manylinux_2_28_x86_64", "manylinux_2_27_x86_64", "manylinux_2_17_x86_64",
             "manylinux2014_x86_64", "linux_x86_64")
GPU_WHISPER = ("nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*")  # install.sh --gpu-whisper


def _requirements() -> list[str]:
    import tomllib
    root = Path(__file__).resolve().parents[1]
    deps = tomllib.loads((root / "pyproject.toml").read_text())["project"]["dependencies"]
    build = tomllib.loads((root / "pyproject.toml").read_text())["build-system"]["requires"]
    return [d.split("#")[0].strip() for d in deps] + list(build) + ["pip", "wheel"]


def pack_wheels(p: Pack) -> None:
    """Every Python package Phosphor installs, for each Python above: install.sh then runs
    pip with --no-index, never touching PyPI."""
    dest = p.root / "wheels"
    dest.mkdir(parents=True, exist_ok=True)
    for py in PYTHONS:
        args = [sys.executable, "-m", "pip", "download", "--quiet", "--dest", str(dest),
                "--only-binary=:all:", "--implementation", "cp", "--python-version", py]
        for plat in PLATFORMS:
            args += ["--platform", plat]
        print(f"  Python {py}: Phosphor's packages", flush=True)
        subprocess.run(args + _requirements(), check=True)
        print(f"  Python {py}: Whisper's GPU libraries (install.sh --gpu-whisper)", flush=True)
        subprocess.run(args + list(GPU_WHISPER), check=True)
    for f in sorted(dest.glob("*.whl")):
        p.rows.append((f.relative_to(p.root), f.stat().st_size, _sha(f), "https://pypi.org",
                       "see each package (THIRD-PARTY.md)"))


PACKS = {"wheels": pack_wheels, "core": pack_core, "whisper": pack_whisper, "engines": pack_engines,
         "pictures": pack_pictures, "starter": pack_starter}


def make_parts(pack_dir: Path, out: Path, name: str, version: str,
               limit: int = 1900 << 20) -> list[Path]:
    """Cut a fetched pack into tar files of at most `limit` bytes each, every path under
    phosphor-<version>/offline/ so they all unpack into the release's folder. A file
    bigger than a part goes in pieces (NAME.000, NAME.001 ...), which install.sh joins
    and checks against the MANIFEST. Each part is complete on its own: losing one means
    fetching that one again, nothing else."""
    import tarfile
    src = Path(pack_dir) / "offline"
    out.mkdir(parents=True, exist_ok=True)
    prefix = f"phosphor-{version}/offline"
    items: list[tuple[Path, str, int, int]] = []  # (file, name in tar, offset, length)
    for f in sorted(p for p in src.rglob("*") if p.is_file() and not p.name.endswith(".part")):
        rel = f.relative_to(src).as_posix()
        size = f.stat().st_size
        if size <= limit - (1 << 20):
            items.append((f, f"{prefix}/{rel}", 0, size))
        else:
            piece = limit - (1 << 20)
            for i, off in enumerate(range(0, size, piece)):
                items.append((f, f"{prefix}/{rel}.{i:03d}", off, min(piece, size - off)))
    parts: list[Path] = []
    cur: tarfile.TarFile | None = None
    used = 0

    def open_next():
        nonlocal cur, used
        if cur is not None:
            cur.close()
        path = out / f"phosphor-{version}-offline-{name}-{len(parts) + 1:02d}.tar"
        parts.append(path)
        cur, used = tarfile.open(path, "w", format=tarfile.GNU_FORMAT), 0
    for f, arc, off, length in items:
        if cur is None or used + length + 4096 > limit:
            open_next()
        info = tarfile.TarInfo(arc)
        info.size, info.mode, info.mtime = length, 0o644, int(f.stat().st_mtime)
        with open(f, "rb") as fh:
            fh.seek(off)
            cur.addfile(info, _Window(fh, length))
        used += length + 1024
    if cur is not None:
        cur.close()
    return parts


class _Window:
    """A file read from `start` for `length` bytes, for tarfile.addfile."""
    def __init__(self, fh, length: int):
        self.fh, self.left = fh, length

    def read(self, n: int = -1) -> bytes:
        if self.left <= 0:
            return b""
        n = self.left if n < 0 else min(n, self.left)
        data = self.fh.read(n)
        self.left -= len(data)
        return data


def main(argv: list[str]) -> int:
    if len(argv) >= 1 and argv[0] == "parts":
        # parts PACKDIR OUTDIR NAME VERSION
        made = make_parts(Path(argv[1]), Path(argv[2]), argv[3], argv[4])
        for m in made:
            print(f"{m.name}  {m.stat().st_size / 1e9:.2f} GB")
        return 0
    if len(argv) >= 1 and argv[0] == "list":
        print(__doc__)
        return 0
    if len(argv) not in (3, 4) or argv[0] != "fetch" or argv[1] not in PACKS:
        print(__doc__)
        return 2
    root = Path(argv[2]).expanduser() / "offline"
    pack = Pack(root)
    only = argv[3] if len(argv) > 3 else ""  # a part of a file name: fetch just those
    if only:
        real_hf = pack.hf
        pack.hf = lambda repo, want, to, lic: real_hf(
            repo, lambda f: want(f) if only in f else None, to, lic)
    PACKS[argv[1]](pack)
    pack.write(argv[1])
    print(f"{argv[1]}: {len(pack.rows)} files, "
          f"{sum(r[1] for r in pack.rows) / 1e9:.1f} GB in {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
