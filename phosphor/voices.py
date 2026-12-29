# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The voices Phosphor can fetch, and what each one may be used for.

The rule (docs/LICENSING.md): a voice is listed here only when BOTH its weights and the
recordings it was trained on are under Apache-2.0, MIT, BSD, CC0 or CC BY. No
NonCommercial, no ShareAlike, no "research only". Every entry records both licences,
where they were read, and when.

Downloads come from Hugging Face and are checked against its SHA-256 (getmodel.download),
like models. Nothing is sent but the request for the file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import config

VOICES_DIR = config.DATA_DIR / "voices"
KOKORO_DIR = VOICES_DIR / "kokoro"
KOKORO_REPO = "onnx-community/Kokoro-82M-v1.0-ONNX"
KOKORO_RATE = 24000
PIPER_REPO = "rhasspy/piper-voices"
DEFAULT_PIPER = "en_US-libritts_r-medium"
LEGACY_PIPER = "en_US-lessac-medium"  # the default before 0.12 (research-only data)
CHECKED = "2026-11-09"


@dataclass(frozen=True)
class VoiceFile:
    """One file to fetch. Shaped like a getmodel.Starter, so getmodel.download takes it."""
    repo: str
    filename: str  # path inside the repo
    local: str  # path under VOICES_DIR
    size_bytes: int
    license: str

    @property
    def key(self) -> str:
        return Path(self.local).stem

    @property
    def title(self) -> str:
        return Path(self.filename).name

    @property
    def url(self) -> str:
        from .getmodel import HF
        return f"{HF}/{self.repo}/resolve/main/{self.filename}"

    @property
    def size_mb(self) -> int:
        return max(1, round(self.size_bytes / 1e6))


@dataclass(frozen=True)
class Licence:
    weights: str
    data: str
    source: str  # where both were read
    note: str = ""
    ok: bool = True  # False: not for anything but private experiments (see note)


# ------------------------------------------------------------------ Kokoro

KOKORO_LICENCE = Licence(
    "Apache-2.0", "public domain, Apache/MIT and CC BY recordings, plus synthetic audio "
    "(the model card lists them)", f"https://huggingface.co/hexgrad/Kokoro-82M (checked "
    f"{CHECKED}); ONNX export: https://huggingface.co/{KOKORO_REPO}",
    "Kokoro's author says part of its training audio was made with commercial TTS "
    "services. The weights are Apache-2.0; that provenance is the author's to stand "
    "behind, and Phosphor says so rather than hide it.")

KOKORO_MODELS = {  # file in onnx/ -> (bytes, what it is)
    "model.onnx": (325_532_232, "full quality (32-bit), the default"),
    "model_quantized.onnx": (92_361_116, "8-bit: a third of the size, slightly rougher"),
}

# English voices only: Phosphor speaks through espeak-ng's English phonemes. The letters
# say accent and voice: a = American, b = British; f = female, m = male.
KOKORO_VOICES = {
    "af_heart": "American, female, warm (the default)",
    "af_bella": "American, female, bright",
    "af_nicole": "American, female, soft and close",
    "af_sarah": "American, female",
    "af_sky": "American, female, light",
    "af_alloy": "American, female",
    "af_aoede": "American, female",
    "af_jessica": "American, female",
    "af_kore": "American, female",
    "af_nova": "American, female",
    "af_river": "American, female",
    "am_michael": "American, male, calm",
    "am_fenrir": "American, male, deep",
    "am_puck": "American, male, lively",
    "am_adam": "American, male",
    "am_echo": "American, male",
    "am_eric": "American, male",
    "am_liam": "American, male",
    "am_onyx": "American, male, low",
    "am_santa": "American, male, jolly",
    "bf_emma": "British, female",
    "bf_alice": "British, female",
    "bf_isabella": "British, female",
    "bf_lily": "British, female",
    "bm_george": "British, male",
    "bm_fable": "British, male, storyteller",
    "bm_lewis": "British, male",
    "bm_daniel": "British, male",
}
DEFAULT_KOKORO_VOICE = "af_heart"
KOKORO_VOICE_BYTES = 522_240


def kokoro_model_file(name: str = "model.onnx") -> VoiceFile:
    size = KOKORO_MODELS.get(name, KOKORO_MODELS["model.onnx"])[0]
    return VoiceFile(KOKORO_REPO, f"onnx/{name}", f"kokoro/{name}", size, "Apache-2.0")


def kokoro_voice_file(voice: str) -> VoiceFile:
    return VoiceFile(KOKORO_REPO, f"voices/{voice}.bin", f"kokoro/voices/{voice}.bin",
                     KOKORO_VOICE_BYTES, "Apache-2.0")


def kokoro_choice(cfg: dict) -> tuple[str, str]:
    """(model file, voice name) from the config, with bad values put right."""
    t = cfg.get("tts", {})
    model = t.get("kokoro_model") or "model.onnx"
    if model not in KOKORO_MODELS:
        model = "model.onnx"
    voice = (t.get("kokoro_voice") or DEFAULT_KOKORO_VOICE).strip()
    if voice not in KOKORO_VOICES:
        voice = DEFAULT_KOKORO_VOICE
    return model, voice


def kokoro_paths(cfg: dict) -> tuple[Path, Path]:
    model, voice = kokoro_choice(cfg)
    return (VOICES_DIR / kokoro_model_file(model).local,
            VOICES_DIR / kokoro_voice_file(voice).local)


# ------------------------------------------------------------------ Piper

PIPER_VOICES = {  # stem -> (files, licence)
    DEFAULT_PIPER: (
        (VoiceFile(PIPER_REPO, "en/en_US/libritts_r/medium/en_US-libritts_r-medium.onnx",
                   "en_US-libritts_r-medium.onnx", 78_580_914, "MIT"),
         VoiceFile(PIPER_REPO, "en/en_US/libritts_r/medium/en_US-libritts_r-medium.onnx.json",
                   "en_US-libritts_r-medium.onnx.json", 20_123, "MIT")),
        Licence("MIT (rhasspy/piper-voices)", "CC BY 4.0: LibriTTS-R (Koizumi et al., 2023), "
                "https://www.openslr.org/141/",
                f"https://huggingface.co/{PIPER_REPO}/blob/main/en/en_US/libritts_r/medium/"
                f"MODEL_CARD (checked {CHECKED})",
                "CC BY asks for credit: LibriTTS-R is credited in THIRD-PARTY.md.")),
}

# Piper voices whose training data isn't free to use, by the stem's start. Phosphor still
# plays them (they're on your disk, your call) but says what the data's licence says.
FLAGGED_PIPER = {
    "en_US-lessac": Licence(
        "MIT (repository label)", "Blizzard 2013 Lessac corpus: research use only",
        "https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html "
        f"(checked {CHECKED})",
        "The recordings it was trained on are licensed for research only: no commercial "
        "use, no passing them on. Don't use this voice in anything you publish or sell.",
        ok=False),
    "en_US-ryan": Licence(
        "MIT (repository label)", "RyanSpeech: CC BY-NC-SA 4.0",
        f"https://huggingface.co/{PIPER_REPO}/blob/main/en/en_US/ryan/high/MODEL_CARD "
        f"(checked {CHECKED})",
        "NonCommercial and ShareAlike: not for anything you publish or sell.", ok=False),
    "en_US-hfc_female": Licence(
        "MIT (repository label)", "Hi-Fi-CAPTAIN: CC BY-NC-SA 4.0",
        f"https://huggingface.co/{PIPER_REPO}/blob/main/en/en_US/hfc_female/medium/"
        f"MODEL_CARD (checked {CHECKED})",
        "NonCommercial and ShareAlike: not for anything you publish or sell.", ok=False),
}

UNKNOWN_PIPER = Licence(
    "MIT (repository label)", "see the voice's MODEL_CARD", f"https://huggingface.co/"
    f"{PIPER_REPO}",
    "Each Piper voice was trained on different recordings with their own licence. Read "
    "its MODEL_CARD before using it in anything you publish.")

ESPEAK_LICENCE = Licence("GPL-3.0-or-later (espeak-ng)", "rules, not recordings",
                         "https://github.com/espeak-ng/espeak-ng")


def default_piper_path() -> Path:
    return VOICES_DIR / f"{DEFAULT_PIPER}.onnx"


def piper_path(cfg: dict) -> Path:
    """The Piper voice to load. An install from before 0.12 that never chose a voice still
    has the old default (Lessac) and not the new one: keep using it rather than go
    silent; /voice says why that should change."""
    want = Path(cfg.get("tts", {}).get("piper_voice") or default_piper_path()).expanduser()
    if not want.exists() and want == default_piper_path():
        legacy = VOICES_DIR / f"{LEGACY_PIPER}.onnx"
        if legacy.exists():
            return legacy
    return want


def piper_licence(path: Path) -> Licence:
    stem = path.name.removesuffix(".onnx")
    if stem in PIPER_VOICES:
        return PIPER_VOICES[stem][1]
    for start, lic in FLAGGED_PIPER.items():
        if stem.startswith(start):
            return lic
    return UNKNOWN_PIPER


# ------------------------------------------------------------------ all of them

BACKENDS = ("kokoro", "piper", "espeak", "none")


def licence(cfg: dict, backend: str | None = None) -> Licence | None:
    b = backend or cfg["tts"]["backend"]
    if b == "kokoro":
        return KOKORO_LICENCE
    if b == "piper":
        return piper_licence(piper_path(cfg))
    if b == "espeak":
        return ESPEAK_LICENCE
    return None


def needed(cfg: dict, backend: str | None = None) -> list[VoiceFile]:
    """The files a backend still has to fetch before it can speak."""
    b = backend or cfg["tts"]["backend"]
    if b == "kokoro":
        model, voice = kokoro_choice(cfg)
        files = [kokoro_model_file(model), kokoro_voice_file(voice)]
    elif b == "piper":
        path = piper_path(cfg)
        stem = path.name.removesuffix(".onnx")
        if path.exists() or stem not in PIPER_VOICES:
            return []
        files = list(PIPER_VOICES[stem][0])
    else:
        return []
    return [f for f in files if not (VOICES_DIR / f.local).exists()]


def ready(cfg: dict, backend: str | None = None) -> bool:
    b = backend or cfg["tts"]["backend"]
    if b == "piper":
        return piper_path(cfg).exists()
    return not needed(cfg, b)


def fetch(files: list[VoiceFile], progress=None, cancel=None) -> list[Path]:
    """Download the files, each checked against Hugging Face's checksum; one that can't be
    checked raises OSError instead of being used."""
    from . import getmodel
    out = []
    for f in files:
        dest = VOICES_DIR / f.local
        out.append(getmodel.download(f, dest.parent, progress, cancel=cancel,
                                     local_name=dest.name, require=True))
    return out


def size_mb(files: list[VoiceFile]) -> int:
    return round(sum(f.size_bytes for f in files) / 1e6)


# ------------------------------------------------------------------ the choice, remembered

def _choice_path() -> Path:
    return config.DATA_DIR / "voice.json"


def saved() -> dict:
    """What /voice chose last: {"backend": ..., "kokoro_voice": ..., ...}."""
    try:
        d = json.loads(_choice_path().read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
    keep = {"backend", "kokoro_voice", "kokoro_model", "piper_voice"}
    return {k: str(v) for k, v in d.items() if k in keep and isinstance(v, str)}


def save(**choice: str) -> None:
    d = {**saved(), **{k: v for k, v in choice.items() if v is not None}}
    try:
        _choice_path().parent.mkdir(parents=True, exist_ok=True)
        _choice_path().write_text(json.dumps(d, indent=1))
    except OSError:
        pass


def apply_saved(cfg: dict) -> dict:
    """A /voice choice wins over the config file (it is the newer word)."""
    choice = saved()
    if choice.get("backend") in BACKENDS:
        cfg["tts"]["backend"] = choice["backend"]
    for k in ("kokoro_voice", "kokoro_model", "piper_voice"):
        if choice.get(k):
            cfg["tts"][k] = choice[k]
    return cfg


def describe(cfg: dict) -> str:
    """One line for the voice in use, with its licence."""
    b = cfg["tts"]["backend"]
    if b == "kokoro":
        model, voice = kokoro_choice(cfg)
        name = f"Kokoro {voice} ({KOKORO_VOICES[voice]}"
        name += ", 8-bit)" if model != "model.onnx" else ")"
    elif b == "piper":
        name = f"Piper {piper_path(cfg).name.removesuffix('.onnx')}"
    elif b == "espeak":
        name = "espeak-ng (robotic, instant)"
    else:
        return "off"
    lic = licence(cfg, b)
    return name + (f": weights {lic.weights}; trained on {lic.data}" if lic else "")
