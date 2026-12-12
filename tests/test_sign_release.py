# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""scripts/sign-release.sh against a fake GitHub (a curl serving local files): it waits for
the build, checks the download, signs it, and the signature passes Phosphor's own check.
Without gh it leaves the file in dist/ and says where to drag it."""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

from phosphor import signing, updater

ROOT = Path(__file__).resolve().parents[1]

FAKE_CURL = r'''#!/usr/bin/env bash
# curl stand-in: the URL's last part is looked up in $FAKE_GH (-I just answers whether)
out=""; head=0; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    -*I*) head=1 ;;
    http*) url="$1" ;;
  esac
  shift
done
f="$FAKE_GH/${url##*/}"
[ -f "$f" ] || exit 22
[ $head = 1 ] && exit 0
cp "$f" "$out"
'''


def _setup(tmp_path, body=b"the AppImage GitHub built" * 50, sums=None):
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "sign-release.sh", repo / "scripts")
    shutil.copytree(ROOT / "phosphor", repo / "phosphor",
                    ignore=shutil.ignore_patterns("__pycache__", "release.pub"))
    home = tmp_path / "home"
    conf = home / ".config"
    signing.new_key(b"passphrase!", conf / "phosphor-release" / "release.key",
                    repo / "phosphor" / "release.pub")
    gh = tmp_path / "gh"
    gh.mkdir()
    (gh / updater.ASSET).write_bytes(body)
    (gh / "SHA256SUMS").write_text(sums or f"{hashlib.sha256(body).hexdigest()}  "
                                           f"{updater.ASSET}\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "curl").write_text(FAKE_CURL)
    (bin_ / "curl").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(home),
           "XDG_CONFIG_HOME": str(conf), "FAKE_GH": str(gh),
           "PHOSPHOR_PYTHON": sys.executable, "PHOSPHOR_RELEASE_PASSPHRASE": "passphrase!"}
    return repo, env


def test_a_release_is_signed_and_phosphor_accepts_the_signature(tmp_path):
    repo, env = _setup(tmp_path)
    r = subprocess.run([str(repo / "scripts" / "sign-release.sh"), "1.2.3"], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "drag" in r.stdout and "releases/edit/v1.2.3" in r.stdout  # no gh here
    sig = repo / "dist" / (updater.ASSET + ".minisig")
    f = tmp_path / "gh" / updater.ASSET
    key = updater.parse_public_key((repo / "phosphor" / "release.pub").read_text())
    fields = updater.trusted_fields(updater.verify_signature(f, sig.read_text(), key))
    assert fields == {**fields, "version": "1.2.3", "file": updater.ASSET}


def test_a_download_that_doesnt_match_its_checksum_is_not_signed(tmp_path):
    repo, env = _setup(tmp_path, sums=f"{'0' * 64}  {updater.ASSET}\n")
    r = subprocess.run([str(repo / "scripts" / "sign-release.sh"), "1.2.3"], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and "not signed" in r.stderr
    assert not (repo / "dist").exists()


def test_a_second_key_is_refused(tmp_path):
    repo, env = _setup(tmp_path)
    r = subprocess.run([str(repo / "scripts" / "sign-release.sh"), "--new-key"], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "already" in r.stderr
