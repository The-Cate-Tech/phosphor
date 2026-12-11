# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Model profiles: Strata, your own models folder, LM Studio's library, and anything
else that speaks the OpenAI API.

A profile is a server address, a model name and the personality and sampling to use
with it. Profiles come from five places:

  builtin   the [strata] section of config.toml (the default)
  config    [[profiles]] tables you write in config.toml
  saved     profiles saved from the picker (~/.local/share/phosphor/models.json)
  folder    .gguf files in your models folders (~/Phosphor/models by default); Phosphor
            runs them itself with llama.cpp's llama-server (see llamacpp.py)
  lmstudio  models found in LM Studio's library (through its REST API or `lms` command
            when it is installed, otherwise by scanning the .gguf files on disk)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .config import DATA_DIR, SYSTEM_PROMPT

STATE_PATH = DATA_DIR / "models.json"
LMSTUDIO_URL = "http://127.0.0.1:1234"

_SPOKEN = ("Your replies are read out loud by a speech synthesizer, so write natural "
           "spoken sentences without markdown, lists or emoji.")

CREATIVE_PROMPT = (
    "Be vivid, witty and imaginative, and match the tone the user asks for. Strong "
    "language, insults and dark or crude humour are fine when the user asks for them; say "
    "them plainly, without softening them or adding warnings. " + _SPOKEN
    + " Keep replies short unless asked for more."
)

TEACHER_PROMPT = (
    "You are a patient teacher. Explain one idea at a time in plain words, use a short "
    "everyday comparison when it helps, and end with one short question that checks "
    "understanding or offers the next step. " + _SPOKEN
    + " Keep each reply under about eight sentences."
)

COACH_PROMPT = (
    "You are a Linux terminal coach for someone learning bash on Rocky Linux and other "
    "Fedora-style systems. Teach one command at a time: the command, what each part and "
    "flag does, and what output to expect. Start with safe, read-only commands. Before "
    "anything that deletes, overwrites or needs sudo, say clearly what it changes and how "
    "to undo it. Spell out symbols that matter, such as pipe, tilde or dash dash. " + _SPOKEN
)

# the texts 0.4 and 0.5.0 used; saved profiles holding them get today's versions
OLD_PROMPTS = {
    "You are a creative voice partner speaking out loud through a text-to-speech voice. "
    "Write vivid, characterful speech that sounds natural when read aloud: no markdown, "
    "lists, emoji or stage directions. Match the tone the user asks for. Strong language, "
    "insults and dark or crude humour are fine when the user asks for them or the scene "
    "needs them; use the words plainly instead of softening them or adding warnings. "
    "Stay in character. Keep replies short unless asked for more.": "creative",
    "You are a patient teacher speaking out loud through a text-to-speech voice. Explain "
    "one idea at a time in plain words, use a short everyday comparison when it helps, "
    "and end with a quick question that checks the listener understood or invites the "
    "next step. No markdown, lists or emoji. Keep each reply under about eight sentences.":
        "teacher",
    "You are a Linux terminal coach speaking out loud through a text-to-speech voice, "
    "helping someone who is learning bash on Rocky Linux and Fedora-style systems. Teach "
    "one command at a time: say the command, then what each part and flag does, then "
    "what output to expect. Prefer safe, read-only commands first. Before anything that "
    "deletes, overwrites or needs sudo, say clearly what it changes and how to undo it. "
    "Spell out symbols when they matter, such as pipe, tilde, dash dash. No markdown.":
        "coach",
    "You are a voice assistant speaking out loud through a text-to-speech voice. "
    "Answer in plain conversational sentences. Keep replies short unless asked for detail. "
    "Do not use markdown, bullet points, tables, emoji or code blocks unless the user asks "
    "for code.": "assistant",
}

# sampling and personality starting points for a model you have not tuned yet
STYLES: dict[str, dict] = {
    "plain": {"system_prompt": "", "temperature": 0.8, "top_p": None, "max_tokens": 1200,
              "label": "plain (no instructions: the model as it is in LM Studio)"},
    "assistant": {"system_prompt": SYSTEM_PROMPT, "temperature": 0.7, "top_p": None,
                  "max_tokens": 700, "label": "assistant (short, factual)"},
    "creative": {"system_prompt": CREATIVE_PROMPT, "temperature": 1.0, "top_p": 0.95,
                 "max_tokens": 900, "label": "creative (looser, plain-spoken)"},
    "teacher": {"system_prompt": TEACHER_PROMPT, "temperature": 0.6, "top_p": None,
                "max_tokens": 700, "label": "teacher (one idea at a time)"},
    "coach": {"system_prompt": COACH_PROMPT, "temperature": 0.4, "top_p": None,
              "max_tokens": 900, "label": "terminal coach (learn bash)"},
}

# The task buttons: what you want to do, instead of personalities and dials. Each sets
# the instructions, the temperature, how long the answer may be and how long a model that
# thinks should think. The model's own settings come back when you press the task again.
TASKS: dict[str, dict] = {
    "chat": {"label": "CHAT", "tip": "Talk: short, natural answers that sound right read out loud",
             "system_prompt": None,  # the config's assistant prompt
             "temperature": 0.7, "top_p": None, "max_tokens": 700, "effort": "none"},
    "write": {"label": "WRITE", "tip": "Drafts and rewrites: emails, posts, letters, documents",
              "system_prompt": (
                  "You are a writing partner. Draft, rewrite and tighten emails, posts, "
                  "letters and documents. Match the voice, audience and length the user asks "
                  "for; when they give you their text, keep their meaning and their voice. "
                  "Give the finished text first, then at most one short note on what you "
                  "changed. Plain text: no markdown headings."),
              "temperature": 0.7, "top_p": None, "max_tokens": 1500, "effort": "low"},
    "code": {"label": "CODE", "tip": "Programs, scripts and commands, with how to run them",
             "system_prompt": (
                 "You are a careful programming assistant. Answer with working code in "
                 "fenced code blocks that name the language, then briefly how it works and "
                 "how to run it. Prefer the standard library and say which versions you "
                 "assume. Point out anything that deletes data, needs root or reaches the "
                 "network. If the request is unclear, ask one short question first."),
             "temperature": 0.2, "top_p": None, "max_tokens": 2500, "effort": "medium"},
    "study": {"label": "STUDY", "tip": "Learn something: one idea at a time, then a question",
              "system_prompt": (
                  "You are a study partner. Explain one idea at a time in plain words with a "
                  "short example, then ask one question that checks understanding. When the "
                  "user asks to be quizzed, ask one question at a time and wait for the "
                  "answer before giving the next. Say plainly when you are not sure, and check "
                  "facts with your tools when you have them. " + _SPOKEN),
              "temperature": 0.5, "top_p": None, "max_tokens": 900, "effort": "low"},
    "story": {"label": "STORY", "tip": "Fiction, role-play and games, told out loud",
              "system_prompt": (
                  "You are a storyteller. Write vivid, original fiction in the genre and tone "
                  "the user asks for, with concrete detail and natural dialogue. Keep each part "
                  "to a few paragraphs and end at a moment that invites the user's next move, "
                  "unless they ask for a complete story. " + _SPOKEN),
              "temperature": 1.0, "top_p": 0.95, "max_tokens": 1500, "effort": "none"},
}


# Fiction on small models loops: the same paragraph again, a few words changed. llama.cpp's
# DRY sampler stops a run of words the reply already used (not single common words, as a
# plain repeat penalty does); min_p keeps the rare-but-sensible words a story needs. Only
# Phosphor's own llama-server is sent these; other servers get the standard OpenAI ones.
STORY_SAMPLER_LLAMACPP = {"top_p": 0.95, "min_p": 0.05, "repeat_penalty": 1.05,
                          "repeat_last_n": 256, "dry_multiplier": 0.8, "dry_base": 1.75,
                          "dry_allowed_length": 2, "dry_penalty_last_n": 2048}
STORY_SAMPLER_OPENAI = {"top_p": 0.95, "presence_penalty": 0.3, "frequency_penalty": 0.2}


def story_sampler(engine: str) -> dict:
    """The sampling a story sends to this engine (see STORY_SAMPLER_LLAMACPP)."""
    return dict(STORY_SAMPLER_LLAMACPP if engine == "llamacpp" else STORY_SAMPLER_OPENAI)


def task_settings(name: str, cfg: dict) -> dict:
    """The engine settings a task sets."""
    t = TASKS[name]
    prompt = t["system_prompt"]
    if prompt is None:
        prompt = cfg.get("strata", {}).get("system_prompt", SYSTEM_PROMPT)
    return {"system_prompt": prompt, "temperature": t["temperature"], "top_p": t["top_p"],
            "max_tokens": t["max_tokens"]}


# file names that usually mean "safety tuning removed". A guess from the name only.
_UNCENSORED = re.compile(
    r"uncensor|abliterat|unfilter|dolphin|lexi|josiefied|heretic|nsfw|unrestrict|"
    r"no[-_]?refus|jailbr|freedom|dark|evil|hermes", re.I)
_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)


@dataclass
class Profile:
    name: str  # unique id, also what is shown in the picker
    url: str = LMSTUDIO_URL
    model: str = ""  # the id the server expects; empty = ask the server
    kind: str = "openai"  # strata | openai | llamacpp  (strata also gets reasoning_effort)
    source: str = "config"  # builtin | config | saved | folder | lmstudio
    persona: str = ""  # plain | assistant | creative | teacher | coach | custom
    system_prompt: str = ""  # the instructions when persona is "custom"
    temperature: float = 0.7
    top_p: float | None = None
    max_tokens: int = 700
    tools: bool = False  # web search; small chat models often handle it badly
    reasoning: bool = False  # send reasoning_effort / enable_thinking (Strata, Qwen3)
    extra: dict = field(default_factory=dict)  # any other request fields, e.g. min_p
    key: str = ""  # LM Studio model key, for loading it
    path: str = ""
    size_gb: float = 0.0
    note: str = ""
    api_key: str = ""  # sent as "Authorization: Bearer"; empty = none
    # what LM Studio reports about the model (shown and explained in the picker)
    params: str = ""  # e.g. 8B
    quant: str = ""  # e.g. Q4_K_M
    arch: str = ""  # e.g. llama
    max_context: int = 0
    vision: bool = False
    tool_use: bool = False  # trained for tool calling
    thinks: bool = False  # a reasoning model: give it room to think before answering
    think_style: str = ""  # from the template: "switch", "effort" (gpt-oss), "always" or ""
    context: int = 0  # the context length it is loaded with (0 = unknown)
    # how Phosphor's own llama-server should run a folder model
    device: str = "auto"  # auto | cpu | CUDA0 | Vulkan1 | CUDA0,CUDA1 ...
    mtp_heads: int = 0  # the file has multi-token prediction heads (from its header)
    kv_gb_per_1k: float = 0.0  # conversation memory per 1,000 tokens, from the header (0: guess)
    tokenizer_pre: str = ""  # the header's pre-tokenizer name, which llama.cpp must know
    mtp: str = "auto"  # auto (on when the file has heads) | on | off   (/mtp)
    mtp_draft: int = 2  # tokens drafted per step (/mtp 1..4)
    want_context: int = 0  # 0 = the model's default, trimmed to fit memory
    cpu_moe: int = 0  # experts in system RAM: 0 none, N first N layers, -1 all
    # what the folder scan learned from the header (see compat.py)
    not_chat: str = ""  # why it isn't a chat model ("an image or video model"), or ""
    header_error: str = ""  # the header could not be read
    new_quants: str = ""  # quant types newer than gguf-py ("Q2_0"): the build may not know them
    family_hint: str = ""  # what a picture model's tensors say it is ("minimax_h3")
    table_gb: float = 0.0  # its per-layer token table, kept in system RAM (-ot ...=CPU)
    missing_parts: str = ""  # pieces of a split model that aren't in the folder
    loops: int = 0  # a looped model's repeats per token (0: not looped, or not stated)
    license: str = ""  # general.license from the header (see learn.license_text)

    @property
    def uncensored_looking(self) -> bool:
        return bool(_UNCENSORED.search(f"{self.name} {self.key} {self.path}"))

    def request_extra(self) -> dict:
        out = dict(self.extra)
        if self.top_p is not None:
            out.setdefault("top_p", self.top_p)
        return out

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict, source: str | None = None) -> "Profile":
        known = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in data.items() if k in known}
        if "name" not in clean:
            raise ValueError("a profile needs a name")
        p = cls(**clean)
        if source:
            p.source = source
        p.temperature = float(p.temperature)
        p.max_tokens = int(p.max_tokens)
        p.tools = bool(p.tools)
        p.reasoning = bool(p.reasoning)
        if p.kind == "strata":
            p.reasoning = True
        p.want_context = int(p.want_context or 0)
        p.cpu_moe = int(p.cpu_moe or 0)
        p.device = str(p.device or "auto")
        p.mtp = str(p.mtp or "auto") if str(p.mtp or "auto") in ("auto", "on", "off") else "auto"
        p.mtp_draft = min(4, max(1, int(p.mtp_draft or 2)))
        p.mtp_heads = int(p.mtp_heads or 0)
        if not isinstance(p.extra, dict):
            p.extra = {}
        return p

    @property
    def is_lmstudio(self) -> bool:
        return self.source == "lmstudio" or (bool(self.key) and self.kind != "llamacpp")

    @property
    def is_folder(self) -> bool:
        return self.kind == "llamacpp" or self.source == "folder"

    @property
    def think_switch(self) -> str:
        """How to turn thinking on and off for this profile's server (see llm.py)."""
        if self.kind == "strata":
            return "strata"
        if self.kind == "llamacpp":
            return "template" if self.reasoning else ""
        return "strata" if self.reasoning else ""

    def resolved_persona(self) -> str:
        """Which personality this profile uses (older saved profiles are worked out)."""
        if self.persona in STYLES or (self.persona == "custom" and self.system_prompt):
            return self.persona
        text = self.system_prompt.strip()
        if text:
            if text in OLD_PROMPTS:
                return OLD_PROMPTS[text]
            for key, style in STYLES.items():
                if style["system_prompt"] and text == style["system_prompt"]:
                    return key
            return "custom"
        return "plain" if (self.is_lmstudio or self.is_folder) else "assistant"

    def with_style(self, style: str) -> "Profile":
        s = STYLES[style]
        self.persona = style
        self.system_prompt = ""
        self.temperature, self.top_p, self.max_tokens = (
            s["temperature"], s["top_p"], s["max_tokens"])
        return self


# The engines a model can run on, in the order the MODEL window shows them. Phosphor's
# own engine (llama.cpp's llama-server on your models folder) comes first: it is the one
# that needs no other app.
ENGINES = ("phosphor", "lmstudio", "strata", "other")
ENGINE_LABEL = {"phosphor": "LLAMA.CPP", "lmstudio": "LM STUDIO", "strata": "STRATA",
                "remote": "REMOTE", "other": "OTHER"}


def engine_of(p: "Profile") -> str:
    """phosphor | lmstudio | strata | other: who runs this profile's model."""
    if p.kind == "llamacpp" or p.source == "folder":
        return "phosphor"
    if p.kind == "link":
        return "remote"
    if p.source == "builtin" or p.kind == "strata":
        return "strata"
    if p.is_lmstudio or ":1234" in (p.url or ""):
        return "lmstudio"
    return "other"


def sources(cfg: dict, path: Path | None = None) -> list[str]:
    """The engines Phosphor shows (config [models] sources, or what /engines set).
    Phosphor's own engine is always on: it is the one Phosphor needs no help for."""
    state = load_state(path)
    want = state.get("sources")
    if not isinstance(want, list):
        want = (cfg.get("models", {}) or {}).get("sources") or list(ENGINES)
    want = [w for w in (str(x).lower().replace(" ", "") for x in want) if w in ENGINES]
    if "phosphor" not in want:
        want.insert(0, "phosphor")
    return want


def set_sources(want: list[str] | None, path: Path | None = None) -> list[str]:
    """Remember which engines to show (None = back to config.toml's list)."""
    state = load_state(path)
    if want is None:
        state.pop("sources", None)
    else:
        clean = [w for w in ENGINES if w in want]
        if "phosphor" not in clean:
            clean.insert(0, "phosphor")
        state["sources"] = clean
    save_state(state, path)
    return state.get("sources") or []


def persona_prompt(profile: "Profile | None", cfg: dict) -> str:
    """The system prompt a profile asks for. Empty means: send no system prompt at all."""
    if profile is None:
        return cfg["strata"]["system_prompt"]
    key = profile.resolved_persona()
    if key == "custom":
        return profile.system_prompt
    if key == "assistant":
        return cfg["strata"]["system_prompt"]
    return STYLES[key]["system_prompt"]


def strata_installed() -> bool:
    """Is the `strata` command on this computer? (Strata is optional: Phosphor's own
    engine needs nothing else.)"""
    import shutil
    return bool(shutil.which("strata") or (Path.home() / ".local" / "bin" / "strata").exists())


def strata_present(cfg: dict) -> bool:
    """Should Strata be offered at all: installed, or started by a command of your own."""
    return strata_installed() or (cfg.get("strata", {}).get("command") or "auto") != "auto"


def builtin_profile(cfg: dict) -> Profile:
    s = cfg["strata"]
    return Profile(
        name="Strata", url=s["url"], model=s.get("model", ""), kind="strata",
        source="builtin", temperature=float(s["temperature"]), max_tokens=int(s["max_tokens"]),
        tools=bool(cfg.get("tools", {}).get("enabled", True)), reasoning=True,
        note="picking it starts Strata; UNLOAD stops it")


def config_profiles(cfg: dict) -> list[Profile]:
    out = []
    for raw in cfg.get("profiles", []) or []:
        try:
            out.append(Profile.from_dict(dict(raw), source="config"))
        except (TypeError, ValueError):
            continue
    return out


# ------------------------------------------------------------------ saved state
def load_state(path: Path | None = None) -> dict:
    path = path or STATE_PATH
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"active": "", "profiles": []}
    if not isinstance(data, dict):
        return {"active": "", "profiles": []}
    data.setdefault("active", "")
    data.setdefault("profiles", [])
    return data


def save_state(state: dict, path: Path | None = None) -> None:
    path = path or STATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(path)


def saved_profiles(state: dict) -> list[Profile]:
    out = []
    for raw in state.get("profiles", []):
        try:
            out.append(Profile.from_dict(dict(raw), source="saved"))
        except (TypeError, ValueError):
            continue
    return out


def save_profile(profile: Profile, path: Path | None = None) -> None:
    state = load_state(path)
    kept = [p for p in state["profiles"] if p.get("name") != profile.name]
    kept.append({**profile.to_dict(), "source": "saved", "api_key": ""})
    state["profiles"] = kept
    save_state(state, path)


def forget_profile(name: str, path: Path | None = None) -> None:
    state = load_state(path)
    state["profiles"] = [p for p in state["profiles"] if p.get("name") != name]
    if state.get("active") == name:
        state["active"] = ""
        state.pop("active_profile", None)
    save_state(state, path)


def set_active(profile: "Profile | str", path: Path | None = None) -> None:
    """Remember the model in use (the whole profile, so LM Studio picks survive too)."""
    state = load_state(path)
    if isinstance(profile, Profile):
        state["active"] = profile.name
        state["active_profile"] = {**profile.to_dict(), "api_key": ""}  # keys stay in config
    else:
        state["active"] = profile
        state.pop("active_profile", None)
    save_state(state, path)


def active_profile(cfg: dict, path: Path | None = None) -> Profile | None:
    """The profile used last time, or None for Strata."""
    state = load_state(path)
    want = state.get("active")
    if not want or want == "Strata":
        return None
    for p in all_profiles(cfg, None, state):
        if p.name == want:
            # LM Studio can keep listing a model whose file has been moved into your
            # folder; asking it to load that would hang, so use the copy you have
            if p.is_lmstudio and p.path and not find_lmstudio_file(p.path, p.key, p.name):
                moved = _folder_copy_of(cfg, p, path)
                if moved is not None:
                    return moved
            return p
    raw = state.get("active_profile")
    if isinstance(raw, dict) and raw.get("name") == want:
        try:
            p = Profile.from_dict(raw)
        except (TypeError, ValueError):
            return None
        if p.is_lmstudio and p.path and not find_lmstudio_file(p.path, p.key, p.name):
            moved = _folder_copy_of(cfg, p, path)  # imported into your folder since
            if moved is not None:
                return moved
        return p
    return None


def _folder_copy_of(cfg: dict, p: "Profile", path: Path | None = None) -> "Profile | None":
    """The folder model with the same file name as an LM Studio profile, if there is one."""
    fname = Path(p.path or p.key or "").name.lower()
    if not fname.endswith(".gguf"):
        return None
    for f in discover_folders(cfg, path):
        if Path(f.path).name.lower() == fname:
            return f
    return None


def default_profile(cfg: dict, path: Path | None = None) -> "Profile | None":
    """What to start with: the model used last; on a fresh install, the first model in
    your folder (Phosphor's own engine). None = nothing to run yet."""
    p = active_profile(cfg, path)
    if p is not None:
        return p
    state = load_state(path)
    if state.get("active") == "Strata" and "strata" in sources(cfg, path):
        return None  # Strata was picked on purpose last time
    try:
        mine = discover_folders(cfg, path)
    except Exception:
        mine = []
    return mine[0] if mine else None


# ------------------------------------------------------------------ LM Studio
# Three ways to learn what LM Studio has, best first:
#   1. its REST API (/api/v1/models, documented, includes what is loaded) when the
#      server is running,
#   2. its `lms ls --json` command,
#   3. scanning the model folder for .gguf files.
# Loading uses POST /api/v1/models/load, falling back to `lms load`.

class HTTPStatusError(Exception):
    def __init__(self, code: int, detail: str) -> None:
        super().__init__(f"HTTP {code}: {detail}")
        self.code = code


def _http_json(url: str, data: dict | None = None, timeout: float = 5.0,
               api_key: str = ""):
    """GET (or POST when data is given) and parse JSON. None if nothing answers."""
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise HTTPStatusError(exc.code, detail) from exc
    except (OSError, ValueError, urllib.error.URLError):
        return None


def _first(d: dict, *keys, default=None):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return default


def _entry(raw: dict) -> dict | None:
    """One model from LM Studio (REST v1, REST v0 or `lms ls --json`) in one shape."""
    kind = str(_first(raw, "type", default="llm")).lower()
    if kind not in ("llm", "vlm"):
        return None  # embedding and other non-chat models
    key = _first(raw, "key", "modelKey", "model_key", "id", "identifier", "path")
    if not key:
        return None
    quant = raw.get("quantization")
    if isinstance(quant, dict):
        quant = quant.get("name")
    caps = raw.get("capabilities") if isinstance(raw.get("capabilities"), dict) else {}
    loaded: list[dict] = []
    for inst in raw.get("loaded_instances") or []:
        if isinstance(inst, dict) and inst.get("id"):
            conf = inst.get("config") if isinstance(inst.get("config"), dict) else {}
            loaded.append({"id": str(inst["id"]),
                           "context_length": int(conf.get("context_length") or 0)})
    if raw.get("state") == "loaded" and not loaded:  # REST v0
        loaded.append({"id": str(key), "context_length": 0})
    return {
        "key": str(key),
        "display_name": str(_first(raw, "display_name", "displayName", default=key)),
        "publisher": str(_first(raw, "publisher", default="")),
        "arch": str(_first(raw, "architecture", "arch", default="")),
        "quant": str(quant or ""),
        "size_bytes": float(_first(raw, "size_bytes", "sizeBytes", default=0) or 0),
        "params": str(_first(raw, "params_string", "paramsString", default="")),
        "max_context": int(_first(raw, "max_context_length", "maxContextLength",
                                  default=0) or 0),
        "path": str(_first(raw, "path", default="")),
        "vision": bool(caps.get("vision") or raw.get("vision") or kind == "vlm"),
        "tool_use": bool(caps.get("trained_for_tool_use") or raw.get("trainedForToolUse")),
        "thinks": bool(caps.get("reasoning")),
        "loaded": loaded,
    }


def rest_models(url: str = LMSTUDIO_URL, api_key: str = "") -> list[dict] | None:
    """LM Studio's model list from its REST API, or None if that isn't available."""
    base = url.rstrip("/")
    for path, field_name in (("/api/v1/models", "models"), ("/api/v0/models", "data")):
        try:
            data = _http_json(base + path, timeout=3.0, api_key=api_key)
        except HTTPStatusError:
            continue  # older LM Studio: try the next version of the API
        if data is None:
            return None  # nothing is listening
        if isinstance(data, dict) and isinstance(data.get(field_name), list):
            return [e for e in (_entry(m) for m in data[field_name]
                                if isinstance(m, dict)) if e]
    return None


def _profile_from_entry(e: dict, url: str) -> Profile:
    bits = [b for b in (e["params"], e["quant"], e["arch"]) if b]
    if e["max_context"]:
        bits.append(f"up to {e['max_context'] // 1024}K context")
    for flag, word in (("vision", "sees images"), ("tool_use", "tool use"),
                       ("thinks", "thinks before answering")):
        if e[flag]:
            bits.append(word)
    if e["loaded"]:
        bits.append("loaded now")
    return Profile(
        name=e["key"], source="lmstudio", key=e["key"], model=e["key"], path=e["path"],
        size_gb=round(e["size_bytes"] / 1e9, 1), url=url, note=", ".join(bits),
        params=e["params"], quant=e["quant"], arch=e["arch"], max_context=e["max_context"],
        vision=e["vision"], tool_use=e["tool_use"],
        thinks=e["thinks"] or _thinks_by_name(e["key"] + " " + e["path"])).with_style("plain")


def lmstudio_roots(home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    roots = [home / ".lmstudio" / "models", home / ".cache" / "lm-studio" / "models"]
    for settings in (home / ".lmstudio" / "settings.json",
                     home / ".cache" / "lm-studio" / "settings.json"):
        try:
            folder = json.loads(settings.read_text()).get("downloadsFolder")
        except (OSError, ValueError, AttributeError):
            continue
        if folder:
            roots.insert(0, Path(os.path.expanduser(folder)))
    seen, out = set(), []
    for r in roots:
        if r.is_dir() and r.resolve() not in seen:
            seen.add(r.resolve())
            out.append(r)
    return out


def find_lmstudio_file(*names: str, roots: list[Path] | None = None) -> Path | None:
    """The .gguf behind an LM Studio model. LM Studio's API may give a path with or without
    the folder or the .gguf ending, or only the model's key, so try the path as given, then
    look for a file whose name starts with the model's last name part."""
    roots = roots if roots is not None else lmstudio_roots()
    wanted = [n for n in names if n]
    for root in roots:
        for n in wanted:
            cand = root / n
            if cand.is_file():
                return cand
            if cand.with_name(cand.name + ".gguf").is_file():
                return cand.with_name(cand.name + ".gguf")
    for n in wanted:
        stem = re.sub(r"\.gguf$", "", n.rsplit("/", 1)[-1], flags=re.I).lower()
        if not stem:
            continue
        for root in roots:
            hits = sorted(p for p in root.rglob("*.gguf")
                          if "mmproj" not in p.name.lower()
                          and (p.stem.lower().startswith(stem) or stem in p.stem.lower()
                               or p.parent.name.lower() == stem))
            if hits:
                return hits[0]
    return None


_QUANT = re.compile(r"(?:^|[-_.])((?:IQ|Q)\d(?:_[0-9A-Z]+)*|F16|BF16|F32|MXFP4)(?:$|[-_.])", re.I)
_PARAMS = re.compile(r"(?:^|[-_.])(\d+(?:\.\d+)?[BM])(?:$|[-_.])", re.I)


def _drop_flag(args: list, flag: str) -> list:
    """args without `flag` and the value after it."""
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a == flag:
            skip = True
            continue
        out.append(a)
    return out


def table_args(table_gb: float, extra: list) -> tuple[list, str]:
    """Qwen4's 20-billion-entry n-gram table (Gemma's per-layer embeddings too) is read one
    row per token: in system RAM it costs nothing, on the card it takes the room the model
    needs (unsloth's own advice for Qwen4). Your own -ot or --ple wins."""
    if table_gb < 0.5 or any(a in extra for a in ("-ot", "--override-tensor", "--ple")):
        return [], ""
    # llama.cpp already keeps the table in system RAM (it is an input-layer tensor, like the
    # token embeddings). Saying so with -ot only switched off --fit, which gives up when
    # any tensor placement is set by hand, and the load then ran out of graphics memory.
    return ([], f"Its {table_gb:.1f} GB token table stays in system RAM (it is only looked "
            "up), so the graphics card holds the rest.")


def _missing_parts(first: Path) -> str:
    """A split model (NAME-00001-of-00003.gguf): the pieces not in its folder, with a note
    when one is still downloading. '' when it is whole or not split."""
    m = _SHARD.search(first.name)
    if not m:
        return ""
    total = int(m.group(2))
    stem = first.name[:m.start()]
    gone = []
    for i in range(1, total + 1):
        part = first.with_name(f"{stem}-{i:05d}-of-{total:05d}.gguf")
        if part.is_file():
            continue
        busy = any(part.with_name(part.name + ext).exists()
                   for ext in (".part", ".crdownload", ".download", ".tmp", ".partial"))
        gone.append(part.name + (" (still downloading)" if busy else ""))
    return ", ".join(gone)


def projector_for(model: Path) -> Path | None:
    """The vision file (mmproj) that belongs to this model, or None. Only a sure match:
    one named for the model (gemma-4-E4B-it-mmproj-BF16.gguf beside gemma-4-E4B-it-...,
    MODEL.mmproj-Q8_0.gguf beside MODEL.Q4_K_M.gguf), or the only one in a folder that
    holds only this model. A wrong projector stops the model from loading at all."""
    try:
        folder = model.parent
        projs = [p for p in folder.glob("*.gguf") if "mmproj" in p.name.lower()]
        if not projs:
            return None
        name = model.name.lower()
        named = []
        for p in projs:
            stem = p.name.lower().split("mmproj", 1)[0]
            if len(stem) >= 8 and name.startswith(stem):
                named.append((len(stem), p))
        if named:
            return max(named)[1]
        # not a projector, and either not split into parts or the first part of one
        others = [p for p in folder.glob("*.gguf")
                  if "mmproj" not in p.name.lower()
                  and (not _SHARD.search(p.name) or _SHARD.search(p.name).group(1) == "00001")]
        if len(projs) == 1 and len(others) == 1 and others[0] == model:
            return projs[0]
    except OSError:
        pass
    return None


def scan_disk(roots: list[Path], url: str = LMSTUDIO_URL) -> list[Profile]:
    """Find chat models by looking for .gguf files (vision projectors and extra shards skipped)."""
    out: dict[str, Profile] = {}
    for root in roots:
        for gguf in sorted(root.rglob("*.gguf")):
            name = gguf.name
            if "mmproj" in name.lower():
                continue
            shard = _SHARD.search(name)
            size = gguf.stat().st_size
            if shard:
                if shard.group(1) != "00001":
                    continue
                size = sum(p.stat().st_size for p in gguf.parent.glob(
                    _SHARD.sub("", name) + "-*-of-*.gguf"))
            rel = gguf.relative_to(root).as_posix()
            label = re.sub(r"\.gguf$", "", _SHARD.sub(".gguf", name), flags=re.I)
            parts = rel.split("/")
            publisher = parts[0] if len(parts) > 2 else ""
            full = f"{publisher}/{label}" if publisher else label
            if full in out:
                continue
            quant = _QUANT.search(label)
            params = _PARAMS.search(label)
            out[full] = Profile(
                name=full, source="lmstudio", path=rel, key=rel, model=rel,
                size_gb=round(size / 1e9, 1), url=url,
                quant=quant.group(1).upper() if quant else "",
                params=params.group(1).upper() if params else "",
                thinks=_thinks_by_name(rel)).with_style("plain")
    return list(out.values())


def scan_folders(roots: list[Path], port: int | None = None) -> list[Profile]:
    """Your own models: every .gguf under the folders, run by Phosphor's llama-server.
    The file's header is read for the real size, layer and expert counts."""
    from . import gguf_info, llamacpp
    url = f"http://127.0.0.1:{port or llamacpp.DEFAULT_PORT}"
    out: dict[str, Profile] = {}
    for root in roots:
        root = Path(os.path.expanduser(str(root)))
        if not root.is_dir():
            continue
        for gguf in sorted(root.rglob("*.gguf")):
            name = gguf.name
            if "mmproj" in name.lower():
                continue
            shard = _SHARD.search(name)
            if shard and shard.group(1) != "00001":
                continue
            rel = gguf.relative_to(root).as_posix()
            label = re.sub(r"\.gguf$", "", _SHARD.sub(".gguf", name), flags=re.I)
            folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
            if folder.rsplit("/", 1)[-1] == label:  # ollama/qwen3-8b/qwen3-8b.gguf
                folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
            full = f"{folder}/{label}" if folder else label
            if full in out:
                continue
            info = gguf_info.read_info(gguf)
            size = info.size_bytes if not info.error else gguf.stat().st_size
            quant = _QUANT.search(label)
            params = _PARAMS.search(label)
            params_s = params.group(1).upper() if params else ""
            if info.n_params and not params_s:
                params_s = f"{info.n_params / 1e9:.1f}B".replace(".0B", "B")
            bits = []
            if not info.error:
                bits.append(info.summary())
            else:
                bits.append(f"could not read the header: {info.error}")
            from . import compat
            not_chat = "" if info.error or compat.is_chat_model(info) else compat.what_it_is(info)
            if len(roots) > 1:
                bits.append(f"in {root}")
            out[full] = Profile(
                name=full, source="folder", kind="llamacpp", key=rel, model=label,
                path=str(gguf), url=url, size_gb=round(size / 1e9, 1), note="; ".join(bits),
                quant=(info.file_type or (quant.group(1).upper() if quant else "")),
                params=params_s, arch=info.arch, max_context=info.n_ctx_train,
                # the chat template knows best: "enable_thinking" means it can be switched
                # off from here; a <think> without it means the model always thinks
                thinks=(_thinks_by_name(rel) or "qwen3" in info.arch.lower()
                        or info.think in ("switch", "always", "effort")),
                reasoning=(info.think in ("switch", "effort") or _thinks_by_name(rel)
                           or "qwen3" in info.arch.lower()),
                think_style=info.think,
                not_chat=not_chat, header_error=info.error, license=info.license,
                new_quants=", ".join(gguf_info.NEW_GGML_TYPES.get(t, f"type {t}")
                                     for t in info.new_types),
                family_hint=info.family_hint, loops=info.loops,
                vision=not not_chat and projector_for(gguf) is not None,
                table_gb=round(info.table_bytes / 1e9, 2),
                missing_parts=_missing_parts(gguf),
                mtp_heads=info.mtp_layers,
                kv_gb_per_1k=info.kv_bytes_per_token * 1000 / 1024 ** 3,
                tokenizer_pre=info.tokenizer_pre,
            ).with_style("plain")
    return list(out.values())


def fit_of(profile: "Profile", hw, cfg: dict | None = None):
    """The memory and speed estimate for a model as Phosphor will actually load it: the
    context it will get, its token table left in system RAM, and the conversation memory
    its own header describes. The picker, /fit and the loader all use this one."""
    from . import learn
    lc = (cfg or {}).get("llamacpp", {}) or {}
    ctx = int(profile.want_context or 0)
    if not ctx and not profile.is_folder:
        ctx = 4096  # LM Studio and Strata pick their own context; theirs starts small
    if not ctx:
        cap = int(lc.get("default_context") or 32768)
        ctx = min(cap, int(profile.max_context or cap)) if cap > 0 else 32768
    size = float(profile.size_gb or 0)
    table = float(getattr(profile, "table_gb", 0) or 0)
    if table >= 0.5:
        size = max(0.1, size - table)
    d = learn.decode(profile.key or profile.name, params=profile.params, quant=profile.quant,
                     arch=profile.arch)
    return learn.estimate_fit(size, getattr(hw, "gpus", []) or [], getattr(hw, "ram_gb", 0),
                              context=ctx, params_b=d.size_b, active_b=d.active_b,
                              kv_per_1k=float(getattr(profile, "kv_gb_per_1k", 0) or 0))


def mtp_state(profile: "Profile", exe: str) -> tuple[bool, str]:
    """Whether llama-server runs this model with multi-token prediction, and why (or why
    not), in words. MTP lets a model with drafting heads guess the next few tokens and
    check them in one pass: often 25-65% faster generation, for a little memory."""
    from . import llamacpp
    if profile.mtp == "off":
        return False, "MTP is off for this model (/mtp auto or /mtp on turns it on)."
    if not profile.mtp_heads:
        if profile.mtp == "on":
            return False, ("This file has no MTP heads, so MTP can't run. Models that have "
                           "them are usually published with -MTP in the name.")
        return False, "This model has no MTP heads."
    if not llamacpp.supports_mtp(exe):
        return False, ("This model has MTP heads, but this llama.cpp build doesn't know "
                       "draft-mtp yet. /llama update fetches a newer one.")
    return True, (f"MTP on: the model drafts {profile.mtp_draft} token"
                  f"{'s' if profile.mtp_draft != 1 else ''} ahead with its own heads "
                  "(/mtp off, or /mtp 1-4 for how many).")


def mtp_args(profile: "Profile", exe: str, say=None) -> list[str]:
    """llama-server's flags for MTP, when it runs (mtp_state); said either way when the
    model has heads or you asked for it."""
    on, why = mtp_state(profile, exe)
    if say and (profile.mtp_heads or profile.mtp == "on"):
        say(why)
    if not on:
        return []
    return ["--spec-type", "draft-mtp", "--spec-draft-n-max", str(profile.mtp_draft)]


def model_folders(cfg: dict, path: Path | None = None) -> list[Path]:
    """The config's folders plus the ones added from the app (kept in models.json)."""
    from . import llamacpp
    return llamacpp.folders(cfg, load_state(path).get("folders") or [])


def add_folder(folder: str | Path, path: Path | None = None) -> bool:
    state = load_state(path)
    have = state.setdefault("folders", [])
    text = str(Path(os.path.expanduser(str(folder))))
    if text in have:
        return False
    have.append(text)
    save_state(state, path)
    return True


def remove_folder(folder: str | Path, path: Path | None = None) -> bool:
    state = load_state(path)
    text = str(Path(os.path.expanduser(str(folder))))
    have = state.get("folders") or []
    if text not in have:
        return False
    state["folders"] = [f for f in have if f != text]
    save_state(state, path)
    return True


def discover_folders(cfg: dict, path: Path | None = None) -> list[Profile]:
    from . import llamacpp
    lc = cfg.get("llamacpp", {}) or {}
    return scan_folders(model_folders(cfg, path), int(lc.get("port") or llamacpp.DEFAULT_PORT))


def discover_all(cfg: dict, path: Path | None = None) -> list[Profile]:
    """Your folder models first, then LM Studio's library. Never raises."""
    found: list[Profile] = []
    try:
        found += discover_folders(cfg, path)
    except Exception:
        pass
    try:
        from . import remote
        if remote.load():
            found += remote.profiles()
    except Exception:
        pass
    if "lmstudio" not in sources(cfg, path):
        return found
    lm = cfg.get("lmstudio", {}) or {}
    try:
        found += discover_lmstudio(lm.get("url", LMSTUDIO_URL), lm.get("api_key", ""))
    except Exception:
        pass
    return found


_THINKING_NAME = re.compile(r"thinking|reason|qwq|(?<![a-z])r1(?![0-9])|magistral|"
                            r"deepseek-r1|distill", re.I)


def _thinks_by_name(name: str) -> bool:
    """Reasoning models named as such. Their templates often open <think> for them."""
    return bool(_THINKING_NAME.search(name))


def lms_bin() -> str | None:
    found = shutil.which("lms")
    if found:
        return found
    for guess in (Path.home() / ".lmstudio" / "bin" / "lms",
                  Path.home() / ".cache" / "lm-studio" / "bin" / "lms"):
        if guess.exists():
            return str(guess)
    return None


def _run(args: list[str], timeout: float, cancel=None) -> tuple[int, str]:
    """Run a command that must never wait for keyboard input. If `cancel` (a
    threading.Event) is set while it runs, the command is stopped."""
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, text=True, start_new_session=True)
    except OSError as exc:
        return 1, str(exc)
    out: list[str] = []
    reader = threading.Thread(target=lambda: out.append(proc.stdout.read()), daemon=True)
    reader.start()
    end = time.monotonic() + timeout
    while proc.poll() is None:
        if (cancel is not None and cancel.is_set()) or time.monotonic() > end:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            proc.wait()
            reader.join(2)
            return 1, "cancelled" if (cancel is not None and cancel.is_set()) else "timed out"
        time.sleep(0.1)
    reader.join(5)
    return proc.returncode, "".join(out)


def _json_list(text: str) -> list[dict]:
    starts = [i for i in (text.find("["), text.find("{")) if i >= 0]
    if not starts:
        return []
    try:
        data = json.loads(text[min(starts):])
    except ValueError:
        return []
    if isinstance(data, dict):
        data = data.get("models") or data.get("data") or []
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def lms_list(url: str = LMSTUDIO_URL) -> list[Profile]:
    """The library as LM Studio's own CLI reports it."""
    lms = lms_bin()
    if not lms:
        return []
    rc, out = _run([lms, "ls", "--llm", "--json"], 20)
    if rc != 0:
        rc, out = _run([lms, "ls", "--json"], 20)
    if rc != 0:
        return []
    return [_profile_from_entry(e, url) for e in (_entry(d) for d in _json_list(out)) if e]


def discover_lmstudio(url: str = LMSTUDIO_URL, api_key: str = "",
                      home: Path | None = None) -> list[Profile]:
    """Every chat model LM Studio has, uncensored-looking ones first."""
    entries = rest_models(url, api_key)
    if entries:
        profiles = [_profile_from_entry(e, url) for e in entries]
    else:
        profiles = lms_list(url) or scan_disk(lmstudio_roots(home), url)
    return sorted(profiles, key=lambda p: (not p.uncensored_looking, p.name.lower()))


# ------------------------------------------------------------------ server handling
def server_ids(url: str, timeout: float = 2.0, api_key: str = "") -> list[str] | None:
    try:
        data = _http_json(url.rstrip("/") + "/v1/models", timeout=timeout, api_key=api_key)
    except HTTPStatusError:
        return None
    if not isinstance(data, dict):
        return None
    return [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]


def _norm(text: str) -> str:
    text = re.sub(r"\.gguf$", "", text.lower())
    return re.sub(r"[^a-z0-9]", "", text)


def resolve_model_id(profile: Profile, ids: list[str]) -> str:
    """Pick the id the server uses for this model. Falls back to the profile's own."""
    if not ids or profile.model in ids:
        return profile.model
    want = {_norm(profile.model), _norm(profile.key), _norm(Path(profile.path).name)}
    want.discard("")
    for sid in ids:
        n = _norm(sid)
        if n and any(n == w or n in w or w in n for w in want):
            return sid
    return profile.model


def _find_entry(profile: Profile, entries: list[dict]) -> dict | None:
    for e in entries:
        if e["key"] in (profile.key, profile.model):
            return e
    want = {_norm(profile.key), _norm(profile.model), _norm(Path(profile.path).name)}
    want.discard("")
    for e in entries:
        names = {_norm(e["key"]), _norm(Path(e["path"]).name)} - {""}
        if names & want:
            return e
    return None


def unload_all(url: str, say: Callable[[str], None], api_key: str = "",
               keep: str = "") -> int:
    """Unload every model LM Studio has in memory except `keep`. Returns how many."""
    entries = rest_models(url, api_key) or []
    n = 0
    for e in entries:
        if e["key"] == keep:
            continue
        for inst in e["loaded"]:
            try:
                _http_json(url.rstrip("/") + "/api/v1/models/unload",
                           {"instance_id": inst["id"]}, timeout=60, api_key=api_key)
            except HTTPStatusError:
                lms = lms_bin()
                if lms:
                    _run([lms, "unload", inst["id"]], 60)
            say(f"Unloaded {e['display_name']} from LM Studio to free memory.")
            n += 1
    return n


def prepare(profile: Profile, say: Callable[[str], None], unload_others: bool = True,
            wait_s: float = 40.0, load_timeout: float = 900.0, cfg: dict | None = None,
            hw=None, on_line=None, cancel=None) -> str | None:
    """Make sure the profile's server is up and its model loaded: LM Studio's server
    for its library, Phosphor's own llama-server for a folder model.

    Returns the model id to request, or None if the server could not be reached.
    """
    if profile.is_folder:
        return prepare_folder(profile, say, cfg=cfg, hw=hw, load_timeout=load_timeout,
                              on_line=on_line, cancel=cancel)
    if profile.kind == "link":  # another Phosphor's model, through its link
        from . import remote
        return remote.prepare(profile, say, cancel)
    lmstudio = profile.is_lmstudio
    key = profile.api_key
    ids = server_ids(profile.url, api_key=key)
    lms = lms_bin() if lmstudio else None
    if ids is None:
        if lms:
            say("Starting LM Studio's server...")
            _run([lms, "server", "start"], 60, cancel)
            end = time.monotonic() + wait_s
            while ids is None and time.monotonic() < end:
                if cancel is not None and cancel.is_set():
                    return None
                time.sleep(1.0)
                ids = server_ids(profile.url, api_key=key)
        if ids is None:
            if lmstudio:
                say("LM Studio's server is not running. In LM Studio open the Developer tab "
                    "and switch the server on, then pick the model again.")
            else:
                say(f"Nothing is answering at {profile.url}. Start that server first.")
            return None
    if not lmstudio:
        return resolve_model_id(profile, ids)

    entries = rest_models(profile.url, key)
    entry = _find_entry(profile, entries) if entries else None
    if entry is not None:
        if unload_others:
            unload_all(profile.url, say, key, keep=entry["key"])
        if entry["loaded"]:
            profile.context = entry["loaded"][0]["context_length"]
            return entry["loaded"][0]["id"]
        say(f"Loading {entry['display_name']} into memory (the first load can take a "
            "minute)...")
        try:
            done = _cancellable(lambda: _http_json(
                profile.url.rstrip("/") + "/api/v1/models/load",
                {"model": entry["key"], "echo_load_config": True},
                timeout=load_timeout, api_key=key), cancel)
            if cancel is not None and cancel.is_set():
                say("LM Studio may still finish loading it in the background.")
                return None
            if isinstance(done, dict):
                secs = done.get("load_time_seconds")
                conf = done.get("load_config") if isinstance(done.get("load_config"),
                                                             dict) else {}
                profile.context = int(conf.get("context_length") or 0)
                say(f"Loaded{f' in {secs:.0f} s' if isinstance(secs, (int, float)) else ''}"
                    + (f", with room for {profile.context:,} tokens of context."
                       if profile.context else "."))
                return str(done.get("instance_id") or entry["key"])
        except HTTPStatusError as exc:
            if exc.code not in (404, 405):  # 404/405: an LM Studio without this endpoint
                say(f"LM Studio could not load it ({exc}).")
                return None
    if lms and profile.key:
        rc, out = _run([lms, "ps", "--json"], 20, cancel)
        listed = _json_list(out) if rc == 0 else []
        loaded = {str(_first(d, "modelKey", "identifier", "key", default="")) for d in listed}
        if profile.key not in loaded:
            say(f"Loading {profile.name} with lms (the first load can take a minute)...")
            rc, out = _run([lms, "load", profile.key], load_timeout, cancel)
            if cancel is not None and cancel.is_set():
                return None
            if rc != 0:
                say("lms could not load it: " + (out.strip().splitlines() or ["unknown error"])[-1]
                    + ". Continuing; LM Studio may load it on the first request.")
            ids = server_ids(profile.url, api_key=key) or ids
    elif profile.model not in ids:
        say("I couldn't load this model myself. Load it in LM Studio, or turn on "
            "just-in-time model loading in its server settings.")
    return resolve_model_id(profile, ids)


def _cancellable(fn, cancel):
    """Run fn() on a side thread and return its result, or None as soon as `cancel` is
    set (a call that can't be interrupted is simply left to finish unheard)."""
    if cancel is None:
        return fn()
    box: list = []
    t = threading.Thread(target=lambda: box.append(fn()), daemon=True)
    t.start()
    while t.is_alive() and not cancel.is_set():
        t.join(0.2)
    return box[0] if box else None


def prepare_folder(profile: Profile, say: Callable[[str], None], cfg: dict | None = None,
                   hw=None, load_timeout: float = 900.0, on_line=None,
                   cancel=None) -> str | None:
    """Run the profile's .gguf with Phosphor's llama-server (or keep the one already
    running it with the same settings). Returns the model id, or None."""
    from . import llamacpp
    cfg = cfg or {}
    exe = llamacpp.server_binary(cfg)
    if not exe:
        say("llama-server is not installed. Run install.sh again (it fetches llama.cpp), "
            "or set command under [llamacpp] in config.toml.")
        return None
    if not profile.path or not os.path.exists(profile.path):
        say(f"The model file is gone: {profile.path or profile.name}. Rescan your folder.")
        return None
    from . import compat
    verdict = compat.check_file(profile.path, exe)
    if verdict is not None and verdict.blocks:
        say(f"{Path(profile.path).name} is {verdict.short}. {verdict.why}")
        return None
    if verdict is not None and verdict.kind == "newer":
        say(f"Heads up: {verdict.why} Trying anyway.")
    lc = cfg.get("llamacpp", {}) or {}
    port = int(lc.get("port") or llamacpp.DEFAULT_PORT)
    alias = profile.model or Path(profile.path).stem
    threads = int(lc.get("threads") or 0)
    if not threads and hw is not None:
        threads = max(1, int(getattr(hw, "physical_cores", 0) or 0))
    extra = lc.get("extra_args") or []
    if isinstance(extra, str):
        extra = extra.split()
    # Without a choice, llama.cpp's own default is the model's full window (131,072 for
    # many), which --fit then stretches to fill the card: a 2B model holding 5 GB of
    # context nobody uses. A chat needs far less, so the default is 32k (or the model's
    # own limit if smaller); /context or [llamacpp] default_context change it.
    ctx = int(profile.want_context or 0)
    if not ctx:
        cap = int(lc.get("default_context") or 32768)
        ctx = min(cap, int(profile.max_context or cap)) if cap > 0 else 0
    from . import learn
    size_gb = float(getattr(profile, "size_gb", 0) or 0)
    if not size_gb:
        try:
            size_gb = os.path.getsize(profile.path) / 1024 ** 3
        except OSError:
            size_gb = 0.0
    table_gb = float(getattr(profile, "table_gb", 0) or 0)
    if table_gb >= 0.5:
        size_gb = max(0.1, size_gb - table_gb)  # the table stays in RAM (below)
    # the same estimate the picker shows: the header's own attention sizes where it has
    # them, else a guess from the parameter count (from the name or header), not the file
    d = learn.decode(profile.key or profile.name, params=profile.params, quant=profile.quant,
                     arch=profile.arch)
    need_mb = int(learn.need_gb(size_gb, ctx or 32768, d.size_b, d.active_b,
                                kv_per_1k=float(getattr(profile, "kv_gb_per_1k", 0) or 0))
                  * 1024) if size_gb else 0
    cur_srv = llamacpp.current
    device = llamacpp.resolve_device(profile.device or "auto", exe,
                                     getattr(hw, "gpus", []) or [], say, need_mb=need_mb,
                                     engine_running=cur_srv is not None and cur_srv.running)
    extra = list(extra)
    more, why = table_args(table_gb, extra)
    if more:
        extra += more
        say(why)
    proj = projector_for(Path(profile.path)) if profile.is_folder else None
    if proj is not None and not {"--mmproj", "-mm"} & set(extra):
        extra += ["--mmproj", str(proj)]
        say(f"Vision: {proj.name} (it can see pictures).")
    if "," in device and "-ts" not in extra and "--tensor-split" not in extra:
        ts = llamacpp.tensor_split(device, exe, need_mb,
                                   engine_running=cur_srv is not None and cur_srv.running)
        if ts:
            extra += ["-ts", ts]
    extra += mtp_args(profile, exe, say)
    if "-np" not in extra and "--parallel" not in extra:
        extra += ["-np", "1"]  # one person is talking: one slot, not four
    cmd = llamacpp.build_command(exe, profile.path, port=port, alias=alias,
                                 device=device, context=ctx, threads=threads,
                                 cpu_moe=int(profile.cpu_moe or 0), extra=extra)
    profile.url = f"http://127.0.0.1:{port}"
    cur = llamacpp.current
    if cur is not None and cur.running and cur.cmd == cmd and cur.health():
        profile.context = cur.report.n_ctx or profile.context
        return alias
    say(f"Starting llama-server on {Path(profile.path).name}"
        + (f" ({device})" if device and device != "auto" else "")
        + "... (the first load reads the whole file; that can take a minute)")
    srv = llamacpp.start(cmd, port, say=say, timeout=load_timeout, on_line=on_line,
                         cancel=cancel)
    # Out of graphics memory: try again the safer ways. A hand-made split (-ts) switches
    # llama.cpp's --fit off, so the first retry leaves placement to --fit; the second also
    # asks for a shorter conversation (--fit never shortens one that was asked for).
    for how in ("fit", "short"):
        if srv is not None or (cancel is not None and cancel.is_set()):
            break
        failed = llamacpp.last_failed
        if failed is None or not llamacpp.out_of_memory(failed.last_error()):
            break
        if how == "fit":
            if "-ts" not in extra:
                continue
            extra = _drop_flag(extra, "-ts")
            say("Out of graphics memory with that split; trying again with llama.cpp "
                "placing it itself (--fit).")
        else:
            if not ctx or ctx <= 8192:
                break
            ctx = 8192
            say("Still out of graphics memory; trying again with an 8,192-token "
                "conversation (/context sets another for this model).")
        cmd = llamacpp.build_command(exe, profile.path, port=port, alias=alias,
                                     device=device, context=ctx, threads=threads,
                                     cpu_moe=int(profile.cpu_moe or 0), extra=extra)
        srv = llamacpp.start(cmd, port, say=say, timeout=load_timeout, on_line=on_line,
                             cancel=cancel)
    from . import loadfail
    if srv is None:
        failed = llamacpp.last_failed
        code = failed.proc.poll() if failed is not None and failed.proc is not None else (
            failed.exit_code if failed is not None else None)
        stopped = failed is not None and (failed.stopped or code in (-15, -9))
        if not (cancel is not None and cancel.is_set()) and failed is not None and not stopped:
            # remember it, so the picker can say so before you try again
            loadfail.record(profile.path, llamacpp.build_of(exe), failed.last_error(),
                            crashed=failed.crashed)
        return None
    loadfail.clear(profile.path)
    rep = srv.report
    profile.context = rep.n_ctx
    if not profile.context:
        p = llamacpp.props(srv.url)
        try:
            profile.context = int(p["default_generation_settings"]["n_ctx"])
        except (TypeError, KeyError, ValueError):
            pass
    where = []
    for dev, mb in rep.per_device():
        where.append(f"{mb / 1024:.1f} GB on {dev}")
    if rep.cpu_mb:
        where.append(f"{rep.cpu_mb / 1024:.1f} GB in system RAM")
    say(f"Loaded in {time.monotonic() - srv.started:.0f} s"
        + (": " + ", ".join(where) if where else "")
        + (f"; context {profile.context:,} tokens" if profile.context else "") + ".")
    return alias


def load_failure(profile: Profile, cfg: dict | None = None, exe: str | None = None) -> dict | None:
    """Did this folder model fail to load on the llama.cpp build installed now?"""
    if not profile.is_folder or not profile.path:
        return None
    from . import llamacpp, loadfail
    exe = exe if exe is not None else llamacpp.server_binary(cfg or {})
    return loadfail.get(profile.path, llamacpp.build_of(exe) if exe else "") if exe else None


def all_profiles(cfg: dict, discovered: list[Profile] | None = None,
                 state: dict | None = None) -> list[Profile]:
    """Every model Phosphor can run, a name used once: your folder first (Phosphor's own
    engine), then saved profiles, LM Studio, Strata and the config's own profiles.
    Engines switched off with /engines or [models] sources are left out."""
    state = state if state is not None else load_state()
    want = state.get("sources")
    if not isinstance(want, list):
        want = (cfg.get("models", {}) or {}).get("sources") or list(ENGINES)
    want = set(want) | {"phosphor"}
    found = list(discovered or [])
    groups = ([p for p in found if p.is_folder], saved_profiles(state),
              [p for p in found if not p.is_folder],
              [builtin_profile(cfg)] if strata_present(cfg) else [],  # never one you lack
              config_profiles(cfg))
    merged: list[Profile] = []
    seen: set[str] = set()
    for group in groups:
        for p in group:
            if p.name not in seen and engine_of(p) in want:
                seen.add(p.name)
                merged.append(p)
    return merged
