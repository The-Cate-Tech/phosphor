# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/bug: one text file that says what Phosphor is, what it runs on, and what went wrong.

The report is for you to pass on yourself (paste it, attach it). Phosphor sends it
nowhere. It carries no conversation: only Phosphor's own messages, the names of commands,
errors, freezes and the engine's log. Before it is saved it is scrubbed: no home folder,
user name or computer name (phosphor.privacy), no other account's folder name, no address
of another computer, and no long token or key.
"""

from __future__ import annotations

import os
import platform
import re
import time
from pathlib import Path

from . import __version__, journal, privacy

_URL_HOST = re.compile(r"(https?://)([^/\s:\"']+)")
_IPV4 = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}(?![\w:])")
_TOKEN = re.compile(r"(?<![\w/.-])[A-Za-z0-9_\-]{40,}(?![\w/.-])")
_LOCAL = ("127.", "0.0.0.0", "localhost")
_OTHER_HOME = re.compile(r"/(home|Users)/(?!\[someone\])[^/\s\"':]+")


def folder() -> Path:
    """Where reports are saved: beside your models, so it is easy to find."""
    return Path(os.path.expanduser("~/Phosphor/bug-reports"))


def scrub(text: str) -> str:
    """privacy.scrub, and then: other computers' addresses and anything key-shaped."""
    text = privacy.scrub(text)
    # your own home is ~ by now; another account's folder (a shared models folder, say)
    # would name that person
    text = _OTHER_HOME.sub(lambda m: f"/{m.group(1)}/[someone]", text)

    def host(m):
        h = m.group(2)
        return m.group(0) if h.startswith(_LOCAL) or h == "this-computer" \
            else m.group(1) + "other-computer"
    text = _URL_HOST.sub(host, text)

    def ip(m):
        if m.group(0).startswith(_LOCAL) or any(int(g) > 255 for g in m.groups()):
            return m.group(0)
        return "x.x.x.x"
    text = _IPV4.sub(ip, text)
    text = _IPV6.sub("x:x:x:x", text)
    return _TOKEN.sub(lambda m: "[removed: looks like a key]" if looks_like_key(m.group(0))
                      else m.group(0), text)


def looks_like_key(word: str) -> bool:
    """A long run of letters and digits that keeps switching between capitals, small
    letters and digits (a token, a hash) rather than reading like a name. A model's file
    name ("DeepSeek-R1-Distill-Qwen-32B-abliterated-Q4_K_M") stays."""
    chars = [c for c in word if c.isalnum()]
    if len(chars) < 32:
        return False
    kind = ["d" if c.isdigit() else "u" if c.isupper() else "l" for c in chars]
    switches = sum(1 for a, b in zip(kind, kind[1:]) if a != b)
    return switches / (len(kind) - 1) > 0.44


def _how_installed() -> str:
    if os.environ.get("PHOSPHOR_APPIMAGE"):
        return "the AppImage"
    here = Path(__file__).resolve()
    if ".local/share/phosphor" in str(here) or "site-packages" in str(here):
        return "installed by install.sh"
    return "run from the source folder"


def _section(title: str, body: str) -> str:
    return f"== {title} ==\n{body.rstrip() or '(nothing)'}\n"


def _safe(fn) -> str:
    """One section failing must never stop the report."""
    try:
        return fn()
    except Exception as exc:  # the report is for when things are broken
        return f"(could not be gathered: {type(exc).__name__}: {exc})"


def _phosphor() -> str:
    from PySide6 import __version__ as pyside
    from PySide6.QtCore import qVersion
    lines = [f"version    {__version__} ({_how_installed()})",
             f"python     {platform.python_version()}, PySide6 {pyside}, Qt {qVersion()}",
             f"kernel     {platform.release()}",
             f"session    {os.environ.get('XDG_SESSION_TYPE', '?')} / "
             f"{os.environ.get('XDG_CURRENT_DESKTOP', '?')}"
             f" (Qt platform: {os.environ.get('QT_QPA_PLATFORM', 'default')})"]
    return "\n".join(lines)


def _computer(hw) -> str:
    lines = [f"system     {hw.distro or '?'}",
             f"cpu        {hw.cpu_model} ({hw.physical_cores} cores, {hw.threads} threads)",
             f"ram        {hw.ram_gb:.0f} GB"]
    for g in hw.gpus:
        lines.append(f"gpu {g.index}      {g.name}, {g.vram_mb} MB"
                     + (f", driver {g.driver}" if g.driver else "") + f" ({g.vendor})")
    if not hw.gpus:
        lines.append("gpu        none found")
    return "\n".join(lines)


def _engine(win) -> str:
    from . import llamabuilds, llamacpp, models
    prof = win.engine.profile
    cur = next((b for b in llamabuilds.installed() if b.current), None)
    srv = llamacpp.current
    lines = [f"engine     {win.engine_name()}",
             f"llama.cpp  {cur.label if cur else 'none installed by Phosphor'}"
             f" (pinned {llamabuilds.pinned() or '?'})",
             f"engines on {', '.join(models.sources(win.cfg))}"]
    if prof is None:
        lines.append("model      " + ("none yet" if win.no_model else "Strata (the default)"))
    else:
        lines.append(f"model      {prof.name} [{prof.source}/{prof.kind}]"
                     + (f" {prof.size_gb:.1f} GB" if prof.size_gb else "")
                     + (f" arch {prof.arch}" if prof.arch else "")
                     + (f" {prof.quant}" if prof.quant else "")
                     + (f" context {prof.context}" if prof.context else "")
                     + f" device {prof.device}")
        if prof.path:
            lines.append(f"file       {prof.path}")
    lines.append(f"server     {'answering' if win.server_online() else 'not answering'}"
                 + (f"; Phosphor's llama-server {'running' if srv.running else 'stopped'}"
                    if srv is not None else ""))
    unloaded = getattr(win, "_unloaded", None)
    lines.append("state      "
                 + ", ".join(filter(None, [
                     f"unloaded by you ({unloaded.name})" if unloaded is not None else "",
                     "a model is loading" if win._load_cancel is not None else "",
                     "an engine job is running" if getattr(win, "_llama_job", None) else "",
                     f"CH1 runs {'a shell' if win._ch1_shell else 'Strata' if win._ch1_strata else 'something'}"
                     if win.term.running else "",
                     f"showing {win.term.channel}"])))
    return "\n".join(lines)


def _settings(win) -> str:
    cfg = win.cfg
    tts, stt = cfg["tts"], cfg["stt"]
    voice = tts.get("backend", "?")
    if voice == "kokoro":
        voice += f" ({tts.get('kokoro_voice', '?')})"
    elif voice == "piper":
        voice += f" ({tts.get('piper_voice', '?')})"
    return "\n".join([
        f"voice      {voice}",
        f"whisper    {stt.get('model', '?')} on {stt.get('device', '?')}"
        f" (loaded: {'yes' if win.engine.stt is not None else 'no'})",
        f"tools      {'on' if cfg.get('tools', {}).get('enabled', True) else 'off'}",
        f"look       {cfg['ui'].get('theme') or 'default'}",
        f"link       {'on' if getattr(win, 'link_server', None) else 'off'}"])


def _freezes(watch) -> str:
    out = []
    if watch is None:
        out.append("(the freeze recorder isn't running in this Phosphor)")
    elif watch.records:
        out.append(f"this session: {len(watch.records)}")
        out += [journal.describe_stall(r) for r in list(watch.records)[-8:]]
    else:
        out.append("this session: none of a second or more")
    earlier = journal.tail_file(journal.STALL_PATH, 9000)
    if earlier:
        out.append("\nstalls.log (this and earlier sessions, newest last):\n" + earlier)
    return "\n".join(out)


def _journal() -> str:
    lines = []
    for t, kind, text in journal.recent(160):
        if kind == "crash":
            continue  # shown in full under ERRORS
        first, *rest = text.splitlines() or [""]
        lines.append(f"{time.strftime('%H:%M:%S', time.localtime(t))} {kind:<5} {first}")
        lines += ["               " + r for r in rest[:6]]
    return "\n".join(lines)


def _engine_log() -> str:
    from . import llamacpp
    srv = llamacpp.current or llamacpp.last_failed
    if srv is None:
        return "(Phosphor's llama-server hasn't run in this session)"
    return "\n".join(srv.lines[-60:])


def _secrets(win) -> list[str]:
    """Every key or token Phosphor holds, so each can be taken out by name."""
    found = [win.cfg.get("lmstudio", {}).get("api_key", "")]
    try:
        found += [p.api_key for p in win.known_profiles()]
    except Exception:
        pass
    from . import link
    found.append(str(link.load_state().get("token") or ""))  # read only: never makes one
    return sorted({s for s in found if s and len(s) >= 6}, key=len, reverse=True)


def build(win, described: str = "") -> str:
    """The whole report, scrubbed."""
    watch = getattr(win, "stall_watch", None)
    crashes = journal.tail_file(journal.CRASH_PATH, 9000)
    parts = [
        "PHOSPHOR BUG REPORT",
        f"made {journal.stamp()} by /bug. Phosphor sent it nowhere: pass it on yourself.",
        "It has no conversation in it. Home folder, user name, computer name, other "
        "computers' addresses and key-shaped text were removed.",
        "",
        _section("WHAT HAPPENED", described.strip() or
                 "(not described. Add a line here: what you did, what you expected, what "
                 "happened instead.)"),
        _section("PHOSPHOR", _safe(_phosphor)),
        _section("COMPUTER", _safe(lambda: _computer(win.hw))),
        _section("ENGINE AND MODEL", _safe(lambda: _engine(win))),
        _section("SETTINGS", _safe(lambda: _settings(win))),
        _section("FREEZES (the window stopped responding)", _safe(lambda: _freezes(watch))),
        _section("ERRORS NOTHING CAUGHT (crashes.log, newest last)", crashes),
        _section("WHAT PHOSPHOR SAID (its messages and command names; no conversation)",
                 _safe(_journal)),
        _section("ENGINE LOG (llama-server, last lines)", _safe(_engine_log)),
    ]
    head = "\n".join(parts[:5])  # the title, and what you said happened: yours to give
    text = head + "\n" + journal.strike_out("\n".join(parts[5:]))
    for secret in _safe_list(lambda: _secrets(win)):
        text = text.replace(secret, "[removed: a key]")
    return scrub(text)


def _safe_list(fn) -> list:
    try:
        return list(fn())
    except Exception:
        return []


def save(text: str, where: Path | None = None) -> Path:
    where = where or folder()
    where.mkdir(parents=True, exist_ok=True)
    path = where / f"phosphor-bug-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    n = 1
    while path.exists():
        n += 1
        path = where / f"phosphor-bug-{time.strftime('%Y%m%d-%H%M%S')}-{n}.txt"
    path.write_text(text, encoding="utf-8")
    return path
