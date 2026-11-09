# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import csv

from phosphor import bench


def full_result():
    return {"model": "qwen3-8b", "mode": "full", "runs": [
        {"tok_s": 31.0, "gen_tok_s": 30.2, "first_token_s": 0.41, "tokens": 300,
         "gen_tokens": 300, "seconds": 10.3},
        {"tok_s": 33.0, "gen_tok_s": 32.5, "first_token_s": 0.30, "tokens": 300,
         "gen_tokens": 300, "seconds": 9.5},
        {"tok_s": 29.0, "gen_tok_s": 28.9, "first_token_s": 0.35, "tokens": 300,
         "gen_tokens": 300, "seconds": 10.8}],
        "prompt": {"prompt_tokens": 1480, "prompt_tok_s": 2100.0, "first_token_s": 0.7},
        "monitor": {"samples": 40, "cpu_util": {"avg": 22.0, "max": 60.0}, "gpus": [
            {"name": "RTX 4070 Ti SUPER", "vendor": "nvidia", "util": {"avg": 88.0, "max": 99.0},
             "power": {"avg": 210.0, "max": 262.0}, "vram_used_mb": {"avg": 6000.0, "max": 6400.0},
             "temp": {"avg": 60.0, "max": 68.0}, "pcie_gen": {"avg": 3.8, "max": 4.0},
             "pcie_width": {"avg": 16.0, "max": 16.0}, "pcie_gen_max": 4, "pcie_width_max": 16},
            {"name": "RTX 4060", "vendor": "nvidia", "util": {"avg": 2.0, "max": 5.0},
             "power": {"avg": 12.0, "max": 14.0}, "vram_used_mb": {"avg": 300.0, "max": 300.0},
             "temp": {"avg": 40.0, "max": 41.0}, "pcie_gen": {"avg": 1.0, "max": 1.0},
             "pcie_width": {"avg": 4.0, "max": 4.0}, "pcie_gen_max": 4, "pcie_width_max": 4}]}}


def test_summarise_takes_medians_and_the_busiest_gpu():
    s = bench.summarise(full_result())
    assert s["tok_s"] == 30.2 and s["first_token_s"] == 0.35 and s["runs"] == 3
    assert s["counts"] == "server" and s["prompt_tok_s"] == 2100.0
    assert s["gpu"] == "RTX 4070 Ti SUPER" and s["gpu_power_max"] == 262.0
    assert s["pcie_now"] == "Gen4 x16" and s["pcie_max"] == "Gen4 x16" and s["pcie_gen_avg"] == 3.8
    assert s["gpu_vram_max_gb"] == 6.25 and s["cpu_util_avg"] == 22.0
    assert '"name":"RTX 4060"' in s["gpus"]


def test_quick_result_without_server_counts():
    s = bench.summarise({"model": "m", "mode": "quick", "runs": [
        {"tok_s": 12.0, "first_token_s": 1.2, "tokens": 300, "seconds": 26.0}]})
    assert s["tok_s"] == 12.0 and s["counts"] == "estimated" and "gpu" not in s
    lines = bench.result_lines({"runs": [{"tok_s": 12.0, "first_token_s": 1.2, "tokens": 300,
                                          "seconds": 26.0}]})
    assert lines[0].strip().startswith("generation  12.0 tok/s")
    assert any("estimated from streamed pieces" in ln for ln in lines)


def test_record_and_leaderboard(tmp_path):
    path = tmp_path / "bench.csv"
    s = bench.record(full_result(), "Ryzen 9 5900X / RTX 4070 Ti SUPER + RTX 4060", "plain",
                     "0.6.0", path=path, distro="Rocky Linux 10.2", engine="llamacpp",
                     device="CUDA0", context=8192)
    assert s["tok_s"] == 30.2
    bench.record({"model": "slow-70b", "mode": "quick", "runs": [
        {"tok_s": 4.0, "first_token_s": 2.0, "tokens": 300, "seconds": 75.0}]},
        "Ryzen 9 5900X / RTX 4070 Ti SUPER + RTX 4060", "plain", "0.6.0", path=path)
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0].keys()) == bench.FIELDS
    r = rows[0]
    assert (r["engine"], r["device"], r["context"], r["mode"], r["runs"]) == (
        "llamacpp", "CUDA0", "8192", "full", "3")
    assert (r["tok_s"], r["prompt_tok_s"], r["pcie_now"], r["gpu_power_max"]) == (
        "30.2", "2100.0", "Gen4 x16", "262")
    assert r["distro"] == "Rocky Linux 10.2" and r["counts"] == "server"
    board = bench.leaderboard("Ryzen 9 5900X / RTX 4070 Ti SUPER + RTX 4060", path=path)
    assert [b["model"] for b in board] == ["qwen3-8b", "slow-70b"]
    assert board[0]["engine"] == "llamacpp" and board[0]["prompt_tok_s"] == "2100.0"
    lines = bench.bar_lines(board, 60, mark="slow-70b")
    assert lines[0].startswith(" qwen3-8b") and lines[1].startswith("*slow-70b")
    assert bench.leaderboard("another machine", path=path) == []


def test_old_bench_file_is_kept_aside(tmp_path):
    path = tmp_path / "bench.csv"
    path.write_text("date,machine,model,profile,tok_s,first_token_s,tokens,seconds,phosphor\n"
                    "2026-11-01 10:00,m,old,plain,20.0,0.5,300,15.0,0.5.2\n")
    bench.record({"model": "new", "mode": "quick", "runs": [
        {"tok_s": 10.0, "first_token_s": 1.0, "tokens": 300, "seconds": 30.0}]},
        "m", "plain", "0.6.0", path=path)
    assert (tmp_path / "bench-old-format.csv").read_text().startswith("date,machine,model")
    board = bench.leaderboard(path=path)
    assert [b["model"] for b in board] == ["new"]


def test_result_lines_full():
    lines = bench.result_lines(full_result())
    text = "\n".join(lines)
    assert "median of 3" in text and "reading     2100 tok/s" in text
    assert "RTX 4070 Ti SUPER: load 88% avg / 99% peak, 210 W avg / 262 W peak" in text
    assert "PCIe        Gen4 x16 while busy, average Gen3.8" in text
    assert "RTX 4060: load 2% avg" in text and "CPU         22% average" in text


def test_long_prompt_is_long_and_unique():
    a, b = bench.long_prompt("2026-11-04 01:00"), bench.long_prompt("2026-11-04 01:01")
    assert a != b and len(a) > bench.PROMPT_TOKENS_WANTED * 4
    assert a.endswith("what was the engineer doing?")
