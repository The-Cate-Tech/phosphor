# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""How Phosphor was installed decides where updates come from (0.19.0), and install.sh
--uninstall clears the way for the RPM. The update check (0.21.0) is tested against what
PackageKit and dnf really said on Rocky 10 and Fedora: tests/data/software/*.json."""
import json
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
    assert "dnf upgrade phosphor-local-ai" in howinstalled.updates_text()
    assert howinstalled.fetches_engines()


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


# ------------------------------------------------------------------ the update check
def said(system: str, case: str) -> subprocess.CompletedProcess:
    data = json.loads((ROOT / f"tests/data/software/{system}.json").read_text())["cases"][case]
    return subprocess.CompletedProcess([], data["rc"], data["out"], data["err"])


class Replay:
    """Stands in for howinstalled._run: answers pkcon and dnf from the captured outputs."""

    def __init__(self, system, **cases):
        self.system, self.cases, self.asked = system, cases, []

    def __call__(self, argv, timeout):
        prog, words = Path(argv[0]).name, argv[1:]
        self.asked.append([prog, *words])
        if prog == "pkcon":
            key = "pk_time" if "get-time" in words else "pk"
        else:
            key = "dnf_from" if "repoquery" in words else "dnf"
        case = self.cases.get(key)
        if case is None:
            raise AssertionError(f"not expected to be asked: {prog} {words}")
        if isinstance(case, BaseException):
            raise case
        return said(self.system, case) if isinstance(case, str) else case


def use(monkeypatch, replay, have=("pkcon", "dnf")):
    monkeypatch.setattr(howinstalled.shutil, "which",
                        lambda name: f"/usr/bin/{name}" if name in have else None)
    monkeypatch.setattr(howinstalled, "_run", replay)
    return replay


SYSTEMS = sorted(p.stem for p in (ROOT / "tests/data/software").glob("*.json"))


@pytest.mark.parametrize("system", SYSTEMS)
def test_packagekit_is_asked_first_and_needs_no_dnf(monkeypatch, system):
    r = use(monkeypatch, Replay(system, pk="pk-update", pk_time="pk-time"))
    a = howinstalled.check_updates()
    assert (a.newer, a.asked) == ("0.21.0", "PackageKit")
    assert r.asked[0] == ["pkcon", "-p", "get-updates"]
    assert not any(q[0] == "dnf" for q in r.asked)
    r = use(monkeypatch, Replay(system, pk="pk-none", pk_time="pk-time"))
    a = howinstalled.check_updates()
    assert a.newer is None and a.asked == "PackageKit"


def cases_of(system: str) -> dict:
    return json.loads((ROOT / f"tests/data/software/{system}.json").read_text())["cases"]


@pytest.mark.parametrize("system, case", [(s, c) for s in SYSTEMS
                                          for c in ("pk-fatal", "pk-gone") if c in cases_of(s)])
def test_packagekit_that_could_not_look_is_never_an_answer(monkeypatch, system, case):
    """pkcon ends with 0 when its service can't be reached, and with 5 or 7 when it couldn't
    read a repository: none of those is 'nothing is waiting'."""
    use(monkeypatch, Replay(system, pk=case, pk_time="pk-time"))
    assert howinstalled.from_packagekit() is None
    # ...and then dnf is asked; here it can't read the repository either, so nobody can say
    use(monkeypatch, Replay(system, pk=case, pk_time="pk-time", dnf="dnf-skipped-key",
                            dnf_from="dnf-from"))
    with pytest.raises(howinstalled.RpmCheckError, match="signing key"):
        howinstalled.check_updates()


@pytest.mark.parametrize("system", SYSTEMS)
def test_dnf_that_left_our_repository_out_is_never_newest(monkeypatch, system):
    """An ordinary account's dnf has no keys of its own: it leaves a signed repository out
    and still ends as if nothing were waiting (the wrong 'newest' of 0.19.1 to 0.20.0)."""
    for case, why in (("dnf-skipped-key", "signing key"), ("dnf-unreachable", "reached"),
                      ("dnf-fatal", "phosphor")):
        r = use(monkeypatch, Replay(system, dnf=case, dnf_from="dnf-from"), have=("dnf",))
        with pytest.raises(howinstalled.RpmCheckError, match=why):
            howinstalled.check_updates()
        check = next(q for q in r.asked if "check-update" in q)
        assert "--assumeno" in check and "-y" not in check and "-q" not in check
        assert "--refresh" in check and howinstalled.PACKAGE in check


@pytest.mark.parametrize("system", SYSTEMS)
def test_dnf_answers_where_it_could_read_the_repository(monkeypatch, system):
    use(monkeypatch, Replay(system, dnf="dnf-update", dnf_from="dnf-from"), have=("dnf",))
    a = howinstalled.check_updates()
    assert (a.newer, a.asked) == ("0.21.0", "dnf")
    use(monkeypatch, Replay(system, dnf="dnf-none", dnf_from="dnf-from"), have=("dnf",))
    assert howinstalled.check_updates().newer is None


def test_what_packagekit_itself_leaves_out_cannot_be_seen(monkeypatch):
    """Known and not fixable from here (Fedora 45, PackageKit's dnf5 backend): a repository
    whose key file is missing is left out without a word, and 'no updates' comes back. So
    the sentence never says 'the newest there is', only 'the newest this PC's software
    service knows of' (tests/test_updater.py checks the wording)."""
    use(monkeypatch, Replay("fedora45", pk="pk-silent", pk_time="pk-time"))
    a = howinstalled.check_updates()
    assert a.newer is None and a.asked == "PackageKit"


def test_dnf5_marks_what_went_wrong_without_naming_the_repository(monkeypatch):
    """dnf 5 ends with 0 and 'Repositories loaded.' after a repository it couldn't read;
    only a '>>>' line says so, and it doesn't say which repository."""
    for case in ("dnf-skipped-key", "dnf-unreachable"):
        said_ = said("fedora45", case)
        assert said_.returncode == 0 and "Repositories loaded." in said_.stderr
        assert howinstalled.left_out(said_.stdout + said_.stderr) == ["?"]
    assert howinstalled.left_out(said("fedora45", "dnf-none").stderr) == []
    assert howinstalled.left_out(said("fedora45", "dnf-update").stderr) == []
    assert howinstalled.left_out(said("rocky10", "dnf-skipped-key").stderr) == ["phosphor"]
    assert howinstalled.left_out(said("rocky10", "dnf-unreachable").stderr) == ["phosphor"]


def test_another_repository_left_out_does_not_spoil_the_answer(monkeypatch):
    """Ours was read; somebody else's repository is down: dnf's 'nothing' still counts,
    as long as dnf can say ours isn't the one it left out."""
    done = subprocess.CompletedProcess
    nothing = done([], 0, "", "Errors during downloading metadata for repository 'broken':\n"
                   "Error: Failed to download metadata for repo 'broken': Cannot download "
                   "repomd.xml\nIgnoring repositories: broken\n")
    use(monkeypatch, Replay("rocky10", dnf=nothing, dnf_from=done([], 0, "phosphor\n", "")),
        have=("dnf",))
    assert howinstalled.check_updates().newer is None
    # dnf doesn't know where ours came from (installed from a file): then it can't be sure
    use(monkeypatch, Replay("rocky10", dnf=nothing, dnf_from=done([], 0, "\n", "")),
        have=("dnf",))
    with pytest.raises(howinstalled.RpmCheckError, match="broken"):
        howinstalled.check_updates()
    # ours is the one left out
    use(monkeypatch, Replay("rocky10", dnf=nothing, dnf_from=done([], 0, "broken\n", "")),
        have=("dnf",))
    with pytest.raises(howinstalled.RpmCheckError):
        howinstalled.check_updates()


def test_check_never_waits_on_a_question(monkeypatch):
    """Nothing on the input, plain C messages, and a clock on it."""
    seen = {}

    def fake(argv, **kw):
        seen.update(kw, argv=argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(howinstalled.subprocess, "run", fake)
    howinstalled._run(["pkcon", "-p", "get-updates"], 5)
    assert seen["stdin"] == subprocess.DEVNULL and seen["timeout"] == 5
    assert seen["env"]["LC_ALL"] == "C"


def test_check_with_nobody_to_ask(monkeypatch):
    use(monkeypatch, Replay("rocky10"), have=())
    with pytest.raises(howinstalled.RpmCheckError, match="PackageKit nor dnf"):
        howinstalled.check_updates()
    slow = subprocess.TimeoutExpired("pkcon", 1)
    use(monkeypatch, Replay("rocky10", pk=slow, dnf=subprocess.TimeoutExpired("dnf", 1)))
    with pytest.raises(howinstalled.RpmCheckError, match="too long"):
        howinstalled.check_updates()


def test_versions_are_read_out_of_both_lists():
    v = howinstalled.version_in
    assert v("Available    phosphor-local-ai-0.21.0-1.el10.x86_64 (phosphor)") == "0.21.0"
    assert v("Enhancement  phosphor-local-ai-1:0.21.0~rc1-2.fc45.noarch (copr:x)") == "0.21.0~rc1"
    assert v("Available    phosphor-local-ai-doc-0.21.0-1.el10.noarch (phosphor)") is None
    assert v("Available    not-phosphor-local-ai-0.21.0-1.el10.noarch (x)") is None
    d = howinstalled._dnf_version
    assert d("phosphor-local-ai.x86_64   0.19.2-1.el10   phosphor\n") == "0.19.2"
    assert d("phosphor-local-ai.noarch  2:0.21.0-3.fc45  updates\n") == "0.21.0"
    assert d("phosphor-mic.x86_64   0.3.0-1.el10   phosphor\n") is None
    assert howinstalled.age_text(None) == "" and howinstalled.age_text(120) == ""
    assert howinstalled.age_text(3 * 3600) == "3 hours ago"
    assert howinstalled.age_text(5 * 86400) == "5 days ago"


def test_the_software_app_follows_the_desktop(monkeypatch):
    """Discover on KDE, Software elsewhere; whichever is installed; never a wrong name."""
    def have(*names):
        monkeypatch.setattr(howinstalled.shutil, "which",
                            lambda n: f"/usr/bin/{n}" if n in names else None)

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    have("gnome-software", "plasma-discover")
    assert howinstalled.software_manager() == ("Software",
                                               ["/usr/bin/gnome-software", "--mode=updates"])
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert howinstalled.software_manager() == ("Discover", ["/usr/bin/plasma-discover",
                                                            "--mode", "update"])
    have("gnome-software")  # KDE, but only Software is installed
    assert howinstalled.software_manager()[0] == "Software"
    assert "Software" in howinstalled.updates_text()
    have()
    assert howinstalled.software_manager() is None
    assert howinstalled.software_name() == "Discover"
    assert howinstalled.open_software_updates() == ""
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert howinstalled.software_name() == "Software"

    started = []
    have("plasma-discover")
    monkeypatch.setattr(howinstalled.subprocess, "Popen",
                        lambda cmd, **kw: started.append((cmd, kw)))
    assert howinstalled.open_software_updates() == "Discover"
    assert started[0][0] == ["/usr/bin/plasma-discover", "--mode", "update"]
    assert started[0][1]["stdin"] == subprocess.DEVNULL


# ------------------------------------------------------------------ the two packages
def test_a_distribution_build_says_so_in_build_json(monkeypatch, tmp_path):
    """Fedora's package has no launcher of its own: it writes build.json beside the code."""
    monkeypatch.delenv("PHOSPHOR_PACKAGE", raising=False)
    monkeypatch.delenv("PHOSPHOR_APPIMAGE", raising=False)
    f = tmp_path / "build.json"
    monkeypatch.setattr(howinstalled, "BUILD_FILE", f)
    howinstalled.build.cache_clear()
    try:
        assert howinstalled.kind() == howinstalled.SOURCE and howinstalled.fetches_engines()
        f.write_text('{"package": "rpm", "flavour": "system", "for": "Fedora 45"}')
        howinstalled.build.cache_clear()
        assert howinstalled.kind() == howinstalled.RPM
        assert howinstalled.system_build() and not howinstalled.self_contained()
        assert not howinstalled.fetches_engines()
        assert howinstalled.engine_package() == "llama-cpp"
        assert "Fedora 45" in howinstalled.describe()
        # a packager may decide otherwise
        f.write_text('{"package": "rpm", "flavour": "system", "engine_downloads": true}')
        howinstalled.build.cache_clear()
        assert howinstalled.fetches_engines()
        # the Phosphor repository's launcher wins over a stray file
        monkeypatch.setenv("PHOSPHOR_PACKAGE", "rpm")
        assert not howinstalled.system_build() and howinstalled.self_contained()
        monkeypatch.delenv("PHOSPHOR_PACKAGE")
        for junk in ("", "[1, 2]", "{not json", '"rpm"'):
            f.write_text(junk)
            howinstalled.build.cache_clear()
            assert howinstalled.kind() == howinstalled.SOURCE
    finally:
        howinstalled.build.cache_clear()


def test_no_build_json_in_the_repository():
    """Only a distribution's package writes it; a stray one would switch the downloads off."""
    assert not (ROOT / "phosphor/build.json").exists()
