# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The offline packs: cut into parts under the size limit, unpacked side by side, the big
files joined again and every file checked; and Whisper models kept by Phosphor."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _packs():
    spec = importlib.util.spec_from_file_location("offline_packs", ROOT / "scripts" / "offline_packs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pack(tmp_path: Path) -> tuple[Path, dict]:
    off = tmp_path / "pack" / "offline"
    files = {"whisper/large-v3/model.bin": os.urandom(3_300_000),
             "whisper/large-v3/config.json": b'{"a": 1}',
             "voices/kokoro/model.onnx": os.urandom(900_000)}
    rows = ["file\tbytes\tsha256\tsource\tlicence"]
    for rel, data in files.items():
        (off / rel).parent.mkdir(parents=True, exist_ok=True)
        (off / rel).write_bytes(data)
        rows.append(f"{rel}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}\thf\tMIT")
    (off / "MANIFEST-test.tsv").write_text("\n".join(rows) + "\n")
    return off.parent, files


def test_parts_stay_under_the_limit_and_join_back_exactly(tmp_path):
    mod = _packs()
    pack, files = _pack(tmp_path)
    limit = (1 << 20) + 1_500_000  # pieces of 1.5 MB
    parts = mod.make_parts(pack, tmp_path / "out", "whisper", "9.9.9", limit=limit)
    assert len(parts) >= 2 and all(p.stat().st_size <= limit for p in parts)
    assert parts[0].name == "phosphor-9.9.9-offline-whisper-01.tar"
    dest = tmp_path / "unpacked"
    dest.mkdir()
    for p in parts:
        with tarfile.open(p) as t:
            t.extractall(dest, filter="data")
    off = dest / "phosphor-9.9.9" / "offline"
    assert (off / "whisper/large-v3/model.bin.000").exists()
    r = subprocess.run(["bash", str(ROOT / "scripts" / "offline-join.sh"), str(off)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "joining model.bin from 3 pieces" in r.stdout and "3 files checked" in r.stdout
    for rel, data in files.items():
        assert (off / rel).read_bytes() == data
    assert not list(off.rglob("*.000"))


def test_a_damaged_file_stops_the_install(tmp_path):
    pack, _ = _pack(tmp_path)
    off = pack / "offline"
    (off / "voices/kokoro/model.onnx").write_bytes(b"not the model")
    r = subprocess.run(["bash", str(ROOT / "scripts" / "offline-join.sh"), str(off)],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "DAMAGED: voices/kokoro/model.onnx" in r.stdout


def test_whisper_models_kept_by_phosphor_load_by_path_and_switch(tmp_path, monkeypatch):
    from phosphor import whisper_models as wm
    (tmp_path / "whisper" / "medium.en").mkdir(parents=True)
    (tmp_path / "whisper" / "medium.en" / "model.bin").write_bytes(b"x")
    (tmp_path / "whisper" / "tiny").mkdir()  # no model.bin: not a model
    assert wm.installed(tmp_path) == ["medium.en"]
    assert wm.path_for("medium.en", tmp_path) == str(tmp_path / "whisper" / "medium.en")
    assert wm.path_for("small.en", tmp_path) == "small.en"  # faster-whisper's own, as before
    assert wm.chosen({"stt": {"model": "small.en"}}, tmp_path) == "small.en"
    wm.choose("medium.en", tmp_path)
    assert wm.chosen({"stt": {"model": "small.en"}}, tmp_path) == "medium.en"


def test_install_sh_uses_the_packs_and_never_pypi():
    s = (ROOT / "install.sh").read_text()
    assert 'PIP_FROM=(--no-index --find-links "$OFF/wheels")' in s
    assert 'bash "$SRC/scripts/offline-join.sh" "$OFF"' in s
    assert "PHOSPHOR_LLAMA_OFFLINE=1" in s
    assert s.count('"${PIP_FROM[@]}"') == 3


def test_a_vision_file_is_paired_only_when_it_surely_belongs(tmp_path):
    from phosphor.models import projector_for
    star = tmp_path / "gemma-4-E4B-heretic"
    star.mkdir()
    model = star / "gemma-4-E4B-it-ultra-uncensored-heretic-Q4_K_M.gguf"
    proj = star / "gemma-4-E4B-it-mmproj-BF16.gguf"
    model.write_bytes(b"GGUF")
    proj.write_bytes(b"GGUF")
    assert projector_for(model) == proj  # named for it
    shared = tmp_path / "16gb"
    shared.mkdir()
    a = shared / "DeepSeek-V4-Pro-Qwen3.5-9B-heretic.Q8_0.gguf"
    b = shared / "dolphin3-8b.gguf"
    pa = shared / "DeepSeek-V4-Pro-Qwen3.5-9B-heretic.mmproj-Q8_0.gguf"
    loose = shared / "mmproj-F16.gguf"
    for f in (a, b, pa, loose):
        f.write_bytes(b"GGUF")
    assert projector_for(a) == pa
    assert projector_for(b) is None  # a folder of many models: the loose one is nobody's
    own = tmp_path / "lmstudio" / "SomeVL"
    own.mkdir(parents=True)
    m = own / "SomeVL-7B-Q4_K_M.gguf"
    p = own / "mmproj-model-f16.gguf"
    m.write_bytes(b"GGUF")
    p.write_bytes(b"GGUF")
    assert projector_for(m) == p  # alone with its model in its own folder
