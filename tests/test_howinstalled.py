# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""How Phosphor was installed decides where updates come from (0.19.0), and install.sh
--uninstall clears the way for the RPM."""
import os
import subprocess
from pathlib import Path

import pytest

from phosphor import howinstalled

ROOT = Path(__file__).resolve().parent.parent


def test_kind_follows_the_launchers(monkeypatch):
    monkeypatch.delenv("PHOSPHOR_PACKAGE", raising=False)
    monkeypatch.delenv("PHOSPHOR_APPIMAGE", raising=False)
    assert howinstalled.kind() == howinstalled.SOURCE
    assert not howinstalled.self_contained()
    monkeypatch.setenv("PHOSPHOR_APPIMAGE", "/tmp/Phosphor.AppImage")
    assert howinstalled.kind() == howinstalled.APPIMAGE
    assert howinstalled.self_contained()
    monkeypatch.setenv("PHOSPHOR_PACKAGE", "rpm")  # the RPM's launcher wins
    assert howinstalled.kind() == howinstalled.RPM
    assert howinstalled.self_contained()
    assert "Phosphor repository" in howinstalled.describe()
    assert "dnf upgrade phosphor-local-ai" in howinstalled.RPM_UPDATES


def test_the_rpm_names_agree():
    """Package, app ID and launcher must say the same thing in every file."""
    spec = (ROOT / "packaging/rpm/phosphor-local-ai.spec").read_text()
    pins = (ROOT / "scripts/pins.sh").read_text()
    bundle = (ROOT / "scripts/build-bundle.sh").read_text()
    meta = (ROOT / f"data/{howinstalled.DESKTOP_ID}.metainfo.xml").read_text()
    desk = (ROOT / f"data/{howinstalled.DESKTOP_ID}.desktop").read_text()
    from phosphor import __version__
    assert f"Name:           {howinstalled.PACKAGE}" in spec
    assert f"Version:        {__version__}" in spec
    assert f'<release version="{__version__}"' in meta
    assert f'PKG="{howinstalled.PACKAGE}"' in pins
    assert f'APP_ID="{howinstalled.DESKTOP_ID}"' in pins
    assert f"PHOSPHOR_DESKTOP_ID={howinstalled.DESKTOP_ID}" in bundle
    assert "PHOSPHOR_PACKAGE=rpm" in bundle
    assert f"<launchable type=\"desktop-id\">{howinstalled.DESKTOP_ID}.desktop</launchable>" in meta
    assert f"StartupWMClass={howinstalled.DESKTOP_ID}" in desk
    assert "<name>Phosphor Local AI</name>" in meta and "Name=Phosphor Local AI" in desk


def test_store_screenshots_are_in_the_repository():
    import re
    meta = (ROOT / f"data/{howinstalled.DESKTOP_ID}.metainfo.xml").read_text()
    shots = re.findall(r"/main/(data/screenshots/[^<]+)</image>", meta)
    assert len(shots) >= 2
    for s in shots:
        assert (ROOT / s).is_file(), s


@pytest.mark.skipif(os.name != "posix", reason="install.sh is for Linux")
def test_install_sh_uninstall_takes_out_only_its_own(tmp_path):
    home = tmp_path / "home"
    data = home / ".local/share/phosphor"
    venv = data / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin/phosphor").write_text("#!/bin/sh\n")
    (data / "get-llama.sh").write_text("#!/bin/sh\n")
    keep = [home / ".config/phosphor/config.toml", data / "bench.jsonl",
            home / "Phosphor/models/a.gguf"]
    for f in keep:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("mine")
    bin_ = home / ".local/bin"
    bin_.mkdir(parents=True)
    (bin_ / "phosphor").write_text(f'#!/usr/bin/env bash\nexec "{venv}/bin/phosphor" "$@"\n')
    apps = home / ".local/share/applications"
    apps.mkdir(parents=True)
    (apps / "phosphor.desktop").write_text(f"[Desktop Entry]\nExec={bin_}/phosphor --launch\n")
    icon = home / ".local/share/icons/hicolor/scalable/apps/phosphor.svg"
    icon.parent.mkdir(parents=True)
    icon.write_text("<svg/>")
    other = apps / "other.desktop"   # not ours: must stay
    other.write_text("[Desktop Entry]\nExec=/usr/bin/other\n")
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    r = subprocess.run(["bash", str(ROOT / "install.sh"), "--uninstall"], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not (bin_ / "phosphor").exists()
    assert not (apps / "phosphor.desktop").exists()
    assert not icon.exists() and not venv.exists()
    assert not (data / "get-llama.sh").exists()  # it would go stale (0.19.3)
    assert other.exists()
    for f in keep:
        assert f.read_text() == "mine"
    assert "still there" in r.stdout
    # a second run finds nothing to do, and says so
    r = subprocess.run(["bash", str(ROOT / "install.sh"), "--uninstall"], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "Nothing to take out" in r.stdout


@pytest.mark.skipif(os.name != "posix", reason="install.sh is for Linux")
def test_install_sh_uninstall_leaves_a_command_that_isnt_its_own(tmp_path):
    home = tmp_path / "home"
    bin_ = home / ".local/bin"
    bin_.mkdir(parents=True)
    (bin_ / "phosphor").write_text("#!/bin/sh\necho someone else's\n")
    r = subprocess.run(["bash", str(ROOT / "install.sh"), "--uninstall"],
                       env={"HOME": str(home), "PATH": os.environ["PATH"]},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0
    assert (bin_ / "phosphor").exists()


def test_rpm_check_reads_dnf(monkeypatch):
    """The RPM's update button: dnf's answer becomes the corner's (0.19.1)."""
    import shutil as _sh
    monkeypatch.setattr(_sh, "which", lambda name: "/usr/bin/" + name)
    calls = []

    def fake(args, timeout, answers):
        calls.append(args)
        return answers.pop(0)

    answers = [(100, "\nphosphor-local-ai.x86_64   0.19.2-1.el10   phosphor\n", "")]
    monkeypatch.setattr(howinstalled, "_ask_packagekit", lambda *a, **k: (False, None))
    monkeypatch.setattr(howinstalled, "_dnf_check", lambda a, t: fake(a, t, answers))
    assert howinstalled.rpm_newer_version() == "0.19.2"
    assert "--enablerepo=phosphor" in calls[0]

    answers[:] = [(0, "", "")]
    assert howinstalled.rpm_newer_version() is None

    # the Phosphor repository under another name: falls back to every enabled repository
    calls.clear()
    answers[:] = [(1, "", "Error: Unknown repo: 'phosphor'"), (0, "", "")]
    assert howinstalled.rpm_newer_version() is None
    assert len(calls) == 2 and "--enablerepo=phosphor" not in calls[1]

    answers[:] = [(1, "", "x"), (1, "", "Error: Failed to download metadata for repo 'phosphor'")]
    with pytest.raises(howinstalled.RpmCheckError, match="Failed to download"):
        howinstalled.rpm_newer_version()


def test_rpm_check_without_dnf(monkeypatch):
    monkeypatch.setattr(howinstalled, "_ask_packagekit", lambda *a, **k: (False, None))
    import shutil as _sh
    monkeypatch.setattr(_sh, "which", lambda name: None)
    with pytest.raises(howinstalled.RpmCheckError, match="dnf"):
        howinstalled.rpm_newer_version()

def test_update_check_asks_packagekit_first(monkeypatch):
    """The suite's rule (SOFTWARE-MANAGERS.md in phosphor-packages): PackageKit, then dnf."""
    h = howinstalled
    pkg = h.PACKAGE
    assert h.read_packagekit(5, "There are no updates available at this time.\n") == (True, None)
    assert h.read_packagekit(0, f"Results:\nAvailable    {pkg}-1:0.9.1-1.el10.x86_64 (phosphor)\n") == (True, "0.9.1")
    # other packages' updates, and one that only starts with our name, aren't ours
    assert h.read_packagekit(0, f"Security bash-5.2-1.el10.x86_64 (baseos)\nAvailable {pkg}-extras-1.0-1.noarch (x)\n") == (True, None)
    assert h.read_packagekit(7, "") == (False, None)      # PackageKit not running: dnf gets the question
    monkeypatch.setattr(h, "_ask_packagekit", lambda *a, **k: (True, "0.9.1"))
    assert h.rpm_newer_version() == "0.9.1"


def test_a_repository_dnf_skipped_is_never_the_newest(monkeypatch):
    h = howinstalled
    assert h.dnf_skipped("Importing GPG key 0xA53D7305:\n") and h.dnf_skipped("Ignoring repositories: phosphor")
    assert not h.dnf_skipped("")
    monkeypatch.setattr(h, "_ask_packagekit", lambda *a, **k: (False, None))
    monkeypatch.setattr(h.shutil if hasattr(h, "shutil") else __import__("shutil"), "which", lambda p: "/usr/bin/" + p)
    monkeypatch.setattr(h, "_dnf_check", lambda a, t: (0, "", "Importing GPG key 0xA53D7305:\n"))
    with pytest.raises(h.RpmCheckError, match="from this account"):
        h.rpm_newer_version()

