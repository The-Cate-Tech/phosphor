# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""PICK FOR ME and checksums: models matched to the machine and the job, SHA256SUMS
written and checked (also by sha256sum itself), and the dialog that downloads one."""

import hashlib
import shutil
import subprocess
import threading

import pytest

from phosphor import catalog, getmodel, sums


def test_every_catalog_model_is_open_licensed_and_complete():
    keys = set()
    for e in catalog.ENTRIES:
        assert e.license == "Apache-2.0" and e.filename.endswith(".gguf")
        assert e.size_bytes > 1e9 and e.tasks and set(e.tasks) <= set(catalog.TASKS)
        assert e.key not in keys and "mtp" not in e.filename.lower()  # MTP files crash b12017
        keys.add(e.key)
        assert e.url.startswith(getmodel.HF + "/" + e.repo + "/resolve/main/")
    for task in catalog.TASKS:
        assert any(task in e.tasks for e in catalog.ENTRIES)


@pytest.mark.parametrize("vram,ram,task,best,fit", [
    (8, 30, "chat", "qwen3.6-35b-a3b", "good"),     # Dennis's laptop: MoE with RAM
    (8, 30, "code", "qwen3-coder-30b-a3b", "good"),
    (16, 125, "story", "mistral-nemo-12b", "fast"),  # the reference workstation
    (16, 125, "write", "mistral-small-3.2-24b", "fast"),
    (0, 16, "chat", "qwen3.5-4b", "cpu"),             # no graphics card
    (0.5, 8, "study", "qwen3.5-4b", "cpu"),           # iGPU and 8 GB
    (24, 64, "code", "qwen3-coder-30b-a3b", "fast"),
])
def test_the_pick_suits_the_machine_and_the_job(vram, ram, task, best, fit):
    picks = catalog.recommend(task, vram, ram)
    assert picks[0].entry.key == best and picks[0].fit == fit
    assert len({p.entry.key for p in picks}) == len(picks) <= 3
    assert all(p.fit != "no" for p in picks)


def test_a_tiny_machine_still_gets_one_answer():
    picks = catalog.recommend("chat", 0, 4)
    assert len(picks) == 1 and picks[0].entry.key == "qwen3.5-2b"
    assert picks[0].why.startswith("the smallest there is")


def test_manifest_is_sha256sum_compatible_and_verify_finds_changes(tmp_path):
    a, b = tmp_path / "a.gguf", tmp_path / "sub" / "b.gguf"
    b.parent.mkdir()
    a.write_bytes(b"model a" * 1000)
    b.write_bytes(b"model b" * 1000)
    (tmp_path / "notes.txt").write_text("not a model")
    path, n, hashed = sums.manifest(tmp_path)
    assert (n, hashed) == (2, 2) and path.name == "SHA256SUMS"
    assert sums.read_sums(tmp_path) == {
        "a.gguf": hashlib.sha256(a.read_bytes()).hexdigest(),
        "sub/b.gguf": hashlib.sha256(b.read_bytes()).hexdigest()}
    if shutil.which("sha256sum"):
        out = subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=tmp_path,
                             capture_output=True, text=True)
        assert out.returncode == 0 and "a.gguf: OK" in out.stdout
    assert sums.manifest(tmp_path)[2] == 0  # nothing changed: nothing read again
    assert {r.status for r in sums.verify(tmp_path)} == {"ok"}
    a.write_bytes(b"model A" * 1000)  # damaged / changed
    (tmp_path / "c.gguf").write_bytes(b"new")
    b.unlink()
    got = {r.name: r.status for r in sums.verify(tmp_path)}
    assert got == {"a.gguf": "changed", "c.gguf": "new", "b.gguf": "missing"}


def test_verify_can_be_stopped(tmp_path):
    (tmp_path / "a.gguf").write_bytes(b"x" * 10)
    stop = threading.Event()
    stop.set()
    assert [r.status for r in sums.verify(tmp_path, cancel=stop)] == ["stopped"]


def test_online_verify_compares_with_hugging_face(tmp_path, monkeypatch):
    e = catalog.by_key("qwen3.5-2b")
    f = tmp_path / e.filename
    f.write_bytes(b"weights")
    good = hashlib.sha256(b"weights").hexdigest()
    asked = []
    monkeypatch.setattr(sums, "remote_sha256", lambda repo, name, timeout=20: (
        asked.append((repo, name)) or good))
    sums.manifest(tmp_path)
    (r,) = sums.verify(tmp_path, online=True)
    assert r.status == "upstream_ok" and asked == [(e.repo, e.filename)]
    monkeypatch.setattr(sums, "remote_sha256", lambda repo, name, timeout=20: "f" * 64)
    (r,) = sums.verify(tmp_path, online=True)
    assert r.status == "mismatch" and "differs from unsloth/Qwen3.5-2B-GGUF" in r.note
    other = tmp_path / "my-own-finetune.gguf"  # source unknown: nothing is asked
    other.write_bytes(b"mine")
    asked.clear()
    monkeypatch.setattr(sums, "remote_sha256", lambda *a, **k: asked.append(a))
    assert {r.name: r.status for r in sums.verify(tmp_path, online=True)}[other.name] == "new"
    assert all(name != other.name for _, name in asked)


# ------------------------------------------------------------------ in the window

from test_pages import HW, app, pump, printed, win  # noqa: E402,F401


def test_pick_command_lists_three_for_the_task(app, win):
    win._send_text("/pick code")
    text = printed(win)
    assert "## PICK FOR ME: CODE" in text and "$ /get qwen3-coder-30b-a3b" in text
    assert "Apache-2.0" in text
    win._send_text("/pick dancing")
    assert "No task 'dancing'" in printed(win)


def test_pick_dialog_downloads_and_loads(app, win, monkeypatch, tmp_path):
    from phosphor.ui.pickdlg import PickDialog
    folder = tmp_path / "pick-models"
    folder.mkdir()
    monkeypatch.setattr(win, "model_folders", lambda: [folder])
    loaded = []
    monkeypatch.setattr(win.commands, "handle", lambda line: loaded.append(line) or True)
    monkeypatch.setattr(win, "scan_models", lambda then=None: then and then())

    def fake_download(entry, where, progress=None, cancel=None, report=None, **kw):
        progress(5, 10)
        path = where / entry.filename
        path.write_bytes(b"gguf")
        report.update(sha256="a" * 64, verified=True)
        return path
    monkeypatch.setattr(getmodel, "download", fake_download)
    dlg = PickDialog(win, "story")
    assert dlg.task_btns["story"].isChecked() and dlg.list.count() >= 1
    dlg.set_task("code")
    assert dlg.current().entry.key in ("qwen3-coder-30b-a3b", "qwen3.5-9b", "qwen3.5-4b",
                                       "qwen3.5-2b", "gpt-oss-20b", "qwen3.6-35b-a3b")
    key = dlg.current().entry
    dlg.download()
    assert pump(app, lambda: loaded, 20)
    assert loaded == [f"/model {key.filename[:-5]}"] and (folder / key.filename).exists()
    assert "SHA-256 matches Hugging Face" in win.log.toPlainText()


def test_manifest_and_verify_commands(app, win, monkeypatch, tmp_path):
    folder = tmp_path / "sums-models"
    folder.mkdir()
    (folder / "m.gguf").write_bytes(b"weights" * 100)
    monkeypatch.setattr(win, "model_folders", lambda: [folder])
    win._send_text("/manifest")
    assert pump(app, lambda: "1 model (1 read now)" in printed(win), 20)
    assert (folder / "SHA256SUMS").exists() and "sha256sum -c SHA256SUMS" in printed(win)
    win._send_text("/verify")
    assert pump(app, lambda: "Nothing changed." in printed(win), 20)
    assert "✓  m.gguf" in printed(win)
    (folder / "m.gguf").write_bytes(b"tampered")
    win._send_text("/verify")
    assert pump(app, lambda: "changed or damaged" in printed(win), 20)
    assert "✗  m.gguf" in printed(win)


def test_cli_pick_and_verify(monkeypatch, tmp_path, capsys):
    from phosphor import __main__ as cli, hardware
    monkeypatch.setattr(hardware, "detect", lambda: HW)
    assert cli.pick("code", {}) == 0
    out = capsys.readouterr().out
    assert "phosphor --get-model" in out and "CODE on this computer" in out
    folder = tmp_path / "cli-models"
    folder.mkdir()
    (folder / "m.gguf").write_bytes(b"w")
    cfg = {"models": {"folders": [str(folder)]}}
    monkeypatch.setattr("phosphor.models.model_folders", lambda cfg: [folder])
    assert cli.sums_cli(cfg, verify=False, online=False) == 0
    assert cli.sums_cli(cfg, verify=True, online=False) == 0
    (folder / "m.gguf").write_bytes(b"x")
    assert cli.sums_cli(cfg, verify=True, online=False) == 1
    assert "CHANGED" in capsys.readouterr().out
