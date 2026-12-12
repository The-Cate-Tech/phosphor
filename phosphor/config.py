# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Configuration: built-in defaults merged with ~/.config/phosphor/config.toml."""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

# an empty XDG variable means "unset" (the XDG spec), not "the current folder"
from .oscompat import config_dir, data_dir

CONFIG_DIR = config_dir()  # ~/.config/phosphor; %APPDATA%\\Phosphor on Windows
DATA_DIR = data_dir()  # ~/.local/share/phosphor; %LOCALAPPDATA%\\Phosphor on Windows
CONFIG_PATH = CONFIG_DIR / "config.toml"

# Written as plain instructions about the reply, never as a story about the model
# ("you are a voice trapped in an app") or about things the user might say: small
# and uncensored models act those out.
SYSTEM_PROMPT = (
    "You are a helpful assistant. Your replies are read out loud by a speech "
    "synthesizer, so answer in plain conversational sentences, without markdown, bullet "
    "points, tables, emoji or code blocks unless asked for code. Keep replies short unless "
    "asked for detail."
)

DEFAULTS: dict = {
    "strata": {
        "url": "http://127.0.0.1:8081",
        "model": "",  # empty: ask the server which model it serves
        "command": "auto",  # auto: built for this machine's GPU and RAM
        "stop_command": "strata launch --stop",
        "start_timeout": 600,  # seconds to wait for Strata to load a model before giving up
        "system_prompt": SYSTEM_PROMPT,
        "reasoning_effort": "none",  # none | low | medium | high (Strata's default is high)
        "max_tokens": 700,  # for the answer; thinking gets its own extra budget
        "temperature": 0.7,
        "history_turns": 8,
    },
    "voice": {
        "listen_on_start": False,
        "speak_replies": True,
        "speak_thoughts": False,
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
        "device": "auto",  # auto | cpu | cuda | cuda:1
        "compute_type": "int8",
        "cuda_compute_type": "float16",
        "language": "en",
        "cpu_threads": "auto",
        "preload": True,  # load Whisper at startup instead of on first use
    },
    "tts": {
        "backend": "kokoro",  # kokoro | piper | espeak | none (voices.py, /voice)
        "kokoro_voice": "af_heart",  # /voice lists them
        "kokoro_model": "model.onnx",  # or model_quantized.onnx (8-bit, a third the size)
        "kokoro_speed": 1.0,
        "kokoro_threads": "auto",  # auto = half the cores, at most 4
        "piper_voice": str(DATA_DIR / "voices" / "en_US-libritts_r-medium.onnx"),
        "piper_length_scale": 1.0,  # < 1 faster, > 1 slower
        "thought_length_scale": 0.85,  # thoughts read a little faster
        "espeak_voice": "en-us",
        "espeak_speed": 165,
        "threads": 2,  # keep the voice off Strata's CPU cores
    },
    "tools": {
        "enabled": True,
        "web_search": True,
        "wikipedia": True,
        "vatican": True,
        "read_page": True,
        "images": True,  # pictures from your own image server (AUTO: when one answers)
        "announce": True,  # say "Searching the web." while a tool runs
        "max_rounds": 3,
        "max_result_chars": 2500,
        "timeout_s": 12,
    },
    "link": {
        # Phosphor Link (/link on): your phone or another computer, over Tailscale only
        "name": "Phosphor",  # what a paired device calls this computer
        "port": 8765,
    },
    "images": {
        # image servers to look for, in order: "kind url". kinds: comfyui, a1111 (also
        # Forge and SD.Next, started with --api), openai (sd-server, LocalAI...)
        "servers": ["comfyui http://127.0.0.1:8188", "a1111 http://127.0.0.1:7860"],
        "folder": "",  # where pictures are saved; "" = ~/Pictures/Phosphor
        "checkpoint": "",  # "" = the one loaded (Forge) or the first one (ComfyUI)
        "comfy_workflow": "",  # your own ComfyUI workflow, saved with Export (API)
        "width": 0,  # 0 = 1024 for SDXL/Flux-class models, 512 for SD 1.5
        "height": 0,
        "steps": 0,  # 0 = 6 for turbo/lightning models, else 25
        "cfg_scale": 0,
        "negative": "blurry, low quality, deformed, watermark, signature, text",
        "timeout_s": 300,
    },
    "lmstudio": {
        "url": "http://127.0.0.1:1234",  # LM Studio's server (Developer tab)
        "api_key": "",  # only if you switched on authentication in LM Studio
        "unload_others": True,  # free GPU memory: one LM Studio model loaded at a time
    },
    "models": {
        # folders Phosphor scans for .gguf files you downloaded yourself (~ is your home);
        # the first one is where /get puts starter models
        "folders": ["~/Phosphor/models"],
        # which engines the MODEL window shows: phosphor (your folder, always on),
        # lmstudio, strata, other; /engines changes it from the app
        "sources": ["phosphor", "lmstudio", "strata", "other"],
    },
    "llamacpp": {
        "command": "auto",  # path to llama-server; auto = Phosphor's copy, then the system's
        "port": 8083,  # where Phosphor's own server listens (localhost only)
        "threads": 0,  # 0 = one per physical core
        "extra_args": [],  # anything else for llama-server, e.g. ["--flash-attn", "on"]
        "autostart": True,  # load the last folder model when Phosphor opens
        "default_context": 32768,  # context when you have not chosen one (0 = the model's full window)
    },
    "about": {"links": []},  # your socials/git, shown under Phosphor's name in /about and on cards
    "ui": {
        "theme": "",  # crt | modern | glass | synthwave; empty: modern
        "phosphor": "color",  # color | green | amber (the CRT look)
        "scanlines": True,
        "bloom": True,
        "boot_animation": True,
        "font_family": "",
        "font_size": 12,
        "show_hardware": True,
        "start_channel": "chat",  # the CRT channel on opening: strata | chat | stats | experts
        "crt_follow": True,  # switch the CRT to the chat channel when you ask something
        "crt_thoughts": True,  # show the model's thinking (dim) on the chat channel
        "crt_thoughts_max": 600,  # characters of thinking per answer on the CRT
        "crt_type_cps": 160,  # teletype speed, characters per second (speeds up to keep up)
        "experts_screen": True,  # CH4: read the model file and the engine's log for placement
        "stats_refresh_s": 2,  # how often CH3 redraws while it is showing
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
    from . import whisper_models  # /whisper's choice outranks config.toml's [stt] model
    cfg["stt"]["model"] = whisper_models.chosen(cfg)
    cfg["_path"] = str(path)
    return cfg


def strata_command(cfg: dict, hw=None) -> str:
    """The command that starts Strata (picking it under MODEL): the config's, or one
    built for this machine."""
    cmd = cfg["strata"]["command"]
    if cmd and cmd != "auto":
        return cmd
    from . import hardware
    from urllib.parse import urlsplit
    port = urlsplit(cfg["strata"]["url"]).port or 8081
    return hardware.strata_command(hw or hardware.detect(), port=port)
