# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.12: files that go with a model but aren't one. Strata's per-layer lookup table
(arch strata-ple) was called "an image or video model"; MTP heads split out of a model
(mtp-NAME.gguf, ~1 GB) were listed as a chat model that couldn't load."""

import pytest
import numpy as np

from phosphor import compat, gguf_info, models

gguf = pytest.importorskip("gguf")  # writes the test models (not in every distribution)


def _write(path, arch, *, blocks=0, mtp=0, tensors=("blk.0.attn_q.weight",), tokenizer=True):
    w = gguf.GGUFWriter(str(path), arch)
    w.add_type("model")
    if blocks:
        w.add_block_count(blocks)
    if mtp:
        w.add_uint32(f"{arch}.nextn_predict_layers", mtp)
    if tokenizer:
        w.add_tokenizer_model("gpt2")
        w.add_string("tokenizer.ggml.pre", "qwen4")
    for t in tensors:
        w.add_tensor(t, np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()
    return path


def test_stratas_ple_table_is_named_for_what_it_is(tmp_path):
    p = _write(tmp_path / "Qwen4-35B-A3B-PLE-Q8_0.gguf", "strata-ple",
               tensors=("ple.table",), tokenizer=False)
    info = gguf_info.read_info(p)
    assert not compat.is_chat_model(info)
    what = compat.what_it_is(info)
    assert "Strata's per-layer lookup table" in what and "image" not in what
    v = compat.check(str(p), None, arch=info.arch, not_chat=what)
    assert v is not None and v.blocks and v.kind == "not_chat"
    assert "goes with a model" in v.short


def test_mtp_heads_split_out_are_not_a_model(tmp_path):
    # 41 layers in the header, weights for the last (the MTP layer) only, plus the vocabulary
    p = _write(tmp_path / "mtp-Qwen4-35B-A3B-Q4_K_M.gguf", "qwen4exp", blocks=41, mtp=1,
               tensors=("token_embd.weight", "blk.40.attn_q.weight", "blk.40.nextn.eh_proj.weight"))
    info = gguf_info.read_info(p)
    assert info.mtp_only and not compat.is_chat_model(info)
    assert "multi-token prediction heads alone" in compat.what_it_is(info)


def test_a_full_model_with_mtp_heads_is_still_a_model(tmp_path):
    p = _write(tmp_path / "Qwen4-35B-A3B-UD-IQ4_NL.gguf", "qwen4exp", blocks=3, mtp=1,
               tensors=("token_embd.weight", "blk.0.attn_q.weight", "blk.1.attn_q.weight",
                        "blk.2.nextn.eh_proj.weight"))
    info = gguf_info.read_info(p)
    assert not info.mtp_only and compat.is_chat_model(info)


def test_the_model_list_marks_both_as_not_to_pick(tmp_path):
    _write(tmp_path / "STRATA-PLE-Q8_0.gguf", "strata-ple", tensors=("ple.table",), tokenizer=False)
    _write(tmp_path / "mtp-Qwen4-35B-A3B-BF16.gguf", "qwen4exp", blocks=41, mtp=1,
           tensors=("blk.40.attn_q.weight",))
    _write(tmp_path / "Qwen4-9B.gguf", "qwen4exp", blocks=2,
           tensors=("blk.0.attn_q.weight", "blk.1.attn_q.weight"))
    found = {p.name: p for p in models.scan_folders([tmp_path])}
    assert "Strata's per-layer" in found["STRATA-PLE-Q8_0"].not_chat
    assert "prediction heads alone" in found["mtp-Qwen4-35B-A3B-BF16"].not_chat
    assert found["Qwen4-9B"].not_chat == ""
