# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""⏏ UNLOAD / ↻ RELOAD, the model unloaded around an engine update, and old engine builds
kept instead of deleted (the real get-llama.sh, run offline from a stand-in archive)."""

import io
import json
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

from phosphor import llamabuilds, llamacpp

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_pages import printed as _printed


def printed(w) -> str:
    """What CH2 printed, notes included."""
    return _printed(w) + "\n" + "\n".join(str(a[0]) for k, a in w.term.tape.events
                                           if k == "note")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "get-llama.sh"


def _load_folder_model(app, win):
    if not any(p.is_folder for p in win.known_profiles()):
        win.scan_models()
        assert pump(app, lambda: any(p.is_folder for p in win.known_profiles()), 20)
    prof = next(p for p in win.known_profiles() if p.is_folder)
    win.switch_model(prof)
    assert pump(app, lambda: win.engine.profile is prof and win.server_online(), 20)
    return prof


# ------------------------------------------------------------------ UNLOAD / RELOAD

def test_unload_frees_the_model_and_reload_brings_it_back(app, win):
    assert win.unload_btn.text() == "⏏ UNLOAD"
    prof = _load_folder_model(app, win)
    srv = llamacpp.current
    win.unload_btn.click()
    assert pump(app, lambda: "Unloaded " + prof.name in printed(win), 20)
    assert llamacpp.current is None and not srv.running
    assert win.unload_btn.text() == "↻ RELOAD" and prof.name in win.unload_btn.toolTip()
    win._send_text("hello")  # not sent to a model that isn't there
    assert "is unloaded (its memory is free)" in printed(win)
    win.unload_btn.click()
    assert pump(app, lambda: win.server_online() and llamacpp.current is not None, 20)
    assert win.unload_btn.text() == "⏏ UNLOAD" and win._unloaded is None


def test_unload_and_reload_commands_and_what_cannot_be_unloaded(app, win):
    win.cfg["strata"]["stop_command"] = ""  # Strata that Phosphor has no way to stop
    win._send_text("/unload")
    assert "no command to stop Strata" in " ".join(printed(win).split())
    assert win._unloaded is None
    win._send_text("/reload")
    assert "Nothing was unloaded" in printed(win)
    prof = _load_folder_model(app, win)
    win._send_text("/unload")
    assert pump(app, lambda: llamacpp.current is None and win._unloaded is prof, 20)
    win._send_text("/unload")
    assert "already unloaded" in printed(win)
    win._send_text("/reload")
    assert pump(app, lambda: win.server_online() and win._unloaded is None, 20)


def test_the_button_row_still_fits(app, win):
    win.resize(1280, 690)
    win.show()
    app.processEvents()
    for b in (win.model_btn, win.unload_btn):
        assert b.height() >= b.sizeHint().height() - 2 and b.width() > 20
    assert win.unload_btn.y() == win.model_btn.y()  # beside MODEL, not a new row
    win.hide()


# ------------------------------------------------------------------ around an engine update

def test_an_engine_update_unloads_first_and_loads_it_again(app, win, monkeypatch):
    prof = _load_folder_model(app, win)
    seen = {}

    def fake_run(tag, backend, on_line, cancel=None, data_dir=None, archive_only=False):
        seen["running_during_update"] = llamacpp.current is not None
        on_line("  installed: (stand-in)")
        return 0
    monkeypatch.setattr(llamabuilds, "run", fake_run)
    win._send_text("/llama update")
    assert pump(app, lambda: "Loading " + prof.name + " again" in printed(win), 20)
    assert "Unloading " + prof.name + " first" in printed(win)
    assert seen["running_during_update"] is False
    assert pump(app, lambda: win.server_online() and llamacpp.current is not None, 20)


def test_a_failed_update_loads_it_again_on_the_build_you_had(app, win, monkeypatch):
    prof = _load_folder_model(app, win)
    monkeypatch.setattr(llamabuilds, "run", lambda *a, **k: 1)
    win._send_text("/llama use b99999")
    assert pump(app, lambda: "llama.cpp was not changed" in printed(win), 20)
    assert "Loading " + prof.name + " again on the build you had" in printed(win)
    assert pump(app, lambda: win.server_online(), 20)


def test_keeping_a_copy_leaves_the_model_running(app, win, monkeypatch):
    _load_folder_model(app, win)
    seen = {}

    def fake_run(tag, backend, on_line, cancel=None, data_dir=None, archive_only=False):
        seen["running"] = llamacpp.current is not None and archive_only
        return 0
    monkeypatch.setattr(llamabuilds, "run", fake_run)
    win._send_text("/llama archive b12017")
    assert pump(app, lambda: "Kept in your archive" in printed(win), 20)
    assert seen["running"] is True and llamacpp.current is not None


def test_a_user_unload_stays_unloaded_through_an_update(app, win, monkeypatch):
    _load_folder_model(app, win)
    win._send_text("/unload")
    assert pump(app, lambda: llamacpp.current is None, 20)
    monkeypatch.setattr(llamabuilds, "run", lambda *a, **k: 0)
    win._send_text("/llama update")
    assert pump(app, lambda: win._llama_job is None and "llama.cpp" in printed(win), 20)
    assert "again" not in printed(win).split("/llama update")[-1]
    assert llamacpp.current is None and win._unloaded is not None


# ------------------------------------------------------------------ Link

def test_link_unload(app, win):
    from phosphor.ui.linkhost import WindowHost
    host = WindowHost(win)
    prof = _load_folder_model(app, win)
    import threading
    got = {}
    t = threading.Thread(target=lambda: got.setdefault("name", host.unload()))
    t.start()
    assert pump(app, lambda: not t.is_alive(), 20)
    assert got["name"] == prof.name and llamacpp.current is None
    from phosphor import link
    t2 = threading.Thread(target=lambda: got.setdefault("err", _catch(host.unload)))
    t2.start()
    assert pump(app, lambda: not t2.is_alive(), 20)
    assert isinstance(got["err"], link.LinkError) and got["err"].code == 409


def _catch(fn):
    try:
        fn()
    except Exception as exc:
        return exc


def test_link_api_unload_endpoint():
    import test_link
    from phosphor import link
    srv, _, url = test_link.serve("tags", delay=0.001)
    host = test_link.FakeHost(url)
    ls = link.LinkServer(host, "127.0.0.1", 0, "t" * 43, allow_local=True).start()
    try:
        code, _, body = test_link.call(ls, "POST", "/v1/models/unload")
        assert code == 200 and json.loads(body) == {"ok": True, "unloaded": "Tiny-A"}
        assert test_link.call(ls, "POST", "/v1/models/unload")[0] == 409
    finally:
        ls.stop()
        srv.shutdown()


# ------------------------------------------------------------------ old builds kept

def _fake_release(archive: Path, tag: str) -> None:
    """A stand-in llama.cpp release in the archive: a llama-server that runs."""
    d = archive / "llama.cpp" / tag
    d.mkdir(parents=True)
    body = f"#!/bin/sh\necho 'version: {tag[1:]} (stand-in)'\n".encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("build/bin/llama-server")
        info.size, info.mode = len(body), 0o755
        tar.addfile(info, io.BytesIO(body))
    (d / f"llama-{tag}-bin-ubuntu-x64.tar.gz").write_bytes(buf.getvalue())


def _get(tmp_path: Path, tag: str, **env) -> str:
    e = dict(os.environ, PHOSPHOR_DATA=str(tmp_path / "data"),
             PHOSPHOR_ENGINES=str(tmp_path / "engines"), PHOSPHOR_LLAMA_OFFLINE="1",
             PHOSPHOR_LLAMA_TAG=tag, **env)
    out = subprocess.run(["bash", str(SCRIPT), "cpu"], env=e, capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout


@pytest.mark.skipif(not Path("/bin/bash").exists(), reason="needs bash")
def test_old_builds_are_kept_not_deleted_and_come_back(tmp_path, monkeypatch):
    for tag in ("b100", "b200", "b300", "b400"):
        _fake_release(tmp_path / "engines", tag)
    for tag in ("b100", "b200", "b300"):
        out = _get(tmp_path, tag)
    root = tmp_path / "data" / "llama.cpp"
    builds = tmp_path / "engines" / "builds"
    assert "kept the old build b100-cpu" in out
    assert sorted(p.name for p in root.iterdir() if p.name.startswith("b")) == [
        "b200-cpu", "b300-cpu"]  # in use, and the one before
    assert (builds / "b100-cpu" / "llama-server").exists()  # set aside whole, not deleted
    monkeypatch.setenv("PHOSPHOR_ENGINES", str(tmp_path / "engines"))
    kept = llamabuilds.kept_builds()
    assert [k.label for k in kept] == ["b100 (cpu)"] and kept[0].bytes > 0
    out = _get(tmp_path, "b100")  # /llama use b100: no download, moved back
    assert "bringing back llama.cpp b100 (cpu) from your kept builds" in out
    assert (root / "current").resolve().name == "b100-cpu"
    assert not (builds / "b100-cpu").exists()
    assert (builds / "b200-cpu" / "llama-server").exists()  # now the oldest: set aside
    out = _get(tmp_path, "b400", PHOSPHOR_LLAMA_NOARCHIVE="1")  # "keep nothing" still means it
    assert "removed the old build b300-cpu" in out
    assert not (builds / "b300-cpu").exists()


def test_llama_lists_kept_builds(app, win, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOSPHOR_ENGINES", str(tmp_path / "engines"))
    kept = tmp_path / "engines" / "builds" / "b11000-cuda-13.4"
    kept.mkdir(parents=True)
    (kept / "llama-server").write_text("#!/bin/sh\n")
    win._send_text("/llama")
    assert pump(app, lambda: "never deleted by Phosphor" in printed(win), 20)
    text = printed(win)
    assert "kept" in text and "b11000 (cuda-13.4)" in text and "/llama use b11000" in text
    assert "never deleted by Phosphor" in text


def test_after_a_link_unload_the_phone_can_load_again(app, win):
    """0.18.1: the phone's sequence. After UNLOAD the list said the model was still
    loaded, so the app greyed it out and nothing could be loaded again."""
    from phosphor.ui.linkhost import WindowHost
    import threading
    host = WindowHost(win)
    prof = _load_folder_model(app, win)

    def bg(fn):
        box = {}
        t = threading.Thread(target=lambda: box.setdefault("r", fn()))
        t.start()
        assert pump(app, lambda: not t.is_alive(), 30)
        return box.get("r")
    assert bg(host.unload) == prof.name
    st = bg(host.status)
    assert st["model"]["ready"] is False
    listed = {m["id"]: m for m in bg(host.models)}
    assert listed[prof.name]["loaded"] is False  # tappable again on the phone
    assert bg(lambda: host.load(prof.name, timeout=25)) == prof.name
    assert pump(app, lambda: win.server_online(), 20) and win._unloaded is None
    assert {m["id"]: m for m in bg(host.models)}[prof.name]["loaded"] is True


def test_engine_window_closed_mid_update_is_left_alone(app, win):
    """crashes.log, 0.18.0: the llama.cpp update kept writing to the ENGINE window after
    it was closed and deleted."""
    from shiboken6 import delete
    from phosphor.ui.enginedlg import EngineDialog
    d = EngineDialog(win)
    line = d._line
    delete(d)
    line("still downloading")  # no RuntimeError
    line(None)


def test_a_message_typed_while_the_model_loads_is_kept_not_refused(app, win):
    """Typed during a load (RELOAD takes a few seconds on a real model), a message was
    answered with "X is not answering ... pick it again": wrong, and the words were lost."""
    import threading
    prof = _load_folder_model(app, win)
    answers = win._stats["answers"]
    win._load_cancel = threading.Event()  # as while switch_model's load is running
    try:
        win._send_text("what is the weather like")
    finally:
        win._load_cancel = None
    said = " ".join(printed(win).split())
    assert "still loading, so that wasn't sent" in said
    assert "is not answering" not in said
    assert win.term.chat_buffer == "what is the weather like"  # Enter sends it again
    assert win._stats["answers"] == answers and win._stats["questions"] == 0
    win._send_text("/stats")  # commands still work while it loads
    assert prof.name in printed(win)
