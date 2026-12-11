# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/bug: the journal, the freeze recorder, the scrubbed report, and the ENGINE window that
no longer waits on a disk."""

import getpass
import socket
import threading
import time
from pathlib import Path

import pytest

from phosphor import bugreport, journal, llamabuilds
from phosphor.ui import enginedlg

from test_llamabuilds import setup_builds
from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed as _printed


def printed(w) -> str:
    return " ".join(_printed(w).split())


@pytest.fixture(autouse=True)
def _private_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(journal, "CRASH_PATH", tmp_path / "crashes.log")
    monkeypatch.setattr(journal, "STALL_PATH", tmp_path / "stalls.log")
    monkeypatch.setattr(bugreport, "folder", lambda: tmp_path / "bug-reports")
    journal.clear()


# ------------------------------------------------------------------ the freeze recorder

def _stuck_here_for(seconds: float) -> None:
    time.sleep(seconds)


def test_a_freeze_is_recorded_with_the_line_it_was_stuck_on(tmp_path):
    seen = []
    watch = journal.StallWatch(threshold=0.2, interval=0.05, path=tmp_path / "stalls.log",
                               on_stall=seen.append).start()
    try:
        for _ in range(4):  # a window that answers: beats arrive
            watch.beat()
            time.sleep(0.05)
        assert not watch.records
        _stuck_here_for(0.6)  # the window's thread stops
        watch.beat()
        deadline = time.monotonic() + 3
        while not watch.records and time.monotonic() < deadline:
            watch.beat()
            time.sleep(0.05)
    finally:
        watch.stop()
    assert len(watch.records) == 1 and seen == list(watch.records)
    rec = watch.records[0]
    assert rec["seconds"] >= 0.2
    assert any("_stuck_here_for" in s for s in rec["stack"])  # where, by name
    text = (tmp_path / "stalls.log").read_text()
    # written when the freeze is noticed, not when it ends: a freeze that never ends is
    # still on disk
    assert "stopped responding" in text and "_stuck_here_for" in text
    assert "responding again after" in text
    assert str(Path.home()) not in text  # short paths only
    assert any(k == "stall" for _t, k, _x in journal.recent())


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_errors_nothing_caught_are_kept(tmp_path):
    import sys
    old = sys.excepthook, threading.excepthook
    try:
        journal.install_hooks()

        def boom():
            raise ValueError("the widget fell over")
        t = threading.Thread(target=boom, name="worker-7")
        t.start()
        t.join()
    finally:
        sys.excepthook, threading.excepthook = old
    text = journal.CRASH_PATH.read_text()
    assert "ValueError: the widget fell over" in text and "worker-7" in text and "boom" in text


def test_logs_stay_small(tmp_path):
    p = tmp_path / "big.log"
    for i in range(400):
        journal.append_file(p, f"line {i} " + "x" * 2000)
    assert p.stat().st_size < journal.MAX_FILE + 4096
    assert "line 399" in journal.tail_file(p, 5000)


# ------------------------------------------------------------------ scrubbing

def test_the_report_is_scrubbed():
    home, user, host = str(Path.home()), getpass.getuser(), socket.gethostname()
    key = "sk-Ab3dE9fGh1JkLm5nOpQr7sTuVwXy2ZaBcDeFgHi4"
    raw = (f"file {home}/Phosphor/models/DeepSeek-R1-Distill-Qwen-32B-abliterated-Q4_K_M.gguf\n"
           f"server http://192.168.1.44:8080/v1 and http://nas.lan:1234 and "
           f"http://127.0.0.1:8080/v1 and http://localhost:1234\n"
           f"peer 100.101.102.103 fe80:0:0:0:1c2d:3e4f:5a6b:7c8d version 0.12.3\n"
           f"Authorization: Bearer {key}\n"
           "also /home/otheruser/models/Shared-Q4_K_M.gguf and /home/otheruser\n")
    out = bugreport.scrub(raw)
    # another account's folder would name that person
    assert "otheruser" not in out and "/home/[someone]/models/Shared-Q4_K_M.gguf" in out
    assert bugreport.scrub(out) == out  # scrubbing twice changes nothing
    assert home not in out and "~/Phosphor/models/" in out
    assert "DeepSeek-R1-Distill-Qwen-32B-abliterated-Q4_K_M.gguf" in out  # a name stays
    assert "192.168.1.44" not in out and "nas.lan" not in out and "100.101.102.103" not in out
    assert "fe80" not in out
    assert "http://127.0.0.1:8080/v1" in out and "http://localhost:1234" in out
    assert "0.12.3" in out  # a version number isn't an address
    assert key not in out and "looks like a key" in out
    if len(host) > 3 and host not in ("localhost", "localhost.localdomain"):
        assert host not in bugreport.scrub(f"{user}@{host}:~$ ls")
    assert not bugreport.looks_like_key("Qwen3.6-35B-A3B-Instruct-abliterated-Q4_K_M-00001")
    assert bugreport.looks_like_key("a8F3kQ9zX2mB7vN4cL1pR6tY0wE5uI8oA3sD")


# ------------------------------------------------------------------ /bug in the window

def test_bug_saves_a_report_with_no_conversation_in_it(app, win, tmp_path):
    win.cfg["lmstudio"]["api_key"] = "lm-secret-key-12345"
    win.term.chat_print("my private question about my health", "user")
    win.term.chat_print("the model's private answer", "answer")
    win._send_text("/persona a pirate who knows my secrets")
    win._send_text("/llama use nonsense")
    win._send_text("/nosuchcommand")
    journal.add("note", "talking to lm-secret-key-12345 at http://10.0.0.9:1234")
    win._send_text("tell me about my secret plan for the allotment")  # a chat line
    journal.add("note", "Could not send 'tell me about my secret plan for the all…'")
    win._send_text("/bug the engine window froze when I pressed USE")
    assert pump(app, lambda: "BUG REPORT SAVED" in printed(win), 20)
    files = list((tmp_path / "bug-reports").glob("phosphor-bug-*.txt"))
    assert len(files) == 1
    text = files[0].read_text()
    assert "PHOSPHOR BUG REPORT" in text and "sent it nowhere" in text
    assert "the engine window froze when I pressed USE" in text  # what you said happened
    for section in ("== PHOSPHOR ==", "== COMPUTER ==", "== ENGINE AND MODEL ==",
                    "== SETTINGS ==", "== FREEZES", "== ERRORS NOTHING CAUGHT",
                    "== WHAT PHOSPHOR SAID", "== ENGINE LOG"):
        assert section in text, section
    from phosphor import __version__
    assert f"version    {__version__}" in text and HW.cpu_model in text
    # no conversation, and no words typed after a command that carries your own words
    assert "private question" not in text and "private answer" not in text
    assert "pirate" not in text and "cmd   /persona" in text
    assert "personality '[your words]" in text  # Phosphor's reply, your words struck out
    assert "cmd   /llama use nonsense" in text  # a command about Phosphor keeps its words
    assert "isn't a llama.cpp release name" in text  # and the error it gave
    assert "secret plan" not in text and "Could not send '[your words]" in text
    assert "lm-secret-key-12345" not in text and "10.0.0.9" not in text
    assert str(Path.home()) not in text
    assert "could not be gathered" not in text
    assert "It is on the clipboard too" in printed(win) or "Nothing was sent anywhere" in printed(win)


def test_the_bug_button_and_a_command_that_fails(app, win, tmp_path, monkeypatch):
    assert win.bug_btn.text() in ("⚑ BUG REPORT", "⚑ BUG")

    def broken(arg):
        raise RuntimeError("kaboom in /vram")
    monkeypatch.setattr(win.commands, "cmd_vram", broken)
    win._send_text("/vram")
    assert "/vram failed: RuntimeError: kaboom in /vram" in printed(win)
    assert "/bug saves a report" in printed(win)
    assert "kaboom in /vram" in journal.CRASH_PATH.read_text()
    win.bug_btn.click()
    assert pump(app, lambda: "BUG REPORT SAVED" in printed(win), 20)
    text = next((tmp_path / "bug-reports").glob("*.txt")).read_text()
    assert "RuntimeError: kaboom in /vram" in text and "not described" in text
    assert "Next time, say what happened" in printed(win)


def test_a_section_that_fails_never_stops_the_report(app, win, monkeypatch):
    monkeypatch.setattr(bugreport, "_computer", lambda hw: 1 / 0)
    text = bugreport.build(win, "x")
    assert "could not be gathered: ZeroDivisionError" in text and "== SETTINGS ==" in text


def test_the_window_notices_its_own_freeze(app, win, tmp_path):
    win.watch_for_stalls()
    win.stall_watch.threshold, win.stall_watch.interval = 0.3, 0.05
    win._beat_timer.setInterval(40)
    win.stall_watch.path = tmp_path / "stalls.log"
    assert pump(app, lambda: False, 0.4) is False  # running normally: beats arrive
    assert not win.stall_watch.records
    time.sleep(0.7)  # the window's thread stops (this test is on it)
    assert pump(app, lambda: len(win.stall_watch.records) == 1, 20)
    assert "the window stopped responding" in (tmp_path / "stalls.log").read_text()
    win.stall_watch.stop()


# ------------------------------------------------------------------ the ENGINE window

def test_the_engine_window_never_reads_the_disk_on_the_windows_thread(app, win, tmp_path,
                                                                      monkeypatch):
    setup_builds(tmp_path, monkeypatch, win.cfg["llamacpp"]["command"])
    main = threading.get_ident()
    where, release = [], threading.Event()
    real = enginedlg.EngineDialog.rows

    def slow_rows(self):  # an archive on a drive that takes a while to wake
        where.append(threading.get_ident())
        release.wait(5)
        return real(self)
    monkeypatch.setattr(enginedlg.EngineDialog, "rows", slow_rows)
    began = time.monotonic()
    win.open_engine_settings()
    dlg = win._engine_dlg
    assert time.monotonic() - began < 1.0  # opened at once, the drive still asleep
    assert "Reading your builds" in dlg.summary.text() and dlg.list.count() == 0
    app.processEvents()
    assert dlg.isVisible()
    release.set()
    assert pump(app, lambda: dlg.list.count() > 0, 20)
    assert where and main not in where  # read on another thread
    assert "has no backup yet: SAVE CURRENT ENGINE AS BACKUP" in dlg.summary.text()
    dlg.close()


def test_one_engine_job_at_a_time_and_stop_ends_it(app, win, tmp_path, monkeypatch):
    setup_builds(tmp_path, monkeypatch, win.cfg["llamacpp"]["command"])
    started, cancelled = [], []

    def slow_run(tag, backend, on_line, cancel=None, data_dir=None, archive_only=False):
        started.append(tag)
        on_line("downloading... 10%")
        cancel.wait(10)
        cancelled.append(cancel.is_set())
        on_line("stopped; the build you had is still in use")
        return 130
    monkeypatch.setattr(llamabuilds, "run", slow_run)
    win.open_engine_settings()
    dlg = win._engine_dlg
    assert pump(app, lambda: dlg.list.count() > 0, 20)
    assert dlg.stop_btn.isHidden()
    dlg._run("latest")
    dlg._run("latest")  # a second and third click while it runs: nothing more starts
    dlg._run("b99999")
    assert pump(app, lambda: "downloading... 10%" in dlg.log.toPlainText(), 20)
    assert started == ["latest"]
    assert not dlg.stop_btn.isHidden() and not dlg.update_btn.isEnabled()
    dlg.stop_btn.click()
    assert pump(app, lambda: win._llama_job is None, 20)
    assert cancelled == [True] and "llama.cpp was not changed" in printed(win)
    assert pump(app, lambda: dlg.stop_btn.isHidden() and dlg.update_btn.isEnabled(), 20)
    dlg.close()


def test_a_slower_older_refresh_never_overwrites_a_newer_one(app, win, tmp_path, monkeypatch):
    setup_builds(tmp_path, monkeypatch, win.cfg["llamacpp"]["command"])
    gates = [threading.Event(), threading.Event()]
    calls = []
    real = enginedlg.EngineDialog.rows

    def rows(self):
        n = len(calls)
        calls.append(n)
        gates[min(n, 1)].wait(5)
        got = real(self)
        if n == 0:  # the older read saw a stale world
            got = [dict(got[0], tag="b00001", current=False)]
        return got
    monkeypatch.setattr(enginedlg.EngineDialog, "rows", rows)
    win.open_engine_settings()  # refresh 1 (slow)
    dlg = win._engine_dlg
    dlg.refresh()  # refresh 2
    gates[1].set()
    assert pump(app, lambda: dlg.list.count() > 0, 20)
    gates[0].set()  # the old one finishes last
    pump(app, lambda: False, 0.5)
    assert "b00001" not in dlg.list.item(0).text() and "b12017" in dlg.list.item(0).text()
    dlg.close()
