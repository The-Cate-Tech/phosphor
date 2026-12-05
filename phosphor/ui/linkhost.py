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
                              for t in w.engine.toolbox.tools.values()]
                    if w.engine.tools_enabled else [],
                    "pictures": w._local_picture_queue() is not None}
        return self.on_gui(read)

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
            box.modes.update(eng.toolbox.modes)  # the desktop's ON/OFF/AUTO, as set now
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
                tools_prompt=lambda: engine_mod.date_prompt() + " "
                + engine_mod.tool_prompt(box.tools))
        return self.on_gui(build)

    def draw_picture(self, prompt: str, timeout: float = 1200):
        """(server thread) Draw with CH6 for a phone chat; the picture shows on the
        computer too, and the chat model is loaded again afterwards. Returns its path."""
        got: dict = {}
        done = threading.Event()

        def listener(kind, *args):
            if kind == "media":
                got["path"] = Path(args[0])
                done.set()
            elif kind == "failed":
                got["error"] = str(args[0]) if args else "the picture engine failed"
                done.set()
        self.on_gui(lambda: self.win.draw_in_chat(prompt, also=listener))
        if not done.wait(timeout):
            raise RuntimeError("the picture is taking too long; it will still appear on "
                               "the computer")
        if "error" in got:
            raise RuntimeError(got["error"])
        # the chat model comes back after the picture: wait for it, so the next message
        # from the phone has a model to answer it
        end = time.monotonic() + 600
        while time.monotonic() < end and not self.on_gui(self.win.server_online):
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
        out = []
        for p in self._profiles():
            v = compat.check_profile(p, exe) if p.is_folder else None
            out.append({"id": p.name, "object": "model", "owned_by": "phosphor",
                        "engine": "llamacpp" if p.is_folder else p.kind,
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
