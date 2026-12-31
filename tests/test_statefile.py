# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What Phosphor keeps survives a power cut (0.21.0): a write is all or nothing, and a
damaged file reads as a missing one."""
import json
import os
import threading

import pytest

from phosphor import statefile


def test_a_write_replaces_in_one_step_and_leaves_nothing_behind(tmp_path):
    f = tmp_path / "deep" / "state.json"
    statefile.write_json(f, {"a": 1})
    assert json.loads(f.read_text()) == {"a": 1}
    statefile.write(f, "second")
    assert f.read_text() == "second"
    statefile.write(f, b"\x00\xff")
    assert f.read_bytes() == b"\x00\xff"
    assert [p.name for p in f.parent.iterdir()] == ["state.json"]


def test_a_write_that_fails_keeps_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "state.json"
    statefile.write_json(f, {"kept": True})

    def full(fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(statefile.os, "fsync", full)
    with pytest.raises(OSError):
        statefile.write_json(f, {"kept": False})
    assert statefile.save_json(f, {"kept": False}) is False  # the quiet kind says so
    monkeypatch.undo()
    assert json.loads(f.read_text()) == {"kept": True}
    assert not list(tmp_path.glob(".*"))  # no half-written file left beside it


@pytest.mark.linux_only  # links need special rights on Windows
def test_a_settings_file_that_is_a_link_stays_a_link(tmp_path):
    """Someone keeps config files in a dotfiles folder and links them into place. Swapping
    the new file in at the link's place turned the link into a file and left the dotfiles
    copy behind (0.21.0, before it was released). The bytes go to what the link points at."""
    dotfiles, config = tmp_path / "dotfiles", tmp_path / "config"
    dotfiles.mkdir()
    config.mkdir()
    (dotfiles / "look.json").write_text('{"look": "crt"}')
    link = config / "look.json"
    link.symlink_to("../dotfiles/look.json")  # relative, as stow makes them
    statefile.write_json(link, {"look": "modern"})
    assert link.is_symlink() and os.readlink(link) == "../dotfiles/look.json"
    assert json.loads((dotfiles / "look.json").read_text()) == {"look": "modern"}
    assert not list(config.glob(".*")) and not list(dotfiles.glob(".*"))
    # a link to a link, and one whose file isn't there yet
    (config / "again.json").symlink_to(link)
    statefile.write_json(config / "again.json", {"look": "amber"})
    assert (config / "again.json").is_symlink() and link.is_symlink()
    assert json.loads((dotfiles / "look.json").read_text()) == {"look": "amber"}
    (config / "new.json").symlink_to(dotfiles / "kept" / "new.json")
    statefile.write_json(config / "new.json", {"n": 1})
    assert (config / "new.json").is_symlink()
    assert json.loads((dotfiles / "kept" / "new.json").read_text()) == {"n": 1}


def test_where_nothing_can_be_swapped_in_the_file_is_written_over(tmp_path, monkeypatch):
    """A single file handed into a container is a mount of its own: nothing can be renamed
    onto it (EBUSY). A file in a folder you may not write to can't get a neighbour. Both
    were writable before 0.21.0 and must stay so; a full disk must not take this road."""
    import errno
    f = tmp_path / "config.json"
    statefile.write_json(f, {"n": 1, "padding": "x" * 200})
    real_replace = os.replace

    def a_mount(src, dst):
        raise OSError(errno.EBUSY, "Device or resource busy", str(dst))

    monkeypatch.setattr(os, "replace", a_mount)
    statefile.write_json(f, {"n": 2})
    assert statefile.read_json(f) == {"n": 2}  # shorter than before: nothing of the old left
    assert not list(tmp_path.glob(".config.json.*"))
    with pytest.raises(OSError):  # a new file can't be made this way: there's nothing to write over
        statefile.write_json(tmp_path / "other.json", {})
    assert not list(tmp_path.glob(".other.json.*")) and not (tmp_path / "other.json").exists()
    monkeypatch.setattr(os, "replace", real_replace)

    def no_neighbours(path, private):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    monkeypatch.setattr(statefile, "_fresh", no_neighbours)
    statefile.write_json(f, {"n": 3})
    assert statefile.read_json(f) == {"n": 3}
    with pytest.raises(PermissionError):
        statefile.write_json(tmp_path / "another.json", {})
    monkeypatch.undo()

    def full(src, dst):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "replace", full)
    with pytest.raises(OSError):
        statefile.write_json(f, {"n": 4})
    monkeypatch.undo()
    assert statefile.read_json(f) == {"n": 3}  # whole, and the old one


def test_a_file_somebody_has_open_is_tried_again_on_windows(tmp_path, monkeypatch):
    """Windows refuses to replace a file that is open at that moment. One refusal mustn't
    cost the write; a file that stays locked still fails, with the old content in place."""
    target = tmp_path / "models.json"
    statefile.write_json(target, {"n": 1})
    real, refusals = os.replace, []

    def busy_twice(src, dst):
        if len(refusals) < 2:
            refusals.append(dst)
            raise PermissionError(13, "The process cannot access the file", str(dst))
        real(src, dst)

    monkeypatch.setattr(statefile, "_SWAP_TRIES", 25)
    monkeypatch.setattr(statefile.time, "sleep", lambda s: None)
    monkeypatch.setattr(os, "replace", busy_twice)
    statefile.write_json(target, {"n": 2})
    assert len(refusals) == 2 and statefile.read_json(target) == {"n": 2}

    def locked(src, dst):
        raise PermissionError(13, "The process cannot access the file", str(dst))

    monkeypatch.setattr(os, "replace", locked)
    with pytest.raises(PermissionError):
        statefile.write_json(target, {"n": 3})
    assert statefile.save_json(target, {"n": 3}) is False
    monkeypatch.setattr(os, "replace", real)
    assert statefile.read_json(target) == {"n": 2}
    assert not list(tmp_path.glob(".models.json.*"))  # nothing left beside it


def test_the_data_is_forced_to_disk_before_it_takes_the_name(tmp_path, monkeypatch):
    """Replacing without that can leave an empty file after a power cut (XFS)."""
    order = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(statefile.os, "fsync", lambda fd: (order.append("sync"),
                                                         real_fsync(fd))[1])
    monkeypatch.setattr(statefile.os, "replace", lambda a, b: (order.append("replace"),
                                                             real_replace(a, b))[1])
    statefile.write(tmp_path / "x", "data")
    assert order[:2] == ["sync", "replace"]


@pytest.mark.skipif(os.name != "posix", reason="file rights as on Linux")
def test_private_files_stay_private_and_others_keep_their_rights(tmp_path):
    secret = tmp_path / "link.json"
    statefile.write_json(secret, {"key": "x"}, private=True)
    assert secret.stat().st_mode & 0o777 == 0o600
    plain = tmp_path / "view.json"
    statefile.write_json(plain, {})
    os.chmod(plain, 0o640)
    statefile.write_json(plain, {"view": "simple"})
    assert plain.stat().st_mode & 0o777 == 0o640
    os.chmod(secret, 0o600)
    statefile.write_json(secret, {"key": "y"})  # a later plain write can't loosen it
    assert secret.stat().st_mode & 0o777 == 0o600


def test_writes_from_many_threads_never_mix(tmp_path):
    f = tmp_path / "state.json"
    texts = [json.dumps({"n": i, "pad": "x" * 20000}) for i in range(8)]
    errors = []

    def work(t):
        try:
            for _ in range(15):
                statefile.write(f, t)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(t,)) for t in texts]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert f.read_text() in texts
    assert not list(tmp_path.glob(".*"))


def test_leftovers_of_an_interrupted_write_are_cleared(tmp_path):
    f = tmp_path / "state.json"
    old = tmp_path / ".state.json.999.1.tmp"
    old.write_text("half")
    os.utime(old, (1, 1))
    new = tmp_path / ".state.json.999.2.tmp"
    new.write_text("someone is writing this right now")
    other = tmp_path / ".other.json.999.1.tmp"
    other.write_text("not ours")
    os.utime(other, (1, 1))
    statefile.write(f, "ok")
    assert not old.exists() and new.exists() and other.exists()


@pytest.mark.parametrize("damage", [b"", b'{"a": [1, 2', b"null", b"[1]", b'"word"', b"7",
                                    bytes(range(256)), b"[" * 100000])
def test_a_damaged_file_reads_as_a_missing_one(tmp_path, damage):
    f = tmp_path / "state.json"
    f.write_bytes(damage)
    assert statefile.read_json(f) == {}
    assert statefile.read_json(tmp_path / "missing.json") == {}
    assert statefile.read_json(tmp_path) == {}  # a folder where a file should be
    assert isinstance(statefile.read_text(f), str)
    if damage == b"[1]":
        assert statefile.read_json(f, list) == [1]
    else:
        assert statefile.read_json(f, list) == []


def test_words_keeps_only_strings():
    assert statefile.words(["a", 1, None, "b", ["c"]]) == ["a", "b"]
    assert statefile.words("abc") == [] and statefile.words(None) == []
    assert statefile.words({"a": 1}) == []


# ------------------------------------------------------------------ config.toml
def _cfg(tmp_path, text):
    from phosphor import config
    f = tmp_path / "config.toml"
    f.write_bytes(text if isinstance(text, bytes) else text.encode())
    return config.load(f)


@pytest.mark.parametrize("damage", [b'[ui]\ntheme = "crt', b"null", b"[1, 2]", b"\x00\xff\xfe" * 40,
                                    b"[ui\n", b"= 3"])
def test_settings_that_cant_be_read_never_stop_the_start(tmp_path, damage):
    """A slip in config.toml used to end the start with a traceback; started from the menu
    that looked like nothing happening at all."""
    from phosphor import config
    cfg = _cfg(tmp_path, damage)
    assert cfg["ui"] == {**config.DEFAULTS["ui"]} and cfg["llamacpp"]["port"] == 8083
    assert len(cfg["_problems"]) == 1 and "can't be read" in cfg["_problems"][0]
    assert str(tmp_path / "config.toml") in cfg["_problems"][0]
    assert (tmp_path / "config.toml").read_bytes() == damage  # never rewritten


def test_a_setting_of_the_wrong_kind_costs_only_itself(tmp_path):
    cfg = _cfg(tmp_path, '''
tts = "piper"
[ui]
font_size = "14"
scanlines = "yes"
theme = "crt"
start_channel = 3
[llamacpp]
port = "eighty"
threads = 6
extra_args = "--flash-attn on"
[stt]
cpu_threads = 4
[mine]
anything = [1, "two"]
''')
    assert cfg["tts"]["backend"] == "kokoro"       # the whole table was text: defaults
    assert cfg["ui"]["font_size"] == 14            # a number in quotes is still a number
    assert cfg["ui"]["scanlines"] is True and cfg["ui"]["theme"] == "crt"
    assert cfg["llamacpp"]["port"] == 8083 and cfg["llamacpp"]["threads"] == 6
    assert cfg["llamacpp"]["extra_args"] == []
    assert cfg["stt"]["cpu_threads"] == 4          # "auto" settings also take a number
    assert cfg["ui"]["start_channel"] == 3         # (the window checks the name itself)
    assert cfg["mine"] == {"anything": [1, "two"]}  # what Phosphor doesn't know passes
    said = " | ".join(cfg["_problems"])
    for name in ("tts should be a table", "ui.scanlines should be true or false",
                 "llamacpp.port should be a number", "llamacpp.extra_args should be a list"):
        assert name in said
    assert len(cfg["_problems"]) == 4


def test_good_settings_have_no_problems(tmp_path):
    from phosphor import config
    cfg = _cfg(tmp_path, '[ui]\ntheme = "glass"\n[voice]\nsensitivity = 2\n')
    assert cfg["_problems"] == [] and cfg["ui"]["theme"] == "glass"
    assert cfg["voice"]["sensitivity"] == 2
    assert config.load(tmp_path / "none.toml")["_problems"] == []
    example = config.load(__import__("pathlib").Path(__file__).parent.parent
                          / "config.example.toml")
    assert example["_problems"] == []
