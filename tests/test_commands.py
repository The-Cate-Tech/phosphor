# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The CH2 slash commands, driven through a real (offscreen) main window."""

import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

from phosphor import bench, config, hardware, models  # noqa: E402
from phosphor.models import Profile  # noqa: E402
from phosphor.plugins import load_registry  # noqa: E402
from phosphor.ui import window as window_mod  # noqa: E402
from phosphor.ui.commands import HELP  # noqa: E402

from mock_strata import serve  # noqa: E402

HW = hardware.Hardware(cpu_model="AMD Ryzen 7 7735HS", physical_cores=8, threads=16,
                       ram_gb=30.6, gpus=[hardware.GPU(0, "NVIDIA GeForce RTX 4060 Laptop GPU",
                                                       8188)])


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(window_mod, "transcript_dir", lambda: tmp_path / "transcripts")
    monkeypatch.setattr(models, "STATE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(bench, "BENCH_PATH", tmp_path / "bench.csv")
    srv, handler, url = serve("tags")
    cfg = config.load(Path("/nonexistent.toml"))
    cfg["strata"]["url"] = url
    cfg["lmstudio"]["url"] = "http://127.0.0.1:9"  # no LM Studio here
    cfg["tts"]["backend"] = "none"
    cfg["ui"]["boot_animation"] = False
    cfg["ui"]["show_hardware"] = False
    cfg["stt"]["preload"] = False
    w = window_mod.MainWindow(cfg, load_registry(), hw=HW)
    # The start-up notice about the web tools is on a timer of 0.8 s. A test that is about
    # the notice asks for it itself; left running, the timer opened a real notice before
    # the test's stand-in for it was in place whenever a runner was slow enough, and
    # every notice after it was then skipped ("one at a time").
    w._web_notice_timer.stop()
    w.handler = handler
    w.resize(1280, 800)
    w.show()
    pump(app, lambda: w.server_online())
    # A first start greets on CH2 0.3 s after the window opens. Let it, before the test
    # begins: it took the screen back in the middle of a test on GitHub's runners twice
    # with 0.21.0, a different test each time (one had gone to CH8, the other to CH6).
    pump(app, lambda: (tmp_path / "welcomed").exists(), 5)
    yield w
    w.closeEvent = lambda e: (w.engine.shutdown(), e.accept())
    w.close()
    srv.shutdown()


def pump(app, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


def printed(w) -> str:
    return "\n".join(str(a[0]) for k, a in w.term.tape.events if k == "print")


def test_help_and_a_typo(app, win):
    win._send_text("/help")
    assert HELP.splitlines()[1] in printed(win)
    win._send_text("/hepl")
    assert "Did you mean /help?" in printed(win)
    assert not win.handler.requests  # commands never reach the model


def test_tab_completes_like_a_shell(app, win):
    c = win.commands.complete
    assert c("/expl") == ("/explain ", [])
    assert c("/ex") == ("/exp", ["/explain", "/experts"])  # common prefix, then the choices
    assert c("/think m") == ("/think medium", [])
    line, options = c("/persona c")
    assert line == "/persona c" and set(options) == {"creative", "coach"}
    assert c("/explain quant") == ("/explain quantization", [])
    win._complete("/he")
    assert win.term.chat_buffer == "/help "


def test_tab_completes_file_paths(app, win, tmp_path):
    (tmp_path / "notes-2026.txt").write_text("x")
    (tmp_path / "music").mkdir()
    line, _ = win.commands.complete(f"/read {tmp_path}/no")
    assert line == f"/read {tmp_path}/notes-2026.txt"
    line, _ = win.commands.complete(f"/read {tmp_path}/mu")
    assert line == f"/read {tmp_path}/music/"


def test_dials_change_the_engine(app, win):
    win._send_text("/temp 1.1")
    assert win.engine.settings["temperature"] == 1.1
    assert "loose and creative" in printed(win)
    win._send_text("/persona coach")
    assert win.engine.settings["system_prompt"] == models.COACH_PROMPT
    win._send_text("/think low")
    assert win.engine.reasoning_effort == "low" and win.effort_btn.text().endswith("LOW")
    win._send_text("/web off")
    assert not win.engine.tools_enabled and win.tools_btn.text() == "⚒ TOOLS: OFF"
    win._send_text("/system")
    assert "Linux terminal coach" in printed(win)


def test_explain_and_decode(app, win):
    win._send_text("/explain kv cache")
    assert "## KV CACHE" in printed(win)
    win._send_text("/decode Dolphin3.0-Llama3.1-8B-Q4_K_M")
    out = printed(win)
    assert "Llama 3.1 (Meta)" in out and "Dolphin" in out and "sweet spot" in out


def test_read_ask_and_save(app, win, tmp_path):
    f = tmp_path / "plan.txt"
    f.write_text("The garden needs tomatoes, basil and a fence.")
    win._send_text(f"/read {f}")
    assert pump(app, lambda: win.engine.attachments)
    assert "[+] plan.txt" in printed(win)
    win._send_text("what does the garden need?")
    assert pump(app, lambda: win._stats["answers"] == 1)
    assert "tomatoes" in win.handler.requests[-1]["messages"][-1]["content"]
    win._send_text("/save")
    saved = list((tmp_path / "transcripts").glob("phosphor-*.md"))
    assert len(saved) == 1
    text = saved[0].read_text()
    assert "**You:** what does the garden need?" in text
    assert "*Attached file: plan.txt" in text and "**AI:** Mixture of experts" in text


def test_bench_then_board_then_stats(app, win, tmp_path):
    win._send_text("/bench")
    assert pump(app, lambda: (tmp_path / "bench.csv").exists())
    assert "tok/s" in printed(win)
    win._send_text("/bench list")
    assert "SPEED BOARD" in printed(win)
    win._send_text("hello")
    assert pump(app, lambda: win._stats["answers"] == 1)
    win._send_text("/stats")
    out = printed(win)
    assert "questions    1" in out and "context now" in out
    assert "8.0K" in win.ctx_label.text()  # Strata on an 8 GB card runs an 8K context


def test_models_and_fit_list_lm_studio_models(app, win):
    win._lm_models = [Profile(name="dolphin3.0-llama3.1-8b", source="lmstudio",
                              key="dolphin3.0-llama3.1-8b", size_gb=4.9, params="8B",
                              quant="Q4_K_M"),
                      Profile(name="mid-20b", source="lmstudio", key="mid-20b", size_gb=13,
                              params="20B"),
                      Profile(name="big-70b", source="lmstudio", key="big-70b", size_gb=42,
                              params="70B")]
    win._send_text("/model")
    out = printed(win)
    assert "★dolphin3.0-llama3.1-8b" in out and "FITS ~" in out
    assert "SPILLS" in out and "TOO BIG" in out
    win._send_text("/fit")
    out = printed(win)
    assert "WILL IT FIT?" in out and "GB in RAM)" in out and "TOO BIG" in out
    win._send_text("/fit dolphin")
    out = printed(win)
    assert "FITS: needs about" in out and "Llama 3.1 (Meta)" in out
    win._send_text("/model nothing-like-this")
    assert "No model matches" in printed(win)


def test_first_run_starts_the_guide_then_whats_new_once_then_tips(app, win, tmp_path):
    from phosphor import __version__
    marker = tmp_path / "welcomed"
    marker.unlink(missing_ok=True)
    win.term.clear_chat_screen()
    win._greet()
    text = printed(win)
    assert "## WELCOME TO PHOSPHOR" in text and "## START HERE" in text
    assert "STEP 1 OF 7: GET A MODEL" in text and "/get downloads" in text
    assert marker.read_text().strip() == __version__
    win.term.tape.events.clear()
    marker.write_text("0.6.2\n")  # an upgrade from 0.6
    win._greet()
    assert "## NEW IN PHOSPHOR 0.12" in printed(win)
    assert marker.read_text().strip() == __version__
    win.term.tape.events.clear()
    win._greet()
    assert "NEW IN" not in printed(win) and "TIP: " in printed(win)


def test_plain_persona_means_no_hidden_instructions(app, win):
    win._send_text("/web off")
    win._send_text("/persona plain")
    assert win.engine.settings["system_prompt"] == ""
    win._send_text("/system")
    assert "Nothing. With the plain personality" in printed(win)
    win._send_text("hello")
    assert pump(app, lambda: win._stats["answers"] == 1)
    assert [m["role"] for m in win.handler.requests[-1]["messages"]] == ["user"]
    win._send_text("/web on")  # with lookups on it needs the date and the tool note only
    assert win.engine.system_prompt().startswith("Today's date is")


def test_copy_commands_put_the_right_text_on_the_clipboard(app, win):
    clip = QApplication.clipboard()
    win._send_text("/copy")
    assert "Nothing to copy yet." in printed(win)
    win._send_text("what is a mixture of experts?")
    assert pump(app, lambda: win._stats["answers"] == 1)
    win._send_text("/copy")
    assert clip.text().startswith("Mixture of experts models")
    win._send_text("/copy all")
    assert clip.text().startswith("# Phosphor conversation") and "**You:**" in clip.text()
    win._send_text("/copy raw")
    assert clip.text().startswith("=== Phosphor") and "--- reply 1" in clip.text()
    # the CRT types at teletype speed: wait until the question is on the screen
    assert pump(app, lambda: "what is a mixture of experts?" in win.term.screen_text())
    win._send_text("/copy screen")
    assert "what is a mixture of experts?" in clip.text()
    win._send_text("/raw")
    assert "content, exactly as streamed" in printed(win)
    win._send_text("/tokens")
    assert any(k == "tokens" for k, _ in win.term.tape.events)
    labels = [item[0] for item in win.term.menu_extras() if item]
    assert "Copy the last exchange, raw (for troubleshooting)" in labels


def test_task_buttons_set_the_job_and_come_back(app, win):
    from phosphor.ui import window as window_mod
    eng = win.engine
    before = (eng.settings["system_prompt"], eng.settings["temperature"])
    win.task_btns["code"].click()
    assert win.task == "code" and win.task_btns["code"].isChecked()
    assert "fenced code blocks" in eng.settings["system_prompt"]
    assert eng.settings["temperature"] == 0.2 and eng.settings["max_tokens"] == 2500
    assert eng.reasoning_effort == "medium" and win.effort_btn.text().endswith("MEDIUM")
    assert window_mod.saved_task() == "code"
    win._send_text("/task story")
    assert win.task == "story" and not win.task_btns["code"].isChecked()
    assert eng.settings["temperature"] == 1.0 and "storyteller" in eng.settings["system_prompt"]
    win._send_text("/task")
    assert "* story" in printed(win)
    win._send_text("/task homework")
    assert "No task 'homework'" in printed(win)
    win.task_btns["story"].click()  # pressed again: the model's own settings
    assert win.task is None and window_mod.saved_task() is None
    assert (eng.settings["system_prompt"], eng.settings["temperature"]) == before
    win._send_text("/task chat")
    assert eng.settings["system_prompt"] == win.cfg["strata"]["system_prompt"]
    win._send_text("/task write")
    prof = models.Profile(name="Tiny", persona="creative", temperature=1.1, reasoning=True)
    win._apply_profile(prof, "tiny")
    assert eng.settings["temperature"] == 0.7 and "writing partner" in eng.settings["system_prompt"]
    assert eng.reasoning_effort == "low"
    win._send_text("/task off")
    assert eng.settings["temperature"] == 1.1 and "witty" in eng.settings["system_prompt"]


def test_setup_fetches_what_is_missing(app, win, monkeypatch, tmp_path):
    from test_pages import pump
    from phosphor import llamacpp, voices
    monkeypatch.setattr(voices, "VOICES_DIR", tmp_path / "voices")
    win.cfg["tts"]["backend"] = "kokoro"
    have = {"engine": False}
    monkeypatch.setattr(llamacpp, "server_binary", lambda cfg: "/x/llama-server"
                        if have["engine"] else None)
    needs = win.commands.setup_needs()
    assert [k for k, _ in needs] == ["engine", "voice"]
    assert "Kokoro" in needs[1][1] and "326 MB" in needs[1][1]
    jobs, fetched = [], []

    def fake_job(tag, archive_only=False, listener=None):
        jobs.append(tag)
        have["engine"] = True
        return True
    monkeypatch.setattr(win.commands, "llama_job", fake_job)

    def fake_fetch(files, progress=None, cancel=None):
        for f in files:
            dest = voices.VOICES_DIR / f.local
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"x")
            fetched.append(f.filename)
        return []
    monkeypatch.setattr(voices, "fetch", fake_fetch)
    win._send_text("/setup")
    assert pump(app, lambda: "Set up. Now a model" in printed(win), 20)
    assert jobs == ["pinned"] and win.commands.setup_needs() == []
    assert fetched == ["onnx/model.onnx", "voices/af_heart.bin"]
    win._send_text("/setup")
    assert "Nothing to fetch" in printed(win)


def test_appimage_finds_its_own_get_llama(monkeypatch, tmp_path):
    from phosphor import llamabuilds
    share = tmp_path / "share"
    share.mkdir()
    (share / "get-llama.sh").write_text('PINNED="b12017"\n')
    monkeypatch.setenv("PHOSPHOR_SHARE", str(share))
    assert llamabuilds.script_path(tmp_path / "empty-data") == share / "get-llama.sh"
    # a copy an old install.sh left behind doesn't win over the package's own (0.19.3)
    old = tmp_path / "old-data"
    old.mkdir()
    (old / "get-llama.sh").write_text('PINNED="b12017"\n')
    assert llamabuilds.script_path(old) == share / "get-llama.sh"
    monkeypatch.delenv("PHOSPHOR_SHARE")
    assert llamabuilds.script_path(old) == old / "get-llama.sh"
