# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The one-line installer, run against a fake GitHub (a curl that serves local files):
newest release found, checksum checked (and a wrong one refused), unpacked, install.sh
run with the arguments."""

import hashlib
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "get-phosphor.sh"

FAKE_CURL = r'''#!/usr/bin/env bash
# curl stand-in: -I -w %{url_effective} answers the releases/latest redirect; otherwise
# the URL's last part is looked up in $FAKE_GH and written to -o
out=""; head=0; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    -w) shift ;;
    -*I*) head=1 ;;
    http*) url="$1" ;;
  esac
  shift
done
if [ $head = 1 ]; then printf '%s' "https://github.com/The-Cate-Tech/phosphor/releases/tag/$FAKE_TAG"; exit 0; fi
f="$FAKE_GH/${url##*/}"
[ -f "$f" ] || exit 22
cp "$f" "$out"
'''


@pytest.fixture
def fake_gh(tmp_path):
    gh = tmp_path / "gh"
    gh.mkdir()
    src = tmp_path / "phosphor-v0.11.0"
    src.mkdir()
    (src / "install.sh").write_text('#!/usr/bin/env bash\necho "INSTALL ran with: $*" > '
                                    '"$HOME/install-ran"\n')
    (src / "install.sh").chmod(0o755)
    archive = gh / "v0.11.0.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(src, arcname="phosphor-0.11.0")
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    (gh / "SHA256SUMS").write_text(f"{sha}  phosphor-v0.11.0.tar.gz\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "curl").write_text(FAKE_CURL)
    (bin_ / "curl").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(home),
           "XDG_DATA_HOME": str(home / ".local/share"), "FAKE_GH": str(gh),
           "FAKE_TAG": "v0.11.0"}
    return gh, home, env


@pytest.mark.skipif(os.geteuid() == 0, reason="the installer refuses to run as root")
def test_installs_the_newest_release_after_checking_it(fake_gh):
    gh, home, env = fake_gh
    run = subprocess.run(["bash", str(SCRIPT), "--starter"], env=env, capture_output=True,
                         text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert "Checksum matches" in run.stdout
    assert (home / "install-ran").read_text().strip() == "INSTALL ran with: --starter"
    src = home / ".local/share/phosphor/src"
    assert (src / "current").resolve() == (src / "v0.11.0").resolve()


@pytest.mark.skipif(os.geteuid() == 0, reason="the installer refuses to run as root")
def test_a_tampered_download_is_refused(fake_gh):
    gh, home, env = fake_gh
    (gh / "SHA256SUMS").write_text("0" * 64 + "  phosphor-v0.11.0.tar.gz\n")
    run = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True,
                         timeout=60)
    assert run.returncode != 0 and "checksum mismatch" in run.stderr
    assert not (home / "install-ran").exists()


def test_it_refuses_root_and_parses():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0
    if os.geteuid() == 0 and shutil.which("bash"):
        run = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, timeout=20)
        assert run.returncode != 0 and "not root" in run.stderr
