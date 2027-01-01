# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Slash commands typed at the CRT's CH2 prompt (or in the side input box).

They are deliberately shell-like: a name, maybe an argument, Tab to complete,
output printed on the screen. Getting comfortable here is a small first step
toward a real terminal.
"""

from __future__ import annotations

import difflib
import re
import textwrap
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import howinstalled
from .. import oscompat
from .. import __version__, brand, compare, doctor, firstrun, getmodel, hardware, importer, \
    journal, learn, llamacpp, models, testlog
from .. import catalog, compat, llamabuilds, voices
from .. import bench as benchmark
from ..config import DATA_DIR
from ..reader import ReadError, read_document
from ..trace import format_trace, last_pieces
from . import theme

HELP = """## PHOSPHOR COMMANDS
  /help              this list
  /start             the guided first run: seven small steps
  /setup             fetch what's missing: the engine (llama.cpp) and the voice
  /voice [name]      the voice and its licence: kokoro, piper, espeak; test, list
  /tour              what all of this is, in two minutes
  /model [n|name]    list your models, or switch to one
  /unload, /reload   take the model out of memory (the ⏏ UNLOAD button), and back
  /pick [task]       models that suit this computer for chat, write, code, study, story
  /get [name]        download a starter or a /pick model into your folder
  /import [move]     bring models over from LM Studio or Alpaca
  /folder [add|open] your models folders, or add one
  /bug [what happened]  save a bug report to pass on (no conversation in it; sent nowhere)
  /welcome           where your models are, and the app menu (the first-start screen)
  /menu [add|remove] Phosphor in your app menu and the phosphor command (AppImage)
  /engines [names]   which engines MODEL shows: phosphor, lmstudio...
  /llama [update]    Phosphor's llama.cpp: which build, update, go back, archive, settings
  /llama install k   switch the kind of build: rocm, vulkan, cuda, cpu (keeps the release)
  /task [name|off]   chat, write, code, study or story (the buttons under the input)
  /persona [name]    plain, assistant, creative, teacher or coach
  /temp [0-2]        how adventurous the answers are
  /think [level]     none, low, medium or high (Strata)
  /tools [name mode] what the model may use: auto, on or off, each or all
  /apps [link|unlink name]  the other Phosphor apps the model may use (Doctor, Share...)
  /send [file]       hand the last picture (or a file) to Phosphor Share; you send it there
  /image [prompt]    draw a picture (your picture model, else your image server); alone: open the last one
  /search [engine]   where web searches go: duckduckgo, or searxng (your own, on this computer)
  /search fallback on|off   when a search fails, ask Phosphor Search (off until you say on)
  /web [on|off]      tools on or off for this model (same as the TOOLS menu's top)
  /net [watch|stop]  what Phosphor and the programs it started are connected to;
                     watch notes every new connection (read here, nothing sent)
  /update [now]      is a newer Phosphor out? (asks GitHub, or the Phosphor repository for the RPM, only then)
  /manual [topic]    CH7: what Phosphor is and how every part works; a topic jumps there
  /read FILE         give the model a text, PDF or Word file
  /fit               which of your models fit in graphics memory
  /manifest          write SHA256SUMS for your models folder (sha256sum -c reads it)
  /verify [online]   check every model against SHA256SUMS (online: and Hugging Face)
  /bench [full|list] measure speed; full adds reading speed and hardware
  /bench all [full]  every model in your folders, one after another, saved as CSV + JSON
  /doctor            why it runs as fast as it does, and what would help
  /compare 1 2       the same question to two models, side by side
  /card [pick]       your last benchmark as a picture (pick: choose the folder)
  /gpu [n|all|cpu]   your graphics cards, or run the folder model on one
  /gpu off|on n      switch a card off for Phosphor (its engine, Strata, Whisper)
  /gpu rocm          is AMD's ROCm ready here? (runtime, access, kernels for each card)
  /mtp [on|off|1-4]  multi-token prediction: faster answers from models with MTP heads
  /font [screen|ui] name   the screen's or the interface's font; /font size 14
  /context [n]       context size for a folder model (0 = its default)
  /moe [n|all|0]     keep the first n layers' experts in system RAM
  /experts [on|off]  CH4, where the model's bytes live
  /vram              CH5: every MB of graphics memory, and who holds it
  /pictures          CH6: draw pictures and videos with a picture model
  /whisper [name]    which speech-to-text model listens (the ones you have, offline)
  /testlog [ok|fail] record that this version works on this machine
  /decode [name]     explain a model name: 8B, A3B, Q4_K_M...
  /explain [term]    the glossary: token, context, quantization...
  /system            the hidden instructions the model gets
  /stats             this session in numbers
  /save              save the conversation as a Markdown file
  /copy [what]       the last answer; all, screen, raw, log, stats or bench
  /link [on|pair]    Phosphor Link: your phone or another computer, over Tailscale
  /chats [N]         the phone app's chats (kept on this computer); a number shows one
  /character [name]  role-play, co-writing, screenplays: the library, or use one (off)
  /story save|load|remember   save the story as one file, continue one, update its memory
  /cast [name|off]   CH8: pick a character to talk to (a dog, an owl, a sea captain...)
  /remote [add CODE] use another Phosphor's models (a bigger computer's) through its link
  /about             who made Phosphor, and where to find them
  /theme [name]      how Phosphor looks: crt, modern, glass or synthwave (LOOK button)
  /raw [n]           what was really sent and streamed in the last exchange
  /tokens            the last reply split into the tokens it streamed as
  /forget            clear the model's memory of this chat
  /clear             clear this screen (Ctrl+L)
Alt+1..8 or the bezel buttons switch CH1 ENGINE, CH2 CHAT, CH3 STATS,
CH4 EXPERTS, CH5 VRAM, CH6 PICTURES, CH7 MANUAL and CH8 CAST. Tab completes. Up and Down recall.
Ctrl+C stops an answer. Drag to select, Ctrl+Shift+C copies, right-click for more. The
mouse wheel scrolls (spin it to go faster, Shift for pages), so do the bar on the right
and Shift+PgUp/PgDn; Shift+Home and Shift+End go to the oldest and newest lines."""

TOUR = """## WELCOME TO PHOSPHOR
Everything here runs on this computer. What you type or say, and
everything the model answers, stays on it. The one exception is a
web lookup, and only while TOOLS isn't OFF.

Three parts work together:
  ears    Whisper turns your speech into text       /explain whisper
  brain   a language model writes the answer        /explain token
  voice   Kokoro reads the answer out loud          /explain tts

To start: /start walks you through it. In short: a model is one .gguf
file in ~/Phosphor/models. /get fetches a small free one, /import
brings over the ones LM Studio or Alpaca already have, and any .gguf
you download can go there too. Phosphor runs it itself; nothing else
is needed. Then type a question here and press Enter, or hold F9 and
talk.

CH3 (Alt+3) shows your machine and the numbers: speed, memory, the
PCIe link. CH4 (Alt+4) shows where a model's experts live: graphics
memory, system RAM or the disk, and what each costs per token.

Things to try:
  $ /fit                   which of your models fit, and how fast
  $ /persona coach         learn bash with a patient terminal coach
  $ /read ~/notes.txt      ask about your own files, privately
  $ /explain quantization  what Q4_K_M in a model's name means
  $ /bench full            measure your model's speed, properly
  $ /doctor                why it is this fast, and what would help
  $ /compare 1 2           two models, one question, side by side
  $ /gpu                   your graphics cards and their PCIe links
/help lists every command. Tab completes them."""

# commands whose words after the name go in the journal (/bug): the ones about Phosphor
# itself. /draw, /compare, /persona and the rest carry your own words, so only their
# names are kept.
JOURNAL_ARGS = {"/search", "/llama", "/engines", "/unload", "/reload", "/menu", "/voice", "/setup",
                "/theme", "/vram", "/bench", "/link", "/get", "/import", "/doctor"}

COMMANDS = ["/help", "/manual", "/apps", "/cast", "/send", "/update", "/net", "/commands", "/chats", "/character", "/story", "/search", "/tour", "/model", "/models", "/persona", "/temp", "/think", "/web",
            "/read", "/fit", "/bench", "/decode", "/explain", "/system", "/stats", "/save",
            "/forget", "/clear", "/copy", "/raw", "/tokens", "/gpu", "/mtp", "/font", "/context", "/moe",
            "/folder", "/get", "/experts", "/testlog", "/start", "/import", "/engines", "/llama",
            "/doctor", "/compare", "/card", "/about", "/theme", "/look", "/tools", "/image", "/task", "/pick",
            "/manifest", "/verify", "/link", "/remote",
            "/setup", "/voice", "/vram", "/pictures", "/whisper", "/licence", "/license", "/unload", "/reload",
            "/welcome", "/menu", "/bug"]

TEMPS = [(0.3, "steady and predictable: good for facts and code"),
         (0.8, "the usual balance"),
         (1.2, "loose and creative: good for stories, may wander"),
         (9.9, "very random: expect nonsense")]


def llamacpp_home(path) -> str:
    home = str(Path.home())
    return str(path).replace(home, "~", 1) if str(path).startswith(home) else str(path)


def wrap(text: str, width: int, indent: str = "") -> str:
    return "\n".join(textwrap.fill(par, width=max(20, width), initial_indent=indent,
                                   subsequent_indent=indent) if par.strip() else ""
                     for par in text.split("\n"))


class Commands:
    """Runs /commands for the main window."""

    def __init__(self, win) -> None:
        self.win = win

    # ------------------------------------------------------------ plumbing
    @property
    def width(self) -> int:
        return max(40, self.win.term.cols - 2)

    def out(self, text: str, style: str = "help") -> None:
        if style == "error":
            journal.add("error", text)
        self.win.term.chat_print(text, style)

    def say(self, text: str) -> None:
        self.out(wrap(text, self.width))

    def handle(self, line: str) -> bool:
        """Run `line` if it is a command. Returns False for anything else."""
        line = line.strip()
        if not line.startswith("/") or line.startswith("//"):
            return False
        name, _, arg = line.partition(" ")
        name, arg = name.lower(), arg.strip()
        if self.win.cfg["ui"].get("crt_follow", True):
            self.win.term.show_channel("chat")
        self.out(f"> {line}", "command")
        # the journal (for /bug) keeps the command's name; what follows it only for the
        # commands about Phosphor itself, never for ones that carry your words
        journal.add("cmd", name + (" " + arg if arg and name in JOURNAL_ARGS else ""))
        if arg and name not in JOURNAL_ARGS and name != "/bug":
            journal.keep_out(arg)  # struck out of a report wherever a message repeats it
        handler = getattr(self, "cmd_" + name[1:].replace("-", "_"), None)
        if handler is None:
            close = difflib.get_close_matches(name, COMMANDS, n=1)
            self.out(f"unknown command {name}"
                     + (f". Did you mean {close[0]}?" if close else ". Try /help."), "error")
            return True
        try:
            handler(arg)
        except Exception as exc:  # a command must never take the window down
            import traceback
            text = traceback.format_exc().rstrip()
            journal.add("crash", f"{name} failed: {text}")
            journal.append_file(journal.CRASH_PATH, f"--- {journal.stamp()}  {name}\n{text}\n")
            self.out(f"{name} failed: {type(exc).__name__}: {exc}   (/bug saves a report)",
                     "error")
        return True

    def complete(self, buffer: str) -> tuple[str, list[str]]:
        """Tab: the completed line, plus the choices when there is more than one."""
        if not buffer.startswith("/"):
            return buffer, []
        if " " not in buffer:
            options = [c for c in COMMANDS if c.startswith(buffer.lower())]
            return self._finish(buffer, "", options, suffix=" ")
        name, _, arg = buffer.partition(" ")
        choices = {
            "/explain": learn.terms(),
            "/persona": list(models.STYLES),
            "/character": ["off", "list"] + [c.name for c in _story_library()],
            "/story": ["save", "screenplay", "load", "remember"],
            "/apps": ["find"] + [f"{verb} {a.short.lower()}" for verb in ("link", "unlink")
                                 for a in self.win.app_links.apps],
            "/cast": ["off", "list"] + _cast_names(),
            "/task": list(models.TASKS) + ["off"],
            "/pick": list(models.TASKS),
            "/verify": ["online"],
            "/link": ["on", "off", "pair", "status", "new-token"],
            "/voice": (["kokoro", "piper", "espeak", "off", "test", "list", "small", "full"]
                       + [f"kokoro {v}" for v in voices.KOKORO_VOICES]),
            "/remote": ["add", "remove", "list"],
            "/think": ["none", "low", "medium", "high"],
            "/search": ["duckduckgo", "searxng", "fallback on", "fallback off"],
            "/web": ["on", "off"],
            "/tools": (["auto", "off", "on", "find"]
                       + [f"{a} {m}" for a in ("web", "wiki", "vatican", "page", "image")
                          for m in ("auto", "on", "off")]),
            "/bench": ["full", "list", "all", "all full"],
            "/copy": ["all", "screen", "raw", "log", "stats", "bench"],
            "/theme": list(theme.ORDER),
            "/card": ["pick"],
            "/look": list(theme.ORDER),
            "/gpu": ["all", "cpu", "auto", "off", "on", "rocm"] + [str(g.index) for g in self.win.hw.gpus],
            "/moe": ["0", "all"],
            "/mtp": ["on", "off", "auto", "1", "2", "3", "4"],
            "/font": ["screen", "ui", "size", "reset"],
            "/folder": ["add", "remove", "open", "scan"],
            "/menu": ["add", "remove"],
            "/bug": ["open"],
            "/get": [s.key for s in getmodel.STARTERS] + [e.key for e in catalog.ENTRIES],
            "/experts": ["on", "off"],
            "/testlog": ["ok", "fail", "list"],
            "/start": ["reset", "off"],
            "/import": ["move", "link", "copy", "undo"],
            "/engines": ["all", "phosphor", "lmstudio", "strata", "other", "reset"],
            "/llama": (["update", "use pinned", "archive", "check on", "check off", "check now",
                        "settings"]
                       + [f"use {t}" for t in sorted({b.tag for b in llamabuilds.installed()}
                                                      | {k.tag for k in llamabuilds.archived()}
                                                      | {k.tag for k in
                                                         llamabuilds.kept_builds()})]),
            "/compare": [str(i) for i in range(1, len(self.win.known_profiles()) + 1)],
            "/model": [p.name for p in self.win.known_profiles()],
            "/models": [p.name for p in self.win.known_profiles()],
            "/fit": [p.name for p in self.win.known_profiles()],
        }.get(name.lower())
        if name.lower() == "/read":
            return self._complete_path(name, arg)
        if name.lower() == "/folder" and arg.lower().startswith(("add ", "remove ")):
            verb, _, rest = arg.partition(" ")
            return self._complete_path(f"{name} {verb}", rest)
        if not choices:
            return buffer, []
        options = [c for c in choices if c.lower().startswith(arg.lower())]
        return self._finish(arg, name + " ", options)

    @staticmethod
    def _finish(typed: str, prefix: str, options: list[str], suffix: str = "") -> tuple:
        if not options:
            return prefix + typed, []
        if len(options) == 1:
            return prefix + options[0] + suffix, []
        common = options[0]
        for o in options[1:]:
            while not o.lower().startswith(common.lower()):
                common = common[:-1]
        return prefix + (common if len(common) > len(typed) else typed), options

    def _complete_path(self, name: str, arg: str) -> tuple[str, list[str]]:
        raw = arg or "~/"
        p = Path(raw).expanduser()
        folder, stem = (p, "") if raw.endswith("/") else (p.parent, p.name)
        try:
            entries = sorted(e for e in folder.iterdir() if not e.name.startswith(".")
                             or stem.startswith("."))
        except OSError:
            return f"{name} {arg}", []
        hits = [e for e in entries if e.name.startswith(stem)]
        shown_dir = raw[: len(raw) - len(stem)] if stem else raw
        names = [e.name + ("/" if e.is_dir() else "") for e in hits]
        line, options = self._finish(stem, f"{name} {shown_dir}", names)
        return line, options

    # ------------------------------------------------------------ commands
    def cmd_theme(self, arg: str) -> None:
        want = arg.strip().lower()
        if not want:
            lines = []
            for name in theme.ORDER:
                mark = "*" if name == theme.CURRENT else " "
                lines.append(f"  {mark} {name:<10} {theme.THEMES[name]['about']}")
            self.out("## LOOKS   * in use\n" + "\n".join(lines)
                     + "\nPick one with /theme modern, or press LOOK to step through them. "
                     "Your choice is remembered; [ui] theme in the config sets the first one.",
                     "help")
            return
        match = [n for n in theme.ORDER if n.startswith(want)]
        if len(match) != 1:
            self.say(f"No look called '{want}'. There are: {', '.join(theme.ORDER)}.")
            return
        name = self.win.set_look(match[0], say=False)
        note = ""
        if theme.TRANSLUCENT and not self.win._see_through:
            note = (" The see-through part starts the next time Phosphor opens (the window "
                    "has to be made see-through before it first shows).")
        self.say(f"Look: {theme.label(name)}, {theme.THEMES[name]['about']}.{note}")

    cmd_look = cmd_theme

    def cmd_about(self, arg: str) -> None:
        links = brand.links()
        self.out(f"## ABOUT\n{brand.name()}\nA retro voice front-end for local AI. It runs "
                 "entirely on this computer: nothing is sent anywhere unless you turn on web "
                 "lookups."
                 + ("\n" + "\n".join(f"  {x}" for x in links) if links else
                    "\nAdd your links under [about] in the config to show them here."), "help")

    def cmd_help(self, arg: str) -> None:
        self.out(HELP)

    cmd_commands = cmd_help  # the README says "/commands": typing it should work

    def cmd_tour(self, arg: str) -> None:
        self.out(TOUR)

    def cmd_clear(self, arg: str) -> None:
        self.win.term.clear_chat_screen()

    def cmd_forget(self, arg: str) -> None:
        self.win.engine.clear_history()
        self.out("The model's memory of this chat is cleared. It starts fresh.")

    def cmd_explain(self, arg: str) -> None:
        if not arg:
            names = learn.terms()
            col = max(len(n) for n in names) + 2
            per = max(1, self.width // col)
            rows = [" ".join(f"{n:<{col - 1}}" for n in names[i:i + per])
                    for i in range(0, len(names), per)]
            self.out("## GLOSSARY: /explain TERM\n" + "\n".join("  " + r for r in rows))
            return
        hit = learn.lookup(arg)
        if hit is None:
            close = difflib.get_close_matches(arg.lower(), learn.terms(), n=3, cutoff=0.5)
            self.out(f"'{arg}' is not in the glossary"
                     + (f". Close: {', '.join(close)}" if close else "")
                     + ". You can also just ask the model.", "note")
            return
        title, body = hit
        self.out(f"## {title.upper()}\n" + wrap(body, self.width))

    def cmd_decode(self, arg: str) -> None:
        name = arg or self.win.current_model_name()
        if not name:
            self.out("Give me a model name, for example: "
                     "/decode Dolphin3.0-Llama3.1-8B-Q4_K_M", "note")
            return
        prof = None if arg else self.win.engine.profile
        d = learn.decode(name, params=getattr(prof, "params", ""),
                         quant=getattr(prof, "quant", ""), arch=getattr(prof, "arch", ""))
        lines = d.lines()
        if not lines:
            self.out(f"I can't read anything from '{name}'.", "note")
            return
        text = "\n".join(textwrap.fill(f"{label:<6} {value}", width=self.width,
                                       subsequent_indent=" " * 7) for label, value in lines)
        self.out(f"## {name}\n{text}")

    def cmd_system(self, arg: str) -> None:
        prompt = self.win.engine.system_prompt()
        if not prompt:
            self.out("## WHAT THE MODEL IS TOLD BEFORE YOUR FIRST MESSAGE\n" + wrap(
                "Nothing. With the plain personality there are no hidden instructions: the "
                "model sees only the conversation, the same as chatting in LM Studio. "
                "/persona assistant (or creative, teacher, coach) adds some.", self.width))
            return
        self.out("## WHAT THE MODEL IS TOLD BEFORE YOUR FIRST MESSAGE\n"
                 + wrap(prompt, self.width, "  ")
                 + "\n" + wrap("Every answer is shaped by this. /persona swaps it for "
                               "another; /explain system prompt says more.", self.width))

    def cmd_temp(self, arg: str) -> None:
        cur = float(self.win.engine.settings["temperature"])
        if not arg:
            self.say(f"Temperature is {cur:g}. Lower is steadier, higher is more creative "
                     "(0 to 2). Example: /temp 1.1")
            return
        try:
            value = float(arg)
        except ValueError:
            self.out("Give a number between 0 and 2, like /temp 0.9", "error")
            return
        value = max(0.0, min(2.0, value))
        self.win.engine.update_settings(temperature=value)
        meaning = next(text for limit, text in TEMPS if value <= limit)
        self.say(f"Temperature {cur:g} -> {value:g}: {meaning}.")

    def cmd_persona(self, arg: str) -> None:
        if not arg:
            lines = [f"  {k:<10} {v['label'].split('(')[-1].rstrip(')')}"
                     for k, v in models.STYLES.items()]
            self.out("## PERSONALITIES: /persona NAME\n" + "\n".join(lines))
            return
        key = arg.lower().split()[0]
        if key not in models.STYLES:
            close = difflib.get_close_matches(key, list(models.STYLES), n=1)
            self.out(f"No personality '{arg}'" + (f". Did you mean {close[0]}?" if close
                                                    else "."), "error")
            return
        style = models.STYLES[key]
        prompt = style["system_prompt"] if key != "assistant" else \
            self.win.cfg["strata"]["system_prompt"]
        self.win.engine.update_settings(system_prompt=prompt,
                                        temperature=style["temperature"])
        self.say(f"Personality: {key} (temperature {style['temperature']:g}). The "
                 "conversation is kept. /system shows the new instructions.")

    def cmd_task(self, arg: str) -> None:
        key = arg.lower().split()[0] if arg.strip() else ""
        if not key:
            cur = self.win.task
            lines = [f"  {'*' if k == cur else ' '} {k:<7}{t['tip']}"
                     for k, t in models.TASKS.items()]
            self.out("## TASKS: /task NAME, or the buttons under the input\n" + "\n".join(lines)
                     + "\n" + ("  /task off goes back to the model's own settings." if cur else
                               "  * none: the model's own personality and settings."))
            return
        if key in ("off", "none", "clear"):
            self.win.set_task(None)
            return
        if key not in models.TASKS:
            close = difflib.get_close_matches(key, list(models.TASKS), n=1)
            self.out(f"No task '{key}'" + (f". Did you mean {close[0]}?" if close else
                                            ". Try chat, write, code, study or story."), "error")
            return
        self.win.set_task(key)

    def cmd_think(self, arg: str) -> None:
        prof = self.win.engine.profile
        if prof is not None and not prof.reasoning:
            self.say("This model " + ("always thinks before it answers: its template has no "
                                      "off switch." if prof is not None and prof.thinks
                                      else "doesn't think before answering.")
                     + " /explain reasoning")
            return
        levels = ["none", "low", "medium", "high"]
        if arg.lower() not in levels:
            self.say(f"Thinking is {self.win.engine.reasoning_effort or 'high'}. Choose: "
                     + ", ".join(levels) + ". none answers at once, which suits voice best.")
            return
        self.win.engine.reasoning_effort = arg.lower()
        self.win._show_effort()
        self.say(f"Thinking: {arg.lower()}.")

    def cmd_web(self, arg: str) -> None:
        if arg.lower() in ("on", "off"):
            self.win.set_tools_enabled(arg.lower() == "on")
        on = self.win.engine.tools_enabled
        self.say(f"Tools are {'on' if on else 'off'} for this model. "
                 + ("Searches go to DuckDuckGo, Wikipedia and vatican.va, and every query "
                    "is shown. /tools sets each one." if on else "Nothing leaves this machine."))

    def set_tool(self, name: str, mode: str, asked: bool = False) -> None:
        from .. import tools as tools_mod
        box = self.win.engine.toolbox
        full = tools_mod.ALIASES.get(name, name)
        if not asked and mode in ("auto", "on") and self.win.unseen_web_tools([full]):
            # a web tool being switched on: what it sends, first
            self.win.confirm_web([full], lambda: self.set_tool(full, mode, asked=True))
            self.win._show_tools()
            return
        try:
            name = box.set_mode(name, mode)
        except KeyError:
            self.out(f"No tool called '{name}'. /tools lists them.", "error")
            return
        except ValueError:
            self.out(f"'{mode}' isn't a mode: auto, on or off.", "error")
            return
        if mode != "off" and not self.win.engine.tools_enabled:
            self.win._enable_tools(True)  # this tool's notice was just answered
        self.win._show_tools()
        tool = box.all[name]
        ok, why = box.ready(name)
        now = "offered now" if name in box.tools else "not offered now"
        self.say(f"{tool.label or name}: {mode.upper()} ({now}"
                 + (f": {why}" if why else "") + ").")

    def cmd_manual(self, arg: str) -> None:
        """/manual: CH7, the manual. /manual TOPIC jumps to the part about it (/manual 6,
        /manual quantization). /manual answers off|on: whether questions about Phosphor get
        the manual's passages."""
        from .. import manual
        words = arg.strip()
        low = words.lower()
        if low.startswith("answers"):
            eng = self.win.engine
            mode = low.split()[1] if len(low.split()) > 1 else ""
            if mode in ("on", "off"):
                eng.manual_help = mode == "on"
            self.say("Questions about Phosphor are answered from the manual: the model gets "
                     "its matching passages with the question." if eng.manual_help else
                     "Questions about Phosphor go to the model without the manual "
                     "(/manual answers on puts it back).")
            return
        term = self.win.term
        if not words:
            term.show_channel("manual")
            return
        manual.render(term.cols, term.rows)  # so the places of the sections are known
        line = manual.topic_line(words)
        if line is None:
            term.show_channel("manual")
            self.say(f"The manual has nothing on “{words}”: CH7 shows its contents.")
            return
        term.jump_page("manual", line)

    def cmd_update(self, arg: str) -> None:
        """/update: is a newer Phosphor out? (asks GitHub, only now). /update now installs
        it (the AppImage; a copy from the repository is told the git command). /update
        cancel stops a download."""
        word = arg.strip().lower()
        if word in ("cancel", "stop"):
            self.say("Stopping the download." if self.win.cancel_update()
                     else "No update is downloading.")
            return
        if word in ("now", "install", "yes"):
            if self.win._update_state == "fresh":
                self.win.offer_update()
            elif self.win._update_state == "ready":
                self.win.offer_restart()
            else:
                self.win.check_for_update(then_install=True)
            return
        self.win.check_for_update()

    def cmd_net(self, arg: str) -> None:
        """/net: what Phosphor, the programs it started and the engine it talks to are
        connected to right now. /net watch notes each new connection; /net stop."""
        from .. import netview
        word = arg.strip().lower()
        if word in ("watch", "on", "start"):
            self.win.start_net_watch()
            return
        if word in ("stop", "off"):
            self.win.stop_net_watch()
            return
        conns = netview.snapshot(netview.phosphor_pids(self.win.net_extra_pids()))
        lines = ["## NETWORK (read from this computer's own tables: nothing is sent, and "
                 "no address is looked up)"]
        lines += netview.describe(conns) or ["  no network connections at all right now"]
        out = [c for c in conns if c.outside]
        lines.append("")
        lines.append(f"  {len(out)} connection(s) leave this computer right now."
                     if out else "  Nothing is connected to the internet right now.")
        lines += [
            "",
            "  What can reach the internet, and only when it's used:",
            "    the web tools (web search, Wikipedia, vatican.va, reading pages): /tools",
            "    downloads you start (/get, voices, Whisper, picture models, /llama update)",
            "    Phosphor Link listens on Tailscale only, when /link is on",
            "  A model file can't connect to anything: it reaches the network only through its",
            "  engine or the tools above, and both are listed here.",
            "",
            "/net watch notes every new connection while you use Phosphor (sampled each "
            "second); /net stop ends it. docs/PRIVACY.md has more."]
        self.out("\n".join(lines))

    def cmd_search(self, arg: str) -> None:
        """/search: which engine web_search uses. DuckDuckGo needs nothing, but limits how
        often one computer may search; a SearXNG of your own doesn't."""
        from .. import tools as tools_mod
        words = arg.split()
        if words and words[0].lower() in ("searxng", "searx", "own", "local"):
            url = words[1] if len(words) > 1 else tools_mod.SEARXNG_URL
            try:
                tools_mod.set_search_engine("searxng", url)
            except tools_mod.ToolError as exc:
                self.out(f"/search: {exc}", "error")
                return
            ok = tools_mod.searxng_answers(url)
            self.say(f"Web searches now go to your SearXNG at {url}. "
                     + ("It answers." if ok else "It isn't answering yet: start its "
                        "container (podman start searxng). Until it answers, a search "
                        "fails rather than going to DuckDuckGo.")
                     + " /search duckduckgo goes back.")
            return
        if words and words[0].lower() == "fallback":
            # when the search you chose fails: ask Phosphor Search (0.21.0). Off by default
            want = words[1].lower() if len(words) > 1 else ""
            if want in ("on", "off") and len(words) == 2:
                self.win.set_search_fallback(want == "on")
                return
            if len(words) > 1:
                self.out("Use /search fallback on, or /search fallback off.", "error")
                return
            self.say(self._fallback_state() + " /search fallback on, or off, changes it.")
            return
        if words and words[0].lower() in ("duckduckgo", "ddg", "default"):
            tools_mod.set_search_engine("duckduckgo")
            self.say("Web searches go to DuckDuckGo again (no account; it limits how often "
                     "one computer may search).")
            return
        if words:
            self.out("Use /search duckduckgo, /search searxng [http://127.0.0.1:8888], or "
                     "/search fallback on (or off).", "error")
            return
        engine, url = tools_mod.search_engine()
        now = f"your SearXNG at {url}" if engine == "searxng" else "DuckDuckGo"
        running = tools_mod.searxng_answers()
        self.say(
            f"Web searches go to {now}.\n\nDuckDuckGo needs no account, but it limits how "
            "often one computer may search, and refuses for a while after a burst. SearXNG "
            "is a search engine you run on this computer (searxng.org): it asks Brave, "
            "Mojeek, Bing, Wikipedia and others and merges the results, so no single "
            "engine sees all your searches, and it needs no account or key. Phosphor only "
            "ever talks to it on 127.0.0.1 and never starts it for you; docs/WEB-TOOLS.md, "
            "under \"Search on your own computer\", has the one Podman command.\n\n"
            + (f"A SearXNG is running at {tools_mod.SEARXNG_URL} now: /search searxng "
               "uses it." if running and engine != "searxng" else
               "/search searxng switches to it; /search duckduckgo goes back.")
            + "\n\n" + self._fallback_state() + " /search fallback on, or off, changes it.")

    def _fallback_state(self) -> str:
        """Where the last resort for a failed search stands, for /search."""
        from .. import tools as tools_mod
        links = self.win.app_links
        if tools_mod.search_fallback():
            ready, why = links.search_ready()
            return ("The fallback is on: when a web search fails, Phosphor Search is asked "
                    "for the same words (Startpage, Brave Search, DuckDuckGo or Google "
                    "answers), and the answer says so."
                    + ("" if ready else f" Not right now, though: {why}."))
        linked, why = links.search_linked()
        return ("The fallback is off: "
                + ("when DuckDuckGo refuses, Wikipedia's search is asked and nothing else."
                   if tools_mod.search_engine()[0] == "duckduckgo" else
                   "when your SearXNG fails, nothing else is asked.")
                + " Phosphor Search, a browser that keeps nothing, can be the last resort"
                + ("." if linked else f", once it is ready: {why}."))

    def cmd_tools(self, arg: str) -> None:
        from .. import images
        box = self.win.engine.toolbox
        words = arg.lower().split()
        if words == ["find"]:
            images.forget()
            server = images.find(self.win.cfg, fresh=True)
            listed = ", ".join(f"{s.label} {s.url}" for s in images.servers(self.win.cfg))
            self.say(f"Image server: {server.label} at {server.url}." if server else
                     f"No image server answered (looked for {listed or 'none listed'}). "
                     "Start ComfyUI, or Forge/Automatic1111 with --api, or list yours in "
                     "[images] servers.")
            self.win._show_tools()
            return
        if words in (["auto"], ["on"]):
            def go() -> None:
                box.set_all("auto") if words == ["auto"] else None
                self.win._enable_tools(True)
                self.say("Tools: every one on AUTO, offered whenever it can work."
                         if words == ["auto"] else "Tools are on for this model.")
            # web tools this switches on, whose notice hasn't been shown: that first
            unseen = self.win.unseen_web_tools(list(box.all) if words == ["auto"] else None)
            if unseen:
                self.win.confirm_web(unseen, go, yes="Turn them on", no="Keep them off")
                return
            go()
            return
        if words == ["off"]:
            self.win.set_tools_enabled(False)
            self.say("Tools are off for this model: nothing leaves this machine. "
                     "/tools auto turns them back on.")
            return
        if len(words) == 2:
            self.set_tool(words[0], words[1])
            return
        if words:
            self.out("Usage: /tools, /tools auto|off, /tools NAME auto|on|off, /tools find",
                     "error")
            return
        on = self.win.engine.tools_enabled
        lines = [f"## TOOLS: {box.summary() if on else 'OFF'}"
                 + ("" if on else "   (off for this model: /tools auto)")]
        for name, tool in box.all.items():
            if tool.group == "app":
                continue
            ok, why = box.ready(name)
            mode = box.modes.get(name, "auto")
            mark = "*" if name in box.tools and on else " "
            lines.append(f"  {mark} {tool.label or name:<19}{mode.upper():<6}{why}")
        linked = [a for a in self.win.app_links.apps if self.win.app_links.linked(a)]
        if self.win.app_links.apps:
            lines.append("  Phosphor apps: " + (", ".join(a.short for a in linked) + " linked"
                                               if linked else "none linked") + ". /apps")
        lines += ["", "* = offered to the model now. AUTO offers a tool when it can work: the "
                  "web ones", "while this computer is online, pictures while an image server "
                  "answers.", "  $ /tools image on        always offer pictures",
                  "  $ /tools web off         no web search", "  $ /tools off             "
                  "no tools at all for this model",
                  f"Pictures go to {llamacpp_home(images.folder(self.win.cfg))}"]
        self.out("\n".join(lines))

    def cmd_send(self, arg: str) -> None:
        """/send: open Phosphor Share with the picture shown on CH6 (or the last one made)
        ready to send. /send FILE hands over that file. Nothing is sent from here."""
        from pathlib import Path
        from .. import apps
        win = self.win
        word = arg.strip()
        if word:
            path = Path(word).expanduser()
            if not path.is_file():
                self.out(f"There is no file {path}.", "error")
                return
        else:
            shown = win.pictures.shown
            last = getattr(win.last_picture, "path", None)
            path = shown if shown is not None and shown.exists() else \
                Path(last) if last and Path(last).exists() else None
            if path is None:
                self.out("Nothing to send yet: /send FILE, or draw a picture first (/image).",
                         "error")
                return
        try:
            apps.hand_to_share([path])
        except apps.AppError as exc:
            self.out(f"Could not hand it to Phosphor Share: {exc}.", "error")
            return
        self.say(f"Phosphor Share is open with {path.name} ready. Choose the device and press "
                 "Send there; nothing has been sent yet.")

    def cmd_apps(self, arg: str) -> None:
        """/apps: the other Phosphor apps the model can use. /apps link NAME (after a
        warning), /apps unlink NAME, /apps find (look again)."""
        win = self.win
        links = win.app_links
        words = arg.lower().split()
        if words == ["find"]:
            def found() -> None:
                n = len(links.apps)
                self.say(f"{n} Phosphor app{'s' if n != 1 else ''} on this PC that a model "
                         "can use" + (": " + ", ".join(a.short for a in links.apps) if n else
                                      ". Doctor, Rewind, Disk, Shield, Share and Search can be: /manual apps")
                         + ".")
            win.refresh_apps(found)
            return
        if len(words) == 2 and words[0] in ("link", "unlink"):
            app = links.find(words[1])
            if app is None:
                self.out(f"No Phosphor app '{words[1]}' that a model can use on this PC. "
                         "/apps lists them.", "error")
            elif words[0] == "link":
                win.link_app(app)
            elif not links.linked(app):
                self.out(f"{app.name} isn't linked.", "note")
            else:
                win.unlink_app(app)
            return
        if words:
            self.out("Usage: /apps, /apps link NAME, /apps unlink NAME, /apps find", "error")
            return
        lines = ["## PHOSPHOR APPS THE MODEL CAN USE"]
        if not links.apps:
            lines += ["  None on this PC. Phosphor Doctor, Rewind, Disk, Shield, Share and Search",
                      f"  can be used this way once installed ({howinstalled.software_name()}, or sudo",
                      "  dnf install phosphor-doctor). /apps find looks again; /manual apps says",
                      "  more."]
        for app in links.apps:
            linked = links.linked(app)
            ok, why = links.usable(app) if linked else (False, "")
            state = ("can't be used: " + app.problem if not app.tools else
                     "LINKED" if ok else f"LINKED, not offered ({why})" if linked else "not linked")
            lines.append(f"  {app.short:<10}{state}")
            if app.about:
                lines.append(f"            {app.about}")
            for t in app.tools:
                asks = "  (asks you first, in the app)" if t["name"] in app.asks_user else ""
                lines.append(f"            {app.prefix}_{t['name']}{asks}")
            if linked and app.switch_on:
                lines.append(f"            also allow it in the app:  {app.switch_on}")
        for line in links.skipped:
            lines.append(f"  left out: {line}")
        host = win.model_host()
        lines += ["", "A model makes mistakes. An app never changes or sends anything without",
                  "your yes in its own window: read what it shows, every time.",
                  "  $ /apps link doctor      read the warning, then decide",
                  "  $ /apps unlink doctor"]
        if host:
            lines.append(f"The model runs on {host}: what a linked app answers is sent there.")
        if links.apps and not win.engine.tools_enabled:
            lines.append("Tools are off for this model: /tools on.")
        self.out("\n".join(lines))

    def _progress_printer(self):
        shown = {"pct": -10}

        def progress(done, total):
            pct = int(100 * done / total) if total else 0
            if pct >= shown["pct"] + 10:
                shown["pct"] = pct
                self.win.bridge.call.emit(lambda: self.out(
                    f"  {done / 1e6:,.0f} of {total / 1e6:,.0f} MB ({pct}%)", "note"))
        return progress

    def cmd_voice(self, arg: str) -> None:
        cfg = self.win.cfg
        words = arg.lower().split()
        if not words:
            lic = voices.licence(cfg)
            lines = [f"## VOICE: {voices.describe(cfg)}"]
            if lic is not None:
                lines += [f"  read at  {lic.source}"]
                if lic.note:
                    lines += textwrap.wrap(("  NOTE  " if not lic.ok else "  note  ") + lic.note,
                                           max(40, self.width - 2),
                                           subsequent_indent="        ")
            have = {b: voices.ready(cfg, b) for b in ("kokoro", "piper")}
            lines += ["", "  kokoro   most natural, 82M (Apache-2.0)        "
                      + ("here" if have["kokoro"] else
                         f"{voices.size_mb(voices.needed(cfg, 'kokoro'))} MB to fetch"),
                      "  piper    light and quick: LibriTTS-R (CC BY)   "
                      + ("here" if have["piper"] else
                         f"{voices.size_mb(voices.needed(cfg, 'piper'))} MB to fetch"),
                      "  espeak   the retro robot, instant (espeak-ng)",
                      "",
                      "  $ /voice kokoro am_michael   switch (and fetch what's missing)",
                      "  $ /voice list                Kokoro's voices",
                      "  $ /voice test                say a line and time it",
                      "  $ /voice small               Kokoro's 8-bit model: 92 MB, a bit rougher",
                      "Every voice on this list is free to use for anything, recordings "
                      "included: /licence says how that is checked."]
            self.out("\n".join(lines))
            return
        what = words[0]
        if what == "list":
            cur = voices.kokoro_choice(cfg)[1]
            lines = ["## KOKORO VOICES   (a/b = American/British, f/m = female/male)"]
            for name, desc in voices.KOKORO_VOICES.items():
                here = (voices.VOICES_DIR / voices.kokoro_voice_file(name).local).exists()
                lines.append(f" {'*' if name == cur else ' '}{name:<12} {desc:<40} "
                             f"{'here' if here else '0.5 MB'}")
            self.out("\n".join(lines))
            self.say("/voice kokoro NAME switches (fetching it if needed). * = in use.")
            return
        if what == "test":
            self._voice_test()
            return
        if what in ("small", "full"):
            model = "model_quantized.onnx" if what == "small" else "model.onnx"
            self._switch_voice("kokoro", kokoro_model=model)
            return
        if what in ("off", "none"):
            self._switch_voice("none")
            return
        if what == "kokoro":
            name = words[1] if len(words) > 1 else None
            if name and name not in voices.KOKORO_VOICES:
                close = difflib.get_close_matches(name, list(voices.KOKORO_VOICES), n=1)
                self.out(f"No Kokoro voice '{name}'." + (f" Did you mean {close[0]}?" if close
                         else "") + " /voice list shows them.", "error")
                return
            self._switch_voice("kokoro", kokoro_voice=name)
            return
        if what in ("piper", "espeak"):
            self._switch_voice(what)
            return
        if what in voices.KOKORO_VOICES:
            self._switch_voice("kokoro", kokoro_voice=what)
            return
        self.out("Usage: /voice, /voice kokoro [NAME], /voice piper, /voice espeak, "
                 "/voice off, /voice list, /voice test, /voice small|full", "error")

    def _switch_voice(self, backend: str, **choice) -> None:
        cfg = self.win.cfg
        trial = {**cfg, "tts": {**cfg["tts"], "backend": backend,
                                **{k: v for k, v in choice.items() if v}}}
        if backend == "piper" and not voices.ready(trial, "piper"):
            trial["tts"]["piper_voice"] = str(voices.default_piper_path())
        files = voices.needed(trial, backend)

        def apply(_result=None):
            if isinstance(_result, Exception):
                self.out(f"The voice didn't download: {_result}. Nothing was changed; "
                         "run it again to resume.", "error")
                return
            cfg["tts"].update(trial["tts"])
            voices.save(backend=backend, **{k: v for k, v in choice.items() if v},
                        **({"piper_voice": trial["tts"]["piper_voice"]}
                           if backend == "piper" else {}))
            if backend == "none":
                self.win.engine.tts = None
                self.say("The voice is off (SPEAK stays as it was). /voice kokoro brings "
                         "it back.")
                return
            self.win.engine.reload_voice()
            self.say(f"Voice: {voices.describe(cfg)}. /voice test says a line.")
        if not files:
            apply()
            return
        lic = voices.licence(trial, backend)
        self.say(f"Fetching {voices.size_mb(files)} MB from Hugging Face ({files[0].repo}), "
                 f"checked against its SHA-256. Weights {lic.weights}; trained on "
                 f"{lic.data}." if lic else "Fetching...")
        self.win.run_bg(lambda: voices.fetch(files, self._progress_printer()), apply)

    def _voice_test(self) -> None:
        eng = self.win.engine
        if eng.tts is None:
            self.out("No voice is loaded: SPEAK may be off, or it is still loading. /voice "
                     "says which one is set.", "error")
            return
        line = ("Hello. This is Phosphor, speaking from this computer. Nothing you say "
                "leaves it.")

        def done(r):
            if isinstance(r, Exception):
                self.out(f"The voice failed: {r}", "error")
                return
            rtf = r["rtf"]
            verdict = ("faster than speech: answers start talking quickly" if rtf and rtf < 0.5
                       else "keeps up with speech" if rtf and rtf < 1 else
                       "slower than speech: expect gaps between sentences. /voice small or "
                       "/voice piper are lighter")
            self.say(f"{r['audio_s']:.1f} s of speech made in {r['seconds']:.2f} s "
                     f"(real-time factor {rtf:.2f}: {verdict}). {voices.describe(self.win.cfg)}.")
        self.win.run_bg(lambda: eng.test_voice(line), done)

    def cmd_unload(self, arg: str) -> None:
        self.win.unload_model()

    def cmd_reload(self, arg: str) -> None:
        self.win.reload_model()

    def cmd_bug(self, arg: str) -> None:
        """Save a bug report (bugreport.py) and copy it. `/bug open` shows the folder."""
        from .. import bugreport
        if arg.strip().lower() == "open":
            where = bugreport.folder()
            where.mkdir(parents=True, exist_ok=True)
            oscompat.open_path(where)
            self.say(f"Your bug reports are in {where}.")
            return
        text = bugreport.build(self.win, arg)

        def done(path):
            if isinstance(path, Exception):
                self.out(f"/bug: could not save the report: {path}", "error")
                return
            try:
                from PySide6.QtWidgets import QApplication
                QApplication.clipboard().setText(text)
                copied = " It is on the clipboard too."
            except Exception:
                copied = ""
            self.out(f"## BUG REPORT SAVED\n  {path}\n  {len(text.splitlines())} lines: "
                     "Phosphor, your hardware, the engine and model, freezes, errors, "
                     "Phosphor's own messages and the engine's log.")
            self.say("Nothing was sent anywhere: paste it or attach the file to whoever is "
                     "helping." + copied + " It has no conversation in it, and your home "
                     "folder, user name, computer name, other computers' addresses and keys "
                     "were removed, but read it before you share it. /bug open shows the "
                     "folder."
                     + ("" if arg.strip() else " Next time, say what happened: /bug the "
                        "engine window froze when I pressed USE."))
        self.win.run_bg(lambda: bugreport.save(text), done)

    def cmd_welcome(self, arg: str) -> None:
        self.win.show_welcome()

    def cmd_menu(self, arg: str) -> None:
        """Phosphor in the app menu and the phosphor command: the AppImage's own entry and
        link (install.sh writes its own, and this never touches those)."""
        from .. import desktop
        verb = arg.strip().lower()
        app = desktop.appimage()
        if verb == "remove":
            done = desktop.remove()
            self.say("; ".join(done) + "." if done else
                     "Nothing to take out: the AppImage hasn't added itself to this computer.")
            return
        if verb == "add":
            if app is None and howinstalled.kind() == howinstalled.RPM:
                self.say("Phosphor Local AI came from the Phosphor repository, so it is already "
                         "in your app menu and the phosphor command works in any terminal.")
                return
            if app is None:
                self.say("Only the AppImage adds itself here. install.sh already made the menu "
                         "entry and the phosphor command; run ./install.sh again to restore "
                         "them.")
                return
            try:
                done = desktop.add_menu(app, __version__) + desktop.add_command(app)
            except OSError as exc:
                self.out(f"/menu: could not write it: {exc}", "error")
                return
            self.say("; ".join(done) + ". /menu remove takes them out again.")
            return
        st = desktop.status()

        def where(exists, ours, points, path):
            if not exists:
                return "not there"
            if ours:
                return f"the AppImage's, starting {desktop.home_short(points)}" if points \
                    else "the AppImage's"
            return "install.sh's (or your own): Phosphor leaves it alone"
        self.out("## PHOSPHOR ON THIS COMPUTER\n"
                 f"  menu entry  {desktop.home_short(st.entry)}: "
                 f"{where(st.entry_exists, st.entry_ours, st.entry_points_to, st.entry)}\n"
                 f"  command     {desktop.home_short(st.command)}: "
                 f"{where(st.command_exists, st.command_ours, st.command_points_to, st.command)}"
                 + (f"\n  running     {desktop.home_short(app)}" if app else
                    "\n  running     an installed Phosphor (install.sh), not the AppImage"))
        if app is not None:
            self.say("/menu add puts the AppImage in your menu and adds the phosphor command; "
                     "/menu remove takes out only what it added.")

    def cmd_vram(self, arg: str) -> None:
        self.win.term.show_channel("vram")
        self.say("CH5 VRAM: each card's memory, who holds it, and inside Phosphor's engine "
                 "the model, its context and its buffers. Alt+5 any time; Alt+2 comes back. "
                 "PICK FOR ME leaves out what other programs hold.")

    def cmd_whisper(self, arg: str) -> None:
        """/whisper lists the Whisper models Phosphor keeps; /whisper NAME switches."""
        from .. import whisper_models as wm
        from ..plugins import stt_backend, stt_missing, stt_whispercpp
        engine = stt_backend(self.win.cfg)
        cpp = engine == "whisper.cpp"
        have = wm.installed(engine=engine)
        cur = str(self.win.cfg["stt"]["model"])
        name = arg.strip()
        if not name:
            lines = [f"## WHISPER (speech to text, with {engine})"]
            if stt_missing(engine):
                lines.append(f"  ! {stt_missing(engine)}")
            for n in have:
                about, mb = wm.ABOUT.get(n, ("", 0))
                lines.append(f"  {'●' if n == cur else ' '} {n:<16} {mb / 1000:4.1f} GB  {about}")
            if not have and cpp:
                lines.append(f"  none on this PC yet. '{cur}' is fetched from Hugging Face and "
                             "checked the first time you talk.")
                lines.append("  It can be: " + ", ".join(stt_whispercpp.NAMES))
            elif not have:
                lines.append("  none kept by Phosphor yet: the offline packs bring them "
                             f"(now: '{cur}', from faster-whisper's own cache)")
            lines.append("/whisper NAME switches; it loads the next time you talk.")
            self.out("\n".join(lines), "help")
            return
        known = stt_whispercpp.NAMES if cpp else wm.ABOUT
        if name not in have and name not in known:
            self.out(f"No Whisper model '{name}'"
                     + (f" for whisper.cpp. It has: {', '.join(stt_whispercpp.NAMES)}."
                        if cpp else ". /whisper lists the ones you have."), "error")
            return
        wm.choose(name)
        self.win.cfg["stt"]["model"] = name
        eng = self.win.engine
        eng.stt = None  # the next turn loads the new one
        where = "kept by Phosphor (offline)" if name in have else (
            "not on this PC yet: it is fetched and checked the first time you talk" if cpp
            else "not kept by Phosphor: faster-whisper fetches it the first time")
        self.say(f"Whisper is now '{name}', {where}. It loads the next time you talk.")

    def cmd_pictures(self, arg: str) -> None:
        self.win.term.show_channel("pictures")
        if arg:
            self.win.pictures.submit(arg)

    def cmd_licence(self, arg: str) -> None:
        self.out("## LICENCE\n"
                 "Phosphor is free software: GPL-3.0-or-later, (C) 2026 Dennis Godowsky.\n"
                 "You may run, study, change and share it; a changed version you share\n"
                 "stays under the GPL, with its source. The names \"Phosphor by Cate-Tech\"\n"
                 "and the logo stay with their owner (TRADEMARKS.md): forks rename.\n"
                 "Every part it ships or fetches is GPL-3.0-compatible, and every model\n"
                 "and voice it offers is free to use for anything: for voices, the\n"
                 "recordings they learned from too. docs/LICENSING.md has the whole audit;\n"
                 "THIRD-PARTY.md lists each part, its licence and its source.\n"
                 f"Voice now: {voices.describe(self.win.cfg)}")

    cmd_license = cmd_licence

    def cmd_image(self, arg: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from .. import images
        if not arg:
            pic = self.win.last_picture
            if pic is None or not pic.path.exists():
                self.say("No picture yet. /image and a description draws one, for example: "
                         "/image a lighthouse at dusk, oil painting. Pictures go to "
                         f"{llamacpp_home(images.folder(self.win.cfg))}.")
                return
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pic.path)))
            self.say(f"Opened {llamacpp_home(pic.path)}.")
            return
        pics = self.win.pictures
        if pics.model is not None or pics.picture_models():
            # Phosphor's own picture engine (CH6), with the picture model from your folder:
            # the same one CH6 draws with, its notes and the picture right here in the chat
            if pics.busy:
                self.say("Still drawing the last one. HUSH (Ctrl+C) stops it.")
                return
            found = pics.picture_models()
            if pics.model is None and len(found) > 1:  # several, and none chosen yet
                names = "\n".join(f"  {i}. {p.name}" for i, p in enumerate(found, 1))
                self.out("Which picture model? Choose one under 🖼 in the Simple view, or "
                         "with /model N on CH6 (Alt+6), then /image again:\n" + names)
                return
            self.win.draw_in_chat(arg)
            return
        if getattr(self.win, "_drawing", None):
            self.say("Still drawing the last one. HUSH (Ctrl+C) stops it.")
            return
        cfg = self.win.cfg
        cancel = threading.Event()
        self.win._drawing = cancel
        self.say("Drawing... (Ctrl+C stops it)")

        def run():
            try:
                pic = images.generate(cfg, arg, cancel=cancel)
                self.win.bridge.picture.emit(pic)
            except images.ImageError as exc:
                msg = str(exc)
                self.win.bridge.call.emit(lambda: self.out(f"/image: {msg}", "error"))
            except Exception as exc:  # never leave "drawing" stuck
                msg = f"{type(exc).__name__}: {exc}"
                self.win.bridge.call.emit(lambda: self.out(f"/image failed: {msg}", "error"))
            finally:
                self.win._drawing = None

        threading.Thread(target=run, daemon=True).start()

    def cmd_read(self, arg: str) -> None:
        if not arg:
            self.say("Give a file: /read ~/Documents/notes.txt (text, Markdown, code, PDF, "
                     "Word .docx, LibreOffice .odt). Tab completes the path. You can also "
                     "drop a file on the window.")
            return
        self.read_file(arg)

    def read_file(self, path: str) -> None:
        limit = self.win.context_limit() or 8192
        max_chars = int(min(40000, max(4000, limit * 3.6 * 0.45)))

        def run():
            try:
                doc = read_document(path, max_chars=max_chars)
            except (ReadError, OSError) as exc:
                self.win.bridge.doc_ready.emit(None, str(exc))
                return
            self.win.bridge.doc_ready.emit(doc, "")
        threading.Thread(target=run, daemon=True).start()

    def doc_ready(self, doc, error: str) -> None:
        if doc is None:
            self.out(error, "error")
            return
        self.win.engine.attach_document(doc)
        cut = (f" It is long, so the first {doc.words:,} words go in."
               if doc.truncated else "")
        self.say(f"[+] {doc.name}: {doc.words:,} words, about {doc.approx_tokens:,} tokens, "
                 f"attached to your next question.{cut} It stays on this machine.")
        self.win.on_document(doc)

    def cmd_model(self, arg: str) -> None:
        profiles = self.win.known_profiles()
        if not self.win.models_scanned():
            self.out("Looking through LM Studio's library...", "note")
            self.win.scan_models(then=lambda: self.cmd_model(arg))
            return
        if not arg:
            self._list_models(profiles)
            return
        pick = None
        if arg.isdigit() and 1 <= int(arg) <= len(profiles):
            pick = profiles[int(arg) - 1]
        else:
            hits = [p for p in profiles if p.name.lower() == arg.lower()] or \
                   [p for p in profiles if arg.lower() in p.name.lower()]
            if len(hits) > 1:
                self.out("More than one model matches: " + ", ".join(h.name for h in hits[:6]),
                         "note")
                return
            pick = hits[0] if hits else None
        if pick is None:
            self.out(f"No model matches '{arg}'. /model lists them.", "error")
            return
        self.win.switch_model(pick, free_memory=True)

    cmd_models = cmd_model

    def _list_models(self, profiles: list) -> None:
        active = self.win.engine.profile.name if self.win.engine.profile else ""
        name_w = min(38, max(len(p.name) for p in profiles))
        lines = []
        exe = llamacpp.server_binary(self.win.cfg)
        for i, p in enumerate(profiles, 1):
            mark = "*" if p.name == active else " "
            star = "★" if p.source == "lmstudio" and p.uncensored_looking else " "
            name = p.name if len(p.name) <= name_w else p.name[: name_w - 1] + "…"
            size = f"{p.size_gb:5.1f} GB" if p.size_gb else "        "
            verdict = compat.check_profile(p, exe)
            fit = f"✗ {verdict.short}" if verdict else self._fit_badge(p)
            lines.append(f"{i:>3} {mark}{star}{name:<{name_w}} {size}  {fit}")
        self.out("## YOUR MODELS   * in use   ★ uncensored-looking name\n" + "\n".join(lines)
                 + "\nSwitch with /model 2 or /model dolph. /fit explains the badges."
                 + ("\n✗ means it can't run here as things are: select it in MODEL for "
                    "why. /llama update fetches a newer llama.cpp." if "✗ " in "\n".join(lines)
                    else ""))

    def _fit_badge(self, p) -> str:
        if p.source == "builtin":
            return "Strata manages memory"
        if not p.size_gb:
            return ""
        fit = self._fit(p)
        badge = {"fits": "FITS", "tight": "TIGHT", "spills": "SPILLS", "too big": "TOO BIG"}
        speed = f" ~{fit.speed:.0f} t/s" if fit.speed and fit.speed >= 1 else ""
        return badge.get(fit.verdict, "") + speed

    def cmd_fit(self, arg: str) -> None:
        if not self.win.models_scanned():
            self.out("Looking through LM Studio's library...", "note")
            self.win.scan_models(then=lambda: self.cmd_fit(arg))
            return
        hw = self.win.hw
        gpu = (" + ".join(f"{g.short} {g.mem_text}" for g in hw.gpus)
               or "no NVIDIA GPU")
        head = f"## WILL IT FIT?   {gpu}, {hw.ram_gb:.0f} GB RAM"
        profiles = [p for p in self.win.known_profiles() if p.size_gb]
        if arg:
            profiles = [p for p in profiles if arg.lower() in p.name.lower()]
        if not profiles:
            self.out(head + "\n" + wrap(
                "No LM Studio models with a known size" + (f" match '{arg}'." if arg else
                " were found. Strata manages its own memory."), self.width))
            return
        fits = [(p, self._fit(p)) for p in profiles]
        if len(fits) == 1:  # one model: the whole story
            p, fit = fits[0]
            self.out(head + "\n" + wrap(f"{p.name}, {p.size_gb:.1f} GB. "
                                        + learn.fit_line(fit), self.width))
            self.cmd_decode(p.key or p.name)
            return
        name_w = min(32, max(len(p.name) for p, _ in fits))
        badge = {"fits": "FITS", "tight": "TIGHT", "spills": "SPILLS", "too big": "TOO BIG"}
        rows = []
        for p, fit in fits:
            name = p.name if len(p.name) <= name_w else p.name[: name_w - 1] + "…"
            speed = f"~{fit.speed:.0f} tok/s" if fit.speed and fit.speed >= 1 else ""
            extra = f"  ({fit.on_cpu_gb:.1f} GB in RAM)" if fit.on_cpu_gb else ""
            rows.append(f"  {name:<{name_w}} {p.size_gb:5.1f} GB  "
                        f"{badge.get(fit.verdict, '?'):<8} {speed:<11}{extra}".rstrip())
        legend = ("FITS: all in graphics memory, the fastest. TIGHT: fits, keep chats "
                  "short. SPILLS: part runs from system RAM, slower (mixture-of-experts "
                  "models cope well). Rough rules: the file size plus room for the "
                  "conversation; speed is mostly memory bandwidth. /fit NAME explains one.")
        self.out(head + "\n" + "\n".join(rows) + "\n" + wrap(legend, self.width))

    def _fit(self, p):
        from .. import models as _models
        return _models.fit_of(p, self.win.hw, getattr(self.win, "cfg", None))

    def cmd_bench(self, arg: str) -> None:
        machine = benchmark.machine_name(self.win.hw)
        if arg.lower() == "list":
            board = benchmark.leaderboard(machine)
            if not board:
                self.out("No benchmark runs on this machine yet. Run /bench.", "note")
                return
            self.out(f"## SPEED BOARD   {machine}\n"
                     + "\n".join(benchmark.bar_lines(board, self.width,
                                                     mark=self.win.engine.client.model)))
            self.say("CH3 (Alt+3) shows the board with reading speed, power and PCIe.")
            return
        if arg.lower().split()[:1] == ["all"]:
            from .benchrun import BenchAllRun
            if self.win.bench_all is not None:
                self.say("A /bench all is already running. HUSH (Ctrl+C) stops it.")
                return
            mode = "full" if "full" in arg.lower().split() else "quick"
            BenchAllRun(self.win, mode).start()
            return
        if not self.win.server_online():
            self.out("No model is answering. Start one first (/model, or /start if you have none).",
                     "error")
            return
        extra = [w for w in arg.split() if w.startswith("/")]
        if extra:
            self.say(f"One command at a time: {' '.join(extra)} was not run. /bench takes "
                     "only 'full'; send the others separately.")
            arg = arg.split()[0] if arg.split() and not arg.split()[0].startswith("/") else ""
        full = arg.lower() == "full"
        name = self.win.current_model_name()
        if full:
            self.out(f"$ bench --full {name}   {benchmark.FULL_RUNS} runs of "
                     f"{benchmark.MAX_TOKENS} tokens, a {benchmark.PROMPT_TOKENS_WANTED:,}-token "
                     "prompt, hardware sampled twice a second", "help")
        else:
            self.out(f"$ bench {name}   {benchmark.MAX_TOKENS} tokens, temperature 0, "
                     "thinking off for this test only, your THINK setting is untouched   "
                     "(/bench full for the whole picture)", "help")
        self.win.engine.run_bench("full" if full else "quick")

    def bench_done(self, result: dict) -> None:
        try:
            self._bench_done(result)
        finally:
            hooks, self.win._bench_hooks = self.win._bench_hooks, []
            for hook in hooks:
                hook(result)

    def _bench_done(self, result: dict) -> None:
        if result.get("error") and not result.get("runs"):
            self.win._card_after_bench = False  # nothing to make a picture of
            self.out(f"bench failed: {result['error']}", "error")
            return
        if not result.get("tok_s"):
            self.win._card_after_bench = False
            self.out("bench: no tokens came back.", "error")
            return
        machine = benchmark.machine_name(self.win.hw)
        prof = self.win.engine.profile.name if self.win.engine.profile else "Strata"
        result["model"] = result.get("model") or self.win.current_model_name()
        s = benchmark.record(result, machine, prof, __version__, distro=self.win.hw.distro,
                             engine=self.win.engine_name(), device=self.win.device_label(),
                             context=self.win.context_limit())
        self.win._last_bench = result
        self.win._last_bench_text = "\n".join(
            [f"BENCH  {result['model']}  ({result.get('mode', 'quick')})  on {machine}"]
            + [ln.rstrip() for ln in benchmark.result_lines(result, s)] + ["", brand.signature()])
        self.out(f"## BENCH   {result['model']}   ({result.get('mode', 'quick')})\n"
                 + "\n".join(benchmark.result_lines(result, s)), "help")
        if result.get("error"):
            self.out(f"(one part failed: {result['error']})", "note")
        if s.get("counts") != "server":
            self.say("These counts are estimated from streamed pieces; Phosphor's own "
                     "engine (folder models) reports exact token counts.")
        board = benchmark.leaderboard(machine)
        if len(board) > 1:
            self.out("## SPEED BOARD\n" + "\n".join(
                benchmark.bar_lines(board, self.width, mark=result["model"])))
        self.out(f"Saved to {benchmark.BENCH_PATH}. CH3 (Alt+3) has the full table. "
                 "⤓ STATS IMAGE (or /card) saves a picture of it to share.", "note")
        self.win._refresh_pages()
        self.guide_event("bench")
        if getattr(self.win, "_card_after_bench", False):  # STATS IMAGE asked for this run
            self.win._card_after_bench = False
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self.win.save_stats_image)

    def cmd_stats(self, arg: str) -> None:
        st = self.win.session_stats()
        limit = self.win.context_limit()
        ctx = st["ctx_tokens"]
        ctx_text = (f"about {ctx:,} of {limit:,} tokens ({100 * ctx / limit:.0f}%)"
                    if limit and ctx else f"about {ctx:,} tokens" if ctx else "empty")
        speed = (f"average {st['avg_tok_s']:.1f} tok/s" if st["avg_tok_s"] else "")
        first = (f", first word after {st['avg_first']:.1f} s on average"
                 if st["avg_first"] is not None else "")
        rows = [("model", self.win.current_model_name() or "none yet"),
                ("questions", f"{st['questions']}"),
                ("answers", f"{st['answers']}  {speed}{first}"),
                ("generated", f"about {st['tokens']:,} tokens"),
                ("web lookups", f"{st['lookups']}"),
                ("context now", ctx_text),
                ("files read", f"{st['files']}")]
        self.out("## THIS SESSION\n" + "\n".join(f"  {k:<12} {v}" for k, v in rows))
        if limit and ctx and ctx > 0.8 * limit:
            self.say("The context is nearly full, so the oldest messages will drop out. "
                     "/forget starts fresh. /explain context")

    def _trace(self, arg: str):
        traces = list(self.win.engine.traces)
        n = int(arg) if arg.strip().isdigit() else 1
        if not traces:
            self.out("Nothing recorded yet: ask the model something first.", "note")
            return None
        if not 1 <= n <= len(traces):
            self.out(f"Only {len(traces)} exchanges are kept. /raw 1 is the latest.", "note")
            return None
        return traces[-n]

    def cmd_copy(self, arg: str) -> None:
        words = arg.split()
        what = words[0].lower() if words else ""
        if what == "":
            answers = [t for role, t in self.win.session if role == "assistant"]
            text, label = (answers[-1].strip() if answers else ""), "the last answer"
        elif what == "all":
            text = self.win.transcript_text()
            label = "the whole conversation (Markdown)"
        elif what == "screen":
            text = self.win.term.screen_text()
            label = f"everything on {'CH2' if self.win.term.channel == 'chat' else 'CH1'}"
        elif what == "raw":
            t = self._trace(words[1] if len(words) > 1 else "")
            if t is None:
                return
            text = format_trace(t, __version__)
            label = "the raw exchange (paste it into a bug report or a chat)"
        elif what == "log":
            srv = llamacpp.current or llamacpp.last_failed
            text = srv.log_text() if srv is not None else ""
            if text:
                text = "$ " + llamacpp.shell_line(srv.cmd) + "\n" + text
            label = "llama-server's command line and log"
        elif what == "bench":
            text = getattr(self.win, "_last_bench_text", "") or ""
            if not text:
                self.out("No benchmark yet. Run /bench or /bench full first.", "note")
                return
            text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
            label = "your last benchmark as text, signed, ready to paste"
        elif what in ("stats", "experts"):
            name = "stats" if what == "stats" else "experts"
            render = self.win.term.page_render.get(name)
            raw = render(self.width + 2, 60) if render else ""
            import re as _re
            text = _re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw).replace("\r\n", "\n").strip()
            if text:
                text = f"{brand.name()} · {name.upper()} page\n" + text + "\n\n" + brand.signature()
            label = f"the {name.upper()} page as text"
        else:
            self.out("Use /copy, /copy all, /copy screen, /copy raw [n], /copy log, "
                     "/copy stats or /copy bench.", "error")
            return
        if not text:
            self.out("Nothing to copy yet.", "note")
            return
        from ..privacy import scrub
        clean = scrub(text)
        self.win.term.copy_text(clean)
        self.out(f"Copied {label}: {len(clean):,} characters."
                 + (" Your home folder and computer name are left out, so it is safe to "
                    "share." if clean != text else ""), "note")

    def cmd_raw(self, arg: str) -> None:
        t = self._trace(arg)
        if t is None:
            return
        self.out(format_trace(t, __version__, tokens=False), "raw")
        self.say("Scroll back with the mouse wheel or Shift+PgUp. /copy raw puts all of "
                 "it, tokens included, on the clipboard. It stays in memory only.")

    def cmd_tokens(self, arg: str) -> None:
        t = self._trace(arg)
        if t is None:
            return
        pieces = last_pieces(t)
        if not pieces:
            self.out("That exchange streamed no text.", "note")
            return
        self.out(f"## TOKENS: {len(pieces)} pieces, in alternating colours", "help")
        self.win.term.chat_tokens([p for _, p in pieces])
        self.say("Each colour change is one piece as the server streamed it, and one piece "
                 "is almost always one token. ⏎ marks a line break. Notice how common "
                 "words are one token and rare words get split. /explain token")

    # ------------------------------------------------------------ 0.6: hardware and engine
    def _folder_profile(self, what: str):
        prof = self.win.engine.profile
        if prof is not None and prof.is_folder:
            return prof
        engine = self.win.engine_name()
        where = {"strata": "Strata picks this itself (its launch command is in config.toml)",
                 "lmstudio": "LM Studio decides this: set it in LM Studio's load settings"}.get(
            engine, "the server you are using decides this")
        self.say(f"{what} applies to models from your own folder, which Phosphor runs "
                 f"itself. For this model, {where}. /folder shows your folder models.")
        return None

    def _restart(self, prof, change: str) -> None:
        if prof.source == "saved":
            models.save_profile(prof)
        self.say(f"{change} Restarting llama-server with it (conversation memory is "
                 "cleared)...")
        self.win.switch_model(prof, free_memory=True)

    def cmd_gpu(self, arg: str) -> None:
        hw = self.win.hw
        a = arg.lower().strip()
        from .. import cards
        words = a.split()
        if words and words[0] in ("off", "on"):
            self._gpu_switch(words[0] == "off", words[1:])
            return
        if a == "rocm":  # is ROCm ready on this machine, and if not, what's missing (0.19.2)
            from .. import rocm
            st = rocm.status()
            self.out("## ROCm (AMD)\n" + "\n".join("  " + ln for ln in st.lines()))
            exe = llamacpp.server_binary(self.win.cfg)
            if st.ready and exe and llamacpp.backend_of(exe) != "rocm":
                self.say("ROCm is ready but the engine is the "
                         f"{llamacpp.backend_of(exe)} build. /llama install rocm switches.")
            return
        if not a:
            lines = []
            for g in hw.gpus:
                kind = "integrated" if g.integrated else g.vendor.upper()
                pcie = f"PCIe {g.pcie}" if g.pcie else "PCIe unknown"
                bw = learn.gpu_bandwidth(g.name)
                state = "OFF" if cards.is_off(g) else "on "
                lines.append(f"  {g.index}  {state}  {g.short:<26} {g.vram_mb / 1024:5.1f} GB  "
                             f"{kind:<10} {pcie}" + (f"  ~{bw:.0f} GB/s" if bw else ""))
            if not lines:
                lines.append("  none found: models run on the CPU")
            self.out("## GRAPHICS CARDS\n" + "\n".join(lines))
            prof = self.win.engine.profile
            if prof is not None and prof.is_folder:
                self.say(f"This model runs on: {llamacpp.describe_device(prof.device, hw.gpus)}"
                         f" (now {self.win.device_label() or 'not loaded'}). /gpu 1 picks a "
                         "card, /gpu all splits it across every card, /gpu cpu uses none. "
                         "The PCIe link drops when a card idles: /bench full measures it "
                         "under load.")
            else:
                self.say("Pick a card for a folder model with /gpu N. /explain pcie says "
                         "what the link means.")
            if len(hw.gpus) > 1:
                self.say("/gpu off N switches a card off for Phosphor: its own engine, Strata "
                         "and Whisper leave it alone until /gpu on N.")
            self._show_engine_devices()
            return
        prof = self._folder_profile("Choosing the graphics card")
        if prof is None:
            return
        if a in ("auto", "cpu"):
            spec = a
        elif a in ("all", "both"):
            spec = "gpu:all"
        elif a.isdigit() and any(g.index == int(a) for g in hw.gpus):
            spec = f"gpu:{int(a)}"
        else:
            self.out(f"No GPU '{arg}'. /gpu lists them.", "error")
            return
        prof.device = spec
        self._restart(prof, f"Device: {llamacpp.describe_device(spec, hw.gpus)}.")

    def _gpu_switch(self, off: bool, args: list[str]) -> None:
        """/gpu off N, /gpu on N: a card Phosphor leaves alone everywhere (cards.py)."""
        from .. import cards
        hw = self.win.hw
        if not args or not args[0].isdigit():
            self.out(f"Which card? /gpu {'off' if off else 'on'} N, with N from /gpu.", "error")
            return
        idx = int(args[0])
        gpu = next((g for g in hw.gpus if g.index == idx), None)
        if gpu is None:
            self.out(f"No GPU {idx}. /gpu lists them.", "error")
            return
        if off and not [g for g in cards.usable(hw.gpus) if g is not gpu and not g.integrated]:
            self.say(f"Switching off {gpu.short} leaves no graphics card on: models will run on "
                     "the CPU, which is much slower.")
        cards.set_off(gpu, off)
        self.say(f"GPU {idx} ({gpu.short}) is {'off' if off else 'on'} for Phosphor: "
                 + ("its own engine, Strata and Whisper leave it alone from the next load. "
                    if off else "it can be used again from the next load. ")
                 + "Other programs on this computer are not affected.")
        sync = getattr(self.win, "sync_gpu_buttons", None)
        if sync is not None:
            sync()
        prof = self.win.engine.profile
        if prof is not None and prof.is_folder and self.win.server_online():
            self._restart(prof, "Loading the model again on the cards that are on.")
        elif prof is not None and prof.kind == "strata":
            self.say("Strata keeps its cards until it restarts: ⏏ UNLOAD then ↻ RELOAD.")

    def _show_engine_devices(self) -> None:
        exe = llamacpp.server_binary(self.win.cfg)
        if not exe:
            self.out("llama-server is not installed (install.sh fetches it).", "note")
            return

        def done(devs):
            if isinstance(devs, Exception) or not devs:
                self.out(f"llama-server ({llamacpp.backend_of(exe)} build) sees no graphics "
                         "card: folder models run on the CPU.", "note")
                return
            self.out(f"llama-server ({llamacpp.backend_of(exe)} build) sees: " + ", ".join(
                f"{d.id} {d.name} ({d.free_mb / 1024:.1f} of {d.total_mb / 1024:.1f} GB free)"
                for d in devs), "note")
        self.win.run_bg(lambda: llamacpp.list_devices(exe), done)

    def cmd_context(self, arg: str) -> None:
        prof = self._folder_profile("The context size")
        if prof is None:
            return
        if not arg:
            self.say(f"Context: {prof.context or '?'} tokens now"
                     + (f" (set to {prof.want_context})" if prof.want_context else
                        " (the model's default, trimmed to fit memory)")
                     + f". The model was trained for up to {prof.max_context or '?'}. "
                     "/context 16384 asks for more; bigger needs more memory. /explain context")
            return
        a = arg.lower().strip()
        mult = 1024 if a.endswith("k") else 1
        digits = a[:-1] if a.endswith("k") else a
        if not digits.isdigit():
            self.out("Give a number of tokens, like /context 8192 or /context 16k (0 = default).",
                     "error")
            return
        n = int(digits) * mult
        prof.want_context = n
        self._restart(prof, f"Context: {n:,} tokens." if n else "Context: the model's default.")

    def cmd_mtp(self, arg: str) -> None:
        """/mtp: multi-token prediction. A model with MTP heads drafts its next few tokens
        and checks them in one pass: often 25-65% faster. Folder models: llama.cpp's
        draft-mtp. Strata: its own --mtp switch, at its next start."""
        a = arg.lower().strip()
        prof = self.win.engine.profile
        if prof is None or prof.kind == "strata":
            self._strata_mtp(a)
            return
        prof = self._folder_profile("Multi-token prediction")
        if prof is None:
            return
        exe = llamacpp.server_binary(self.win.cfg)
        if not a:
            on, why = models.mtp_state(prof, exe) if exe else (False, "llama-server isn't installed.")
            self.say(why + ("" if on or not prof.mtp_heads else
                            " /bench before and after shows what it gains on your card."))
            return
        if a in ("on", "off", "auto"):
            prof.mtp = a
        elif a.isdigit() and 1 <= int(a) <= 4:
            prof.mtp, prof.mtp_draft = ("on" if prof.mtp == "off" else prof.mtp), int(a)
        else:
            self.out("/mtp on, /mtp off, /mtp auto, or /mtp 1 to 4 (tokens drafted per step).",
                     "error")
            return
        self._restart(prof, f"MTP: {prof.mtp}" + (f", drafting {prof.mtp_draft}"
                                                 if prof.mtp != "off" else "") + ".")

    def _strata_mtp(self, a: str) -> None:
        from ..hardware import strata_mtp_setting, set_strata_mtp
        cmd = (self.win.cfg["strata"].get("command") or "auto")
        if not a:
            cur = strata_mtp_setting()
            self.say(f"Strata's MTP: {cur}" + (" (on for cards of 12 GB and more, off below)"
                                               if cur == "auto" else "")
                     + ". /mtp on or /mtp off changes it at Strata's next start.")
            return
        if a not in ("on", "off", "auto"):
            self.out("For Strata: /mtp on, /mtp off or /mtp auto.", "error")
            return
        if cmd != "auto":
            self.say("Your config.toml has its own Strata command, which Phosphor doesn't "
                     "change: add --mtp on or --mtp off to command under [strata].")
            return
        set_strata_mtp(a)
        self.say(f"Strata's MTP: {a}, from its next start (⏏ UNLOAD, then ↻ RELOAD).")

    def cmd_font(self, arg: str) -> None:
        """/font lists the fonts; /font screen vt323, /font ui inter, /font size 14,
        /font reset. A bare name sets the screen font (/font creepster)."""
        from .. import typefaces
        words = arg.split()
        screen, ui, size = typefaces.chosen(self.win.cfg["ui"])
        if not words:
            rows = ["## FONTS   * in use", "Screen (the chat, logs and pages):"]
            rows += [f"  {'*' if f.key == screen.key else ' '} {f.key:<16} {f.about}"
                     for f in typefaces.SCREEN]
            if screen.key == "config":
                rows.append(f"  * {screen.family} (from config.toml)")
            rows.append("Interface (buttons, labels):")
            rows += [f"  {'*' if f.key == ui.key else ' '} {f.key:<16} {f.about}"
                     for f in typefaces.INTERFACE]
            rows.append(f"Screen size: {size} pt.")
            self.out("\n".join(rows) + "\n/font screen vt323, /font ui inter, /font size 14, "
                     "/font reset. All ship with Phosphor under the SIL Open Font License.",
                     "help")
            return
        head = words[0].lower()
        if head == "reset":
            self.win.set_fonts(typefaces.SCREEN[0], typefaces.INTERFACE[0], 12)
            typefaces.save({})  # no choice at all: the config's [ui] font_family counts again
            self.say("Fonts: back to the defaults (the system's monospace, the look's own "
                     "interface font, 12 pt).")
            return
        if head == "size":
            if len(words) < 2 or not words[1].isdigit() or int(words[1]) not in typefaces.SIZES:
                self.out(f"/font size N, from {typefaces.SIZES.start} to "
                         f"{typefaces.SIZES.stop - 1}.", "error")
                return
            self.win.set_fonts(size=int(words[1]))
            self.say(f"Screen font size: {words[1]} pt.")
            return
        table, which = typefaces.SCREEN, "screen"
        if head in ("ui", "interface", "buttons"):
            table, which, words = typefaces.INTERFACE, "interface", words[1:]
        elif head == "screen":
            words = words[1:]
        face = typefaces.find(table, " ".join(words))
        if face is None:
            self.out(f"No {which} font called '{' '.join(words)}'. /font lists them.", "error")
            return
        if which == "screen":
            self.win.set_fonts(screen=face)
        else:
            self.win.set_fonts(interface=face)
        tip = "" if face.mono else " It isn't monospaced, so columns run a little ragged."
        if which == "screen" and face.key == "nosifer":
            tip += " It is wide: /font size 10 fits more on a line."
        self.say(f"{which.capitalize()} font: {face.family or face.about}.{tip}")

    def cmd_moe(self, arg: str) -> None:
        prof = self._folder_profile("Moving experts to system RAM")
        if prof is None:
            return
        a = arg.lower().strip()
        if not a:
            cur = prof.cpu_moe
            self.say("Experts in system RAM: " + ("all layers" if cur < 0 else
                                                  f"the first {cur} layers" if cur else "none")
                     + ". For a mixture-of-experts model too big for the card, /moe all keeps "
                     "every expert in RAM (what Strata does) and the rest on the card; "
                     "/moe 20 moves only the first 20 layers' experts. CH4 shows the result.")
            return
        if a == "all":
            prof.cpu_moe = -1
        elif a.isdigit():
            prof.cpu_moe = int(a)
        else:
            self.out("Use /moe all, /moe 0 or /moe N (a number of layers).", "error")
            return
        self._restart(prof, "Experts in system RAM: "
                      + ("all layers." if prof.cpu_moe < 0 else
                         f"the first {prof.cpu_moe} layers." if prof.cpu_moe else "none."))

    def cmd_folder(self, arg: str) -> None:
        verb, _, rest = arg.partition(" ")
        verb, rest = verb.lower(), rest.strip()
        if verb == "add":
            if not rest:
                self.out("Give a folder: /folder add ~/Downloads (Tab completes).", "error")
                return
            p = Path(rest).expanduser()
            if not p.is_dir():
                self.out(f"{p} is not a folder.", "error")
                return
            added = models.add_folder(p)
            self.say(f"{'Added' if added else 'Already listed:'} {p}. Scanning...")
            self.win._lm_models = None
            self.win.folder_watch.refresh()
            self.win.scan_models(then=lambda: self.cmd_folder(""))
            return
        if verb == "remove":
            if models.remove_folder(rest):
                self.say(f"Removed {rest} from the list (the files are untouched).")
                self.win._lm_models = None
                self.win.scan_models()
            else:
                self.out("Only folders added with /folder add can be removed here; the ones "
                         "in config.toml stay until you edit [models] folders.", "note")
            return
        if verb == "open":
            folder = self.win.model_folders()[0]
            if folder == llamacpp.DEFAULT_FOLDER:
                llamacpp.ensure_default_folder()
            folder.mkdir(parents=True, exist_ok=True)
            if oscompat.open_path(folder):
                self.say(f"Opened {folder}.")
            else:
                self.say(f"The folder is {folder}.")
            return
        if verb == "scan":
            self.win._lm_models = None
            self.out("Scanning...", "note")
            self.win.folder_watch.refresh()
            self.win.scan_models(then=lambda: self.cmd_folder(""))
            return
        if not self.win.models_scanned():
            self.out("Scanning your folders and LM Studio's library...", "note")
            self.win.folder_watch.refresh()
            self.win.scan_models(then=lambda: self.cmd_folder(""))
            return
        found = [p for p in self.win.known_profiles() if p.is_folder]
        lines = []
        for f in self.win.model_folders():
            mine = [p for p in found if p.path and Path(p.path).is_relative_to(f)]
            state = f"{len(mine)} model{'s' if len(mine) != 1 else ''}" if f.is_dir() \
                else "does not exist yet"
            lines.append(f"  {f}   ({state})")
            for p in mine[:12]:
                lines.append(f"      {p.name:<40} {p.size_gb:5.1f} GB")
        exe = llamacpp.server_binary(self.win.cfg)
        engine = (f"llama-server: {exe} ({llamacpp.backend_of(exe)} build)" if exe else
                  f"llama-server: not installed ({howinstalled.engine_fix()})")
        self.out("## YOUR MODEL FOLDERS\n" + "\n".join(lines) + "\n  " + engine)
        self.say("To add a model: /get fetches a small free one; /import brings over what "
                 "LM Studio or Alpaca have; or put any .gguf in the folder and /folder scan. "
                 "/folder open shows the folder (its README.txt explains the rest). /folder "
                 "add PATH adds another (Downloads, a big drive). Only run models from "
                 "publishers you trust.")

    def _sums_job(self, title: str, work, report) -> None:
        """Hash on a thread with progress notes; HUSH (Ctrl+C) stops it."""
        if getattr(self.win, "_sums_cancel", None) is not None:
            self.say("Already checking. HUSH (Ctrl+C) stops it.")
            return
        cancel = threading.Event()
        self.win._sums_cancel = cancel
        shown = {"name": "", "t": 0.0}

        def progress(name, done, total):
            now = time.monotonic()
            if name != shown["name"] or now - shown["t"] > 5:
                shown["name"], shown["t"] = name, now
                pct = f" {100 * done / total:.0f}%" if total else ""
                self.win.bridge.call.emit(lambda: self.out(f"  {title}: {name}{pct}", "note"))

        def done(result):
            self.win._sums_cancel = None
            if isinstance(result, Exception):
                self.out(f"{title} failed: {result}", "error")
                return
            report(result)
        self.win.run_bg(lambda: work(progress, cancel), done)

    def cmd_manifest(self, arg: str) -> None:
        from .. import sums
        folders = [Path(f) for f in self.win.model_folders() if Path(f).is_dir()]
        if not folders:
            self.say("No models folder yet. /folder shows where it goes.")
            return
        self.say("Writing SHA256SUMS: every model is read once (a big one takes a minute), "
                 "files already hashed and unchanged are not read again.")

        def work(progress, cancel):
            return [sums.manifest(f, progress, cancel) for f in folders]

        def report(results):
            for path, n, hashed in results:
                self.say(f"{llamacpp_home(path)}: {n} model{'s' if n != 1 else ''} "
                         f"({hashed} read now). Check them any time with /verify, or in a "
                         "terminal without Phosphor:")
                self.out(f"  $ cd {llamacpp_home(path.parent)} && sha256sum -c {path.name}")
        self._sums_job("manifest", work, report)

    def cmd_verify(self, arg: str) -> None:
        from .. import sums
        online = arg.lower().strip() == "online"
        folders = [Path(f) for f in self.win.model_folders() if Path(f).is_dir()]
        if not folders:
            self.say("No models folder yet. /folder shows where it goes.")
            return
        self.say("Reading every model again to check it" + (", and asking Hugging Face for "
                 "the checksum of the ones whose source is known" if online else "")
                 + ". HUSH (Ctrl+C) stops it.")

        def work(progress, cancel):
            return [(f, sums.verify(f, progress, cancel, online=online)) for f in folders]

        marks = {"ok": "✓", "upstream_ok": "✓✓", "new": "+", "changed": "✗", "missing": "−",
                 "mismatch": "✗", "stopped": "…"}

        def report(results):
            lines = ["## VERIFY" + ("   ✓✓ = also matches Hugging Face" if online else "")]
            bad = 0
            for folder, rows in results:
                lines.append(f"  {llamacpp_home(folder)}")
                for r in rows:
                    bad += r.status in ("changed", "mismatch")
                    lines.append(f"    {marks.get(r.status, '?'):<3}{r.name}"
                                 + (f"  ({r.note})" if r.note else ""))
                if not rows:
                    lines.append("    no models")
            self.out("\n".join(lines))
            news = sum(r.status == "new" for _, rows in results for r in rows)
            if bad:
                self.out(f"{bad} file{'s' if bad != 1 else ''} changed or damaged since "
                         "SHA256SUMS was written. Download it again (/get or PICK FOR ME "
                         "resume and check it), or /manifest if you changed it on purpose.",
                         "error")
            else:
                self.say("Nothing changed." + (f" {news} new file{'s' if news != 1 else ''}: "
                                               "/manifest adds them." if news else ""))
        self._sums_job("verify", work, report)

    def setup_needs(self) -> list[tuple[str, str]]:
        """What a first start still has to fetch: [(step, what it is)]."""
        cfg = self.win.cfg
        needs = []
        if not llamacpp.server_binary(cfg) and howinstalled.fetches_engines():
            # (a distribution's package doesn't fetch it: the system's package brings it,
            # and engine_hint() says how when it is missing)
            needs.append(("engine", "the engine: llama.cpp's llama-server, about 40 MB from "
                                    "github.com/ggml-org/llama.cpp (kept with its source)"))
        b = cfg["tts"]["backend"]
        files = voices.needed(cfg, b)
        if files:
            what = ("Kokoro, the natural-sounding voice (Apache-2.0)" if b == "kokoro" else
                    f"Piper's {voices.DEFAULT_PIPER} voice (trained on CC BY recordings)")
            needs.append(("voice", f"the voice: {what}, about {voices.size_mb(files)} MB "
                                   f"from Hugging Face ({files[0].repo})"))
        return needs

    def cmd_setup(self, arg: str) -> None:
        from PySide6.QtCore import QTimer
        needs = self.setup_needs()
        no_engine = not llamacpp.server_binary(self.win.cfg) \
            and not howinstalled.fetches_engines()
        if no_engine:
            self.out(howinstalled.engine_hint(), "error")
        if not needs:
            if not no_engine:
                self.say("Nothing to fetch: the engine and the voice are here. Whisper "
                         "downloads its model the first time you talk (about 75 to 500 MB, "
                         "once). Next: MODEL > PICK FOR ME.")
            return
        if getattr(self.win, "_setting_up", False):
            self.say("Setting up already...")
            return
        self.out("## SETUP\n" + "\n".join(f"  {i}. {what}" for i, (_, what) in
                                            enumerate(needs, 1)))
        self.say("Only these downloads leave this computer, and only now. HUSH stops them.")
        self.win._setting_up = True
        steps = [k for k, _ in needs]

        def next_step():
            if not steps:
                self.win._setting_up = False
                self.win.engine.load_models(need_stt=False)
                self.say("Set up. Now a model: MODEL > PICK FOR ME suggests one for this "
                         "computer, or /pick.")
                self.win.scan_models()
                return
            step = steps.pop(0)
            if step == "engine":
                if not self.llama_job("pinned"):
                    self.win._setting_up = False
                    return
                wait_for_llama()
            elif step == "voice":
                files = voices.needed(self.win.cfg)

                def done(result):
                    if isinstance(result, Exception):
                        self.out(f"The voice didn't download: {result}. /setup tries again.",
                                 "error")
                        self.win._setting_up = False
                        return
                    self.say(f"Voice saved: {llamacpp_home(voices.VOICES_DIR)}.")
                    next_step()
                self.say("Fetching the voice...")
                self.win.run_bg(lambda: voices.fetch(files, self._progress_printer()), done)

        def wait_for_llama():
            if getattr(self.win, "_llama_job", None) is not None:
                QTimer.singleShot(500, wait_for_llama)
                return
            if not llamacpp.server_binary(self.win.cfg):
                self.out("The engine didn't install (CH2 above says why). /setup tries "
                         "again; nothing else was changed.", "error")
                self.win._setting_up = False
                return
            next_step()
        next_step()

    def cmd_character(self, arg: str) -> None:
        """/character: the library (no name), a card by name, or off."""
        from .. import story
        word = arg.strip()
        if not word:
            self.win.open_characters()
            return
        if word.lower() in ("off", "none", "away"):
            if self.win.character is None:
                self.out("No character in use.", "note")
            else:
                self.win.clear_character()
            return
        if word.lower() == "list":
            cards = story.library()
            if not cards:
                self.say("The library is empty. /character opens it: + NEW makes a card.")
                return
            self.out("## CHARACTERS: /character NAME\n" + "\n".join(
                f"  {c.name}  ({story.MODES[c.mode]}"
                + (f", you play {c.you_name}" if c.you_name else "") + ")" for c in cards))
            return
        card = story.find(word)
        if card is None:
            self.out(f"No character '{word}' in the library. /character list shows them; "
                     "/character opens the library.", "error")
            return
        self.win.use_character(card)

    def cmd_cast(self, arg: str) -> None:
        """/cast: CH8, the cast. /cast NAME talks with one, /cast off puts them away,
        /cast list names them."""
        from .. import cast
        win = self.win
        word = arg.strip()
        if not word:
            win.cast.open()
            return
        if word.lower() in ("off", "none", "away"):
            if win.cast.member() is None:
                self.out("Nobody from the cast is in use.", "note")
            else:
                win.clear_character()
            return
        if word.lower() == "list":
            self.out("## THE CAST: /cast NAME\n" + "\n".join(
                f"  {m.name:<17}{m.line}. Good for {m.good_for}." for m in cast.CAST))
            return
        member = cast.find(word)
        if member is None:
            self.out(f"Nobody called '{word}' in the cast. /cast list names them; /cast "
                     "shows them.", "error")
            return
        win.cast.use(member)
        if win.term.channel == "cast":
            win.term.show_channel("chat")

    def cmd_story(self, arg: str) -> None:
        """/story save [file] | screenplay [file] | load FILE | remember"""
        from pathlib import Path
        verb, _, rest = arg.strip().partition(" ")
        verb = verb.lower()
        if verb in ("", "help"):
            self.out("/story save [file]   the card, the story so far and the whole "
                     "conversation, as one Markdown file\n/story screenplay [file]   the "
                     "script as a Fountain screenplay, for Beat, Highland, Fade In or "
                     "WriterSolo to lay out\n/story load FILE     continue a "
                     "saved story\n/story remember      the model writes the story so far "
                     "into the card")
            return
        if verb == "save":
            if self.win.character is None:
                self.out("No character in use: /character picks one, or /save keeps a "
                         "plain transcript.", "error")
                return
            target = Path(rest.strip()).expanduser() if rest.strip() else None
            if target is not None and not target.is_absolute():
                target = self.win.stories_dir() / target
            path = self.win.save_story(target)
            self.say(f"Story saved: {path}. Open it in any editor; /story load {path} "
                     "continues it.")
            return
        if verb in ("screenplay", "fountain", "script"):
            if self.win.character is None:
                self.out("No character in use: /character picks one (screenplay mode is "
                         "made for this).", "error")
                return
            target = Path(rest.strip()).expanduser() if rest.strip() else None
            if target is not None and not target.is_absolute():
                target = self.win.stories_dir() / target
            path = self.win.save_screenplay(target)
            self.say(f"Screenplay saved: {path}. Open it in Beat, Highland, Fade In or "
                     "WriterSolo: they lay it out to the standard and make the PDF.")
            return
        if verb == "load":
            if not rest.strip():
                self.out("/story load FILE: a story saved with /story save (or any card).",
                         "error")
                return
            path = Path(rest.strip()).expanduser()
            if not path.is_absolute() and not path.exists():
                path = self.win.stories_dir() / path
            try:
                n = self.win.load_story(path)
            except (OSError, ValueError) as exc:
                self.out(f"Couldn't load {path}: {exc}", "error")
                return
            if not n:
                self.say("Loaded as a character with no conversation yet: start the story.")
            return
        if verb in ("remember", "update"):
            if self.win.character is None:
                self.out("No character in use.", "error")
                return
            self.say("Asking the model for the story so far…")
            self.win.remember_story()
            return
        self.out(f"/story {verb}: say save, load or remember.", "error")

    def cmd_chats(self, arg: str) -> None:
        """/chats: the conversations from Phosphor Link's phone app. They live on this
        computer (Phosphor's data folder), so they can be read here too."""
        from .. import link_chats
        store = link_chats.ChatStore()
        listed = store.list()
        if not listed:
            self.say("No phone chats yet. Phosphor Link's app keeps its chats on this "
                     "computer: pair a phone (/link pair) and start one there.")
            return
        word = arg.strip()
        if not word:
            lines = ["Phone chats, newest first (/chats N shows one):"]
            for i, c in enumerate(listed[:30], 1):
                when = time.strftime("%d %b %H:%M", time.localtime(c["updated"] or 0))
                lines.append(f"  {i:>2}. {c['title']}  ({c['messages']} messages, {when}"
                             + (f", {c['model']}" if c["model"] else "") + ")")
            if len(listed) > 30:
                lines.append(f"  … and {len(listed) - 30} older ones")
            self.out("\n".join(lines))
            return
        if not word.isdigit() or not 1 <= int(word) <= len(listed):
            self.out(f"/chats: say a number from 1 to {len(listed)}.", "error")
            return
        chat = store.get(listed[int(word) - 1]["id"])
        self.out(f"PHONE CHAT: {chat['title']}")
        for m in chat.get("messages", []):
            if m["role"] == "user":
                self.out(f"you › {m['content']}")
                continue
            for t in m.get("tools") or []:
                self.out(f"  ⚙ {t['name']}" + ("" if t.get("ok", True) else " (failed)"),
                         "note")
            for pic in m.get("pictures") or []:
                self.out(f"  🖼 {pic['name']}", "note")
            if m.get("content"):
                self.out(f"ai › {m['content']}")
            for n in m.get("notes") or []:
                self.out(f"  {n}", "note")

    def cmd_link(self, arg: str) -> None:
        from .. import link
        a = arg.lower().strip()
        win = self.win
        if a == "on":
            if win.start_link():
                self.cmd_link("pair")
            return
        if a == "off":
            win.stop_link()
            self.say("Phosphor Link is off: nothing listens for other devices.")
            return
        if a == "new-token":
            link.token(new=True)
            if win.link_server is not None:
                win.link_server.token = link.token()
            self.say("New token made: every paired device has to pair again (/link pair).")
            return
        if a == "pair":
            srv = win.link_server
            if srv is None:
                self.say("Phosphor Link is off. /link on starts it (Tailscale only).")
                return
            uri = link.pairing_uri(srv.bind, srv.port, srv.token, win.cfg.get("link", {})
                                   .get("name") or "Phosphor", link.tailscale_dns_name())
            try:
                code = link.qr_text(uri)
            except ImportError:
                code = ""
            self.out("## PAIR A DEVICE   scan this with the Phosphor app"
                     + ("\n" + code if code else "\n  (no QR code: neither segno nor "
                        "qrcode is installed. The code below pairs just as well.)"))
            copied = False
            try:  # the code is long and the screen wraps it: the clipboard has it whole
                from PySide6.QtWidgets import QApplication
                QApplication.clipboard().setText(uri)
                copied = True
            except Exception:
                pass
            self.say("Or paste it in the app" + (" (it's on the clipboard now)" if copied
                     else "") + ". It holds this computer's Tailscale address and the "
                     "token, so treat it like a password: anyone on your tailnet with it can "
                     "use your models. /link new-token unpairs every device.")
            self.out(f"  {uri}", "note")
            dns = link.tailscale_dns_name() or ""
            short = dns.split(".")[0] if dns else srv.bind
            code = srv.new_pair_code()
            self.out(f"## OR TYPE THESE IN THE APP\n  computer   {short}"
                     + (f"   (or {srv.bind})" if short != srv.bind else "")
                     + f"\n  code       {code}\n  The code works once, for 10 minutes. "
                     "/link pair makes a new one.")
            return
        srv = win.link_server
        lines = ["## PHOSPHOR LINK"]
        if srv is None:
            ip = link.tailscale_ip()
            lines.append("  off" + (f"   (Tailscale is up here: {ip})" if ip else
                                    "   (Tailscale isn't up on this computer)"))
            lines.append("  $ /link on        listen on the Tailscale address only")
        else:
            lines += [f"  on at {srv.url}   Tailscale addresses only, token required",
                      "  $ /link pair      the QR code for your phone",
                      "  $ /link off       stop listening",
                      "  $ /link new-token unpair every device"]
        lines.append("  API for app authors: docs/LINK-API.md")
        self.out("\n".join(lines))

    def cmd_remote(self, arg: str) -> None:
        from .. import remote
        words = arg.split()
        verb = words[0].lower() if words else "list"
        if verb == "add" and len(words) >= 2:
            try:
                r = remote.add(" ".join(words[1:]))
            except (ValueError, remote.link.LinkError) as exc:
                self.out(f"/remote: {exc}", "error")
                return
            self.say(f"Paired with {r['name']} at {r['url']}: {r['models']} models. They "
                     "show on MODEL's REMOTE tab, and /model NAME uses one; the chat goes "
                     "to that computer, nothing else does.")
            self.win._lm_models = None
            self.win.scan_models()
            return
        if verb == "remove" and len(words) >= 2:
            gone = remote.remove(" ".join(words[1:]))
            self.say(f"Removed {gone}." if gone else "No remote by that name or address.")
            self.win._lm_models = None
            self.win.scan_models()
            return
        known = remote.load()
        if not known:
            self.say("No remotes yet. On the other computer: /link on, then /link pair; "
                     "here: /remote add and the code it shows (phosphor+link://...).")
            return
        lines = ["## REMOTES   other Phosphors whose models you can use"]
        for r in known:
            lines.append(f"  {r['name']:<20} {r['url']}")
        lines.append("  $ /remote remove NAME")
        self.out("\n".join(lines))

    def cmd_pick(self, arg: str) -> None:
        from .pickdlg import folder_names, machine_line
        task = arg.lower().split()[0] if arg.strip() else (self.win.task or "chat")
        if task not in catalog.TASKS:
            self.out(f"No task '{task}'. Choose chat, write, code, study or story.", "error")
            return
        vram, ram, line = machine_line(self.win.hw, self.win.vram_now())
        have = folder_names(self.win)
        picks = catalog.recommend(task, vram, ram)
        lines = [f"## PICK FOR ME: {task.upper()}", f"  {line}", ""]
        for p in picks:
            e = p.entry
            lines.append(f"  {p.why}")
            lines.append(f"    $ /get {e.key:<22} {e.size_bytes / 1e9:4.1f} GB  {p.fit:<5} "
                         + ("✓ in your folder" if e.filename in have else e.repo))
        self.out("\n".join(lines))
        for p in picks[:1]:
            self.say(catalog.describe(p, have))
        self.say("Every one is Apache-2.0. The download is checked against Hugging Face's "
                 "SHA-256 as it arrives. MODEL > PICK FOR ME does the same with buttons.")

    def cmd_get(self, arg: str) -> None:
        hw = self.win.hw
        best = getmodel.pick_for(hw.ram_gb, hw.max_vram_gb)
        if not arg:
            lines = []
            for s in getmodel.STARTERS:
                mark = "*" if s is best else " "
                lines.append(f" {mark}{s.key:<12} {s.size_mb / 1024:4.1f} GB  {s.license:<10} "
                             f"{s.repo}")
            self.out("## STARTER MODELS   * suits this machine\n" + "\n".join(lines))
            self.say(f"/get {best.key} downloads it from Hugging Face into "
                     f"{self.win.model_folders()[0]}. Nothing else is sent. /get NAME for "
                     "another; each one is small enough for an iGPU or a plain CPU.")
            return
        s = getmodel.by_key(arg)
        if s is None:
            self.out(f"No starter or /pick model called '{arg}'. /get and /pick list them.",
                     "error")
            return
        folder = self.win.model_folders()[0]
        if (folder / s.filename).exists():
            self.say(f"{s.filename} is already in {folder}. /model {s.filename[:-5]} uses it.")
            return
        if folder == llamacpp.DEFAULT_FOLDER:
            llamacpp.ensure_default_folder()
        self.say(getmodel.describe(s) + f" Downloading into {folder}...")
        shown = {"pct": -10}

        def progress(done, total):
            pct = int(100 * done / total) if total else 0
            if pct >= shown["pct"] + 10:
                shown["pct"] = pct
                self.win.bridge.call.emit(lambda: self.out(
                    f"  {done / 1e6:,.0f} of {total / 1e6:,.0f} MB ({pct}%)", "note"))

        report: dict = {}

        def done(result):
            if isinstance(result, Exception):
                self.out(f"Download failed: {result}. Run /get {s.key} again to resume.",
                         "error")
                return
            self.win.note_download(result, report)
            self.say(f"Saved {result}. Pick it with /model {Path(result).stem} or MODEL.")
            self.win._lm_models = None
            self.win.scan_models()
        self.win.run_bg(lambda: getmodel.download(s, folder, progress, report=report), done)

    def cmd_experts(self, arg: str) -> None:
        a = arg.lower().strip()
        if a in ("on", "off"):
            self.win.experts_enabled = a == "on"
            self.say("The experts screen is " + ("on: CH4 reads the model file's header and "
                                                 "follows the engine's log." if a == "on" else
                                                 "off: no headers are read and the engine's log "
                                                 "is not followed for it."))
        self.win.term.show_channel("experts")
        self.win.term.refresh_page("experts")

    def cmd_testlog(self, arg: str) -> None:
        verb, _, notes = arg.partition(" ")
        verb = verb.lower()
        machine = benchmark.machine_name(self.win.hw)
        distro = self.win.hw.distro or "unknown OS"
        if verb in ("ok", "fail", "partial"):
            testlog.record(__version__, machine, distro, verb, notes,
                           engine=self.win.engine_name())
            self.say(f"Logged: Phosphor {__version__} on {machine}, {distro}: {verb}"
                     + (f" ({notes})" if notes else "") + f". The log is {testlog.PATH}.")
            self.win._refresh_pages()
            return
        if verb == "list":
            self.out("## TEST LOG\n" + "\n".join(testlog.matrix()))
            return
        st = testlog.status(machine, distro)
        if st:
            self.say(f"Last logged here: Phosphor {st['phosphor']} on {st['date']}: "
                     f"{st['result']}" + (f" ({st['notes']})" if st.get("notes") else "")
                     + ". /testlog list shows every machine.")
        else:
            self.say(f"Nothing logged yet for {machine} on {distro}.")
        self.say("After trying this version: /testlog ok, /testlog partial NOTES or "
                 "/testlog fail NOTES. The machines and distributions to cover are in "
                 "docs/HARDWARE.md.")

    # ------------------------------------------------------------ the guided first run
    def cmd_start(self, arg: str) -> None:
        g = self.win.guide
        a = arg.lower().strip()
        if a == "reset":
            g.reset()
            self.say("The guide starts over.")
        elif a == "off":
            g.set_off(True)
            self.say("The guide is off: no more nudges. /start turns it back on.")
            return
        else:
            g.set_off(False)
        # a model may already be there (from LM Studio, /get on the command line...)
        if any(p.is_folder for p in self.win.known_profiles()) or self._folder_has_models():
            g.mark("model_found")
        if self.win.engine.profile is not None and self.win.engine.profile.is_folder \
                and self.win.server_online():
            g.mark("folder_model_ready")
        head = "## START HERE" if not g.done else "## YOUR FIRST RUN"
        self.out(head + "\n" + "\n".join(g.checklist()))
        step = g.current()
        if step is None:
            self.say("All seven done: you have run a model on your own machine, seen where "
                     "it lives and measured it. Next ideas: /compare 1 2 puts two models "
                     "side by side, /card makes a picture of your benchmark to share, and "
                     "/testlog ok records that this version works here.")
            return
        self._show_step(step)

    def _folder_has_models(self) -> bool:
        for f in self.win.model_folders():
            try:
                if f.is_dir() and any(f.rglob("*.gguf")):
                    return True
            except OSError:
                pass
        return False

    def _show_step(self, step) -> None:
        title, why, how = self.win.guide.step_text(step)
        self.out(f"## {title}")
        self.say(why)
        self.out(wrap("▸ " + how, self.width), "note")

    def guide_event(self, event: str) -> None:
        """Something happened that may finish a step of /start: say so, and what's next."""
        g = getattr(self.win, "guide", None)
        if g is None:
            return
        was_on = g.active
        before = g.current()
        hits = g.mark(event)
        if not hits or not was_on:
            return
        for step in hits:
            n = firstrun.STEPS.index(step) + 1
            self.out(f"✓ STEP {n} DONE: {step.title}", "note")
        nxt = g.current()
        if nxt is None:
            self.say("That was the last step of /start. You now know more about running AI "
                     "locally than most people who use it. /compare and /card are next if "
                     "you want them.")
        elif nxt is not before:  # the same step again would only repeat itself
            self._show_step(nxt)

    # ------------------------------------------------------------ bringing models over
    def cmd_import(self, arg: str) -> None:
        verb = arg.lower().strip()
        if verb == "undo":
            batch, rows = importer.last_batch()
            if not rows:
                self.out("No import to undo.", "note")
                return

            def done(res):
                if isinstance(res, Exception):
                    self.out(f"Undo failed: {res}", "error")
                    return
                self.say(f"Put back {res['restored']} file(s) from import {res['batch']}."
                         + (f" Problems: {'; '.join(res['failed'][:3])}" if res["failed"]
                            else ""))
                self.win._lm_models = None
                self.win.scan_models()
            self.out(f"Undoing import {batch} ({len(rows)} files)...", "note")
            self.win.run_bg(importer.undo, done)
            return
        mode = verb if verb in importer.MODES else ""
        folder = self.win.model_folders()[0]
        self.out("Looking in LM Studio's and Alpaca's folders...", "note")

        def found(result):
            if isinstance(result, Exception):
                self.out(f"Could not look: {result}", "error")
                return
            if not result:
                self.say("No LM Studio or Alpaca models found. LM Studio keeps them in "
                         "~/.lmstudio/models, Alpaca in ~/.var/app/com.jeffser.Alpaca/data/"
                         ".ollama. For another place: phosphor --import all --from PATH in a "
                         "terminal.")
                return
            pl = importer.plan(result, folder, mode or "move")
            text = [l.replace(str(Path.home()), "~") for l in importer.describe(pl)]
            self.out("## IMPORT" + ("" if mode else "   (a dry run: nothing is touched)")
                     + "\n" + "\n".join(text))
            if not mode:
                self.say("/import move moves them (LM Studio and Alpaca lose them), /import "
                         "link shares the same files at no extra space (same drive only), "
                         "/import copy duplicates them. /import undo reverses the last one. "
                         "The MODEL window's ⇄ IMPORT lets you tick which ones.")
                return
            if pl.problems or not pl.count:
                return

            def ran(res):
                if isinstance(res, Exception):
                    self.out(f"Import failed: {res}", "error")
                    return
                self.say(f"Done: {res['done']} model(s) now in {folder}. They are under the "
                         "PHOSPHOR tab in MODEL (or /model). /import undo puts them back."
                         + (f" Problems: {'; '.join(res['failed'][:3])}" if res["failed"]
                            else ""))
                self.win._lm_models = None
                self.win.scan_models(then=lambda: self.guide_event("model_found"))
            self.win.run_bg(lambda: importer.run(
                pl, progress=lambda m: self.win.bridge.call.emit(lambda: self.out("  " + m,
                                                                                  "note"))),
                ran)
        self.win.run_bg(lambda: importer.find("all"), found)

    def cmd_llama(self, arg: str) -> None:
        """/llama: the llama.cpp build in use, the archive; update, use, archive, check."""
        words = arg.split()
        verb = words[0].lower() if words else ""
        if verb in ("update", "latest", "newest"):
            self.llama_job("latest")
            return
        if verb in ("use", "switch") and len(words) > 1:
            self.llama_job(words[1])
            return
        if verb in ("archive", "keep", "backup"):
            cur = next((b for b in llamabuilds.installed() if b.current), None)
            tag = words[1] if len(words) > 1 else (cur.tag if cur else "")
            if not tag:
                self.out("No llama.cpp build to keep yet. /llama archive b12017 names one.",
                         "error")
                return
            self.llama_job(tag, archive_only=True)
            return
        if verb in ("check", "settings", "window", "builds") \
                and not howinstalled.fetches_engines():
            self.say(howinstalled.no_downloads_text() + "There are no llama.cpp releases "
                     "to check for or keep: the system's package brings it. /llama shows "
                     "the one in use.")
            return
        if verb == "check":
            what = words[1].lower() if len(words) > 1 else "now"
            if what in ("on", "off"):
                llamabuilds.set_check(what == "on")
                self.say("Phosphor will " + ("ask github.com once a day whether a newer "
                                              "llama.cpp is out, and tell you; it never "
                                              "installs anything by itself."
                                              if what == "on" else
                                              "not check for newer llama.cpp releases."))
            else:
                self.win.check_llama_release(manual=True)
            return
        if verb in ("settings", "window", "builds"):
            self.win.open_engine_settings()
            return
        if verb == "install" and len(words) > 1:  # another kind of build (0.19.2)
            kind = words[1].lower()
            if kind not in ("rocm", "vulkan", "cuda", "cpu", "auto"):
                self.out("/llama install rocm, vulkan, cuda, cpu or auto.", "error")
                return
            if kind == "rocm":
                from .. import rocm
                st = rocm.status()
                if not st.agents:
                    self.out("No AMD card with ROCm's compute driver here, so the ROCm build "
                             "would find nothing to run on. /llama install vulkan works on "
                             "any card.", "error")
                    return
                if st.missing:  # say so before a 300 MB download that can't start
                    self.out("## ROCm isn't installed yet\n" + "\n".join(
                        "  " + ln for ln in st.lines()) + "\nInstall it, then /llama install "
                        "rocm again.", "error")
                    return
                for ln in st.lines():
                    if "can't open /dev/kfd" in ln or "no safe stand-in" in ln:
                        self.say(ln)
            cur = next((b for b in llamabuilds.installed() if b.current), None)
            self.llama_job(cur.tag if cur else "pinned", backend=kind)
            return
        if verb:
            self.out("Use /llama, /llama update, /llama use b12017, /llama use pinned, "
                     "/llama install rocm|vulkan|cuda|cpu, /llama archive, /llama check "
                     "on|off|now or /llama settings.", "error")
            return
        # read off the window's thread: the archive and your models may be on a drive
        # that is asleep, or on a NAS, and the window must not wait for it to wake
        profiles = list(self.win.known_profiles())

        def show(lines):
            if isinstance(lines, Exception):
                self.out(f"/llama: could not read the builds: {lines}", "error")
                return
            self._llama_text(lines)
        self.win.run_bg(lambda: self.llama_summary(profiles), show)

    def _llama_text(self, lines: list[str]) -> None:
        self.out("## LLAMA.CPP   Phosphor's own engine\n" + "\n".join(lines)
                 + "\nllama.cpp ships a new release almost every day; support for a new "
                 "model architecture arrives in one of them. Every release Phosphor downloads "
                 "is kept in your archive with its source code, so you can go back or rebuild "
                 "with no internet. /llama settings opens all of this in a window.", "help")

    def llama_summary(self, profiles=None) -> list[str]:
        """Reads the disk (builds, archive, each model's status): call it off the window's
        thread, with the profiles read on it."""
        exe = llamacpp.server_binary(self.win.cfg)
        builds = llamabuilds.installed()
        cur = next((b for b in builds if b.current), None)
        pin = llamabuilds.pinned()
        kept = {k.tag: k for k in llamabuilds.archived()}
        lines = []
        if exe:
            lines.append(f"  in use     {cur.label if cur else llamacpp.build_of(exe) or 'a llama-server'}"
                         f"   {exe}")
        else:
            lines.append("  in use     none: run install.sh (it fetches llama.cpp)")
        if pin:
            lines.append(f"  pinned     {pin}   the release this Phosphor was tested with")
        for b in builds:
            if not b.current:
                lines.append(f"  also here  {b.label}   /llama use {b.tag}")
        kept_builds = llamabuilds.kept_builds()
        if kept_builds:
            lines.append(f"  kept       {llamacpp_home(llamabuilds.builds_root())}   older builds,"
                         " ready to run (never deleted by Phosphor)")
            for k in kept_builds:
                lines.append(f"    {k.label:<22} {k.size_text:>7}   /llama use {k.tag}")
        root = llamabuilds.archive_root()
        if kept:
            lines.append(f"  archive    {llamacpp_home(root)}")
            for k in kept.values():
                lines.append(f"    {k.tag:<9} {', '.join(k.backends) or 'source only':<18} "
                             f"{'source ✓' if k.source else 'no source'}   {k.size_text}")
        else:
            lines.append(f"  archive    empty ({llamacpp_home(root)}): /llama archive keeps "
                         "a copy of the build in use")
        if cur and cur.tag not in kept:
            lines.append(f"  ! {cur.tag}, the build in use, isn't in your archive yet: "
                         "/llama archive keeps a copy (and its source)")
        state = llamabuilds.check_state()
        lines.append("  checking   " + ("once a day for newer releases (/llama check off)"
                                        if state.get("enabled") else
                                        "off: Phosphor never asks the internet by itself "
                                        "(/llama check on)"))
        marks = {}
        for p in (self.win.known_profiles() if profiles is None else profiles):
            v = compat.check_profile(p, exe)
            if v:
                marks[v.short] = marks.get(v.short, 0) + 1
        if marks:
            lines.append("  marked     " + ", ".join(f"{n} {k}" for k, n in marks.items()))
        return lines

    def llama_job(self, tag: str, archive_only: bool = False, listener=None,
                  backend: str | None = None) -> bool:
        """Run get-llama.sh in the background: switch to `tag` (or only archive it). Its
        lines go to CH2 and to `listener` (the settings window)."""
        win = self.win
        if not howinstalled.fetches_engines():
            # a distribution's package: its llama.cpp comes from the distribution
            self.say(howinstalled.no_downloads_text() + "llama.cpp comes from the "
                     f"{howinstalled.engine_package()} package and updates with the system "
                     f"(sudo dnf upgrade {howinstalled.engine_package()}). /llama shows the "
                     "one in use.")
            return False
        if getattr(win, "_llama_job", None) is not None:
            self.say("A llama.cpp job is already running.")
            return False
        if tag not in ("latest", "pinned") and not re.match(r"^[bv][0-9][0-9.]*$", tag):
            self.out(f"'{tag}' isn't a llama.cpp release name (like b12017), 'pinned' or "
                     "'latest'.", "error")
            return False
        builds = llamabuilds.installed()
        cur = next((b for b in builds if b.current), None)
        backend = backend or llamabuilds.backend_arg(cur)
        before = cur.label if cur else ""
        what = "keeping a copy of" if archive_only else "switching to"
        # Swapping the engine under a running model can crash it, and the new build's
        # checks need the graphics memory it holds: unload first, load it again after.
        # Only keeping a copy (archive) touches nothing that runs.
        srv = llamacpp.current
        prof = win.engine.profile
        reload = (prof if (not archive_only and prof is not None and prof.is_folder
                           and srv is not None and srv.running
                           and getattr(win, "_unloaded", None) is None) else None)
        self.out(f"$ get-llama.sh {backend}   {what} release {tag}   (the build in use stays "
                 "until a new one works; HUSH stops it)", "help")
        if reload is not None:
            self.say(f"Unloading {reload.name} first, so the engine can be swapped safely. It "
                     "loads again when this is done.")
        cancel = threading.Event()
        win._llama_job = cancel

        def line(text):
            def show(t=text):
                self.out(t, "note")
                if listener is not None:
                    listener(t)
            self.win.bridge.call.emit(show)

        def run():
            if not archive_only and llamacpp.stop_current():
                self.win.bridge.call.emit(lambda: (setattr(win, "_server_model", None),
                                                   win._poll_server()))
            rc = llamabuilds.run(tag, backend, line, cancel, archive_only=archive_only)
            self.win.bridge.call.emit(lambda: self._llama_done(rc, before, archive_only,
                                                               listener, reload))
        threading.Thread(target=run, daemon=True).start()
        return True

    def _llama_done(self, rc: int, before: str, archive_only: bool = False,
                    listener=None, reload=None) -> None:
        win = self.win
        win._llama_job = None
        cur = next((b for b in llamabuilds.installed() if b.current), None)
        now = cur.label if cur else "?"
        if listener is not None:
            listener(None)  # finished: the window refreshes its list
        if rc != 0:
            self.out("Nothing was changed." if archive_only else
                     f"llama.cpp was not changed: still {before or now}.", "error")
            if reload is not None:
                self.say(f"Loading {reload.name} again on the build you had...")
                win.switch_model(reload)
            return
        if archive_only:
            self.say("Kept in your archive. /llama shows what is there.")
            return
        if now == before:
            self.say(f"You already have it: llama.cpp {now}.")
        else:
            self.say(f"llama.cpp is now {now} (was {before or 'none'}). Models marked ✗ for "
                     "the old build get a fresh try. /llama use goes back if anything "
                     "misbehaves; older builds are kept in "
                     f"{llamacpp_home(llamabuilds.builds_root())}.")
        if reload is not None:
            self.say(f"Loading {reload.name} again" + ("..." if now == before else
                                                       " on the new build..."))
            win.switch_model(reload)
        win.scan_models()

    # old name, kept for anything that still calls it
    def _llama_switch(self, tag: str) -> None:
        self.llama_job(tag)

    def cmd_engines(self, arg: str) -> None:
        words = [w.lower().replace("-", "").replace(" ", "") for w in arg.split()]
        alias = {"lm": "lmstudio", "lmstudio": "lmstudio", "phosphor": "phosphor",
                 "llamacpp": "phosphor", "folder": "phosphor", "strata": "strata",
                 "other": "other"}
        if words == ["all"]:
            models.set_sources(list(models.ENGINES))
        elif words == ["reset"]:
            models.set_sources(None)
        elif words:
            want = [alias[w] for w in words if w in alias]
            if not want:
                self.out("Engines are phosphor, lmstudio, strata and other.", "error")
                return
            models.set_sources(want)
        on = models.sources(self.win.cfg)
        from .picker import strata_installed
        have = {"phosphor": bool(llamacpp.server_binary(self.win.cfg)),
                "lmstudio": bool(models.lms_bin()), "strata": strata_installed(),
                "other": True}
        lines = []
        for k in models.ENGINES:
            state = "on" if k in on else "off"
            note = {"phosphor": "always on: your models folder",
                    "other": "servers from config.toml"}.get(k, "installed" if have[k]
                                                             else "not installed")
            lines.append(f"  {models.ENGINE_LABEL[k]:<10} {state:<4} {note}")
        self.out("## ENGINES\n" + "\n".join(lines))
        if words:
            self.say("MODEL shows only these now. /engines all shows everything again.")
            self.win._lm_models = None
            self.win.scan_models()
        else:
            self.say("/engines phosphor shows only your own folder; /engines phosphor "
                     "lmstudio adds LM Studio; /engines all for everything.")

    # ------------------------------------------------------------ why is it slow
    def cmd_doctor(self, arg: str) -> None:
        win = self.win
        engine = win.engine_name()
        prof = win.engine.profile
        lm = win.cfg["lmstudio"]

        def gather():
            live = hardware.query_gpus()
            loaded = []
            if engine != "lmstudio":
                try:
                    entries = models.rest_models(lm["url"], lm.get("api_key", "")) or []
                    loaded = [e for e in entries if e.get("loaded")]
                except Exception:
                    loaded = []
            strata = engine != "strata" and models.server_ids(
                win.cfg["strata"]["url"], timeout=1.0) is not None
            return live, loaded, strata, doctor.on_battery()

        def done(result):
            if isinstance(result, Exception):
                live, loaded, strata, battery = [], [], False, None
            else:
                live, loaded, strata, battery = result
            info, pl, rep = win._placement()
            exe = llamacpp.server_binary(win.cfg)
            last = dict(win._last_turn)
            bench = {}
            if win._last_bench:
                from .. import bench as benchmark
                bench = benchmark.summarise(win._last_bench)
            d = {"engine": engine, "model": win.current_model_name(),
                 "size_gb": prof.size_gb if prof else 0, "quant": prof.quant if prof else "",
                 "is_moe": bool(info is not None and not info.error and info.is_moe),
                 "hw": win.hw, "live_gpus": live, "placement": pl, "report": rep,
                 "n_ctx": rep.n_ctx if rep is not None else win.context_limit(),
                 "backend": llamacpp.backend_of(exe) if exe and engine == "llamacpp" else "",
                 "device": prof.device if prof is not None and prof.is_folder else "",
                 "last": last, "bench": bench, "battery": battery,
                 "lmstudio_loaded": loaded, "strata_running": strata,
                 "thinks": bool(prof.thinks if prof else False)}
            if d["backend"] == "rocm":
                from .. import rocm
                d["rocm"] = rocm.status()
            findings = doctor.diagnose(d)
            head = (win.current_model_name() or "no model") + (
                f" on {win.device_label()}" if win.device_label() else "")
            self.out("\n".join(doctor.report_lines(findings, self.width, head)))
            if not win._last_bench and engine not in ("none",):
                self.say("Tip: /bench full first gives the doctor the PCIe link, power and "
                         "temperature to look at too.")
            self.guide_event("doctor")
        self.out("Examining the model, the engine and the hardware...", "note")
        win.run_bg(gather, done)

    # ------------------------------------------------------------ side by side
    def cmd_compare(self, arg: str) -> None:
        win = self.win
        if getattr(win, "_comparing", False):
            self.out("A compare is already running. Ctrl+C stops it.", "note")
            return
        if not win.models_scanned():
            self.out("Looking through your models...", "note")
            win.scan_models(then=lambda: self.cmd_compare(arg))
            return
        picks_text, _, prompt = arg.partition("--")
        prompt = prompt.strip()
        words = picks_text.split()
        profiles = win.known_profiles()
        if len(words) < 2:
            self.out("## COMPARE\nThe same question to two (or three) models, one after the "
                     "other, with the speeds and answers side by side.")
            self.say("/compare 1 2 uses the numbers from /model; /compare 1 2 -- your own "
                     "question asks that instead of the standard one. 'this' means the model "
                     "in use. Each model loads in turn, so it takes a minute.")
            return
        picks = []
        for w in words[:3]:
            p = None
            if w.lower() in ("this", "current", "now") and win.engine.profile is not None:
                p = win.engine.profile
            elif w.isdigit() and 1 <= int(w) <= len(profiles):
                p = profiles[int(w) - 1]
            else:
                hits = [x for x in profiles if w.lower() in x.name.lower()]
                p = hits[0] if len(hits) == 1 else None
            if p is None:
                self.out(f"No single model matches '{w}'. /model lists them with numbers.",
                         "error")
                return
            picks.append(p)
        if len({p.name for p in picks}) < len(picks):
            self.out("Pick different models (the same one twice compares nothing).", "error")
            return
        prompt = prompt or compare_prompt()
        from .. import bench as benchmark
        original = win.engine.profile
        cancel = threading.Event()
        win._comparing = True
        win._compare_cancel = cancel
        win.engine.cancel()
        win.model_btn.setEnabled(False)
        self.out(f"$ compare {' vs '.join(p.name for p in picks)}", "help")
        self.out(wrap("question: " + prompt, self.width, "  "), "help")
        self.say("Each model loads in turn (graphics memory is freed between them), "
                 "temperature 0, thinking off where it can be. Ctrl+C stops.")
        machine = benchmark.machine_name(win.hw)

        def work():
            return compare.run(picks, prompt, win.cfg, win.hw, win.bridge.info.emit, cancel,
                               on_line=win.bridge.engine_line.emit,
                               monitor_factory=win.engine.monitor_factory)

        def done(results):
            win._comparing = False
            win.model_btn.setEnabled(True)
            if isinstance(results, Exception):
                self.out(f"compare failed: {results}", "error")
                results = []
            if results:
                compare.record(results, prompt, machine)
                self.out("## COMPARE\n" + "\n".join(compare.table_lines(results, self.width)))
                self.out("\n".join(compare.answer_lines(results, self.width)))
                self.say("Which answer is better is yours to judge. Saved to "
                         f"{compare.PATH}.")
            if cancel.is_set():
                self.out("compare stopped.", "note")
            # back to the model you were using
            if original is not None:
                win.switch_model(original, free_memory=True)
            elif win.no_model:
                pass
            else:
                win.switch_model(models.builtin_profile(win.cfg), free_memory=True)
        win.run_bg(work, done)

    # ------------------------------------------------------------ a picture to share
    def card_data(self) -> dict | None:
        """What the stats image shows, from the last benchmark; None when there is none."""
        from .. import bench as benchmark
        win = self.win
        result = win._last_bench
        if not result:
            return None
        s = benchmark.summarise(result)
        prof = win.engine.profile
        info, _, rep = win._placement()
        exe = llamacpp.server_binary(win.cfg)
        engine = win.engine_name()
        eng_text = {"llamacpp": f"llama.cpp ({llamacpp.backend_of(exe)})" if exe else
                    "llama.cpp", "lmstudio": "LM Studio", "strata": "Strata"}.get(engine,
                                                                                   engine)
        srv = llamacpp.current
        if engine == "llamacpp" and srv is not None and "draft-mtp" in (srv.cmd or []):
            n = srv.cmd[srv.cmd.index("--spec-draft-n-max") + 1] if "--spec-draft-n-max" \
                in srv.cmd else "?"
            eng_text += f" · MTP {n}"  # a benchmark with drafting isn't comparable without
        def hw_gpu(name: str):
            return next((g for g in win.hw.gpus if name and (g.short in name or name in g.name)),
                        None)
        gpu = hw_gpu(s.get("gpu") or "")
        used = s.get("gpus_used") or []
        pcie_now, pcie_max = s.get("pcie_now"), s.get("pcie_max")
        if len(used) > 1:  # a split model: every card it ran on, each with its memory
            parts = []
            for name in used:
                g = hw_gpu(name)
                parts.append(f"{g.short} {g.mem_text}" if g else name)
            gpu_text, gpu_mem = " + ".join(parts), ""
            each = [x for x in (s.get("pcie_each") or []) if x]
            if len(each) == len(used):  # each card's link, in the same order as the cards
                pcie_now, pcie_max = " + ".join(each), ""
        else:
            gpu_text = gpu.short if gpu else (s.get("gpu") or "")
            gpu_mem = gpu.mem_text if gpu else ""
        return {"model": result.get("model") or win.current_model_name(),
                "params": prof.params if prof else "", "quant": prof.quant if prof else "",
                "arch": (info.arch if info is not None and not info.error else "")
                or (prof.arch if prof else ""),
                "engine": eng_text, "build": llamacpp.build_of(exe) if exe and
                engine == "llamacpp" else "",
                "context": win.context_limit(), "mode": result.get("mode"),
                "runs": s.get("runs"), "tok_s": s.get("tok_s"),
                "prompt_tok_s": s.get("prompt_tok_s"), "first_token_s": s.get("first_token_s"),
                "counts": s.get("counts"),
                "gpu": gpu_text, "gpu_mem": gpu_mem,
                "pcie_now": pcie_now, "pcie_max": pcie_max,
                "power_avg": s.get("gpu_power_avg"), "temp_max": s.get("gpu_temp_max"),
                "cpu_util": s.get("cpu_util_avg"),
                "model_ram_gb": (rep.cpu_mb / 1024 if rep is not None and rep.cpu_mb
                                 else None),
                "layers_on_gpu": rep.layers_offloaded if rep is not None else None,
                "layers_total": rep.layers_total if rep is not None else None,
                "cpu": win.hw.cpu_short, "cpu_gen": win.hw.cpu_generation,
                "ram_gb": win.hw.ram_gb, "distro": win.hw.distro, "version": __version__}

    def save_card(self, path: Path) -> Path | None:
        """Draw the stats image to `path` (a .png), put it on the clipboard, remember the
        folder for next time, and say where it went."""
        from . import card as card_mod
        d = self.card_data()
        if d is None:
            self.out("No benchmark yet in this session: /bench or /bench full first (or "
                     "press ⤓ STATS IMAGE and let it run one).", "note")
            return None
        path = Path(path).expanduser()
        if path.suffix.lower() != ".png":
            path = path.with_name(path.name + ".png")
        try:
            path = card_mod.render(d, path)
        except OSError as exc:
            self.out(f"Could not save the stats image: {exc}", "error")
            return None
        card_mod.remember_dir(path.parent)
        try:
            from PySide6.QtGui import QImage
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setImage(QImage(str(path)))
            copied = " It is on the clipboard too, ready to paste."
        except Exception:
            copied = ""
        self.win.last_card = path
        self.say(f"Saved the stats image to {path}.{copied} It shows the model, the engine "
                 "and build, the settings and your hardware, so others can compare like "
                 "with like. No user or computer name is on it.")
        return path

    def cmd_card(self, arg: str) -> None:
        """/card saves to the usual folder (the last one used, else Downloads);
        /card pick asks where; /card ~/somewhere saves there."""
        from . import card as card_mod
        want = arg.strip()
        if want.lower() in ("pick", "as", "save", "choose", "where"):
            self.win.save_stats_image()
            return
        if not want:
            self.save_card(card_mod.card_dir() / card_mod.default_name())
            return
        target = Path(want).expanduser()
        if target.is_dir() or not target.suffix:
            if not target.exists():
                try:
                    target.mkdir(parents=True)
                except OSError as exc:
                    self.out(f"Could not make the folder {target}: {exc}", "error")
                    return
            target = target / card_mod.default_name()
        self.save_card(target)

    def cmd_save(self, arg: str) -> None:
        path = self.win.save_transcript(arg or None)
        if path is None:
            self.out("Nothing to save yet.", "note")
            return
        self.say(f"Saved to {path}")


def _cast_names() -> list[str]:
    from .. import cast
    return [m.name for m in cast.CAST]


def _story_library():
    from .. import story
    try:
        return story.library()
    except OSError:
        return []


def compare_prompt() -> str:
    """The standard /compare question: short, answerable by any chat model, with room
    for a difference in quality to show."""
    return ("In about 100 words, explain why the sky is blue to a curious ten-year-old, "
            "then give one everyday example of the same effect.")


def transcript_dir() -> Path:
    docs = Path.home() / "Documents"
    return docs / "Phosphor" if docs.is_dir() else DATA_DIR / "transcripts"


def transcript_markdown(entries: list[tuple[str, str]], model: str, persona: str) -> str:
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = [f"# Phosphor conversation, {when}", "",
           f"Model: {model or 'unknown'}" + (f" · personality: {persona}" if persona else ""),
           ""]
    for role, text in entries:
        if role == "user":
            out += [f"**You:** {text}", ""]
        elif role == "assistant":
            out += [f"**AI:** {text.strip()}", ""]
        elif role == "tool":
            out += [f"> {text}", ""]
        elif role == "file":
            out += [f"*Attached file: {text}*", ""]
        elif role == "stats":
            out += [f"<sub>{text}</sub>", ""]
    return "\n".join(out).rstrip() + "\n"

