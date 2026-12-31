# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/llama: which llama.cpp build Phosphor runs, updating to the newest, going back.
get-llama.sh itself downloads from GitHub; here a stand-in does what it does on disk."""

import pytest
import os
import textwrap

import numpy as np

from phosphor import compat, llamabuilds, llamacpp

from test_pages import HW, app, page, printed, pump, win  # noqa: F401  (fixtures)

gguf = pytest.importorskip("gguf")  # writes the test models (not in every distribution)

FAKE_SCRIPT = textwrap.dedent('''\
    #!/usr/bin/env bash
    set -e
    ROOT="$PHOSPHOR_DATA/llama.cpp"
    case "$PHOSPHOR_LLAMA_TAG" in
        latest) TAG=b12500; echo "  the newest llama.cpp release is $TAG" ;;
        pinned) TAG=b12017 ;;
        *) TAG="$PHOSPHOR_LLAMA_TAG" ;;
    esac
    [ "$1" = cuda ] || { echo "asked for '$1', wanted cuda"; exit 9; }
    if [ -n "$PHOSPHOR_LLAMA_ARCHIVE_ONLY" ]; then
        k="$PHOSPHOR_ENGINES/llama.cpp/$TAG"; mkdir -p "$k"
        echo x > "$k/llama-$TAG-bin-ubuntu-cuda-13.4-x64.tar.gz"
        echo y > "$k/cudart-llama-$TAG-bin-ubuntu-cuda-13.4-x64.tar.gz"
        echo z > "$k/llama.cpp-$TAG-source.tar.gz"
        echo "  llama.cpp $TAG (cuda-13.4) is in your archive: $k"; exit 0
    fi
    dest="$ROOT/$TAG-cuda-13.4"
    if [ ! -d "$dest" ]; then
        [ "$TAG" = b99999 ] && { echo "  download failed"; exit 1; }
        mkdir -p "$dest"
        cp "$ROOT/b12017-cuda-13.4/llama-server" "$dest/"
        printf 'x\\0llama\\0qwen2\\0gemma\\0qwen4next\\0' > "$dest/libllama.so"
        printf '####          20.0%%\\r########      55.0%%\\r############## 100.0%%\\n'
    else
        echo "  llama.cpp $TAG (cuda-13.4) is already here"
    fi
    ln -sfn "$dest" "$ROOT/current"
    echo "  installed: $dest/llama-server"
''')


def setup_builds(tmp_path, monkeypatch, server_exe):
    data = tmp_path / "data"
    first = data / "llama.cpp" / "b12017-cuda-13.4"
    first.mkdir(parents=True)
    (first / "llama-server").write_text(open(server_exe).read())
    (first / "llama-server").chmod(0o755)
    (first / "libllama.so").write_bytes(b"x\0llama\0qwen2\0gemma\0qwen3moe\0")
    os.symlink(first, data / "llama.cpp" / "current")
    (data / "get-llama.sh").write_text(FAKE_SCRIPT.replace("set -e\n", 'set -e\nPINNED="b12017"\n'))
    monkeypatch.setattr(llamabuilds, "DATA_DIR", data)
    monkeypatch.setattr(llamacpp, "DATA_DIR", data)
    return data


def test_the_build_list_pinned_and_backend(tmp_path, monkeypatch):
    exe = tmp_path / "srv"
    exe.write_text("#!/bin/sh\n")
    data = setup_builds(tmp_path, monkeypatch, exe)
    builds = llamabuilds.installed()
    assert [b.label for b in builds] == ["b12017 (cuda-13.4)"] and builds[0].current
    assert llamabuilds.pinned() == "b12017"
    assert llamabuilds.backend_arg(builds[0]) == "cuda"
    lines = []
    rc = llamabuilds.run("latest", "cuda", lines.append)
    assert rc == 0 and "the newest llama.cpp release is b12500" in lines
    assert any(ln.startswith("downloading... ") for ln in lines)
    assert sum("downloading" in ln for ln in lines) <= 3  # the progress bar is thinned out
    assert [b.label for b in llamabuilds.installed() if b.current] == ["b12500 (cuda-13.4)"]
    assert llamabuilds.run("b99999", "cuda", lines.append) == 1  # a failed download
    assert [b.tag for b in llamabuilds.installed() if b.current] == ["b12500"]
    assert (data / "llama.cpp").is_dir()


def test_llama_update_lifts_the_newer_architecture_mark_and_use_goes_back(app, win, tmp_path,
                                                                         monkeypatch):
    setup_builds(tmp_path, monkeypatch, win.cfg["llamacpp"]["command"])
    win.cfg["llamacpp"]["command"] = "auto"
    w = gguf.GGUFWriter(str(win.folder / "Qwen4-Next-Q4_K_M.gguf"), "qwen4next")
    w.add_block_count(1)
    w.add_tokenizer_model("gpt2")
    w.add_tensor("blk.0.attn_q.weight", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    win.scan_models()
    assert pump(app, lambda: any(p.arch == "qwen4next" for p in win.known_profiles()), 20)
    newer = next(p for p in win.known_profiles() if p.arch == "qwen4next")
    assert compat.check_profile(newer, llamacpp.server_binary(win.cfg)).kind == "newer"
    win._send_text("/llama")
    assert pump(app, lambda: "## LLAMA.CPP" in printed(win), 20)
    text = printed(win)
    assert "## LLAMA.CPP" in text and "in use     b12017 (cuda-13.4)" in text
    assert "pinned     b12017" in text and "1 needs a newer llama.cpp" in text
    win._send_text("/llama update")
    assert pump(app, lambda: "llama.cpp is now b12500 (cuda-13.4)" in printed(win), 20)
    assert compat.check_profile(newer, llamacpp.server_binary(win.cfg)) is None
    win._send_text("/llama update")  # already the newest
    assert pump(app, lambda: "You already have it: llama.cpp b12500" in printed(win), 20)
    win._send_text("/llama use b12017")
    assert pump(app, lambda: "llama.cpp is now b12017 (cuda-13.4)" in printed(win), 20)
    win._send_text("/llama use nonsense!")
    assert "isn't a llama.cpp release name" in printed(win)


def test_the_real_script_picks_the_release_latest_pinned_or_remembered(tmp_path):
    """get-llama.sh itself, with PHOSPHOR_LLAMA_DRYRUN (prints the archive it would fetch)
    and a stand-in curl that answers where releases/latest redirects."""
    import subprocess
    from pathlib import Path
    script = Path(__file__).resolve().parents[1] / "scripts" / "get-llama.sh"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "curl").write_text("#!/bin/sh\n"
                               "echo https://github.com/ggml-org/llama.cpp/releases/tag/b12611\n")
    (bin_ / "curl").chmod(0o755)
    data = tmp_path / "data"

    def run(tag=None):
        env = dict(os.environ, PHOSPHOR_DATA=str(data), PHOSPHOR_LLAMA_DRYRUN="1",
                   PATH=f"{bin_}:{os.environ['PATH']}")
        env.pop("PHOSPHOR_LLAMA_TAG", None)
        if tag:
            env["PHOSPHOR_LLAMA_TAG"] = tag
        out = subprocess.run(["bash", str(script), "cpu"], env=env, capture_output=True,
                             text=True, timeout=30)
        return out.stdout.strip().splitlines()[-1]

    pin = llamabuilds.pinned(data_dir=Path("/nonexistent"))  # from the checkout's script
    assert run().endswith(f"llama-{pin}-bin-ubuntu-x64.tar.gz")
    assert run("latest").endswith("llama-b12611-bin-ubuntu-x64.tar.gz")
    assert run("b12345").endswith("llama-b12345-bin-ubuntu-x64.tar.gz")
    (data / "llama.cpp").mkdir(parents=True)
    (data / "llama.cpp" / "chosen-tag").write_text("b12400\n")
    assert run().endswith("llama-b12400-bin-ubuntu-x64.tar.gz")  # the choice is remembered
    assert run("pinned").endswith(f"llama-{pin}-bin-ubuntu-x64.tar.gz")


def _fake_github(tmp_path, tags=("b12017", "b12611")):
    """A stand-in curl serving release files from a folder, and the releases/latest redirect."""
    import tarfile
    rel = tmp_path / "releases"
    rel.mkdir()
    for tag in tags:
        build = tmp_path / f"build-{tag}" / "build" / "bin"
        build.mkdir(parents=True)
        srv = build / "llama-server"
        srv.write_text("#!/bin/sh\n[ \"$1\" = --version ] && echo 'version: %s (cpu)'\n"
                       "[ \"$1\" = --list-devices ] && echo 'Available devices:'\nexit 0\n" % tag)
        srv.chmod(0o755)
        with tarfile.open(rel / f"llama-{tag}-bin-ubuntu-x64.tar.gz", "w:gz") as t:
            t.add(build.parent, arcname="build")
        with tarfile.open(rel / f"{tag}.tar.gz", "w:gz") as t:  # the source archive
            t.add(build.parent, arcname=f"llama.cpp-{tag}")
    bin_ = tmp_path / "fakebin"
    bin_.mkdir()
    (bin_ / "curl").write_text(f"""#!/usr/bin/env bash
out=""; url=""; w=""
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift ;; -w) w="$2"; shift ;; --retry|--max-time|--proto) shift ;; -*) ;; *) url="$1" ;; esac
  shift
done
[ -f "{tmp_path}/no-network" ] && exit 6
if [ -n "$w" ]; then echo https://github.com/ggml-org/llama.cpp/releases/tag/{tags[-1]}; exit 0; fi
case "$url" in https://api.github.com/*)  # the checksums GitHub publishes (0.19.3)
  for a in {rel}/*.tar.gz; do
    echo "\\"name\\": \\"$(basename "$a")\\","
    echo "\\"digest\\": \\"sha256:$(sha256sum "$a" | cut -d' ' -f1)\\""
  done; exit 0 ;;
esac
f="{rel}/$(basename "$url")"
[ -f "$f" ] || exit 22
cp "$f" "$out"
""")
    (bin_ / "curl").chmod(0o755)
    return bin_


def _script(tmp_path, bin_, tag=None, **env_extra):
    import subprocess
    from pathlib import Path
    script = Path(__file__).resolve().parents[1] / "scripts" / "get-llama.sh"
    env = dict(os.environ, PHOSPHOR_DATA=str(tmp_path / "data"),
               PHOSPHOR_ENGINES=str(tmp_path / "engines"), PATH=f"{bin_}:{os.environ['PATH']}")
    env.pop("PHOSPHOR_LLAMA_TAG", None)
    if tag:
        env["PHOSPHOR_LLAMA_TAG"] = tag
    env.update(env_extra)
    return subprocess.run(["bash", str(script), "cpu"], env=env, capture_output=True, text=True,
                          timeout=60)


def test_every_download_is_archived_with_its_source_and_installs_offline_later(tmp_path):
    import shutil
    bin_ = _fake_github(tmp_path)
    r = _script(tmp_path, bin_, "b12017")
    assert r.returncode == 0, r.stdout + r.stderr
    kept = tmp_path / "engines" / "llama.cpp" / "b12017"
    assert (kept / "llama-b12017-bin-ubuntu-x64.tar.gz").is_file()
    assert (kept / "llama.cpp-b12017-source.tar.gz").is_file()
    sums = (kept / "SHA256SUMS").read_text()
    assert "llama-b12017-bin-ubuntu-x64.tar.gz" in sums and "source" in sums
    assert "cmake -B build" in (kept.parent / "README.txt").read_text()
    # the internet is gone and the installed build with it: the archive brings it back
    (tmp_path / "no-network").touch()
    shutil.rmtree(tmp_path / "data" / "llama.cpp")
    r = _script(tmp_path, bin_, "b12017", PHOSPHOR_LLAMA_OFFLINE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "from your archive: llama-b12017-bin-ubuntu-x64.tar.gz" in r.stdout
    assert (tmp_path / "data" / "llama.cpp" / "current" / "llama-server").exists()
    # a release that was never archived can't come from nowhere, and says so
    r = _script(tmp_path, bin_, "b12611", PHOSPHOR_LLAMA_OFFLINE="1",
                PHOSPHOR_LLAMA_NOFALLBACK="1")
    assert r.returncode != 0 and "not in your archive" in r.stdout
    assert (tmp_path / "data" / "llama.cpp" / "current").resolve().name == "b12017-cpu"


def test_archive_only_keeps_a_release_without_installing_it(tmp_path):
    bin_ = _fake_github(tmp_path)
    r = _script(tmp_path, bin_, "b12611", PHOSPHOR_LLAMA_ARCHIVE_ONLY="1")
    assert r.returncode == 0, r.stdout + r.stderr
    kept = tmp_path / "engines" / "llama.cpp" / "b12611"
    assert (kept / "llama-b12611-bin-ubuntu-x64.tar.gz").is_file()
    assert (kept / "llama.cpp-b12611-source.tar.gz").is_file()
    assert not (tmp_path / "data" / "llama.cpp" / "current").exists()


def test_archive_check_and_the_engine_window(app, win, tmp_path, monkeypatch):
    setup_builds(tmp_path, monkeypatch, win.cfg["llamacpp"]["command"])
    win.cfg["llamacpp"]["command"] = "auto"
    win._send_text("/llama")
    assert pump(app, lambda: "archive    empty" in printed(win), 20)
    text = printed(win)
    assert "archive    empty" in text and "isn't in your archive yet" in text
    assert "checking   off" in text
    win._send_text("/llama archive")
    assert pump(app, lambda: "Kept in your archive" in printed(win), 20)
    kept = llamabuilds.archived()
    assert [(k.tag, k.backends, k.source) for k in kept] == [("b12017", ["cuda-13.4"], True)]
    win._send_text("/llama")
    assert pump(app, lambda: "b12017    cuda-13.4" in printed(win), 20)
    assert "source ✓" in printed(win)
    # the daily check is off until switched on, and only ever tells
    assert not llamabuilds.check_due()
    win._send_text("/llama check on")
    assert llamabuilds.check_state()["enabled"] and llamabuilds.check_due()
    monkeypatch.setattr(llamabuilds, "newest_release", lambda timeout=15.0: "b12611")
    win.check_llama_release(manual=True)
    assert pump(app, lambda: "llama.cpp b12611 is out (you run b12017)" in win.log.toPlainText(), 20)
    assert not llamabuilds.check_due()  # checked just now
    assert [b.tag for b in llamabuilds.installed() if b.current] == ["b12017"]  # nothing installed
    win._send_text("/llama check off")
    assert not llamabuilds.check_state()["enabled"]
    # the window lists installed and archived releases and switches between them
    win.open_engine_settings()
    dlg = win._engine_dlg
    assert pump(app, lambda: dlg.list.count() > 0, 20)  # read off the window's thread
    rows = [dlg.list.item(i).text() for i in range(dlg.list.count())]
    assert any(r.startswith("b12017") and "● IN USE: " in r and "source ✓" in r for r in rows)
    assert dlg.list.wordWrap()
    dlg._run("latest")
    assert pump(app, lambda: "llama.cpp is now b12500" in printed(win), 20)
    assert pump(app, lambda: any("b12500" in dlg.list.item(i).text() and "● IN USE" in
                                 dlg.list.item(i).text() for i in range(dlg.list.count())), 5)
    assert "the newest llama.cpp release is b12500" in dlg.log.toPlainText()
    dlg.close()


def test_a_versioned_release_installs_the_build_it_names_with_its_cuda_minor(tmp_path):
    """llama.cpp's v1.1.0 release has no programs, only nightly-tag.txt saying b12774;
    b12774 ships cuda-13.5 where Phosphor asked for cuda-13.4. Both were a 404 before."""
    import tarfile
    bin_ = _fake_github(tmp_path, tags=("b12774",))
    vdir = tmp_path / "releases"
    (vdir / "nightly-tag.txt").write_text("b12774\n")
    rel = tmp_path / "releases"
    cuda = tmp_path / "build-cuda" / "build" / "bin"
    cuda.mkdir(parents=True)
    (cuda / "llama-server").write_text("#!/bin/sh\necho 'version: 1 (cuda)'\nexit 0\n")
    (cuda / "llama-server").chmod(0o755)
    with tarfile.open(rel / "llama-b12774-bin-ubuntu-cuda-13.5-x64.tar.gz", "w:gz") as t:
        t.add(cuda.parent, arcname="build")
    rt = tmp_path / "rt"
    rt.mkdir()
    (rt / "libcudart.so.13").write_text("x")
    with tarfile.open(rel / "cudart-llama-b12774-bin-ubuntu-cuda-13.5-x64.tar.gz", "w:gz") as t:
        t.add(rt, arcname="rt")
    # HEAD requests (-I) answer from the same folder
    curl = (bin_ / "curl").read_text().replace(
        'cp "$f" "$out"', '[ -z "$out" ] && {{ cat "$f"; exit 0; }}\n[ "$out" = /dev/null ] && exit 0\ncp "$f" "$out"'.replace("{{", "{").replace("}}", "}"))
    (bin_ / "curl").write_text(curl)
    smi = bin_ / "nvidia-smi"
    smi.write_text("#!/bin/sh\ncase \"$*\" in *driver_version*) echo 580.95;; "
                   "*compute_cap*) echo 8.9;; *) echo ok;; esac\n")
    smi.chmod(0o755)
    import subprocess
    from pathlib import Path
    script = Path(__file__).resolve().parents[1] / "scripts" / "get-llama.sh"
    env = dict(os.environ, PHOSPHOR_DATA=str(tmp_path / "data"),
               PHOSPHOR_ENGINES=str(tmp_path / "engines"), PATH=f"{bin_}:{os.environ['PATH']}",
               PHOSPHOR_LLAMA_TAG="v1.1.0", PHOSPHOR_LLAMA_NOFALLBACK="1")
    r = subprocess.run(["bash", str(script), "cuda"], env=env, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "llama.cpp v1.1.0 is build b12774" in r.stdout
    assert (tmp_path / "data" / "llama.cpp" / "current").resolve().name == "b12774-cuda-13.5"
    from phosphor import llamabuilds, llamacpp
    assert llamacpp.build_of(str(tmp_path / "data" / "llama.cpp" / "current" / "llama-server")) \
        == "b12774"
    assert llamabuilds.tag_number("v1.1.0") > llamabuilds.tag_number("b12017")


def test_the_newest_release_is_told_by_its_build_number(monkeypatch):
    """So "b12774 is out" is compared with the b12774 you installed, never v1.1.0."""
    import io
    import urllib.request

    class R(io.BytesIO):
        def __init__(self, data, url):
            super().__init__(data)
            self._url = url

        def geturl(self):
            return self._url

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

    def fake(req, timeout=0):
        url = req.full_url
        if url.endswith("/releases/latest"):
            return R(b"", "https://github.com/ggml-org/llama.cpp/releases/tag/v1.1.0")
        if url.endswith("/v1.1.0/nightly-tag.txt"):
            return R(b"b12774\n", url)
        raise AssertionError(url)
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    from phosphor import llamabuilds
    assert llamabuilds.newest_release() == "b12774"
