# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Can this llama.cpp run this .gguf? Image models, projectors, architectures newer than
the build, and files that crashed before are all told apart before loading."""

import pytest
import numpy as np

from phosphor import compat, gguf_info, hardware, loadfail, models

from make_gguf import write_tiny

gguf = pytest.importorskip("gguf")  # writes the test models (not in every distribution)


def fake_build(tmp_path, archs=(b"llama", b"qwen2", b"gemma", b"qwen3moe"), tag="b12017"):
    d = tmp_path / f"{tag}-cuda-13.4"
    d.mkdir()
    exe = d / "llama-server"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    (d / "libllama.so").write_bytes(b"\x7fELF junk\0" + b"\0".join(archs) + b"\0more junk")
    return str(exe)


def gguf_with(path, arch, tokenizer=True, general_type="model"):
    w = gguf.GGUFWriter(str(path), arch)
    w.add_type(general_type)
    w.add_block_count(1)
    if tokenizer:
        w.add_tokenizer_model("gpt2")
    w.add_tensor("blk.0.attn_q.weight", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return path


def test_an_architecture_the_build_never_heard_of_needs_a_newer_llama_cpp(tmp_path):
    exe = fake_build(tmp_path)
    newer = gguf_with(tmp_path / "Qwen4-Next-Q4_K_M.gguf", "qwen4next")
    v = compat.check_file(str(newer), exe)
    assert v.kind == "newer" and v.short == "needs a newer llama.cpp" and not v.blocks
    assert "'qwen4next'" in v.why and "b12017" in v.why and "/llama update" in v.why
    known = gguf_with(tmp_path / "Qwen3-30B-A3B-Q4_K_M.gguf", "qwen3moe")
    assert compat.check_file(str(known), exe) is None


def test_nothing_is_said_when_the_library_cant_be_judged(tmp_path):
    d = tmp_path / "odd"
    d.mkdir()
    exe = d / "llama-server"
    exe.write_text("#!/bin/sh\n")  # a wrapper script, no libllama beside it
    exe.chmod(0o755)
    f = gguf_with(tmp_path / "m.gguf", "qwen4next")
    assert compat.knows_arch("qwen4next", str(exe)) is None
    assert compat.check_file(str(f), str(exe)) is None


def test_image_models_and_projectors_are_not_chat_models(tmp_path):
    exe = fake_build(tmp_path)
    image = gguf_with(tmp_path / "Qwen-Image-2.1-Turbo-Q2_K.gguf", "qwen_image", tokenizer=False)
    v = compat.check_file(str(image), exe)
    # a picture model Phosphor can run goes to CH6 (stable-diffusion.cpp), not to llama.cpp
    assert v.kind == "picture" and v.blocks and "Qwen Image 2.1" in v.why and "CH6" in v.why
    other = gguf_with(tmp_path / "sdxl-thing.gguf", "sdxl", tokenizer=False)
    v = compat.check_file(str(other), exe)
    assert v.kind == "not_chat" and v.blocks and "an image model (sdxl): text → image" in v.why
    proj = gguf_with(tmp_path / "vision-proj.gguf", "clip", tokenizer=False, general_type="mmproj")
    assert "vision projector" in compat.check_file(str(proj), exe).why


def test_the_folder_scan_keeps_what_the_header_said_and_the_loader_refuses_image_models(tmp_path):
    exe = fake_build(tmp_path)
    folder = tmp_path / "models"
    folder.mkdir()
    write_tiny(folder / "Tiny-Q4_K_M.gguf")
    gguf_with(folder / "Qwen-Image-Q2_K.gguf", "qwen_image", tokenizer=False)
    found = {p.name: p for p in models.scan_folders([folder])}
    assert found["Tiny-Q4_K_M"].not_chat == "" and compat.check_profile(found["Tiny-Q4_K_M"], exe) is None
    img = found["Qwen-Image-Q2_K"]
    assert img.not_chat and compat.check_profile(img, exe).kind == "picture"
    said = []
    got = models.prepare_folder(img, said.append, cfg={"llamacpp": {"command": exe}},
                                hw=hardware.Hardware(physical_cores=2))
    assert got is None and any("not a chat model" in s for s in said)


def test_a_crash_on_this_build_beats_the_architecture_check(tmp_path):
    exe = fake_build(tmp_path)
    f = gguf_with(tmp_path / "mtp-Qwen3.8-Q4_0.gguf", "qwen3moe")
    loadfail.record(str(f), "b12017", "llama-server was killed by signal 11", crashed=True)
    v = compat.check_file(str(f), exe)
    assert v.kind == "crashed" and v.short == "crashed on b12017" and not v.blocks
    newer_exe = fake_build(tmp_path, tag="b12500")
    assert compat.check_file(str(f), newer_exe) is None  # a newer build: a fresh try


def test_the_header_reader_keeps_the_tokenizer_and_type(tmp_path):
    f = gguf_with(tmp_path / "x.gguf", "llama", general_type="model")
    info = gguf_info.read_info(f)
    assert info.tokenizer == "gpt2" and info.general_type == "model"


def test_the_licence_is_read_from_the_header_and_explained(tmp_path):
    from phosphor import learn
    w = gguf.GGUFWriter(str(tmp_path / "m.gguf"), "llama")
    w.add_block_count(1)
    w.add_tokenizer_model("gpt2")
    w.add_license("apache-2.0")
    w.add_tensor("blk.0.attn_q.weight", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    assert gguf_info.read_info(tmp_path / "m.gguf").license == "apache-2.0"
    found = models.scan_folders([tmp_path])
    assert found[0].license == "apache-2.0"
    assert learn.license_text("apache-2.0")[0] == "open"
    assert learn.license_text("MIT")[0] == "open"
    kind, text = learn.license_text("llama3.1")
    assert kind == "terms" and "publisher's own terms" in text
    assert learn.license_text("")[0] == "unknown"


def test_copies_for_sharing_leave_out_home_user_and_computer_name(monkeypatch):
    import getpass
    import socket
    from pathlib import Path

    from phosphor.privacy import scrub
    monkeypatch.setattr(Path, "home", staticmethod(lambda: Path("/home/alex")))
    monkeypatch.setattr(getpass, "getuser", lambda: "alex")
    monkeypatch.setattr(socket, "gethostname", lambda: "syn-2001-0db8-0000-0000-0000-0000-0000-0001")
    raw = ("alex@syn-2001-0db8-0000-0000-0000-0000-0000-0001:~/Downloads$ phosphor\n"
           "loading model '/home/alex/Phosphor/models/Abiray/m.gguf'")
    out = scrub(raw)
    assert "alex" not in out and "2001-0db8" not in out
    assert out.startswith("you@this-computer:~/Downloads$") and "'~/Phosphor/models/Abiray" in out
    assert scrub("") == ""
    # the name is taken out whatever its capitals (0.21.0): network names are lower case
    monkeypatch.setattr(socket, "gethostname", lambda: "Workstation")
    out = scrub("listening on workstation.tail1234.ts.net and WORKSTATION.local (Workstation)")
    assert "orkstation" not in out.lower().replace("this-computer", "")
    assert out.count("this-computer") == 3
