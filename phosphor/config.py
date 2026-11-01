"""Configuration: built-in defaults merged with ~/.config/phosphor/config.toml."""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "phosphor"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "phosphor"
CONFIG_PATH = CONFIG_DIR / "config.toml"

SYSTEM_PROMPT = (
    "You are a voice assistant speaking out loud through a text-to-speech voice. "
    "Answer in plain conversational sentences. Keep replies short unless asked for detail. "
    "Do not use markdown, bullet points, tables, emoji or code blocks unless the user asks for code."
)

DEFAULTS: dict = {
    "strata": {
        "url": "http://127.0.0.1:8081",
        "model": "",  # empty: ask the server which model it serves
        "command": (
            "systemd-run --user --scope -p MemoryMax=26G -p MemorySwapMax=0 "
            "strata launch --family qwen36 --model ud-q4_k_xl --vision off --mtp off "
            "--context 8k --port 8081"
        ),
        "stop_command": "strata launch --stop",
        "system_prompt": SYSTEM_PROMPT,
        "max_tokens": 700,
        "temperature": 0.7,
        "history_turns": 8,
    },
    "voice": {
        "listen_on_start": False,
        "speak_replies": True,
        "speak_thoughts": True,
        "max_thought_chars": 1200,  # 0 = read all of it
        "barge_in": False,  # interrupt the AI by talking; use headphones or echo cancel
        "end_silence_ms": 900,  # how long you must be quiet before your turn ends
        "min_speech_ms": 300,
        "max_utterance_s": 30,
        "sensitivity": 3.0,  # speech must be this many times louder than the room noise
        "record_cmd": "auto",
        "playback_cmd": "auto",
    },
    "stt": {
        "backend": "faster-whisper",
        "model": "small.en",
        "device": "cpu",  # the GPU is full of Strata on an 8 GB card
        "compute_type": "int8",
        "language": "en",
        "cpu_threads": 8,
    },
    "tts": {
        "backend": "piper",  # piper | espeak | none
        "piper_voice": str(DATA_DIR / "voices" / "en_US-lessac-medium.onnx"),
        "piper_length_scale": 1.0,  # < 1 faster, > 1 slower
        "thought_length_scale": 0.85,  # thoughts read a little faster
        "espeak_voice": "en-us",
        "espeak_speed": 165,
    },
    "ui": {
        "phosphor": "color",  # color | green | amber
        "scanlines": True,
        "bloom": True,
        "boot_animation": True,
        "font_family": "",
        "font_size": 12,
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load(path: Path | None = None) -> dict:
    """Return defaults merged with the user's config file, if it exists."""
    path = path or CONFIG_PATH
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        with open(path, "rb") as fh:
            cfg = _merge(cfg, tomllib.load(fh))
    cfg["tts"]["piper_voice"] = os.path.expanduser(cfg["tts"]["piper_voice"])
    cfg["_path"] = str(path)
    return cfg
