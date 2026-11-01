"""Plugin registry for speech-to-text and text-to-speech backends.

Built-in: faster-whisper (STT), piper and espeak (TTS), none (TTS off).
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
        name = cfg["stt"]["backend"]
        if name not in self.stt:
            raise KeyError(f"Unknown STT backend '{name}'. Known: {', '.join(self.stt)}")
        return self.stt[name](cfg)

    def make_tts(self, cfg: dict):
        name = cfg["tts"]["backend"]
        if name not in self.tts:
            raise KeyError(f"Unknown TTS backend '{name}'. Known: {', '.join(self.tts)}")
        return self.tts[name](cfg)


def load_registry(user_dir: Path | None = None) -> Registry:
    from . import stt_faster_whisper, tts_espeak, tts_piper

    reg = Registry()
    stt_faster_whisper.register(reg)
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
