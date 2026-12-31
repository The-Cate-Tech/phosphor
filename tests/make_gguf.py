# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Tiny GGUF files for tests: a dense llama and a mixture of experts, random
weights, small enough to write in a blink. The dense one loads in a real
llama-server (norms are F32, which the CPU backend needs)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

try:
    import gguf
except ImportError:  # pragma: no cover
    gguf = None


def write_tiny(path: Path, n_expert: int = 0, n_expert_used: int = 0, n_layer: int = 2,
               dim: int = 64, n_ff: int = 128, n_vocab: int = 256, parts: int = 1) -> list[Path]:
    """Write a tiny model. parts > 1 writes -0000N-of-0000M shards (metadata in the
    first, tensors spread over all). Returns the paths written."""
    if gguf is None:  # Phosphor reads models without it (0.21.0); writing them needs it
        import pytest
        pytest.skip("the gguf package, which writes the test models, isn't installed")
    rng = np.random.default_rng(0)
    arch = "qwen3moe" if n_expert else "llama"
    n_head = 4

    def meta(w):
        w.add_name("tiny-moe" if n_expert else "tiny-test")
        w.add_context_length(512)
        w.add_embedding_length(dim)
        w.add_block_count(n_layer)
        w.add_feed_forward_length(n_ff)
        w.add_head_count(n_head)
        w.add_head_count_kv(n_head)
        w.add_rope_dimension_count(dim // n_head)
        w.add_layer_norm_rms_eps(1e-5)
        w.add_vocab_size(n_vocab)
        w.add_file_type(1)
        if n_expert:
            w.add_expert_count(n_expert)
            w.add_expert_used_count(n_expert_used)
        w.add_tokenizer_model("llama")
        toks = ["<unk>", "<s>", "</s>"] + [f"<0x{i:02X}>" for i in range(n_vocab - 3)]
        w.add_token_list(toks)
        w.add_token_scores([0.0] * n_vocab)
        w.add_token_types([2, 3, 3] + [6] * (n_vocab - 3))
        w.add_bos_token_id(1)
        w.add_eos_token_id(2)
        w.add_unk_token_id(0)

    tensors: list[tuple[str, tuple]] = [("token_embd.weight", (n_vocab, dim)),
                                        ("output_norm.weight", (dim,)),
                                        ("output.weight", (n_vocab, dim))]
    for i in range(n_layer):
        for nm, shp in (("attn_norm", (dim,)), ("attn_q", (dim, dim)), ("attn_k", (dim, dim)),
                        ("attn_v", (dim, dim)), ("attn_output", (dim, dim)),
                        ("ffn_norm", (dim,))):
            tensors.append((f"blk.{i}.{nm}.weight", shp))
        if n_expert:
            tensors += [(f"blk.{i}.ffn_gate_inp.weight", (n_expert, dim)),
                        (f"blk.{i}.ffn_gate_exps.weight", (n_expert, n_ff, dim)),
                        (f"blk.{i}.ffn_down_exps.weight", (n_expert, dim, n_ff)),
                        (f"blk.{i}.ffn_up_exps.weight", (n_expert, n_ff, dim)),
                        (f"blk.{i}.ffn_gate_shexp.weight", (n_ff, dim)),
                        (f"blk.{i}.ffn_down_shexp.weight", (dim, n_ff)),
                        (f"blk.{i}.ffn_up_shexp.weight", (n_ff, dim))]
        else:
            tensors += [(f"blk.{i}.ffn_gate.weight", (n_ff, dim)),
                        (f"blk.{i}.ffn_down.weight", (dim, n_ff)),
                        (f"blk.{i}.ffn_up.weight", (n_ff, dim))]

    def data(shape):
        a = rng.standard_normal(shape) * 0.05
        return (a.astype(np.float32) + 1.0) if len(shape) == 1 else a.astype(np.float16)

    written = []
    if parts == 1:
        w = gguf.GGUFWriter(str(path), arch)
        meta(w)
        for name, shape in tensors:
            w.add_tensor(name, data(shape))
        w.write_header_to_file()
        w.write_kv_data_to_file()
        w.write_tensors_to_file()
        w.close()
        return [path]
    stem = path.name[:-5] if path.name.endswith(".gguf") else path.name
    per = -(-len(tensors) // parts)
    for p in range(parts):
        part = path.parent / f"{stem}-{p + 1:05d}-of-{parts:05d}.gguf"
        w = gguf.GGUFWriter(str(part), arch)
        if p == 0:
            meta(w)
        w.add_uint16("split.no", p)
        w.add_uint16("split.count", parts)
        for name, shape in tensors[p * per:(p + 1) * per]:
            w.add_tensor(name, data(shape))
        w.write_header_to_file()
        w.write_kv_data_to_file()
        w.write_tensors_to_file()
        w.close()
        written.append(part)
    return written
