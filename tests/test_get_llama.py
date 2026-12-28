# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""scripts/get-llama.sh picks the right llama.cpp build (fake nvidia-smi, dry run)."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "get-llama.sh"


def choice(tmp_path, want="auto", driver=None, cap=None, vulkan=False, rocm=False, amd=None):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    smi = bin_dir / "nvidia-smi"
    if driver is not None:
        smi.write_text("#!/bin/sh\ncase \"$*\" in\n"
                       f"  *driver_version*) echo {driver}.65.06 ;;\n"
                       f"  *compute_cap*) printf '{cap}\\n' ;;\nesac\n")
        smi.chmod(0o755)
    elif smi.exists():
        smi.unlink()
    ldc = bin_dir / "ldconfig"
    libs = (["libvulkan.so.1"] if vulkan else []) + (
        ["libamdhip64.so.7", "libhipblas.so.3", "librocblas.so.5"] if rocm else [])
    ldc.write_text("#!/bin/sh\n" + "".join(f"echo '\t{n} (libc6,x86-64) => /usr/lib64/{n}'\n"
                                           for n in libs) + "true\n")
    ldc.chmod(0o755)
    sysroot = tmp_path / "sys"
    nodes = sysroot / "class/kfd/kfd/topology/nodes"
    nodes.mkdir(parents=True, exist_ok=True)
    (nodes / "0").mkdir(exist_ok=True)
    (nodes / "0" / "properties").write_text("gfx_target_version 0\n")
    if amd:
        (nodes / "1").mkdir(exist_ok=True)
        (nodes / "1" / "properties").write_text(f"gfx_target_version {amd}\n")
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "PHOSPHOR_LLAMA_DRYRUN": "1",
           "PHOSPHOR_DATA": str(tmp_path / "data"), "HOME": str(tmp_path),
           "PHOSPHOR_SYS": str(sysroot)}
    r = subprocess.run(["bash", str(SCRIPT), want], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


@pytest.mark.skipif(os.uname().machine != "x86_64", reason="asset names checked for x64")
@pytest.mark.parametrize("args,expect", [
    (dict(driver=580, cap="8.9"), "cuda-13.5 llama-b12977-bin-ubuntu-cuda-13.5-x64.tar.gz"),
    (dict(driver=580, cap="8.9\n6.1"), "cuda-12.8 llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz"),
    (dict(driver=575, cap="7.5"), "cuda-12.8 llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz"),
    (dict(driver=550, cap="8.6", vulkan=True), "vulkan llama-b12977-bin-ubuntu-vulkan-x64.tar.gz"),
    (dict(vulkan=True), "vulkan llama-b12977-bin-ubuntu-vulkan-x64.tar.gz"),
    (dict(), "cpu llama-b12977-bin-ubuntu-x64.tar.gz"),
    (dict(want="rocm", rocm=True), "rocm llama-b12977-bin-ubuntu-rocm-10.0-x64.tar.gz"),
    # ROCm installed and an AMD card: auto picks it; NVIDIA beside it still wins
    (dict(rocm=True, amd=120001, vulkan=True), "rocm llama-b12977-bin-ubuntu-rocm-10.0-x64.tar.gz"),
    (dict(rocm=True, amd=120001, vulkan=True, driver=580, cap="8.9"),
     "cuda-13.5 llama-b12977-bin-ubuntu-cuda-13.5-x64.tar.gz"),
    # an AMD card without ROCm, or ROCm without an AMD card: Vulkan
    (dict(amd=110000, vulkan=True), "vulkan llama-b12977-bin-ubuntu-vulkan-x64.tar.gz"),
    (dict(rocm=True, vulkan=True), "vulkan llama-b12977-bin-ubuntu-vulkan-x64.tar.gz"),
    (dict(want="vulkan", driver=580, cap="8.9"), "vulkan llama-b12977-bin-ubuntu-vulkan-x64.tar.gz"),
])
def test_build_choice(tmp_path, args, expect):
    rc, out, _ = choice(tmp_path, **args)
    assert rc == 0 and out == expect


def test_cuda_wanted_without_a_new_enough_driver_falls_back(tmp_path):
    rc, out, err = choice(tmp_path, want="cuda", driver=535, cap="8.6")
    assert rc == 0 and out.startswith("vulkan") and "570+ needed" in err


def test_unknown_build_is_refused(tmp_path):
    rc, out, err = choice(tmp_path, want="metal")
    assert rc == 2 and "unknown build" in err


def test_rocm_wanted_without_its_runtime_says_how_and_uses_vulkan(tmp_path):
    rc, out, err = choice(tmp_path, want="rocm", vulkan=True, amd=110000)
    assert rc == 0 and out.startswith("vulkan ")
    assert "epel-release" in err and "rocblas" in err and "render" in err
