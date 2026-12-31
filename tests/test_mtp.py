# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.13.0: multi-token prediction. A model whose file has MTP heads runs with llama.cpp's
draft-mtp when the build knows it; /mtp turns it off, on, or sets how many tokens are
drafted; Strata gets its own --mtp switch."""

import numpy as np
import pytest

from phosphor import gguf_info, hardware, llamacpp, models

gguf = pytest.importorskip("gguf")  # writes the test models (not in every distribution)


def _gguf(path, heads: int = 0, tensor: bool = False):
    w = gguf.GGUFWriter(str(path), "qwen35")
    w.add_block_count(1)
    if heads:
        w.add_uint32("qwen35.nextn_predict_layers", heads)
    w.add_tensor("blk.0.attn_q.weight", np.zeros((8, 8), dtype=np.float16))
    if tensor:
        w.add_tensor("blk.1.nextn.eh_proj.weight", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()
    return path


def test_the_header_says_whether_a_model_has_mtp_heads(tmp_path):
    assert gguf_info.read_info(_gguf(tmp_path / "plain.gguf")).mtp_layers == 0
    assert gguf_info.read_info(_gguf(tmp_path / "mtp.gguf", heads=1)).mtp_layers == 1
    # heads present but the key missing (an older converter): the tensors give it away
    assert gguf_info.read_info(_gguf(tmp_path / "t.gguf", tensor=True)).mtp_layers == 1


@pytest.fixture
def build(monkeypatch):
    """A llama-server build whose --help lists draft-mtp (or not)."""
    def make(knows: bool):
        llamacpp._help_cache["/x/llama-server"] = (
            "--spec-type [none|draft-simple|draft-mtp|ngram-mod]" if knows else "--spec-type [none]")
        return "/x/llama-server"
    yield make
    llamacpp._help_cache.clear()


def prof(**kw):
    return models.Profile(name="Qwen3.6-27B-MTP", kind="llamacpp", source="folder",
                          path="/m.gguf", **kw)


def test_a_model_with_heads_drafts_two_tokens_by_default(build):
    exe = build(True)
    said = []
    args = models.mtp_args(prof(mtp_heads=1), exe, said.append)
    assert args == ["--spec-type", "draft-mtp", "--spec-draft-n-max", "2"]
    assert said[0].startswith("MTP on")


def test_off_means_off(build):
    assert models.mtp_args(prof(mtp_heads=1, mtp="off"), build(True)) == []


def test_how_many_tokens_is_yours_to_choose(build):
    args = models.mtp_args(prof(mtp_heads=1, mtp_draft=3), build(True))
    assert args[-1] == "3"


def test_no_heads_no_flags_and_asking_for_it_explains(build):
    exe = build(True)
    assert models.mtp_args(prof(), exe) == []
    said = []
    assert models.mtp_args(prof(mtp="on"), exe, said.append) == []
    assert "no MTP heads" in said[0] and "-MTP" in said[0]


def test_an_old_build_says_to_update(build):
    said = []
    assert models.mtp_args(prof(mtp_heads=1), build(False), said.append) == []
    assert "/llama update" in said[0]


def test_saved_settings_are_kept_sane():
    p = models.Profile.from_dict({"name": "x", "mtp": "sometimes", "mtp_draft": 9})
    assert p.mtp == "auto" and p.mtp_draft == 4


def test_strata_mtp_switch(monkeypatch, tmp_path):
    monkeypatch.setattr(models, "STATE_PATH", tmp_path / "models.json")

    class Big:
        max_vram_gb, ram_gb = 16.0, 0

    class Small:
        max_vram_gb, ram_gb = 8.0, 0
    assert "--mtp" not in hardware.strata_command(Big())  # auto on a big card: Strata decides
    assert "--mtp off --context 8k" in hardware.strata_command(Small())  # as before
    hardware.set_strata_mtp("off")
    assert hardware.strata_command(Big()).endswith("--mtp off")
    hardware.set_strata_mtp("on")
    assert hardware.strata_command(Big()).endswith("--mtp on")
    assert hardware.strata_command(Small()).endswith("--mtp on --context 8k")
