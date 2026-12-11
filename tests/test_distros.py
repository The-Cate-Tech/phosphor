# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Debian, Ubuntu, Mint, Rocky, Fedora, Arch and openSUSE: the installer and Phosphor's
hints name the right package for each (0.18.7). Checked by hand in clean Debian 12,
Ubuntu 24.04, Rocky 9, Rocky 10 and Arch containers; these keep it that way."""

import re
import subprocess
from pathlib import Path

import pytest

from phosphor import hardware

ROOT = Path(__file__).parent.parent
INSTALL = (ROOT / "install.sh").read_text()
GET_LLAMA = (ROOT / "scripts" / "get-llama.sh").read_text()


@pytest.mark.parametrize("pm,pdf,audio,llama", [
    ("dnf", "sudo dnf install poppler-utils", "sudo dnf install pipewire-utils",
     "sudo dnf install libgomp vulkan-loader"),
    ("apt", "sudo apt install poppler-utils", "sudo apt install pulseaudio-utils",
     "sudo apt install libgomp1 libvulkan1"),
    ("pacman", "sudo pacman -S poppler", "sudo pacman -S pipewire-audio",
     "sudo pacman -S gcc-libs vulkan-icd-loader"),
    ("zypper", "sudo zypper install poppler-tools", "sudo zypper install pulseaudio-utils",
     "sudo zypper install libgomp1 libvulkan1"),
])
def test_each_package_manager_gets_its_own_names(pm, pdf, audio, llama):
    assert hardware.install_hint("pdftotext", pm=pm) == pdf
    assert hardware.install_hint("audio", pm=pm) == audio
    assert hardware.install_hint("libgomp.so.1", "libvulkan.so.1", pm=pm) == llama


def test_image_based_systems_get_rpm_ostree():
    hint = hardware.install_hint("espeak-ng", pm="rpm-ostree")
    assert hint.startswith("rpm-ostree install espeak-ng") and "reboot" in hint


def test_an_unknown_system_gets_a_name_not_a_command():
    assert hardware.install_hint("pdftotext", pm="") == \
        "install poppler-utils with your package manager"


def test_a_library_with_no_known_package_is_named_not_guessed():
    assert hardware.install_hint("libGL.so.1", pm="apt") == \
        "install the packages that provide libGL.so.1"
    assert hardware.install_hint("libxcb-cursor.so.0", "libGL.so.1", pm="apt") == \
        "sudo apt install libxcb-cursor0"


def test_package_manager_by_what_is_installed(monkeypatch):
    monkeypatch.setattr(hardware.os.path, "exists", lambda p: False)
    monkeypatch.setattr(hardware.shutil, "which", lambda e: "/usr/bin/x" if e == "pacman" else None)
    assert hardware.package_manager() == "pacman"
    monkeypatch.setattr(hardware.shutil, "which", lambda e: "/usr/bin/x" if e == "apt-get" else None)
    assert hardware.package_manager() == "apt"
    monkeypatch.setattr(hardware.os.path, "exists", lambda p: p == "/run/ostree-booted")
    assert hardware.package_manager() == "rpm-ostree"


def test_no_message_still_says_dnf_only():
    """Before 0.18.7 three messages told every system to run dnf."""
    for f in ("phosphor/reader.py", "phosphor/plugins/tts_espeak.py", "phosphor/ui/picturech.py"):
        assert "sudo dnf install" not in (ROOT / f).read_text(), f


# ------------------------------------------------------------------ install.sh

def _pkg_install_shell(tmp_path, uid0=False):
    """install.sh's sudo setup and pkg_install, run alone with a fake apt-get and sudo."""
    start = INSTALL.index("SUDO=sudo")
    end = INSTALL.index('say "Checking Python')
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    for tool in ("apt-get", "sudo"):
        f = bin_dir / tool
        if tool == "sudo":
            f.write_text(f'#!/bin/sh\necho "sudo $*" >> {log}\nexec "$@"\n')
        else:
            f.write_text(f'#!/bin/sh\necho "apt-get $*" >> {log}\n')
        f.chmod(0o755)
    idfake = bin_dir / "id"
    idfake.write_text("#!/bin/sh\necho " + ("0" if uid0 else "1000") + "\n")
    idfake.chmod(0o755)
    script = INSTALL[start:end] + ('pkg_install python3 "python3-venv python3.12-venv" python python3\n'
                                   'pkg_install a b c d\n')
    env = {"PATH": str(bin_dir)}  # only the fakes: a real dnf or apt-get must not be found
    r = subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, env=env)
    return r, (log.read_text() if log.exists() else "")


def test_apt_refreshes_its_lists_once_then_installs_every_name(tmp_path):
    r, log = _pkg_install_shell(tmp_path)
    lines = [ln for ln in log.splitlines() if ln.startswith("apt-get")]
    assert r.returncode == 0, r.stderr
    assert lines == ["apt-get update -qq", "apt-get install -y python3-venv python3.12-venv",
                     "apt-get install -y b"]


def test_root_needs_no_sudo(tmp_path):
    r, log = _pkg_install_shell(tmp_path, uid0=True)
    assert r.returncode == 0 and "sudo" not in log and "apt-get install -y b" in log


def test_venv_is_checked_with_ensurepip():
    """Debian's python3 imports venv without python3-venv, then can't make one."""
    assert "import venv, ensurepip" in INSTALL
    assert re.search(r"python3-venv python\$pyver-venv", INSTALL)


def test_pw_cat_counts_only_with_raw():
    """PipeWire before 1.2 (Debian 12, Ubuntu 24.04) has a pw-cat without --raw, which
    Phosphor can't use: the installer must not call that a working mic tool."""
    assert "pw-cat --help 2>&1 | grep -q -- '--raw'" in INSTALL
    assert "pkg_install pipewire-utils pulseaudio-utils pipewire-audio pulseaudio-utils" in INSTALL


def test_ldconfig_is_found_outside_path():
    """ldconfig is in /sbin on Debian, outside a normal user's PATH."""
    assert "command -v ldconfig || echo /sbin/ldconfig" in INSTALL
    assert "command -v ldconfig || echo /sbin/ldconfig" in GET_LLAMA
    assert "ldconfig -p 2>/dev/null | grep -q 'libvulkan" not in INSTALL.replace('"$lc" -p', "")


def test_stale_build_folder_is_cleared_before_pip():
    i = INSTALL.index('rm -rf "$SRC/build/lib/phosphor"')
    assert i < INSTALL.index('pip install --upgrade --quiet "${PIP_FROM[@]}" "$SRC"')


def test_get_llama_names_the_missing_library_package(tmp_path):
    start = GET_LLAMA.index("pkg_hint() {")
    end = GET_LLAMA.index("# ldconfig is in /sbin on Debian")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "pacman").write_text("#!/bin/sh\n")
    (bin_dir / "pacman").chmod(0o755)
    r = subprocess.run(["/bin/bash", "-c", GET_LLAMA[start:end] +
                        "pkg_hint libgomp libgomp1 gcc-libs libgomp1"],
                       capture_output=True, text=True, env={"PATH": str(bin_dir)})
    assert r.stdout.strip() == "sudo pacman -S gcc-libs"
    assert "*libgomp.so.1*)" in GET_LLAMA


def test_appimage_bundles_libxcb_cursor():
    build = (ROOT / "scripts" / "build-appimage.sh").read_text()
    wf = (ROOT / ".github" / "workflows" / "appimage.yml").read_text()
    assert 'cp -L "$cursor" "$QTLIB/libxcb-cursor.so.0"' in build
    assert "libxcb-cursor0" in wf
    # 0.18.7's build stopped here: under pipefail, ls on a path that isn't there fails
    step = build[build.index('say "libxcb-cursor'):build.index('say "Licences, notices')]
    assert "$(ls" not in step and "| head" not in step


def test_appimage_cursor_step_runs_with_and_without_the_library(tmp_path):
    build = (ROOT / "scripts" / "build-appimage.sh").read_text()
    step = build[build.index('say "libxcb-cursor'):build.index('say "Licences, notices')]
    qt = tmp_path / "site-packages" / "PySide6" / "Qt" / "lib"
    qt.mkdir(parents=True)
    fake = tmp_path / "libxcb-cursor.so.0"
    fake.write_text("lib")
    head = (f'set -euo pipefail; say() {{ :; }}; APPDIR="{tmp_path}/app"; LIB="{tmp_path}"\n')
    missing = step.replace("/usr/lib/libxcb-cursor.so.0", "/nonexistent/libxcb-cursor.so.0") \
        .replace("/usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0", "/nonexistent/a") \
        .replace("/usr/lib64/libxcb-cursor.so.0", "/nonexistent/b")
    r = subprocess.run(["/bin/bash", "-c", head + missing + "echo DONE"], capture_output=True, text=True)
    assert r.returncode == 0 and "DONE" in r.stdout, r.stderr
    present = missing.replace("/nonexistent/b", str(fake))
    r = subprocess.run(["/bin/bash", "-c", head + present + "echo DONE"], capture_output=True, text=True)
    assert r.returncode == 0 and (qt / "libxcb-cursor.so.0").read_text() == "lib", r.stderr
