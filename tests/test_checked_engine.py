# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Nothing from a llama.cpp download is opened or run before its checksum matches (0.19.3).
The real get-llama.sh runs here against a stand-in for GitHub: a `curl` on PATH that serves
files from a folder."""
import hashlib
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "get-llama.sh"
PINNED = re.search(r'^PINNED="([^"]+)"', SCRIPT.read_text(), re.M)[1]
posix = pytest.mark.skipif(os.name != "posix", reason="get-llama.sh is a Linux script")


def test_every_file_the_pinned_release_offers_has_a_checksum():
    """After changing PINNED: run scripts/pin-llama.sh."""
    block = re.search(r"cat <<'SUMS'\n(.*?)\nSUMS\n", SCRIPT.read_text(), re.S)[1]
    rows = [ln.split() for ln in block.splitlines()]
    assert all(re.fullmatch(r"[0-9a-f]{64}", h) and f"-{PINNED}-" in n for h, n in rows)
    names = {n for _, n in rows}
    for kind in ("", "vulkan-", "rocm-10.0-", "cuda-13.5-", "cuda-12.8-"):
        assert f"llama-{PINNED}-bin-ubuntu-{kind}x64.tar.gz" in names
    for kind in ("cuda-13.5-", "cuda-12.8-"):
        assert f"cudart-llama-{PINNED}-bin-ubuntu-{kind}x64.tar.gz" in names
    for kind in ("", "vulkan-"):
        assert f"llama-{PINNED}-bin-ubuntu-{kind}arm64.tar.gz" in names


CURL = r'''#!/bin/bash
echo "$*" >> "$FAKE/log"
out="" url="" head=""
while [ $# -gt 0 ]; do case "$1" in
    -o) out="$2"; shift ;;
    -w|--max-time|--retry|--proto) shift ;;
    -*I*) head=1 ;;
    http*) url="$1" ;;
esac; shift; done
case "$url" in
    https://api.github.com/*) f="$FAKE/api.json" ;;
    *) f="$FAKE/files/${url##*/}" ;;
esac
[ -f "$f" ] || exit 22
[ -n "$head" ] && exit 0
if [ -n "$out" ]; then cp "$f" "$out"; else cat "$f"; fi
'''


class Rig:
    def __init__(self, tmp):
        self.tmp, self.fake = tmp, tmp / "fake"
        (self.fake / "files").mkdir(parents=True)
        (tmp / "bin").mkdir()
        self.ran = tmp / "ran"  # touched when the downloaded llama-server is started
        for name, text in (("curl", CURL), ("ldconfig", "#!/bin/sh\ntrue\n")):
            (tmp / "bin" / name).write_text(text)
            (tmp / "bin" / name).chmod(0o755)
        self.script = tmp / "get-llama.sh"
        self.arch = {"x86_64": "x64", "aarch64": "arm64"}[os.uname().machine]

    def name(self, tag=PINNED):
        return f"llama-{tag}-bin-ubuntu-{self.arch}.tar.gz"

    def release(self, tag=PINNED, marker=""):
        """A release with a cpu build in it; returns its SHA-256."""
        d = self.tmp / "build" / f"llama-{tag}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "llama-server").write_text(f"#!/bin/sh\n# {marker}\ntouch {self.ran}\necho version {tag}\n")
        (d / "llama-server").chmod(0o755)
        f = self.fake / "files" / self.name(tag)
        with tarfile.open(f, "w:gz") as t:
            t.add(d, d.name)
        return hashlib.sha256(f.read_bytes()).hexdigest()

    def pin(self, sha):
        """get-llama.sh as shipped, with this rig's file as the pinned one."""
        self.script.write_text(re.sub(r"(cat <<'SUMS'\n).*?(\nSUMS\n)",
                                      lambda m: f"{m[1]}{sha}  {self.name()}{m[2]}",
                                      SCRIPT.read_text(), count=1, flags=re.S))

    def api(self, tag, digest, indent=2):
        (self.fake / "api.json").write_text(json.dumps({"name": tag, "assets": [
            {"name": "other.tar.gz", "digest": "sha256:" + "1" * 64},
            {"name": self.name(tag), "label": "", "uploader": {"login": "x"}, "size": 1,
             "digest": digest},
            {"name": "last.tar.gz", "digest": "sha256:" + "2" * 64}]}, indent=indent))

    def run(self, **env):
        self.ran.unlink(missing_ok=True)
        r = subprocess.run(["bash", str(self.script), "cpu"], capture_output=True, text=True,
                           timeout=60, env={"PATH": f"{self.tmp}/bin:/usr/bin:/bin",
                                            "HOME": str(self.tmp), "FAKE": str(self.fake),
                                            "PHOSPHOR_DATA": str(self.tmp / "data"), **env})
        return r.returncode, r.stdout + r.stderr

    @property
    def installed(self):
        return (self.tmp / "data/llama.cpp/current/llama-server").exists()

    def kept(self, tag=PINNED):
        return self.tmp / "Phosphor/engines/llama.cpp" / tag / self.name(tag)

    def forget_install(self):
        subprocess.run(["rm", "-rf", str(self.tmp / "data")], check=True)


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


@posix
def test_the_pinned_build_installs_when_it_matches(rig):
    rig.pin(rig.release())
    rc, out = rig.run()
    assert rc == 0, out
    assert rig.installed and rig.ran.exists()
    assert "checksum matches (came with Phosphor)" in out
    log = (rig.fake / "log").read_text()
    assert "api.github.com" not in log  # nothing to ask: the checksum came with Phosphor
    assert all("--proto =https" in ln for ln in log.splitlines())


@posix
def test_a_changed_pinned_build_is_never_opened(rig):
    rig.pin(rig.release())
    rig.release(marker="someone else's")
    rc, out = rig.run()
    assert rc != 0 and "does NOT match its checksum" in out
    assert not rig.installed and not rig.ran.exists() and not rig.kept().exists()


@posix
@pytest.mark.parametrize("indent", [None, 2])
def test_another_release_is_checked_against_githubs_checksum(rig, indent):
    rig.pin("0" * 64)
    sha = rig.release("b13001")
    rig.api("b13001", "sha256:" + sha, indent)
    rc, out = rig.run(PHOSPHOR_LLAMA_TAG="b13001")
    assert rc == 0 and rig.installed and "published by GitHub" in out, out
    rig.forget_install()
    subprocess.run(["rm", "-rf", str(rig.kept("b13001").parent)], check=True)
    rig.api("b13001", "sha256:" + "a" * 64, indent)
    rc, out = rig.run(PHOSPHOR_LLAMA_TAG="b13001")
    assert rc != 0 and "does NOT match" in out and not rig.ran.exists()


@posix
def test_no_answer_from_github_stops_but_an_old_release_says_so(rig):
    rig.pin("0" * 64)
    rig.release("b13001")
    rc, out = rig.run(PHOSPHOR_LLAMA_TAG="b13001")  # no api.json: GitHub doesn't answer
    assert rc != 0 and "didn't give the checksum" in out and not rig.ran.exists()
    rig.api("b13001", None)  # there, with no checksum published
    rc, out = rig.run(PHOSPHOR_LLAMA_TAG="b13001")
    assert rc == 0 and rig.installed and "NOT CHECKED" in out


@posix
def test_a_damaged_archive_file_is_caught_and_replaced(rig):
    rig.pin(rig.release())
    assert rig.run()[0] == 0
    kept = rig.kept()
    good = kept.read_bytes()
    kept.write_bytes(good[:-20] + b"x" * 20)
    rig.forget_install()
    rc, out = rig.run(PHOSPHOR_LLAMA_OFFLINE="1")  # nothing to replace it with
    assert rc != 0 and str(kept) in out and "offline" in out and not rig.ran.exists()
    rc, out = rig.run()
    assert rc == 0 and rig.installed and "downloading a fresh copy" in out
    assert kept.read_bytes() == good
    sums = (kept.parent / "SHA256SUMS").read_text().splitlines()
    assert len([ln for ln in sums if ln.endswith(kept.name)]) == 1
    rig.forget_install()
    rc, out = rig.run(PHOSPHOR_LLAMA_OFFLINE="1")
    assert rc == 0 and "(checksum matches)" in out


@posix
def test_an_unpinned_archive_file_is_checked_against_its_record(rig):
    rig.pin("0" * 64)
    rig.api("b13001", "sha256:" + rig.release("b13001"))
    assert rig.run(PHOSPHOR_LLAMA_TAG="b13001")[0] == 0
    kept = rig.kept("b13001")
    kept.write_bytes(kept.read_bytes() + b"x")
    rig.forget_install()
    rc, out = rig.run(PHOSPHOR_LLAMA_TAG="b13001", PHOSPHOR_LLAMA_OFFLINE="1")
    assert rc != 0 and "does NOT match" in out and not rig.ran.exists()
