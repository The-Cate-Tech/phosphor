"""Model profiles: Strata, anything else that speaks the OpenAI API, and LM Studio's library.

A profile is a server address, a model name and the personality and sampling to use
with it. Profiles come from four places:

  builtin   the [strata] section of config.toml (the default)
  config    [[profiles]] tables you write in config.toml
  saved     profiles saved from the picker (~/.local/share/phosphor/models.json)
  lmstudio  models found in LM Studio's library (through its `lms` command when it is
            installed, otherwise by scanning the .gguf files on disk)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .config import DATA_DIR, SYSTEM_PROMPT

STATE_PATH = DATA_DIR / "models.json"
LMSTUDIO_URL = "http://127.0.0.1:1234"

CREATIVE_PROMPT = (
    "You are a creative voice partner speaking out loud through a text-to-speech voice. "
    "Write vivid, characterful speech that sounds natural when read aloud: no markdown, "
    "lists, emoji or stage directions. Match the tone the user asks for. Strong language, "
    "insults and dark or crude humour are fine when the user asks for them or the scene "
    "needs them; use the words plainly instead of softening them or adding warnings. "
    "Stay in character. Keep replies short unless asked for more."
)

# sampling and personality starting points for a model you have not tuned yet
STYLES: dict[str, dict] = {
    "assistant": {"system_prompt": SYSTEM_PROMPT, "temperature": 0.7, "top_p": None,
                  "max_tokens": 700},
    "creative": {"system_prompt": CREATIVE_PROMPT, "temperature": 1.0, "top_p": 0.95,
                 "max_tokens": 600},
}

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
    kind: str = "openai"  # strata | openai  (strata also gets reasoning_effort)
    source: str = "config"  # builtin | config | saved | lmstudio
    system_prompt: str = ""  # empty = the default voice prompt from [strata]
    temperature: float = 0.7
    top_p: float | None = None
    max_tokens: int = 700
    tools: bool = False  # web search; small chat models often handle it badly
    reasoning: bool = False  # send reasoning_effort / enable_thinking (Strata, Qwen3)
    extra: dict = field(default_factory=dict)  # any other request fields, e.g. min_p
    key: str = ""  # LM Studio model key, for `lms load`
    path: str = ""
    size_gb: float = 0.0
    note: str = ""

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
        return p

    def with_style(self, style: str) -> "Profile":
        s = STYLES[style]
        self.system_prompt = s["system_prompt"] if style != "assistant" else ""
        self.temperature, self.top_p, self.max_tokens = (
            s["temperature"], s["top_p"], s["max_tokens"])
        return self


def builtin_profile(cfg: dict) -> Profile:
    s = cfg["strata"]
    return Profile(
        name="Strata", url=s["url"], model=s.get("model", ""), kind="strata",
        source="builtin", temperature=float(s["temperature"]), max_tokens=int(s["max_tokens"]),
        tools=bool(cfg.get("tools", {}).get("enabled", True)), reasoning=True,
        note="the default; LAUNCH STRATA starts this one")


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
    kept.append({**profile.to_dict(), "source": "saved"})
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
        state["active_profile"] = profile.to_dict()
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
            return p
    raw = state.get("active_profile")
    if isinstance(raw, dict) and raw.get("name") == want:
        try:
            return Profile.from_dict(raw)
        except (TypeError, ValueError):
            return None
    return None


# ------------------------------------------------------------------ LM Studio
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


def scan_disk(roots: list[Path]) -> list[Profile]:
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
            out[full] = Profile(
                name=full, source="lmstudio", path=rel, key=rel, model=rel,
                size_gb=round(size / 1e9, 1), url=LMSTUDIO_URL)
    return list(out.values())


def lms_bin() -> str | None:
    found = shutil.which("lms")
    if found:
        return found
    guess = Path.home() / ".lmstudio" / "bin" / "lms"
    return str(guess) if guess.exists() else None


def _run(args: list[str], timeout: float) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _json_list(text: str) -> list[dict]:
    start = min([i for i in (text.find("["), text.find("{")) if i >= 0], default=-1)
    if start < 0:
        return []
    try:
        data = json.loads(text[start:])
    except ValueError:
        return []
    if isinstance(data, dict):
        data = data.get("models") or data.get("data") or []
    return [d for d in data if isinstance(d, dict)]


def lms_list() -> list[Profile]:
    """The library as LM Studio's own CLI reports it: gives the exact model keys."""
    lms = lms_bin()
    if not lms:
        return []
    rc, out = _run([lms, "ls", "--json"], 20)
    if rc != 0:
        return []
    found = []
    for item in _json_list(out):
        if str(item.get("type", "llm")).lower() not in ("llm", ""):
            continue
        key = item.get("modelKey") or item.get("identifier") or item.get("path") or ""
        if not key:
            continue
        name = item.get("displayName") or key
        size = float(item.get("sizeBytes") or 0) / 1e9
        bits = [b for b in (item.get("paramsString"), item.get("architecture")) if b]
        if item.get("trainedForToolUse"):
            bits.append("tool use")
        found.append(Profile(
            name=str(key), source="lmstudio", key=str(key), model=str(key),
            path=str(item.get("path") or ""), size_gb=round(size, 1), url=LMSTUDIO_URL,
            note=", ".join(bits) or str(name)))
    return found


def discover_lmstudio(home: Path | None = None) -> list[Profile]:
    """Every chat model LM Studio has, uncensored-looking ones first."""
    profiles = lms_list() or scan_disk(lmstudio_roots(home))
    return sorted(profiles, key=lambda p: (not p.uncensored_looking, p.name.lower()))


# ------------------------------------------------------------------ server handling
def server_ids(url: str, timeout: float = 2.0) -> list[str] | None:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/v1/models", timeout=timeout) as r:
            data = json.load(r)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return [m.get("id", "") for m in data.get("data", [])]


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


def prepare(profile: Profile, say: Callable[[str], None],
            wait_s: float = 40.0, load_timeout: float = 600.0) -> str | None:
    """Make sure the profile's server is up and, for LM Studio, the model is loaded.

    Returns the model id to request, or None if the server could not be reached.
    """
    is_lmstudio = profile.source == "lmstudio" or profile.url.rstrip("/") == LMSTUDIO_URL
    ids = server_ids(profile.url)
    lms = lms_bin() if is_lmstudio else None
    if ids is None:
        if lms:
            say("Starting LM Studio's server...")
            _run([lms, "server", "start"], 60)
            end = time.monotonic() + wait_s
            while ids is None and time.monotonic() < end:
                time.sleep(1.0)
                ids = server_ids(profile.url)
        if ids is None:
            if is_lmstudio:
                say("LM Studio's server is not running. In LM Studio open the Developer tab "
                    "and start the server (or install its lms command), then pick again.")
            else:
                say(f"Nothing is answering at {profile.url}. Start that server first.")
            return None
    if lms and profile.key:
        rc, out = _run([lms, "ps", "--json"], 20)
        loaded = {str(d.get("modelKey", "")) for d in _json_list(out)} | \
                 {str(d.get("identifier", "")) for d in _json_list(out)}
        if rc != 0 or profile.key not in loaded:
            say(f"Loading {profile.name} in LM Studio (the first load can take a minute)...")
            rc, out = _run([lms, "load", profile.key, "--yes"], load_timeout)
            if rc != 0:
                say("lms could not load it: " + (out.strip().splitlines() or ["unknown error"])[-1]
                    + ". Continuing; LM Studio may load it on the first request.")
            ids = server_ids(profile.url) or ids
    elif is_lmstudio and not lms and ids is not None and profile.model not in ids:
        say("The lms command was not found, so I can't load models for you. Load this model "
            "in LM Studio, or turn on 'Just-in-time model loading' in its server settings.")
    return resolve_model_id(profile, ids)


def all_profiles(cfg: dict, discovered: list[Profile] | None = None,
                 state: dict | None = None) -> list[Profile]:
    """Builtin, then config, then saved, then discovered; a name is only used once."""
    state = state if state is not None else load_state()
    merged: list[Profile] = []
    seen: set[str] = set()
    for group in ([builtin_profile(cfg)], config_profiles(cfg), saved_profiles(state),
                  discovered or []):
        for p in group:
            if p.name not in seen:
                seen.add(p.name)
                merged.append(p)
    return merged
