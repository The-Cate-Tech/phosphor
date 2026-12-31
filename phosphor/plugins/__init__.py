# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Plugin registry for speech-to-text and text-to-speech backends.

Built-in: faster-whisper (STT); kokoro, piper and espeak (TTS); none (TTS off).
Your own: drop a .py file in ~/.config/phosphor/plugins/ that defines
`register(registry)` and calls registry.add_stt(name, factory) or
registry.add_tts(name, factory). A factory takes the config dict and returns an
object with `transcribe(audio_int16) -> str` (STT) or
`synthesize(text, thought=False) -> (pcm_bytes, sample_rate)` (TTS).
Plugins can also give the model new tools with registry.add_tool(...).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Callable


class Registry:
    def __init__(self) -> None:
        self.stt: dict[str, Callable] = {}
        self.tts: dict[str, Callable] = {}
        self.tools: list = []
        self.errors: list[str] = []

    def add_tool(self, name: str, description: str, parameters: dict,
                 func: Callable[..., str], cue: str = "") -> None:
        """A tool the model may call. `func(**arguments)` returns text for the model.
        `parameters` is a JSON schema object, e.g.
        {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}"""
        from ..tools import Tool

        def run(limit: int = 2500, timeout: float = 12.0, **kwargs) -> str:
            return str(func(**kwargs))[:limit]
        self.tools.append(Tool(name, description, parameters, run, cue))

    def add_stt(self, name: str, factory: Callable) -> None:
        self.stt[name] = factory

    def add_tts(self, name: str, factory: Callable) -> None:
        self.tts[name] = factory

    def make_stt(self, cfg: dict):
        name = stt_backend(cfg)
        if name not in self.stt:
            raise KeyError(f"Unknown STT backend '{name}'. Known: {', '.join(self.stt)}")
        missing = stt_missing(name)
        if missing:
            raise RuntimeError(missing)
        return self.stt[name](cfg)

    def make_tts(self, cfg: dict):
        """The voice the config asks for. When Kokoro or Piper hasn't been downloaded,
        the next one that is ready speaks instead (Kokoro, then Piper, then espeak-ng),
        so an upgrade or a skipped download never leaves Phosphor mute. The stand-in
        carries `fallback_note` saying so; the error is raised only when none can."""
        name = cfg["tts"]["backend"]
        if name not in self.tts:
            raise KeyError(f"Unknown TTS backend '{name}'. Known: {', '.join(self.tts)}")
        try:
            return self.tts[name](cfg)
        except FileNotFoundError as first:
            for other in ("kokoro", "piper", "espeak"):
                if other == name or other not in self.tts:
                    continue
                try:
                    voice = self.tts[other](cfg)
                except Exception:
                    continue
                try:
                    voice.fallback_note = f"{first} Speaking with {other} until then."
                except AttributeError:
                    pass
                return voice
            raise


# the built-in speech-to-text engines and the Python module each needs
STT_MODULES = {"faster-whisper": "faster_whisper", "whisper.cpp": "pywhispercpp"}


def stt_backend(cfg: dict) -> str:
    """The speech-to-text engine to use: the one config.toml names, when its library is
    installed; otherwise the other built-in one, when that is. A distribution ships one or
    the other (Fedora: whisper.cpp), and Phosphor should talk on both without a setting.
    A backend of your own (a plugin) is always taken as named."""
    name = str(cfg["stt"].get("backend") or "faster-whisper")
    if name not in STT_MODULES or importlib.util.find_spec(STT_MODULES[name]) is not None:
        return name
    for other, module in STT_MODULES.items():
        if other != name and importlib.util.find_spec(module) is not None:
            return other
    return name


def stt_missing(name: str) -> str:
    """'' when the engine's library is installed, else a sentence saying what to install
    (instead of "ModuleNotFoundError: No module named 'faster_whisper'")."""
    module = STT_MODULES.get(name)
    if module is None or importlib.util.find_spec(module) is not None:
        return ""
    from .. import howinstalled
    if howinstalled.system_build():
        return ("speech to text needs whisper.cpp's Python binding, which isn't installed: "
                "sudo dnf install python3-pywhispercpp")
    return ("speech to text needs faster-whisper (pip install faster-whisper) or "
            "whisper.cpp's Python binding (pywhispercpp); neither is installed")


def load_registry(user_dir: Path | None = None) -> Registry:
    from . import stt_faster_whisper, stt_whispercpp, tts_espeak, tts_kokoro, tts_piper

    reg = Registry()
    stt_faster_whisper.register(reg)
    stt_whispercpp.register(reg)
    tts_kokoro.register(reg)
    tts_piper.register(reg)
    tts_espeak.register(reg)
    reg.add_tts("none", lambda cfg: None)

    if user_dir and user_dir.is_dir():
        for path in sorted(user_dir.glob("*.py")):
            try:
                spec = importlib.util.spec_from_file_location(f"phosphor_user_{path.stem}", path)
                mod = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = mod
                spec.loader.exec_module(mod)
                mod.register(reg)
            except Exception as exc:  # a broken user plugin must not stop the app
                reg.errors.append(f"{path.name}: {exc}")
    return reg
