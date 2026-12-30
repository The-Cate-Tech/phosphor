# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The window's side of Phosphor Link: what a paired phone sees and may do. The server
(link.py) runs on its own threads; anything that touches the window is handed to the GUI
thread and waited for."""

from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path

from .. import __version__, bench, compat, link, link_chats, llamacpp
from .. import engine as engine_mod
from ..tools import Toolbox
from . import theme


class WindowHost(link.Host):
    def __init__(self, win) -> None:
        self.win = win
        self.name = win.cfg.get("link", {}).get("name") or "Phosphor"
        self._tts_lock = threading.Lock()
        self._bench_lock = threading.Lock()

    # ------------------------------------------------------------ helpers
    def on_gui(self, fn, timeout: float = 30.0):
        """Run fn() on the GUI thread and return its result."""
        if threading.current_thread() is threading.main_thread():
            return fn()
        box: dict = {}
        done = threading.Event()

        def run():
            try:
                box["ok"] = fn()
            except BaseException as exc:
                box["err"] = exc
            done.set()
        self.win.bridge.call.emit(run)
        if not done.wait(timeout):
            raise link.LinkError(504, "the window didn't answer in time")
        if "err" in box:
            raise box["err"]
        return box.get("ok")

    def note(self, text: str) -> None:
        self.win.bridge.call.emit(lambda: self.win._note(f"LINK › {text}", theme.DIM))

    # ------------------------------------------------------------ status and models
    def status(self) -> dict:
        def read():
            w = self.win
            prof = w.engine.profile
            return {"model": {"id": prof.name if prof else (w.current_model_name() or ""),
                              "engine": w.engine_name(), "ready": w.server_online(),
                              "context": w.context_limit()},
                    "voice": {"transcribe": w.cfg["stt"]["backend"] != "none",
                              "speak": w.cfg["tts"]["backend"] != "none",
                              "whisper_loaded": w.engine.stt is not None},
                    "task": w.task, "machine": bench.machine_name(w.hw),
                    # 0.17.0: what a chat from the phone can use with this model
                    "thinking": link_chats.thinking_support(
                        getattr(w.engine.client, "think_switch", ""), prof),
                    "tools": [{"name": t.name, "label": t.label}
                              for t in w.engine.toolbox.tools.values()
                              if t.group != "app"]  # apps are for the desktop only
                    if w.engine.tools_enabled else [],
                    "pictures": w._local_picture_queue() is not None}
        st = self.on_gui(read)
        why = self.picture_problem()  # 0.18.1: the phone's 🖼 says why it can't
        st["pictures"], st["pictures_note"] = not why, why
        return st

    # ------------------------------------------------------------ chats (0.17.0)
    def turn_host(self):
        """What a phone chat is answered with: the loaded model on a connection of its
        own, a toolbox of its own with the desktop's tool settings, and CH6 for pictures.
        None when no model is loaded."""
        def build():
            w = self.win
            eng = w.engine
            if not w.server_online():
                return None
            box = Toolbox(w.cfg, getattr(eng.registry, "tools", None))
            # the desktop's ON/OFF/AUTO, as set now. The other Phosphor apps aren't in
            # this toolbox at all: they ask in a window on the computer, and the
            # person at the phone can't see it (docs/APPS.md)
            box.modes.update({n: m for n, m in eng.toolbox.modes.items() if n in box.all})
            prof = eng.profile
            settings = dict(eng.settings)
            can_draw = w._local_picture_queue() is not None

            def system_prompt(with_tools: bool) -> str:
                base = (settings.get("system_prompt") or "").strip()
                parts = [base] if base else []
                if base or with_tools:
                    parts.append(engine_mod.date_prompt())
                if with_tools:
                    parts.append(engine_mod.tool_prompt(box.tools))
                return " ".join(parts)
            return link_chats.TurnHost(
                client=eng.client.clone(), toolbox=box, settings=settings, profile=prof,
                max_tool_rounds=eng.max_tool_rounds,
                model=prof.name if prof else (w.current_model_name() or ""),
                engine=w.engine_name(), tools_enabled=eng.tools_enabled,
                _tools_supported=eng._tools_supported, _stops_supported=eng._stops_supported,
                _implicit_think=eng._implicit_think, _guard_noted=True,
                draw=self.draw_picture if can_draw else None, system_prompt=system_prompt,
                manual_help=getattr(eng, "manual_help", True),
                tools_prompt=lambda: engine_mod.date_prompt() + " "
                + engine_mod.tool_prompt(box.tools))
        return self.on_gui(build)

    def picture_problem(self) -> str:
        """Why the phone can't have a picture right now ("" when it can), said before
        anything starts, so the phone isn't left waiting on a question asked on CH6."""
        def check():
            w = self.win
            pics = w.pictures
            if pics.busy or pics._want:
                return "a picture is being drawn on the computer; try again when it's done"
            if w._local_picture_queue() is None:
                found = len(pics.picture_models())
                return ("there is no picture model on the computer: put one in the Phosphor "
                        "folder (CH6 says which work)" if found == 0 else
                        f"the computer has {found} picture models and none is chosen: pick "
                        "one under Picture models in the ⌬ model list")
            from .. import pictures
            if pictures.server_binary(w.cfg) is None:
                return ("the picture engine isn't installed on the computer yet: draw one "
                        "picture on CH6 there first (it offers the download)")
            return ""
        return self.on_gui(check)

    def draw_picture(self, prompt: str, timeout: float = 1200):
        """(server thread) Draw with CH6 for a phone chat; the picture shows on the
        computer too, and the chat model is loaded again afterwards if it had to make room.
        Returns its path."""
        got: dict = {"notes": []}
        done = threading.Event()

        def listener(kind, *args):
            if kind == "note" and args:
                got["notes"].append(str(args[0]))
            elif kind == "media":
                got["path"] = Path(args[0])
                done.set()
            elif kind == "failed":
                got["error"] = (str(args[0]) if args and args[0] else "") \
                    or (got["notes"][-1] if got["notes"] else "the picture engine failed")
                done.set()
        had_chat = self.on_gui(self.win.server_online)
        self.on_gui(lambda: self.win.draw_in_chat(prompt, also=listener))
        end = time.monotonic() + timeout
        while not done.wait(2.0):
            if time.monotonic() > end:
                raise RuntimeError("the picture is taking too long; it will still appear on "
                                   "the computer")
            # CH6 dropped it without a word to us (it asked a question on the computer,
            # or a part needs a sign-in): say what it last said instead of waiting
            pics = self.win.pictures
            idle = self.on_gui(lambda: not pics.busy and not pics._want)
            if idle and not done.is_set():
                raise RuntimeError((got["notes"][-1] if got["notes"] else
                                    "CH6 stopped without drawing it") +
                                   " (CH6 on the computer shows why)")
        if "error" in got:
            raise RuntimeError(got["error"])
        if had_chat:
            # the chat model comes back after the picture: wait for it, so the next
            # message from the phone has a model to answer it
            stop = time.monotonic() + 600
            while time.monotonic() < stop and not self.on_gui(self.win.server_online):
                time.sleep(1.0)
        return got["path"]

    def _profiles(self) -> list:
        w = self.win
        if not w.models_scanned():
            done = threading.Event()
            self.win.bridge.call.emit(lambda: w.scan_models(then=done.set))
            done.wait(60)
        return [p for p in w.known_profiles() if getattr(p, "kind", "") != "link"]

    def models(self) -> list[dict]:
        w = self.win
        exe = llamacpp.server_binary(w.cfg)
        cur = w.engine.profile
        if w._unloaded is not None or not w.server_online():
            cur = None  # UNLOAD keeps the profile for RELOAD, but nothing is in memory
        pics = w.pictures
        # compared as paths, not text: on Windows one may say C:/x and the other C:\\x
        picture_paths = {Path(x.path) for x in self.on_gui(pics.picture_models)}
        drawing_with = Path(pics.model) if pics.model is not None else None
        out = []
        for p in self._profiles():
            if p.path and Path(p.path) in picture_paths:
                # 0.18.1: a picture model is CH6's, not the chat's: "loading" one from the
                # phone chooses it for 🖼, and the chat model stays where it is
                out.append({"id": p.name, "object": "model", "owned_by": "phosphor",
                            "engine": "pictures", "kind": "picture",
                            "loaded": drawing_with == Path(p.path),
                            "size_gb": p.size_gb or None, "params": p.params or None,
                            "quant": p.quant or None, "license": getattr(p, "license", "") or None,
                            "runs": True, "note": "draws pictures (CH6)"})
                continue
            v = compat.check_profile(p, exe) if p.is_folder else None
            out.append({"id": p.name, "object": "model", "owned_by": "phosphor",
                        "engine": "llamacpp" if p.is_folder else p.kind, "kind": "chat",
                        "loaded": cur is not None and p.name == cur.name,
                        "size_gb": p.size_gb or None, "params": p.params or None,
                        "quant": p.quant or None, "license": getattr(p, "license", "") or None,
                        "runs": v is None or not (v.blocks or v.kind in ("crashed", "failed")),
                        "note": v.short if v else ""})
        return out

    def load(self, model_id: str, timeout: float = 900) -> str:
        w = self.win
        prof = next((p for p in self._profiles() if p.name == model_id), None)
        if prof is None:
            raise link.LinkError(404, f"no model called {model_id!r} (GET /v1/models)")
        if w.engine.profile is not None and w.engine.profile.name == prof.name \
                and w.server_online():
            return prof.name
        if any(str(x.path) == str(prof.path) for x in self.on_gui(w.pictures.picture_models)):
            # a picture model: CH6 draws with it from now on. Nothing loads until the
            # first picture (the engine starts then), so this returns at once; before
            # 0.18.1 the phone waited for a chat model that never came
            def choose():
                w.pictures.open_model(prof.path, prof.arch, getattr(prof, "family_hint", ""),
                                      show=False)
                return w.pictures.plan is not None
            if not self.on_gui(choose):
                raise link.LinkError(422, f"Phosphor doesn't know how to run {prof.name} "
                                          "(CH6 on the computer says why)")
            self.note(f"{prof.name} is CH6's picture model now (chosen from a paired device)")
            return prof.name
        got: dict = {}
        done = threading.Event()

        def hook(profile, model_id_):
            if profile is not prof:
                w._model_hooks.append(hook)
                return
            got["id"] = model_id_
            done.set()

        def go():
            w._model_hooks.append(hook)
            w.switch_model(prof)
        self.on_gui(go)
        if not done.wait(timeout):
            raise link.LinkError(504, "the model is still loading; check /v1/link")
        if got.get("id") is None:
            raise link.LinkError(500, f"{prof.name} did not load (the computer's CH1 log "
                                      "says why)")
        return prof.name

    def unload(self, timeout: float = 60) -> str:
        got: dict = {}
        done = threading.Event()

        def finished(name):
            got["name"] = name
            done.set()

        def go():
            if not self.win.unload_model(then=finished, reason="(asked for by a paired "
                                                                 "device)"):
                done.set()
        self.on_gui(go)
        if not done.wait(timeout):
            raise link.LinkError(504, "the model is still unloading; check /v1/link")
        if not got.get("name"):
            raise link.LinkError(409, "nothing Phosphor can unload is loaded (CH2 on the "
                                      "computer says why)")
        return got["name"]

    def chat_target(self) -> tuple[str, str, str]:
        def read():
            w = self.win
            if not w.server_online():
                return "", "", ""
            c = w.engine.client
            return c.base, c.model or w.current_model_name(), getattr(c, "api_key", "") or ""
        return self.on_gui(read)

    # ------------------------------------------------------------ voice
    def transcribe(self, samples) -> str:
        eng = self.win.engine
        if self.win.cfg["stt"]["backend"] == "none":
            raise link.LinkError(503, "speech to text is switched off on the computer")
        if eng.stt is None:
            eng.load_models(need_stt=True)
            end = time.monotonic() + 180
            while eng.stt is None and time.monotonic() < end:
                if getattr(eng, "_stt_failed", False):
                    break
                time.sleep(0.2)
        if eng.stt is None:
            raise link.LinkError(503, f"Whisper isn't ready ({eng.stt_error or 'loading'})")
        return eng.stt.transcribe(samples)

    def speak(self, text: str) -> tuple[bytes, int]:
        eng = self.win.engine
        if self.win.cfg["tts"]["backend"] == "none":
            raise link.LinkError(503, "the voice is switched off on the computer")
        from ..textproc import clean_for_speech
        with self._tts_lock:
            if eng.tts is None:
                try:
                    eng.tts = eng.registry.make_tts(self.win.cfg)
                except Exception as exc:
                    raise link.LinkError(503, f"the voice couldn't load: {exc}") from exc
            return eng.tts.synthesize(clean_for_speech(text) or text)

    # ------------------------------------------------------------ bench
    def bench(self, mode: str) -> dict:
        if not self._bench_lock.acquire(blocking=False):
            raise link.LinkError(409, "a benchmark is already running")
        try:
            def target():
                w = self.win
                if not w.server_online():
                    return None
                return w.engine.client, w.engine.profile
            got = self.on_gui(target)
            if got is None:
                raise link.LinkError(503, "no model is loaded on the computer")
            client, prof = got
            self.note(f"benchmark ({mode}) asked for by a paired device")
            result = bench.measure(client, mode=mode, profile=prof,
                                   monitor_factory=self.win.engine.monitor_factory
                                   if mode == "full" else None,
                                   stamp=time.strftime("%H:%M:%S"))
            if not result.get("runs"):
                raise link.LinkError(500, result.get("error") or "no tokens came back")
            # the window records it, shows it on CH2 and keeps it for the stats image
            self.on_gui(lambda: self.win.commands.bench_done(dict(result)), timeout=30)
            return self.last_bench() or {}
        finally:
            self._bench_lock.release()

    def last_bench(self) -> dict | None:
        def read():
            d = self.win.commands.card_data()
            if not d:
                return None
            return {k: v for k, v in d.items() if isinstance(v, (str, int, float, type(None)))}
        return self.on_gui(read)

    def card_png(self) -> bytes | None:
        def draw():
            from . import card
            d = self.win.commands.card_data()
            if not d:
                return None
            with tempfile.TemporaryDirectory() as tmp:
                path = card.render(d, Path(tmp) / "card.png")
                return path.read_bytes()
        return self.on_gui(draw)


VERSION = __version__
