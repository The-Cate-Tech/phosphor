# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.13: the update button. Checked only when asked; the AppImage is swapped only after
its signature (minisign's format, made on the maintainer's computer) and checksum match;
the old file is kept. Nothing here reaches GitHub: its answers are stand-ins."""

import sys
import hashlib
import io
import urllib.error

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from phosphor import __version__, signing, updater
from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed

NEW = "99.0.0"
PASS = b"correct horse battery"


class _Resp(io.BytesIO):
    def __init__(self, data: bytes, url: str):
        super().__init__(data)
        self.url = url
        self.headers = {"Content-Length": str(len(data))}

    def geturl(self):
        return self.url


@pytest.fixture
def github(monkeypatch):
    """A stand-in github.com: files[url] = bytes; latest names the newest tag."""
    files: dict[str, bytes] = {}
    state = {"latest": f"v{NEW}", "asked": []}

    def fake_open(url, timeout, method="GET"):
        state["asked"].append(url)
        if url.endswith("/releases/latest"):
            return _Resp(b"", f"{updater.RELEASES}/tag/{state['latest']}")
        if url not in files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return _Resp(files[url], url)
    monkeypatch.setattr(updater, "_open", fake_open)
    state["files"] = files
    return state


@pytest.fixture
def key(tmp_path):
    kd = tmp_path / "key"
    kd.mkdir()
    signing.new_key(PASS, kd / "release.key", kd / "release.pub")
    return kd


def _release(github, tmp_path, key, version=NEW, body=b"new AppImage\x7fELF" * 1000,
             sign=True, sign_as=None):
    """Publish a release to the stand-in GitHub, signed with key (unless sign=False)."""
    rel = tmp_path / f"rel-{version}"
    rel.mkdir(exist_ok=True)
    f = rel / updater.ASSET
    f.write_bytes(body)
    base = f"{updater.RELEASES}/download/v{version}"
    github["files"][f"{base}/{updater.ASSET}"] = body
    github["files"][f"{base}/SHA256SUMS"] = (
        f"{hashlib.sha256(body).hexdigest()}  {updater.ASSET}\n"
        f"{hashlib.sha256(body).hexdigest()}  Phosphor-{version}-x86_64.AppImage\n").encode()
    if sign:
        sig = signing.sign(f, sign_as or version, PASS, key / "release.key",
                           key / "release.pub")
        github["files"][f"{base}/{updater.ASSET}.minisig"] = sig.read_bytes()
    return body


def _running(tmp_path):
    target = tmp_path / "apps" / updater.ASSET
    target.parent.mkdir()
    target.write_bytes(b"old AppImage")
    target.chmod(0o755)
    return target


# ---------------------------------------------------------------- the pieces
def test_versions_compare_as_numbers():
    assert updater.version_tuple("v0.18.13") == (0, 18, 13)
    assert updater.is_newer("0.18.13", "0.18.9")  # not as text: "13" < "9" there
    assert not updater.is_newer("0.18.13", "0.18.13")
    assert not updater.is_newer("0.18.12", "0.18.13")


def test_the_newest_version_comes_from_where_releases_latest_points(github):
    assert updater.latest_version() == NEW
    github["latest"] = "not-a-version"
    with pytest.raises(updater.UpdateError, match="unexpected"):
        updater.latest_version()


def test_a_signature_round_trips_and_anything_changed_is_refused(tmp_path, key):
    f = tmp_path / updater.ASSET
    f.write_bytes(b"x" * 5000)
    sig = signing.sign(f, "1.2.3", PASS, key / "release.key", key / "release.pub")
    pub = updater.parse_public_key((key / "release.pub").read_text())
    fields = updater.trusted_fields(updater.verify_signature(f, sig.read_text(), pub))
    assert fields["version"] == "1.2.3" and fields["file"] == updater.ASSET
    f.write_bytes(b"x" * 4999 + b"y")  # one byte changed
    with pytest.raises(updater.UpdateError, match="doesn't match"):
        updater.verify_signature(f, sig.read_text(), pub)
    f.write_bytes(b"x" * 5000)
    # the trusted comment edited (say, to claim a newer version): the second signature fails
    forged = sig.read_text().replace("version:1.2.3", "version:9.9.9")
    with pytest.raises(updater.UpdateError, match="doesn't match"):
        updater.verify_signature(f, forged, pub)


def test_another_key_is_refused(tmp_path, key):
    other = tmp_path / "other"
    other.mkdir()
    signing.new_key(PASS, other / "release.key", other / "release.pub")
    f = tmp_path / updater.ASSET
    f.write_bytes(b"data")
    sig = signing.sign(f, "1.0.0", PASS, other / "release.key", other / "release.pub")
    with pytest.raises(updater.UpdateError, match="different key"):
        updater.verify_signature(f, sig.read_text(),
                                 updater.parse_public_key((key / "release.pub").read_text()))


def test_the_key_is_kept_safe(tmp_path, key):
    if sys.platform != "win32":  # Windows keeps per-user files private by its own rules
        assert oct((key / "release.key").stat().st_mode & 0o777) == "0o600"
    assert "PRIVATE KEY" in (key / "release.key").read_text()
    assert "ENCRYPTED" in (key / "release.key").read_text()
    with pytest.raises(SystemExit, match="already exists"):  # never replaced by accident
        signing.new_key(PASS, key / "release.key", key / "release.pub")
    f = tmp_path / "f"
    f.write_bytes(b"1")
    with pytest.raises(SystemExit, match="wrong passphrase"):
        signing.sign(f, "1.0.0", b"wrong passphrase", key / "release.key", key / "release.pub")


# ---------------------------------------------------------------- installing
def test_a_signed_release_replaces_the_appimage_and_keeps_the_old_one(github, tmp_path, key):
    body = _release(github, tmp_path, key)
    target = _running(tmp_path)
    seen = []
    how = updater.apply(NEW, target, progress=lambda d, t: seen.append((d, t)),
                        key=updater.load_key(key / "release.pub"))
    assert "signature and checksum matched" in how
    assert target.read_bytes() == body
    if sys.platform != "win32":
        assert target.stat().st_mode & 0o111
    assert (target.parent / (updater.ASSET + ".old")).read_bytes() == b"old AppImage"
    assert not (target.parent / (updater.ASSET + ".new")).exists()
    assert seen[-1] == (len(body), len(body))


def test_an_unsigned_release_is_refused_before_it_downloads(github, tmp_path, key):
    _release(github, tmp_path, key, sign=False)
    target = _running(tmp_path)
    with pytest.raises(updater.UpdateError, match="isn't signed yet"):
        updater.apply(NEW, target, key=updater.load_key(key / "release.pub"))
    assert target.read_bytes() == b"old AppImage"
    assert not any(u.endswith(f"/{updater.ASSET}") for u in github["asked"])


def test_an_old_release_signed_again_as_new_is_refused(github, tmp_path, key):
    # a real signature, but made for another version: being handed it must not pass
    _release(github, tmp_path, key, sign_as="0.0.1")
    target = _running(tmp_path)
    with pytest.raises(updater.UpdateError, match="not Phosphor-x86_64.AppImage 99.0.0"):
        updater.apply(NEW, target, key=updater.load_key(key / "release.pub"))
    assert target.read_bytes() == b"old AppImage"


def test_a_swapped_download_is_refused_and_nothing_changes(github, tmp_path, key):
    _release(github, tmp_path, key)
    url = f"{updater.RELEASES}/download/v{NEW}/{updater.ASSET}"
    github["files"][url] = b"something else" * 100
    target = _running(tmp_path)
    with pytest.raises(updater.UpdateError, match="checksum"):
        updater.apply(NEW, target, key=updater.load_key(key / "release.pub"))
    assert target.read_bytes() == b"old AppImage"
    assert sorted(p.name for p in target.parent.iterdir()) == [updater.ASSET]


def test_a_matching_checksum_is_not_enough_when_the_signature_is_wrong(github, tmp_path, key):
    # a stolen GitHub account can upload a bad AppImage AND a matching SHA256SUMS
    _release(github, tmp_path, key)
    bad = b"bad AppImage" * 100
    base = f"{updater.RELEASES}/download/v{NEW}"
    github["files"][f"{base}/{updater.ASSET}"] = bad
    github["files"][f"{base}/SHA256SUMS"] = \
        f"{hashlib.sha256(bad).hexdigest()}  {updater.ASSET}\n".encode()
    target = _running(tmp_path)
    with pytest.raises(updater.UpdateError, match="signature doesn't match"):
        updater.apply(NEW, target, key=updater.load_key(key / "release.pub"))
    assert target.read_bytes() == b"old AppImage"


def test_without_a_release_key_the_checksum_is_checked_and_that_is_said(github, tmp_path, key):
    _release(github, tmp_path, key, sign=False)
    target = _running(tmp_path)
    how = updater.apply(NEW, target, use_key=False)
    assert "no signature was checked" in how


def test_a_folder_phosphor_cant_write_to_is_said_up_front(github, tmp_path, key, monkeypatch):
    _release(github, tmp_path, key)
    target = _running(tmp_path)
    monkeypatch.setattr(updater.os, "access", lambda p, mode: False)
    with pytest.raises(updater.UpdateError, match="can't write"):
        updater.apply(NEW, target, key=updater.load_key(key / "release.pub"))


def test_the_shipped_key_if_any_is_a_real_minisign_key():
    k = updater.load_key()
    assert k is None or (len(k.key_id) == 8 and len(k.key) == 32)


# ---------------------------------------------------------------- the window
def test_nothing_is_checked_until_asked(win, github):
    pump(QApplication.instance(), lambda: False, timeout=0.5)
    assert github["asked"] == []
    assert win.version_btn.text() == f"v{__version__}"
    assert win.version_btn.isVisible()


def test_the_version_button_finds_installs_and_restarts(win, github, tmp_path, key,
                                                        monkeypatch):
    app = QApplication.instance()
    body = _release(github, tmp_path, key)
    target = _running(tmp_path)
    monkeypatch.setenv("APPIMAGE", str(target))
    monkeypatch.setattr(updater, "KEY_FILE", key / "release.pub")
    said = []
    real_say = win.commands.say
    monkeypatch.setattr(win.commands, "say", lambda t: (said.append(t), real_say(t)))
    win.version_btn.click()
    assert pump(app, lambda: win._update_state == "fresh")
    assert win.version_btn.text() == f"↑ v{NEW}" and win.version_btn.property("fresh")
    assert "99.0.0 is out" in printed(win)
    win.version_btn.click()  # asks first
    box = win.findChild(QMessageBox, "updateBox")
    assert box is not None and "Update to Phosphor 99.0.0" in box.text()
    [b for b in box.buttons() if b.text() == "Update"][0].click()
    assert pump(app, lambda: win._update_state == "ready")
    assert target.read_bytes() == body
    assert any("(signature and checksum matched)" in t for t in said)
    restart = win.findChild(QMessageBox, "restartBox")
    assert restart is not None
    restart.done(0)
    monkeypatch.setattr(win, "close", lambda: setattr(win, "_closing", True))
    win.restart_into_update()
    assert updater.RESTART_INTO == target
    updater.RESTART_INTO = None


def test_up_to_date_says_so_briefly(win, github):
    github["latest"] = f"v{__version__}"
    win.version_btn.click()
    assert pump(QApplication.instance(), lambda: win.version_btn.text() == "✓ newest")
    assert "is the newest version" in printed(win)


def test_a_copy_from_the_repository_is_told_the_git_command(win, github, monkeypatch):
    monkeypatch.delenv("APPIMAGE", raising=False)
    win.commands.handle("/update now")
    assert pump(QApplication.instance(), lambda: "git pull --ff-only" in printed(win))
    assert win.findChild(QMessageBox, "updateBox") is None


def test_github_out_of_reach_is_said_and_the_label_comes_back(win, monkeypatch):
    def down(*a, **k):
        raise urllib.error.URLError("no network")
    monkeypatch.setattr(updater, "_open", down)
    win.version_btn.click()
    assert pump(QApplication.instance(), lambda: "Couldn't check" in printed(win))
    assert win.version_btn.text() == f"v{__version__}" and win._update_state == "idle"


# ------------------------------------------------------------------ installed as a package
def flat(w) -> str:
    """What CH2 printed, as one line (the screen wraps long sentences)."""
    return " ".join(printed(w).split())


@pytest.fixture
def packaged(monkeypatch):
    """This Phosphor came from a package; the test says what the software service answers."""
    from phosphor import howinstalled
    monkeypatch.setenv("PHOSPHOR_PACKAGE", "rpm")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    state = {"answer": None, "opened": [], "have": ("gnome-software", "plasma-discover")}

    def check():
        a = state["answer"]
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(howinstalled, "check_updates", check)
    monkeypatch.setattr(howinstalled.shutil, "which",
                        lambda n: f"/usr/bin/{n}" if n in state["have"] else None)
    monkeypatch.setattr(howinstalled.subprocess, "Popen",
                        lambda cmd, **kw: state["opened"].append(cmd))

    def no_github(*a, **k):
        raise AssertionError("a package never asks GitHub")

    monkeypatch.setattr(updater, "_open", no_github)
    return state


def test_a_package_that_could_not_look_never_says_newest(win, packaged):
    """The bug of 0.19.1 to 0.20.0: an ordinary account's dnf left the repository out and
    the corner said '✓ newest'. Nobody could say, so that is what is shown."""
    from phosphor import howinstalled
    packaged["answer"] = howinstalled.RpmCheckError(
        "dnf left out the repository phosphor: this account doesn't have its signing key")
    seen = []
    win.version_btn.click()
    app_ = QApplication.instance()
    assert pump(app_, lambda: seen.append(win.version_btn.text()) or
                "Couldn't check" in flat(win))
    assert "✓ newest" not in seen and win.version_btn.text() == f"v{__version__}"
    said = flat(win)
    assert "signing key" in said and "Software's updates page" in said
    assert "sudo dnf upgrade phosphor-local-ai" in said and "newest" not in said
    assert win._update_state == "idle" and not packaged["opened"]
    # /update now then opens the software app, which does know
    win.commands.handle("/update now")
    assert pump(app_, lambda: packaged["opened"])
    assert packaged["opened"] == [["/usr/bin/gnome-software", "--mode=updates"]]
    assert "shows whether Phosphor Local AI has an update waiting" in flat(win)


def test_a_package_update_opens_the_desktops_own_software_app(win, packaged, monkeypatch):
    from phosphor import howinstalled
    packaged["answer"] = howinstalled.Answer("9.9.9", "PackageKit", 60.0)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    app_ = QApplication.instance()
    win.version_btn.click()
    assert pump(app_, lambda: win.version_btn.text() == "↑ v9.9.9")
    assert "Discover's updates page" in flat(win) and not packaged["opened"]
    win.version_btn.click()
    assert packaged["opened"] == [["/usr/bin/plasma-discover", "--mode", "update"]]
    assert "Opened Discover's updates page" in flat(win)
    # neither software app installed: the plain way, never a crash
    packaged["have"] = ()
    packaged["opened"].clear()
    win.version_btn.click()
    assert not packaged["opened"]
    assert "Neither Software nor Discover is installed" in flat(win)


def test_a_package_at_the_newest_says_who_was_asked_and_how_fresh(win, packaged):
    from phosphor import howinstalled
    app_ = QApplication.instance()
    packaged["answer"] = howinstalled.Answer(None, "PackageKit", 3 * 86400.0)
    win.version_btn.click()
    assert pump(app_, lambda: win.version_btn.text() == "✓ newest")
    said = flat(win)
    assert "the newest this PC's software service knows of" in said
    assert "it last looked 3 days ago" in said and "refresh button" in said
    win._update_state = "idle"
    packaged["answer"] = howinstalled.Answer(None, "dnf", 0.0)
    win.commands.handle("/update")
    assert pump(app_, lambda: "dnf just looked" in flat(win))


def test_a_package_check_that_blows_up_still_answers_the_button(win, packaged):
    packaged["answer"] = ValueError("boom")
    win.version_btn.click()
    assert pump(QApplication.instance(), lambda: "Couldn't check" in flat(win))
    assert win.version_btn.text() == f"v{__version__}" and win._update_state == "idle"


def test_a_package_never_replaces_itself_whoever_asks(monkeypatch, tmp_path):
    """The window doesn't offer it in a package; the updater refuses it as well, before
    anything is fetched: a distribution's files are the package manager's to change."""
    monkeypatch.setenv("PHOSPHOR_PACKAGE", "rpm")
    app_dir = tmp_path / "apps"
    app_dir.mkdir()
    target = app_dir / "Phosphor-x86_64.AppImage"
    target.write_bytes(b"old")
    with pytest.raises(updater.UpdateError, match="installed as a package"):
        updater.apply("9.9.9", target, use_key=False)
    assert target.read_bytes() == b"old" and list(app_dir.iterdir()) == [target]
