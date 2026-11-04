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

from .. import __version__, getmodel, learn, llamacpp, models, testlog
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
  /bench [full|list] measure speed; full adds reading speed and hardware
  /gpu [n|all|cpu]   your graphics cards, or run the folder model on one
  /context [n]       context size for a folder model (0 = its default)
  /moe [n|all|0]     keep the first n layers' experts in system RAM
  /folder [add|open] your models folders, or add one
  /get [name]        download a small starter model into your folder
  /experts [on|off]  CH4, where the model's bytes live
  /testlog [ok|fail] record that this version works on this machine
  /decode [name]     explain a model name: 8B, A3B, Q4_K_M...
  /explain [term]    the glossary: token, context, quantization...
  /system            the hidden instructions the model gets
  /stats             this session in numbers
  /save              save the conversation as a Markdown file
  /copy [what]       the last answer; all, screen, raw, log or stats
  /raw [n]           what was really sent and streamed in the last exchange
  /tokens            the last reply split into the tokens it streamed as
  /forget            clear the model's memory of this chat
  /clear             clear this screen (Ctrl+L)
Alt+1..4 or the bezel buttons switch CH1 STRATA, CH2 CHAT, CH3 STATS and
CH4 EXPERTS. Tab completes. Up and Down recall. Ctrl+C stops an answer.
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

To start: press LAUNCH STRATA, or pick a model with /model. No model
yet? /get fetches a small one into ~/Phosphor/models; put any other
.gguf you download there too. Then type a question here and press
Enter, or hold F9 and talk.

CH3 (Alt+3) shows your machine and the numbers: speed, memory, the
PCIe link. CH4 (Alt+4) shows where a model's experts live: graphics
memory, system RAM or the disk, and what each costs per token.

Things to try:
  $ /fit                   which of your models fit, and how fast
  $ /persona coach         learn bash with a patient terminal coach
  $ /read ~/notes.txt      ask about your own files, privately
  $ /explain quantization  what Q4_K_M in a model's name means
  $ /bench full            measure your model's speed, properly
  $ /gpu                   your graphics cards and their PCIe links
/help lists every command. Tab completes them."""

COMMANDS = ["/help", "/tour", "/model", "/models", "/persona", "/temp", "/think", "/web",
            "/read", "/fit", "/bench", "/decode", "/explain", "/system", "/stats", "/save",
            "/forget", "/clear", "/copy", "/raw", "/tokens", "/gpu", "/context", "/moe",
            "/folder", "/get", "/experts", "/testlog"]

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
            "/bench": ["full", "list"],
            "/copy": ["all", "screen", "raw", "log", "stats"],
            "/gpu": ["all", "cpu", "auto"] + [str(g.index) for g in self.win.hw.gpus],
            "/moe": ["0", "all"],
            "/folder": ["add", "remove", "open", "scan"],
            "/get": [s.key for s in getmodel.STARTERS],
            "/experts": ["on", "off"],
            "/testlog": ["ok", "fail", "list"],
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
            self.say("CH3 (Alt+3) shows the board with reading speed, power and PCIe.")
            return
        if not self.win.server_online():
            self.out("No model is answering. Start one first (LAUNCH STRATA or /model).",
                     "error")
            return
        full = arg.lower() == "full"
        name = self.win.current_model_name()
        if full:
            self.out(f"$ bench --full {name}   {benchmark.FULL_RUNS} runs of "
                     f"{benchmark.MAX_TOKENS} tokens, a {benchmark.PROMPT_TOKENS_WANTED:,}-token "
                     "prompt, hardware sampled twice a second", "help")
        else:
            self.out(f"$ bench {name}   {benchmark.MAX_TOKENS} tokens, temperature 0, "
                     "thinking off   (/bench full for the whole picture)", "help")
        self.win.engine.run_bench("full" if full else "quick")

    def bench_done(self, result: dict) -> None:
        if result.get("error") and not result.get("runs"):
            self.out(f"bench failed: {result['error']}", "error")
            return
        if not result.get("tok_s"):
            self.out("bench: no tokens came back.", "error")
            return
        machine = benchmark.machine_name(self.win.hw)
        prof = self.win.engine.profile.name if self.win.engine.profile else "Strata"
        result["model"] = result.get("model") or self.win.current_model_name()
        s = benchmark.record(result, machine, prof, __version__, distro=self.win.hw.distro,
                             engine=self.win.engine_name(), device=self.win.device_label(),
                             context=self.win.context_limit())
        self.win._last_bench = result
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
        self.out(f"Saved to {benchmark.BENCH_PATH}. CH3 (Alt+3) has the full table.", "note")
        self.win._refresh_pages()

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
            srv = llamacpp.current
            text = srv.log_text() if srv is not None else ""
            if text:
                text = "$ " + llamacpp.shell_line(srv.cmd) + "\n" + text
            label = "llama-server's command line and log"
        elif what in ("stats", "experts"):
            name = "stats" if what == "stats" else "experts"
            render = self.win.term.page_render.get(name)
            raw = render(self.width + 2, 60) if render else ""
            import re as _re
            text = _re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw).replace("\r\n", "\n").strip()
            text = f"Phosphor {__version__} {name.upper()} page\n" + text if text else ""
            label = f"the {name.upper()} page as text"
        else:
            self.out("Use /copy, /copy all, /copy screen, /copy raw [n], /copy log or "
                     "/copy stats.", "error")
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
        if not a:
            lines = []
            for g in hw.gpus:
                kind = "integrated" if g.integrated else g.vendor.upper()
                pcie = f"PCIe {g.pcie}" if g.pcie else "PCIe unknown"
                bw = learn.gpu_bandwidth(g.name)
                lines.append(f"  {g.index}  {g.short:<26} {g.vram_mb / 1024:5.1f} GB  {kind:<10} "
                             f"{pcie}" + (f"  ~{bw:.0f} GB/s" if bw else ""))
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
            import subprocess
            try:
                subprocess.Popen(["xdg-open", str(folder)], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.say(f"Opened {folder}.")
            except OSError:
                self.say(f"The folder is {folder}.")
            return
        if verb == "scan":
            self.win._lm_models = None
            self.out("Scanning...", "note")
            self.win.scan_models(then=lambda: self.cmd_folder(""))
            return
        if not self.win.models_scanned():
            self.out("Scanning your folders and LM Studio's library...", "note")
            self.win.scan_models(then=lambda: self.cmd_folder(""))
            return
        found = [p for p in self.win.known_profiles() if p.is_folder]
        lines = []
        for f in self.win.model_folders():
            mine = [p for p in found if p.path.startswith(str(f) + "/")]
            state = f"{len(mine)} model{'s' if len(mine) != 1 else ''}" if f.is_dir() \
                else "does not exist yet"
            lines.append(f"  {f}   ({state})")
            for p in mine[:12]:
                lines.append(f"      {p.name:<40} {p.size_gb:5.1f} GB")
        exe = llamacpp.server_binary(self.win.cfg)
        engine = (f"llama-server: {exe} ({llamacpp.backend_of(exe)} build)" if exe else
                  "llama-server: not installed (run install.sh again)")
        self.out("## YOUR MODEL FOLDERS\n" + "\n".join(lines) + "\n  " + engine)
        self.say("Put .gguf files in a folder and /folder scan. /folder add PATH adds "
                 "another (Downloads, a big drive). /get fetches a small starter model. "
                 "Only run models from publishers you trust.")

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
            self.out(f"No starter '{arg}'. /get lists them.", "error")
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

        def done(result):
            if isinstance(result, Exception):
                self.out(f"Download failed: {result}. Run /get {s.key} again to resume.",
                         "error")
                return
            self.say(f"Saved {result}. Pick it with /model {Path(result).stem} or MODEL.")
            self.win._lm_models = None
            self.win.scan_models()
        self.win.run_bg(lambda: getmodel.download(s, folder, progress), done)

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

