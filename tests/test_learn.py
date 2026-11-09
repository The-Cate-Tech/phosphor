# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import csv
import zipfile

import pytest

from phosphor import bench, hardware, learn, reader
from phosphor.ui.chattape import ChatTape, Formatter, render, tail_text

LAPTOP = [hardware.GPU(0, "NVIDIA GeForce RTX 4060 Laptop GPU", 8188)]
WORKSTATION = [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376),
         hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188)]


# ------------------------------------------------------------------ glossary
@pytest.mark.parametrize("asked, title", [
    ("tokens", "Token"), ("Q4_K_M", "Quantization (Q4_K_M and friends)"),
    ("uncensored", "Abliterated / uncensored"), ("ttft", "Time to first token"),
    ("temp", "Temperature"), ("quantiz", "Quantization (Q4_K_M and friends)"),
])
def test_glossary_understands_aliases_and_prefixes(asked, title):
    assert learn.lookup(asked)[0] == title


def test_every_alias_points_at_a_real_entry():
    assert all(target in learn.GLOSSARY for target in learn.ALIASES.values())
    assert learn.lookup("flux capacitor") is None


# ------------------------------------------------------------------ names
@pytest.mark.parametrize("name, family, size, active, quant", [
    ("bartowski/Dolphin3.0-Llama3.1-8B-GGUF/Dolphin3.0-Llama3.1-8B-Q4_K_M.gguf",
     "Llama 3.1 (Meta)", 8, 0, "Q4_K_M"),
    ("Qwen3.6-35B-A3B-UD-Q4_K_XL", "Qwen 3.6 (Alibaba)", 35, 3, "Q4_K_XL"),
    ("DeepSeek-R1-Distill-Qwen-7B-Q5_K_M", "Qwen (Alibaba)", 7, 0, "Q5_K_M"),
    ("openai/gpt-oss-20b", "gpt-oss (OpenAI's open-weight model)", 21, 3.6, "MXFP4"),
    ("smollm2-360m-instruct-q8_0", "SmolLM (Hugging Face)", 0.36, 0, "Q8_0"),
    ("Mistral-Small-3.2-24B-Instruct-2506-IQ4_XS", "Mistral Small (Mistral AI)", 24, 0,
     "IQ4_XS"),
])
def test_decode_model_names(name, family, size, active, quant):
    d = learn.decode(name)
    assert (d.family, d.size_b, d.active_b, d.quant) == (family, size, active, quant)
    assert d.lines()


def test_decode_explains_fine_tunes():
    tunes = learn.decode("Josiefied-Qwen3-8B-abliterated-v1-Q4_K_M").tunes
    assert any("abliterated" in t for t in tunes) and any("Josiefied" in t for t in tunes)
    assert learn.decode("Qwen3.6-35B-A3B-UD-Q4_K_XL").unsloth_dynamic
    assert learn.decode("x", params="8B", quant="Q6_K").bits == 6.6


# ------------------------------------------------------------------ fit
def test_an_8b_q4_fits_the_laptop_and_runs_at_a_sensible_speed():
    fit = learn.estimate_fit(4.9, LAPTOP, 32, params_b=8)
    assert fit.verdict == "fits" and 25 < fit.speed < 50
    assert learn.fit_line(fit).startswith("FITS: needs about 5.9 GB")


def test_bigger_models_spill_and_slow_down_and_moe_is_called_out():
    assert learn.estimate_fit(8.2, LAPTOP, 32, params_b=12).verdict == "spills"
    moe = learn.estimate_fit(22.0, LAPTOP, 32, params_b=35, active_b=3)
    assert moe.verdict == "spills" and "mixture of experts" in moe.why
    assert learn.estimate_fit(60, LAPTOP, 32, params_b=100).verdict == "too big"


def test_the_workstations_biggest_card_is_used():
    fit = learn.estimate_fit(8.2, WORKSTATION, 128, params_b=12)
    assert fit.verdict == "fits" and fit.vram_gb > 14


def test_no_gpu_and_unknown_size():
    assert learn.estimate_fit(0, LAPTOP, 32).verdict == "unknown"
    assert "no NVIDIA GPU" in learn.fit_line(learn.estimate_fit(4.9, [], 32, params_b=8))


def test_bandwidth_table_matches_the_laptop_before_the_desktop_card():
    assert learn.gpu_bandwidth("NVIDIA GeForce RTX 4060 Laptop GPU") == 256
    assert learn.gpu_bandwidth("NVIDIA GeForce RTX 4060") == 272
    assert learn.gpu_bandwidth("NVIDIA GeForce RTX 4070 Ti SUPER") == 672
    assert learn.gpu_bandwidth("Some Future Card") is None


# ------------------------------------------------------------------ /read
def test_read_text_and_truncate(tmp_path):
    f = tmp_path / "notes.md"
    f.write_text("# Notes\n\n" + "word " * 5000)
    doc = reader.read_document(str(f), max_chars=2000)
    assert doc.name == "notes.md" and doc.truncated and len(doc.text) <= 2000
    assert doc.total_chars > 20000 and doc.approx_tokens == reader.approx_tokens(doc.text)


def _zip(path, member, xml):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(member, xml)


def test_read_word_and_libreoffice_documents(tmp_path):
    _zip(tmp_path / "a.docx", "word/document.xml",
         "<w:document><w:body><w:p><w:r><w:t>Hello &amp; welcome</w:t></w:r></w:p>"
         "<w:p><w:r><w:t>Second paragraph</w:t></w:r></w:p></w:body></w:document>")
    assert reader.read_document(str(tmp_path / "a.docx")).text == \
        "Hello & welcome\nSecond paragraph"
    _zip(tmp_path / "b.odt", "content.xml",
         "<office:text><text:p>Odt line</text:p></office:text>")
    assert reader.read_document(str(tmp_path / "b.odt")).text == "Odt line"


def test_read_refuses_what_it_cannot_read(tmp_path, monkeypatch):
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01\x02" * 100)
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.4")
    for path, needle in ((tmp_path / "blob.bin", "binary"), (tmp_path, "folder"),
                         (tmp_path / "nope.txt", "No such file")):
        with pytest.raises(reader.ReadError, match=needle):
            reader.read_document(str(path))
    monkeypatch.setattr(reader.shutil, "which", lambda name: None)
    with pytest.raises(reader.ReadError, match="poppler-utils"):
        reader.read_document(str(tmp_path / "doc.pdf"))


# ------------------------------------------------------------------ /bench
def test_bench_board_keeps_the_best_run_per_model(tmp_path):
    path = tmp_path / "bench.csv"
    for model, tok in (("qwen3.6", 37.8), ("dolphin", 41.2), ("qwen3.6", 36.0)):
        bench.record({"model": model, "tok_s": tok, "first_token_s": 0.5, "tokens": 300,
                      "seconds": 8.0}, "laptop", "Strata", "0.5.0", path)
    bench.record({"model": "other", "tok_s": 99, "tokens": 1, "seconds": 1}, "workstation", "x",
                 "0.5.0", path)
    board = bench.leaderboard("laptop", path)
    assert [(b["model"], b["tok_s"], b["runs"]) for b in board] == \
        [("dolphin", 41.2, 1), ("qwen3.6", 37.8, 2)]
    lines = bench.bar_lines(board, 60, mark="qwen3.6")
    assert lines[0].startswith(" dolphin") and lines[1].startswith("*qwen3.6")
    assert all(len(line) <= 60 for line in lines)
    assert list(csv.DictReader(open(path)))[0]["machine"] == "laptop"


# ------------------------------------------------------------------ CH2 printing
def test_print_keeps_tables_lined_up_and_marks_headings_and_commands():
    out = render(Formatter(40).print("## TITLE\n  a   b\n  $ /fit\n" + "x" * 50))
    assert "\x1b[1;38;2;255;184;74mTITLE" in out
    assert "  a   b" in out
    assert "\x1b[38;2;127;216;255m  $ /fit" in out
    assert "x" * 40 + "\r\n" in out  # hard-wrapped at the width


def test_clear_starts_a_fresh_page():
    tape = ChatTape(60)
    tape.add("user", "hello")
    tape.clear()
    assert tape.events == [] and not tape.busy
    tape.add("note", "after")
    assert "after" in render(tape.pending)


def test_tail_keeps_the_colour_of_a_cut_paragraph():
    tape = ChatTape(20)
    tape.add("user", "question")
    tape.add("answer", " ".join(f"word{i}" for i in range(60)) + " ")
    tape.flush()
    chunks = tape.relayout(20)
    full = render(chunks)
    tail = tail_text(chunks, 5)
    assert len(tail) < len(full) and tail.count("\r\n") <= 6
    assert tail.startswith("\x1b[0m\x1b[38;2;200;255;216m")  # still the answer colour
    assert tail_text(chunks, 10_000) == full


def test_two_cards_together_hold_what_one_cannot():
    fit = learn.estimate_fit(16.5, WORKSTATION, 128, params_b=27)  # a 27B at Q4 on 16 + 8 GB
    assert fit.verdict == "fits" and "across both" in fit.why
    assert 15 < fit.speed < 40 and fit.vram_gb > 21
    assert learn.estimate_fit(16.5, WORKSTATION[:1], 128, params_b=27).verdict == "spills"
    edge = learn.estimate_fit(19.5, WORKSTATION, 128, params_b=32)  # a 32B at Q4_K_M
    assert edge.verdict == "tight" and "keep the context short" in edge.why
