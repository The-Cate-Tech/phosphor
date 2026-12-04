# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.15.2: a failed load says why, the loader and picker agree on memory, and each card's
share of a split load is shown."""

from types import SimpleNamespace

from phosphor import learn, llamacpp, models


def test_pick_error_finds_the_reason_not_the_generic_line():
    errors = [
        "0.00.380.101 E llama_model_load: error loading model: missing tensor 'blk.0.attn_k.weight'",
        "0.00.380.200 E llama_model_load_from_file_impl: failed to load model",
        "0.00.383.189 E srv    load_model: failed to load model, '/mnt/drive/LLM/x.gguf'",
        "0.00.383.300 E main: exiting due to model loading error",
    ]
    got = llamacpp.pick_error(errors)
    assert got == "llama.cpp could not load it: missing tensor 'blk.0.attn_k.weight'"


def test_pick_error_prefers_a_specific_line_over_generic_ones():
    errors = ["0.00.1 E ggml_backend_cuda_buffer_type_alloc_buffer: allocating 9000 MiB on "
              "device 1: cudaMalloc failed: out of memory",
              "0.00.2 E srv    load_model: failed to load model, '/m.gguf'"]
    assert llamacpp.pick_error(errors).startswith("ggml_backend_cuda_buffer_type_alloc_buffer")


def test_pick_error_falls_back_to_the_last_generic_line():
    assert "failed to load model" in llamacpp.pick_error(
        ["0.1 E srv    load_model: failed to load model, '/m.gguf'"])
    assert llamacpp.pick_error([]) == ""


def test_pinned_host_memory_counts_as_system_ram():
    rep = llamacpp.LoadReport()
    rep.model_buffers_mb.update({"CUDA0": 2300.0, "CUDA1": 9800.0, "CUDA_Host": 1000.0,
                                 "CPU_Mapped": 500.0})
    assert rep.devices() == ["CUDA0", "CUDA1"]
    assert rep.per_device() == [("CUDA1", 9800.0), ("CUDA0", 2300.0)]
    assert rep.cpu_mb == 1500.0 and rep.gpu_mb == 12100.0


def test_header_kv_size_replaces_the_guess():
    guess = learn.kv_cache_gb(9.1, 32768)
    exact = learn.kv_cache_gb(9.1, 32768, kv_per_1k=0.05)
    assert round(exact, 2) == round(0.05 * 32.768, 2)
    assert exact < guess


def test_picker_and_loader_use_the_same_numbers():
    gpu = SimpleNamespace(vram_mb=16376, name="NVIDIA GeForce RTX 4070 Ti SUPER")
    hw = SimpleNamespace(gpus=[gpu], ram_gb=125)
    p = models.Profile(name="m", source="folder", kind="llamacpp", key="m.gguf", path="/x/m.gguf",
                       size_gb=9.1, params="26.1B", kv_gb_per_1k=0.05)
    fit = models.fit_of(p, hw, {})
    # 32k context (what the loader gives it), measured conversation memory
    assert abs(fit.need_gb - (9.1 + 0.05 * 32.768 + 0.5)) < 0.05


def test_token_table_is_left_out_of_the_card_estimate():
    gpu = SimpleNamespace(vram_mb=16376, name="NVIDIA GeForce RTX 4070 Ti SUPER")
    hw = SimpleNamespace(gpus=[gpu], ram_gb=125)
    p = models.Profile(name="q", source="folder", kind="llamacpp", key="q.gguf", path="/x/q.gguf",
                       size_gb=33.1, table_gb=11.5, kv_gb_per_1k=0.01)
    assert models.fit_of(p, hw, {}).need_gb < 23
