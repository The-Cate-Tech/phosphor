# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""scripts/get-llama.sh picks the right llama.cpp build (fake nvidia-smi, dry run)."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "get-llama.sh"


def choice(tmp_path, want="auto", driver=None, cap=None, vulkan=False):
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
    ldc.write_text("#!/bin/sh\n" + ("echo '\tlibvulkan.so.1 (libc6,x86-64) => /usr/lib/libvulkan.so.1'\n"
                                    if vulkan else "true\n"))
    ldc.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "PHOSPHOR_LLAMA_DRYRUN": "1",
           "PHOSPHOR_DATA": str(tmp_path / "data"), "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(SCRIPT), want], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


@pytest.mark.skipif(os.uname().machine != "x86_64", reason="asset names checked for x64")
@pytest.mark.parametrize("args,expect", [
    (dict(driver=580, cap="8.9"), "cuda-13.5 llama-b12774-bin-ubuntu-cuda-13.5-x64.tar.gz"),
    (dict(driver=580, cap="8.9\n6.1"), "cuda-12.8 llama-b12774-bin-ubuntu-cuda-12.8-x64.tar.gz"),
    (dict(driver=575, cap="7.5"), "cuda-12.8 llama-b12774-bin-ubuntu-cuda-12.8-x64.tar.gz"),
    (dict(driver=550, cap="8.6", vulkan=True), "vulkan llama-b12774-bin-ubuntu-vulkan-x64.tar.gz"),
    (dict(vulkan=True), "vulkan llama-b12774-bin-ubuntu-vulkan-x64.tar.gz"),
    (dict(), "cpu llama-b12774-bin-ubuntu-x64.tar.gz"),
    (dict(want="rocm"), "rocm llama-b12774-bin-ubuntu-rocm-10.0-x64.tar.gz"),
    (dict(want="vulkan", driver=580, cap="8.9"), "vulkan llama-b12774-bin-ubuntu-vulkan-x64.tar.gz"),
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
