# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Start Phosphor with every file it keeps damaged, the way a power cut or a full disk
leaves them, and use it for a moment. Exit 0 when nothing fell over; otherwise the
tracebacks, and exit 1. Run by tests/test_damaged_state.py, or by hand:

    QT_QPA_PLATFORM=offscreen python tests/damaged_state.py empty

The damage: empty | cut | null | list | text | number | binary | stranger | types |
types1 | types2. The 'types' kinds start once to let Phosphor write its own files, add
tests/data/state (files as a longer-used Phosphor keeps them), then swap every value for
one of another kind: a word where a list was, a list where a number was, nothing at all."""
import json
import os
import sys
import tempfile
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
JSON_FILES = ["character.json", "firstrun.json", "welcome.json", "voice.json", "view.json",
              "tools.json", "task.json", "search.json", "remotes.json", "privacy.json",
              "models.json", "model-sources.json", "look.json", "load-failures.json",
              "llama-server.pid", "link.json", "hashes.json", "fonts.json", "cards.json",
              "card.json", "cache/vatican-index.json", "apps.json", "theme.json",
              "whisper.json", "llama-check.json", "link/chats/abc123.json",
              "link/devices.json", "images/picture.png.json", "notice.json"]
OTHER_FILES = ["bench.csv", "compare.csv", "testlog.csv", "network-watch.csv",
               "imports.jsonl", "stalls.log", "crashes.log", "welcomed", "searxng-offered",
               "characters/broken.md", "transcripts/2026-01-01.md", "images/picture.png"]
DAMAGE = {
    "empty": b"",
    "cut": b'{"active": "Strata", "profiles": [{"name": "Str',
    "null": b"null",
    "list": b"[1, [2], {}, null, \"x\"]",
    "text": b'"a word"',
    "number": b"7",
    "binary": bytes(range(256)) * 4,
    "stranger": b'{"somebody": {"else": ["wrote", 1, null]}, "version": 99}',
}
COMMANDS = ["/help", "/about", "/theme", "/font", "/voice", "/whisper", "/search", "/tools",
            "/apps", "/cast", "/story", "/character", "/chats", "/link", "/remote", "/llama",
            "/engines", "/folder", "/model", "/task", "/stats", "/testlog", "/compare",
            "/net", "/vram", "/gpu", "/context", "/pictures", "/licence", "/doctor",
            "/manifest", "/import", "/pick chat", "/welcome", "/bug", "/card", "/experts"]
# what makes Phosphor write its own files, for the 'types' damage to work on
SETTING = ["/theme glass", "/font size 14", "/font", "/task code", "/search duckduckgo",
           "/tools web off", "/tools ask", "/start off", "/start on", "/whisper base.en",
           "/voice none", "/cast fox", "/cast off", "/character", "/llama check off",
           "/engines strata off", "/engines strata on", "/think off", "/temp 0.5",
           "/persona brief", "/system", "/web off", "/mtp off", "/context 8192",
           "/remote", "/link", "/card off gpu", "/menu", "/pictures"]


def other_kind(v, way: int = 0, depth: int = 0):
    """A value of a different kind than v. The file keeps its outline (a dict stays a dict
    with the same names for a few levels), so the damage reaches the values deep inside.
    Three ways of swapping, so each kind is tried against several others."""
    if isinstance(v, dict) and depth < 3 and v:
        return {k: other_kind(x, way, depth + 1) for k, x in v.items()}
    if isinstance(v, list) and depth < 3 and v and way == 2:
        return [other_kind(x, way, depth + 1) for x in v]
    if way == 2:
        return None
    if isinstance(v, dict):
        return ["was", "a", "dict"] if way == 0 else "was a dict"
    if isinstance(v, list):
        return ({"was": "a list"} if depth % 2 else 3) if way == 0 else "was a list"
    if isinstance(v, bool):
        return "yes" if way == 0 else [v]
    if isinstance(v, int | float):
        return [v] if way == 0 else "many"
    if isinstance(v, str):
        return 12345 if way == 0 else {"was": v}
    return {"was": None}


def damage(home: Path, how: str) -> int:
    data, conf = home / "data" / "phosphor", home / "config" / "phosphor"
    n = 0
    if how.startswith("types"):
        way = int(how[5:] or 0)
        for f in list(data.rglob("*.json")) + list(data.glob("*.pid")):
            try:
                value = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            f.write_text(json.dumps(other_kind(value, way)))
            n += 1
        return n
    blob = DAMAGE[how]
    for name in JSON_FILES + OTHER_FILES:
        f = data / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(blob)
        n += 1
    conf.mkdir(parents=True, exist_ok=True)
    (conf / "config.toml").write_bytes(blob)
    return n + 1


def run(how: str, home: Path, use: bool = True) -> list[str]:
    """One start of the app in `home`; the tracebacks of whatever fell over."""
    for k, v in (("HOME", home), ("XDG_DATA_HOME", home / "data"),
                 ("XDG_CONFIG_HOME", home / "config"), ("XDG_CACHE_HOME", home / "cache"),
                 ("XDG_STATE_HOME", home / "state")):
        os.environ[k] = str(v)
    os.environ.pop("PHOSPHOR_PACKAGE", None)
    os.environ.pop("PHOSPHOR_APPIMAGE", None)
    fell: list[str] = []

    def note(kind, exc, tb):
        fell.append("".join(traceback.format_exception(kind, exc, tb)))

    sys.excepthook = note
    threading.excepthook = lambda a: note(a.exc_type, a.exc_value, a.exc_traceback)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from phosphor import config, hardware, models
    from phosphor.plugins import load_registry
    from phosphor.ui.window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    models.discover_lmstudio = lambda *a, **k: []
    try:
        cfg = config.load()
    except Exception:  # settings that can't be read must not stop the start
        fell.append(f"config.load()\n{traceback.format_exc()}")
        cfg = config.load(Path(os.devnull))
    cfg["strata"]["url"] = "http://127.0.0.1:9"
    cfg["lmstudio"]["url"] = "http://127.0.0.1:9"
    cfg["tts"]["backend"] = "none"
    cfg["stt"]["preload"] = False
    cfg["ui"]["boot_animation"] = False
    folder = home / "models"
    folder.mkdir(exist_ok=True)
    cfg["models"]["folders"] = [str(folder)]
    win = MainWindow(cfg, load_registry(), hw=hardware.detect())
    win.resize(1280, 820)
    win.show()

    def pump(ms: int) -> None:
        loop_end = [False]
        QTimer.singleShot(ms, lambda: loop_end.__setitem__(0, True))
        while not loop_end[0]:
            app.processEvents()

    pump(1200)
    if use:
        for name in ("stats", "experts", "vram", "pictures", "manual", "cast", "strata",
                     "chat"):
            try:
                win.term.show_channel(name)
            except Exception:
                fell.append(f"channel {name}\n{traceback.format_exc()}")
            pump(60)
        for cmd in (SETTING + COMMANDS if how == "write" else COMMANDS):
            try:
                win.commands.handle(cmd)
            except Exception:  # what a click would have shown as a traceback
                fell.append(f"{cmd}\n{traceback.format_exc()}")
            pump(40)
        pump(600)
    win.close()
    pump(300)
    return fell


def main() -> int:
    how = sys.argv[1] if len(sys.argv) > 1 else "empty"
    with tempfile.TemporaryDirectory(prefix="phosphor-damaged-") as tmp:
        home = Path(tmp)
        if how.startswith("types"):
            if len(sys.argv) > 2:  # second start, on the files the first one wrote
                home = Path(sys.argv[2])
            else:
                import subprocess
                first = subprocess.run([sys.executable, __file__, "write", tmp], timeout=120)
                if first.returncode:
                    return first.returncode
                seeds = HERE / "data" / "state"
                if seeds.is_dir():  # files as a longer-used Phosphor keeps them
                    import shutil
                    shutil.copytree(seeds, home / "data" / "phosphor", dirs_exist_ok=True)
                print(f"damaged {damage(home, how)} files")
                return subprocess.run([sys.executable, __file__, how, tmp],
                                      timeout=120).returncode
        elif how == "write":
            home = Path(sys.argv[2])
        else:
            print(f"damaged {damage(home, how)} files")
        fell = run(how, home)
        for f in fell:
            print("-" * 70, f, sep="\n", file=sys.stderr)
        print(f"{how}: {len(fell)} fell over")
        return 1 if fell else 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # no waiting on helper threads: the answer is already known
