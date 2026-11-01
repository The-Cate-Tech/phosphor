"""Entry point: `phosphor` opens the app; `phosphor --check` tests the setup."""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, config
from .audio import playback_command, record_command


def check(cfg: dict) -> int:
    ok = True

    def line(good: bool | None, label: str, detail: str = "") -> None:
        nonlocal ok
        mark = {True: "\033[32m OK \033[0m", False: "\033[31mFAIL\033[0m",
                None: "\033[33mWARN\033[0m"}[good]
        if good is False:
            ok = False
        print(f"[{mark}] {label:<22} {detail}")

    print(f"Phosphor {__version__}  config: {cfg['_path']}"
          f"{'' if Path(cfg['_path']).exists() else ' (not created yet, using defaults)'}\n")
    for mod, label in (("PySide6", "Qt GUI (PySide6)"), ("pyte", "terminal emulator"),
                       ("numpy", "numpy")):
        line(importlib.util.find_spec(mod) is not None, label)

    stt = cfg["stt"]["backend"]
    if stt == "faster-whisper":
        line(importlib.util.find_spec("faster_whisper") is not None, "whisper (STT)",
             f"{cfg['stt']['model']} on {cfg['stt']['device']}")
    tts = cfg["tts"]["backend"]
    if tts == "piper":
        have = importlib.util.find_spec("piper") is not None
        voice = Path(cfg["tts"]["piper_voice"])
        line(have, "piper (TTS)")
        line(voice.exists(), "piper voice", str(voice) if voice.exists()
             else f"missing: run  phosphor --get-voice {voice.stem}")
    elif tts == "espeak":
        line(bool(shutil.which("espeak-ng") or shutil.which("espeak")), "espeak-ng (TTS)")

    rec = record_command(cfg["voice"]["record_cmd"])
    line(rec is not None, "microphone tool", " ".join(rec) if rec else "need pw-cat/parecord/arecord")
    play = playback_command(22050, cfg["voice"]["playback_cmd"])
    line(play is not None, "speaker tool", " ".join(play) if play else "need pw-cat/paplay/aplay")

    strata = shutil.which("strata") or (os.path.expanduser("~/.local/bin/strata")
                                        if os.path.exists(os.path.expanduser("~/.local/bin/strata"))
                                        else None)
    line(strata is not None, "strata command", strata or "not found on PATH")

    from .llm import StrataClient
    model = StrataClient(cfg["strata"]["url"]).ping()
    line(True if model is not None else None, "strata server",
         f"online: {model}" if model is not None else f"offline at {cfg['strata']['url']} "
         "(fine: launch it from the app)")

    if shutil.which("nvidia-smi"):
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total",
                              "--format=csv,noheader"], capture_output=True, text=True)
        line(None if cfg["stt"]["device"] == "cuda" else True, "gpu", out.stdout.strip())
    print("\nAll good." if ok else "\nFix the FAIL lines above, then run phosphor --check again.")
    return 0 if ok else 1


def get_voice(name: str) -> int:
    dest = config.DATA_DIR / "voices"
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Downloading Piper voice {name} into {dest}")
    return subprocess.call([sys.executable, "-m", "piper.download_voices", name,
                            "--download-dir", str(dest)])


def main() -> int:
    ap = argparse.ArgumentParser(prog="phosphor", description=__doc__)
    ap.add_argument("--check", action="store_true", help="check dependencies and audio, then exit")
    ap.add_argument("--get-voice", metavar="NAME",
                    help="download a Piper voice, e.g. en_US-lessac-medium")
    ap.add_argument("--config", type=Path, help="use this config file instead of the default")
    ap.add_argument("--version", action="version", version=f"phosphor {__version__}")
    args = ap.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    cfg = config.load(args.config)
    if args.check:
        return check(cfg)
    if args.get_voice:
        return get_voice(args.get_voice)

    from PySide6.QtWidgets import QApplication

    from .plugins import load_registry
    from .ui.window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Phosphor")
    app.setDesktopFileName("phosphor")
    win = MainWindow(cfg, load_registry(config.CONFIG_DIR / "plugins"))
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
