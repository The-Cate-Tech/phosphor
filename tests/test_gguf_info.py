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
    import gguf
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
