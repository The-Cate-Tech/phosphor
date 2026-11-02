"""Slash commands typed at the CRT's CH2 prompt (or in the side input box).

They are deliberately shell-like: a name, maybe an argument, Tab to complete,
output printed on the screen. Getting comfortable here is a small first step
toward a real terminal.
"""

from __future__ import annotations

import difflib
import textwrap
import threading
from datetime import datetime
from pathlib import Path

from .. import __version__, learn, models
from .. import bench as benchmark
from ..config import DATA_DIR
from ..reader import ReadError, read_document
from ..trace import format_trace, last_pieces

HELP = """## PHOSPHOR COMMANDS
  /help              this list
  /tour              what all of this is, in two minutes
  /model [n|name]    list your models, or switch to one
  /persona [name]    plain, assistant, creative, teacher or coach
  /temp [0-2]        how adventurous the answers are
  /think [level]     none, low, medium or high (Strata)
  /web [on|off]      allow web lookups
  /read FILE         give the model a text, PDF or Word file
  /fit               which of your models fit in graphics memory
  /bench [list]      measure this model's speed, or show the board
  /decode [name]     explain a model name: 8B, A3B, Q4_K_M...
  /explain [term]    the glossary: token, context, quantization...
  /system            the hidden instructions the model gets
  /stats             this session in numbers
  /save              save the conversation as a Markdown file
  /copy [what]       the last answer; all, screen, or raw (for bug reports)
  /raw [n]           what was really sent and streamed in the last exchange
  /tokens            the last reply split into the tokens it streamed as
  /forget            clear the model's memory of this chat
  /clear             clear this screen (Ctrl+L)
Tab completes. Up and Down recall. Ctrl+C stops an answer.
Drag to select, Ctrl+Shift+C copies, right-click for more. Mouse wheel
or Shift+PgUp/PgDn scrolls back."""

TOUR = """## WELCOME TO PHOSPHOR
Everything here runs on this computer. What you type or say, and
everything the model answers, stays on it. The one exception is a
web lookup, and only while WEB is switched on.

Three parts work together:
  ears    Whisper turns your speech into text       /explain whisper
  brain   a language model writes the answer        /explain token
  voice   Piper reads the answer out loud           /explain tts

To start: press LAUNCH STRATA, or pick a model with /model. Then
type a question here and press Enter, or hold F9 and talk.

Things to try:
  $ /fit                   which of your models fit, and how fast
  $ /persona coach         learn bash with a patient terminal coach
  $ /read ~/notes.txt      ask about your own files, privately
  $ /explain quantization  what Q4_K_M in a model's name means
  $ /bench                 measure your model's speed
/help lists every command. Tab completes them."""

COMMANDS = ["/help", "/tour", "/model", "/models", "/persona", "/temp", "/think", "/web",
            "/read", "/fit", "/bench", "/decode", "/explain", "/system", "/stats", "/save",
            "/forget", "/clear", "/copy", "/raw", "/tokens"]

TEMPS = [(0.3, "steady and predictable: good for facts and code"),
         (0.8, "the usual balance"),
         (1.2, "loose and creative: good for stories, may wander"),
         (9.9, "very random: expect nonsense")]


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
        handler = getattr(self, "cmd_" + name[1:].replace("-", "_"), None)
        if handler is None:
            close = difflib.get_close_matches(name, COMMANDS, n=1)
            self.out(f"unknown command {name}"
                     + (f". Did you mean {close[0]}?" if close else ". Try /help."), "error")
            return True
        try:
            handler(arg)
        except Exception as exc:  # a command must never take the window down
            self.out(f"{name} failed: {type(exc).__name__}: {exc}", "error")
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
            "/think": ["none", "low", "medium", "high"],
            "/web": ["on", "off"],
            "/bench": ["list"],
            "/copy": ["all", "screen", "raw"],
            "/model": [p.name for p in self.win.known_profiles()],
            "/models": [p.name for p in self.win.known_profiles()],
            "/fit": [p.name for p in self.win.known_profiles()],
        }.get(name.lower())
        if name.lower() == "/read":
            return self._complete_path(name, arg)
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
    def cmd_help(self, arg: str) -> None:
        self.out(HELP)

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

    def cmd_think(self, arg: str) -> None:
        prof = self.win.engine.profile
        if prof is not None and not prof.reasoning:
            self.say("This model's thinking can't be switched from here. /explain reasoning")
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
            self.win.web_chk.setChecked(arg.lower() == "on")
        state = "on" if self.win.engine.tools_enabled else "off"
        self.say(f"Web lookups are {state}. "
                 + ("Searches go to DuckDuckGo, Wikipedia and vatican.va, and every query "
                    "is shown." if state == "on" else "Nothing leaves this machine."))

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
        active = self.win.engine.profile.name if self.win.engine.profile else "Strata"
        name_w = min(38, max(len(p.name) for p in profiles))
        lines = []
        for i, p in enumerate(profiles, 1):
            mark = "*" if p.name == active else " "
            star = "★" if p.source == "lmstudio" and p.uncensored_looking else " "
            name = p.name if len(p.name) <= name_w else p.name[: name_w - 1] + "…"
            size = f"{p.size_gb:5.1f} GB" if p.size_gb else "        "
            fit = self._fit_badge(p)
            lines.append(f"{i:>3} {mark}{star}{name:<{name_w}} {size}  {fit}")
        self.out("## YOUR MODELS   * in use   ★ uncensored-looking name\n" + "\n".join(lines)
                 + "\nSwitch with /model 2 or /model dolph. /fit explains the badges.")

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
        gpu = (" + ".join(f"{g.short} {g.vram_mb / 1024:.0f} GB" for g in hw.gpus)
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
        d = learn.decode(p.key or p.name, params=p.params, quant=p.quant, arch=p.arch)
        return learn.estimate_fit(p.size_gb, self.win.hw.gpus, self.win.hw.ram_gb,
                                  params_b=d.size_b, active_b=d.active_b)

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
            return
        if not self.win.server_online():
            self.out("No model is answering. Start one first (LAUNCH STRATA or /model).",
                     "error")
            return
        name = self.win.current_model_name()
        self.out(f"$ bench {name}   {benchmark.MAX_TOKENS} tokens, temperature 0, "
                 "thinking off", "help")
        self.win.engine.run_bench()

    def bench_done(self, result: dict) -> None:
        if result.get("error"):
            self.out(f"bench failed: {result['error']}", "error")
            return
        if not result.get("tok_s"):
            self.out("bench: no tokens came back.", "error")
            return
        machine = benchmark.machine_name(self.win.hw)
        prof = self.win.engine.profile.name if self.win.engine.profile else "Strata"
        result["model"] = result.get("model") or self.win.current_model_name()
        benchmark.record(result, machine, prof, __version__)
        first = result.get("first_token_s")
        self.out(f"  {result['tok_s']:.1f} tok/s"
                 + (f" · first word {first:.2f} s" if first is not None else "")
                 + f" · {result['tokens']} tokens in {result['seconds']:.1f} s", "help")
        board = benchmark.leaderboard(machine)
        if len(board) > 1:
            self.out("## SPEED BOARD\n" + "\n".join(
                benchmark.bar_lines(board, self.width, mark=result["model"])))
        self.out(f"Saved to {benchmark.BENCH_PATH}", "note")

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
        else:
            self.out("Use /copy, /copy all, /copy screen or /copy raw [n].", "error")
            return
        if not text:
            self.out("Nothing to copy yet.", "note")
            return
        self.win.term.copy_text(text)
        self.out(f"Copied {label}: {len(text):,} characters.", "note")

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

    def cmd_save(self, arg: str) -> None:
        path = self.win.save_transcript(arg or None)
        if path is None:
            self.out("Nothing to save yet.", "note")
            return
        self.say(f"Saved to {path}")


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

