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

import pytest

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


# ------------------------------------------------------------------ 0.15.1

def _split_gguf(folder: Path, stem: str, arch: str, table: bool = False) -> Path:
    gguf = pytest.importorskip("gguf")
    import numpy as np
    first = folder / f"{stem}-00001-of-00002.gguf"
    w = gguf.GGUFWriter(str(first), arch)
    w.add_block_count(1)
    w.add_tokenizer_model("gpt2")
    w.add_tensor("blk.0.attn_q.weight", np.zeros((16, 16), dtype=np.float16))
    if table:
        w.add_tensor("per_layer_token_embd.weight", np.zeros((64, 64), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return first


def test_a_split_model_missing_a_piece_says_which(tmp_path):
    from phosphor import compat, models
    first = _split_gguf(tmp_path, "Qwen4-35B-A3B-UD-IQ4_NL", "qwen4exp")
    second = tmp_path / "Qwen4-35B-A3B-UD-IQ4_NL-00002-of-00002.gguf"
    (tmp_path / (second.name + ".part")).write_bytes(b"half")
    prof = [p for p in models.scan_folders([tmp_path]) if "Qwen4" in p.name][0]
    assert prof.missing_parts == f"{second.name} (still downloading)"
    v = compat.check_profile(prof, None)
    assert v.kind == "missing" and second.name in v.why and v.blocks
    second.write_bytes(b"GGUF")
    prof = [p for p in models.scan_folders([tmp_path]) if "Qwen4" in p.name][0]
    v = compat.check_profile(prof, None)
    assert prof.missing_parts == "" and (v is None or v.kind != "missing")
    assert first.exists()


def test_a_token_table_stays_in_system_ram(tmp_path):
    from phosphor import gguf_info, models
    first = _split_gguf(tmp_path, "Qwen4-35B-A3B-UD-IQ4_NL", "qwen4exp", table=True)
    assert gguf_info.read_info(first).table_bytes == 64 * 64 * 2
    assert models.table_args(11.5, [])[0] == []  # llama.cpp keeps it in RAM itself; -ot broke --fit
    assert "11.5 GB token table stays in system RAM" in models.table_args(11.5, [])[1]
    assert models.table_args(11.5, ["--ple", "x"]) == ([], "")  # your own choice wins
    assert models.table_args(0.1, []) == ([], "")


def test_files_for_other_programs_say_so_and_what_to_get(tmp_path):
    from phosphor import compat
    for f in ("gpt-oss-20b.gguf", "gemma4-12b-heretic-with-proj-ltx-2.5-Q8_0_ROCMFPX.gguf"):
        (tmp_path / f).write_bytes(b"GGUF")
    v = compat.check(str(tmp_path / "gpt-oss-20b.gguf"), None, arch="gptoss")
    assert v.kind == "other_format" and v.short == "made for Ollama, not llama.cpp"
    assert "/get gpt-oss-20b" in v.why and "ggml-org/gpt-oss-20b-GGUF" in v.why
    v = compat.check(str(tmp_path / "gemma4-12b-heretic-with-proj-ltx-2.5-Q8_0_ROCMFPX.gguf"),
                     None, not_chat="a video model (no architecture named)")
    assert v.short == "needs a patched engine for AMD cards" and "won't run on NVIDIA" in v.why


def test_ltx25_is_a_ch6_family_whose_sign_in_parts_are_listed_not_fetched(tmp_path):
    from phosphor import pictures
    fam = pictures.family_of("", "ltx-2.5-22b-dev-transformer-Q4_K_M.gguf")
    assert fam.key == "ltx25-dev" and fam.audio and fam.does.startswith("text → video with sound")
    assert pictures.family_of("", "gemma4-12b-with-proj-ltx-2.5-Q8_0.gguf") is None  # a part
    m = tmp_path / "ltx-2.5-22b-dev-transformer-Q4_K_M.gguf"
    m.write_bytes(b"GGUF")
    plan = pictures.plan_for(m, "", [tmp_path])
    assert [p.role for p in plan.missing] == ["llm", "vae", "audio_vae"]
    assert all(p.gated for p in plan.missing) and "sign in" in plan.missing_text()
    (tmp_path / "gemma4-12b-heretic-with-proj-ltx-2.5-Q8_0_ROCMFPX.gguf").write_bytes(b"x")
    assert pictures.plan_for(m, "", [tmp_path]).missing[0].role == "llm"  # ROCm one ignored
    for f in ("gemma4-12b-with-proj-ltx-2.5-Q8_0.gguf", "ltx-2.5-video-vae-conv-bf16.safetensors",
              "ltx-2.5-audio-vae-bf16.safetensors"):
        (tmp_path / f).write_bytes(b"x")
    plan = pictures.plan_for(m, "", [tmp_path])
    assert plan.ready
    body = pictures.request(plan.family, pictures.Ask("waves", frames=30))
    assert body["video_frames"] == 33 and body["output_format"] == "avi"


def test_the_appimages_whisper_is_found_after_your_own(tmp_path, monkeypatch):
    from phosphor import whisper_models as wm
    share = tmp_path / "share"
    (share / "whisper" / "small.en").mkdir(parents=True)
    (share / "whisper" / "small.en" / "model.bin").write_bytes(b"x")
    data = tmp_path / "data"
    monkeypatch.setattr(wm, "DATA_DIR", data)
    monkeypatch.setenv("PHOSPHOR_SHARE", str(share))
    assert wm.path_for("small.en") == str(share / "whisper" / "small.en")
    assert wm.installed() == ["small.en"]
    (data / "whisper" / "small.en").mkdir(parents=True)
    (data / "whisper" / "small.en" / "model.bin").write_bytes(b"y")
    assert wm.path_for("small.en") == str(data / "whisper" / "small.en")  # yours first
    monkeypatch.delenv("PHOSPHOR_SHARE")
    assert wm.bundled_root() is None
