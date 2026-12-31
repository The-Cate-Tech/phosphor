# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import pytest

pytest.importorskip("gguf")

from phosphor import gguf_info  # noqa: E402
from make_gguf import write_tiny  # noqa: E402


def test_dense_model_layout(tmp_path):
    p = tmp_path / "tiny.gguf"
    write_tiny(p)
    info = gguf_info.read_info(p)
    assert info.error == ""
    assert (info.arch, info.n_layer, info.n_expert, info.is_moe) == ("llama", 2, 0, False)
    assert info.n_ctx_train == 512 and info.n_embd == 64 and info.file_type == "F16"
    assert len(info.layers) == 2 and all(ly.experts == 0 for ly in info.layers)
    assert info.embed_bytes == 256 * 64 * 2 and info.output_bytes == 256 * 64 * 2 + 64 * 4
    assert info.size_bytes == p.stat().st_size
    # a dense model reads every byte per token
    assert info.active_bytes_per_token == info.tensor_bytes < info.size_bytes
    # the same number llama-server prints as 'model params' for this file
    assert info.n_params == 115008


def test_moe_model_layout_and_active_bytes(tmp_path):
    p = tmp_path / "moe.gguf"
    write_tiny(p, n_expert=8, n_expert_used=2)
    info = gguf_info.read_info(p)
    assert info.error == "" and info.is_moe and info.arch == "qwen3moe"
    assert (info.n_expert, info.n_expert_used) == (8, 2)
    ly = info.layers[0]
    per_expert = 3 * 128 * 64 * 2  # gate, down, up at F16
    assert ly.experts == 8 * per_expert
    assert ly.shared == per_expert
    assert ly.other > 0
    # two of eight experts fire per token
    assert info.active_bytes_per_token == info.dense_bytes + info.expert_bytes // 4
    assert "8 experts per layer, 2 used per token" in info.summary()


def test_split_model_sums_all_parts(tmp_path):
    parts = write_tiny(tmp_path / "big.gguf", parts=3)
    assert len(parts) == 3
    info = gguf_info.read_info(parts[0])
    assert info.parts == 3 and info.n_layer == 2 and info.arch == "llama"
    assert info.size_bytes == sum(p.stat().st_size for p in parts)
    assert len(info.layers) == 2 and all(ly.other > 0 for ly in info.layers)


def test_not_a_gguf_reports_an_error(tmp_path):
    p = tmp_path / "bad.gguf"
    p.write_bytes(b"not a model")
    info = gguf_info.read_info(p)
    assert info.error and "bad.gguf" in info.error


def test_missing_file(tmp_path):
    info = gguf_info.read_info(tmp_path / "nope.gguf")
    assert info.error


def test_chat_template_decides_whether_thinking_can_be_switched(tmp_path):
    gguf = pytest.importorskip("gguf")
    import numpy as np

    from phosphor import gguf_info
    cases = {"switch": "{% if enable_thinking %}<think>{% endif %}", "always": "<think>\n",
             "": "{{ messages }}",
             # gpt-oss: always thinks; reasoning_effort sets how much (0.18.1)
             "effort": "Reasoning: {{ reasoning_effort | default('medium') }}<|channel|>analysis"}
    for want, tpl in cases.items():
        f = tmp_path / f"t-{want or 'none'}.gguf"
        w = gguf.GGUFWriter(str(f), "llama")
        w.add_block_count(1)
        w.add_chat_template(tpl + " " * 600)  # longer than the 500-character cut
        w.add_tensor("blk.0.attn_q.weight", np.zeros((8, 8), dtype=np.float16))
        w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()
        assert gguf_info.read_info(f).think == want


def test_gpt_oss_levels_are_offered_on_the_phone():
    """0.18.1: a gpt-oss fine-tune showed "Thinking: n/a" though it thinks."""
    from phosphor import link_chats, models
    prof = models.Profile(name="OpenAI-20B-NEOPlus", source="folder", kind="llamacpp",
                          reasoning=True, thinks=True, think_style="effort")
    t = link_chats.thinking_support(prof.think_switch if hasattr(prof, "think_switch")
                                    else "template", prof)
    assert t["can_think"] and t["levels"] and not t["can_turn_off"]


def test_the_size_table_agrees_with_the_gguf_package():
    """Phosphor reads models with its own table (0.21.0: no gguf package needed, which
    Fedora doesn't ship). If the package ever disagrees, one of the two is wrong."""
    import gguf
    theirs = {int(k): tuple(v) for k, v in gguf.GGML_QUANT_SIZES.items()}
    ours = gguf_info.QUANT_SIZES
    assert {k: ours[k] for k in theirs if k in ours} == {k: v for k, v in theirs.items()
                                                       if k in ours}
    assert not set(theirs) - set(ours), "the package knows a type the table doesn't"


def test_models_are_read_without_the_gguf_package(tmp_path, monkeypatch):
    import sys
    p = tmp_path / "tiny.gguf"
    write_tiny(p, n_expert=8, n_expert_used=2, n_layer=3)
    with_it = gguf_info._read_info(p)
    monkeypatch.setitem(sys.modules, "gguf", None)  # as on a system without the package
    without = gguf_info._read_info(p)
    assert without.error == "" and without == with_it
    assert without.n_layer == 3 and without.is_moe and without.n_params > 0
    # a file that isn't a model still gets a sentence, not a traceback
    junk = tmp_path / "junk.gguf"
    junk.write_bytes(b"GGUF" + b"\xff" * 64)
    assert gguf_info._read_info(junk).error


def test_a_damaged_header_never_reads_the_whole_file_into_memory(tmp_path, monkeypatch):
    """A header whose first count is garbage asked for 4x more of the file each time, up
    to all of it: a 40 GB model in memory. Now it stops at MAX_HEADER and says so."""
    import struct
    monkeypatch.setattr(gguf_info, "MAX_HEADER", 1 << 20)
    f = tmp_path / "big.gguf"
    # version 3, one tensor, one key whose name claims to be 2**40 bytes long
    head = b"GGUF" + struct.pack("<IQQ", 3, 1, 1) + struct.pack("<Q", 1 << 40)
    with open(f, "wb") as fh:
        fh.write(head)
        fh.truncate(64 << 20)  # a sparse 64 MB file
    asked = []
    real_open = open

    class Counting:
        def __init__(self, fh):
            self.fh = fh

        def read(self, n=-1):
            asked.append(n)
            return self.fh.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.fh.close()

    monkeypatch.setattr("builtins.open", lambda *a, **k: Counting(real_open(*a, **k)))
    with pytest.raises(ValueError, match="damaged"):
        gguf_info._FastReader(str(f))
    assert max(asked) <= 8 << 20, asked
