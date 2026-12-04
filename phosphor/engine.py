# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The voice loop: listen -> detect end of turn -> Whisper -> Strata -> speak.

No Qt in here, so it can be tested headless. The GUI passes in callbacks.

Pipeline threads:
  mic (Recorder)  ->  worker (STT + LLM stream)  ->  synth (TTS)  ->  player
Each turn gets an id; cancelling bumps the id and later stages drop stale work.
"""

from __future__ import annotations

import collections
import difflib
import json
import queue
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

import numpy as np

from . import bench as benchmark
from . import journal
from .audio import Player, Recorder
from .llm import StopUnsupported, StrataClient, ToolsUnsupported
from .models import persona_prompt
from .reader import approx_tokens
from .textproc import TURN_STOPS, SentenceChunker, TurnGuard, clean_for_speech
from .tools import Toolbox
from .vad import Endpointer, frame_rms

# states shown on the panel lamps
IDLE, LOADING, LISTENING, HEARING, TRANSCRIBING, THINKING, SEARCHING, SPEAKING = (
    "idle", "loading", "listening", "hearing", "transcribing", "thinking", "searching",
    "speaking")
BUSY = (TRANSCRIBING, THINKING, SEARCHING, SPEAKING)

TOOL_HINTS = {
    "web_search": "web_search for current events or anything that may have changed",
    "wikipedia": "wikipedia for background facts",
    "vatican_documents": "vatican_documents for official Catholic Church teaching such as "
                         "encyclicals, the Catechism and council documents",
    "read_page": "read_page to read a link from earlier results",
    "generate_image": "generate_image to draw a picture when the user asks for one",
}
LOOKUPS = ("web_search", "wikipedia", "vatican_documents", "read_page")


def tool_prompt(names) -> str:
    """What the model is told about the tools it is offered right now."""
    names = list(names)
    hints = [TOOL_HINTS[n] for n in names if n in TOOL_HINTS]
    others = [n for n in names if n not in TOOL_HINTS]
    if not hints and not others:
        return ""
    text = "You have tools. Use " + "; ".join(hints + others) + "."
    if any(n in LOOKUPS for n in names):
        text += (" When a question involves recent events, people in office, or documents "
                 "from the last few years, or anything you are not sure about, search before "
                 "answering instead of saying it does not exist. Say which source you used.")
    return text


TOOL_PROMPT = tool_prompt(LOOKUPS)  # the lookups, as older code and tests know them
# extra room for reasoning on top of the answer budget (strata.max_tokens)
# Sent (and not kept in the conversation) when the lookups for a question are used up.
ANSWER_NOW = ("That was the last lookup allowed for this question. Do not call any more "
              "tools. Answer my question now, in plain words, from the results above. If "
              "they don't settle it, say what you found and what is still unknown.")
ANSWER_NOW_AGAIN = ("No more lookups are possible, and a tool call will not be run. Write "
                    "your answer to my question now as ordinary text, using the results "
                    "you already have.")
THINK_BUDGET = {"none": 0, "low": 1500, "medium": 3000, "high": 4500}


def date_prompt(today: date | None = None) -> str:
    """Just the date, stated as a fact. (A note about training cutoffs made small models
    talk about being out of date or 'trapped'; the tool prompt covers recent events.)"""
    today = today or date.today()
    return f"Today's date is {today.strftime('%A, %d %B %Y')}."


# phrases Whisper is known to invent from silence or noise
PHANTOMS_ALWAYS = ("thanks for watching", "thank you for watching", "subtitles by",
                   "amara.org", "[blank_audio]", "(silence)", "[music]", "(music)", "♪")
PHANTOMS_AFTER_SPEECH = {"thank you", "thanks", "you", "bye", "okay", "ok"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _norm_words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


@dataclass
class Callbacks:
    state: Callable[[str], None] = lambda s: None
    level: Callable[[float, float], None] = lambda lvl, thr: None
    frame: Callable[[np.ndarray], None] = lambda f: None
    user_text: Callable[[str], None] = lambda t: None
    thought: Callable[[str], None] = lambda t: None
    answer: Callable[[str], None] = lambda t: None
    turn_done: Callable[[dict], None] = lambda stats: None
    error: Callable[[str], None] = lambda msg: None
    info: Callable[[str], None] = lambda msg: None
    tool_call: Callable[[str, dict], None] = lambda name, args: None
    mic_stopped: Callable[[], None] = lambda: None  # the recorder ended by itself
    tool_result: Callable[[str, str], None] = lambda name, result: None
    speech_frame: Callable[[np.ndarray], None] = lambda f: None
    bench_done: Callable[[dict], None] = lambda result: None


class VoiceEngine:
    def __init__(self, cfg: dict, registry, callbacks: Callbacks,
                 client: StrataClient | None = None,
                 recorder_factory=Recorder, player: Player | None = None,
                 toolbox: Toolbox | None = None) -> None:
        self.cfg = cfg
        self.registry = registry
        self.cb = callbacks
        s = cfg["strata"]
        self.client = client or StrataClient(s["url"], s.get("model", ""))
        v = cfg["voice"]
        self.endpointer = Endpointer(
            end_silence_ms=int(v["end_silence_ms"]),
            min_speech_ms=int(v["min_speech_ms"]),
            max_utterance_s=float(v["max_utterance_s"]),
            sensitivity=float(v["sensitivity"]),
        )
        self.speak_replies = bool(v["speak_replies"])
        self.speak_thoughts = bool(v["speak_thoughts"])
        self.barge_in = bool(v["barge_in"])
        self.max_thought_chars = int(v["max_thought_chars"])
        self.reasoning_effort = s.get("reasoning_effort") or None
        self.settings = dict(s)  # [strata] plus whatever the active profile overrides
        self.profile = None
        t = cfg.get("tools", {})
        self.tools_enabled = bool(t.get("enabled", True))
        self.max_tool_rounds = int(t.get("max_rounds", 3))
        self.announce_tools = bool(t.get("announce", True))
        self.toolbox = toolbox or Toolbox(cfg, getattr(registry, "tools", None))
        self._tools_supported = True

        self.stt = None
        self.tts = None
        self.history: list[dict] = []
        self._attachments: list = []  # files from /read, sent with the next question
        self._implicit_think = False  # the model's template opens <think> for it
        self._stops_supported = True
        self._guard_noted = False
        self._last_spoken = ""  # the last answer read aloud, to recognise its echo
        self._spoke_until = 0.0
        # the raw story of recent exchanges (requests, streamed pieces, what Phosphor
        # did about them) for /raw and /copy raw. Kept in memory only.
        self.traces: collections.deque = collections.deque(maxlen=20)
        # the tool calls and results behind the most recent answer, so a follow-up like
        # "read me what you found" still has them; older turns keep only plain Q&A
        self._last_tools: list[dict] = []
        self._last_tools_answer: dict | None = None
        self.monitor_factory = None  # () -> hardware.BenchMonitor, set by the window
        self.bench_mode = "quick"
        self.listening = False  # the VOICE switch
        self._state = IDLE
        self._lock = threading.RLock()
        self._load_lock = threading.Lock()
        self.stt_error: str | None = None
        self._stt_failed = False
        self._turn = 0
        self._cancel = threading.Event()
        self._ptt_frames: list[np.ndarray] | None = None

        self._recorder_factory = recorder_factory
        self._recorder = None
        self._silent_frames = 0
        self.player = player or Player(v["playback_cmd"],
                                       on_frame=lambda f: self.cb.speech_frame(f))
        self._jobs: queue.Queue = queue.Queue()
        self._speech: queue.Queue = queue.Queue()
        self._audio: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        for target in (self._worker_loop, self._synth_loop, self._play_loop):
            threading.Thread(target=target, daemon=True).start()

    # ---------------------------------------------------------------- state
    @property
    def state(self) -> str:
        return self._state

    def _set_state(self, state: str) -> None:
        with self._lock:
            self._state = state
        self.cb.state(state)

    def _rest_state(self) -> str:
        return LISTENING if self.listening else IDLE

    # ---------------------------------------------------------------- models
    def load_models(self, need_stt: bool = True, stt_cached_only: bool = False) -> None:
        """Load Whisper and the voice in the background (they take a few seconds).

        Calls are serialized: a second call waits for the first, then loads
        whatever is still missing. stt_cached_only (the preload at startup) loads
        Whisper only if its model is already on disk: starting Phosphor never
        downloads anything; the first time you talk does.
        """
        def run():
            with self._load_lock:
                want_stt = need_stt and self.stt is None
                if want_stt and stt_cached_only and not self._whisper_cached():
                    want_stt = False
                    self.cb.info(f"Whisper's '{self.cfg['stt']['model']}' model isn't "
                                 "downloaded yet: it is fetched from Hugging Face the first "
                                 "time you talk (F9 or VOICE).")
                want_tts = (self.tts is None and self.speak_replies
                            and self.cfg["tts"]["backend"] != "none")
                if not (want_stt or want_tts):
                    return
                with self._lock:
                    show = self._state in (IDLE, LISTENING)
                if show:
                    self._set_state(LOADING)
                if want_stt:
                    self._stt_failed = False
                    self.cb.info(f"Loading Whisper '{self.cfg['stt']['model']}'...")
                    try:
                        self.stt = self.registry.make_stt(self.cfg)
                        self.stt_error = None
                        where = getattr(self.stt, "where", "")
                        self.cb.info("Whisper ready" + (f" on {where}." if where else "."))
                        why = getattr(self.stt, "fallback_reason", "")
                        if why and "CPU" in where:
                            self.cb.info(f"Whisper is on the processor, not the graphics card: "
                                         f"{why[:160]}")
                    except Exception as exc:
                        self.stt_error = f"{type(exc).__name__}: {exc}"
                        self._stt_failed = True
                        self.cb.error(f"Whisper could not load: {self.stt_error}")
                if want_tts:
                    self.cb.info(f"Loading voice '{self.cfg['tts']['backend']}'...")
                    try:
                        self.tts = self.registry.make_tts(self.cfg)
                        note = getattr(self.tts, "fallback_note", "")
                        self.cb.info(f"Voice ready. {note}" if note else "Voice ready.")
                    except Exception as exc:
                        self.cb.error(f"Voice could not load: {type(exc).__name__}: {exc}")
                if self._state == LOADING:
                    self._set_state(self._rest_state())
        threading.Thread(target=run, daemon=True).start()

    def _whisper_cached(self) -> bool:
        if self.cfg["stt"].get("backend") != "faster-whisper":
            return True  # another speech engine: its own business
        try:
            from .plugins.stt_faster_whisper import is_cached
        except Exception:
            return True  # loading it will say what is wrong
        return is_cached(self.cfg)

    # ---------------------------------------------------------------- mic
    def set_listening(self, on: bool) -> bool:
        """The VOICE switch: continuous listening with automatic end-of-turn."""
        self.listening = on
        if on:
            if not self._ensure_mic():
                self.listening = False
                return False
            if self.stt is None:
                self.load_models()
            self.endpointer.reset()
            if self._state == IDLE:
                self._set_state(LISTENING)
        else:
            if self._state in (LISTENING, HEARING):
                self.endpointer.reset()
                self._set_state(IDLE)
        return True

    def _ensure_mic(self) -> bool:
        if self._recorder is not None:
            return True
        rec = self._recorder_factory(self._on_frame, self.cfg["voice"]["record_cmd"])
        rec.on_stop = lambda why, rec=rec: self._mic_stopped(rec, why)
        if not rec.start():
            self.cb.error(rec.error or "Microphone failed to start.")
            journal.add("error", "mic: " + (rec.error or "failed to start"))
            return False
        self._recorder = rec
        self._silent_frames = 0
        journal.add("note", "mic: started " + " ".join(getattr(rec, "command", [])[:1]))
        return True

    def _mic_stopped(self, rec, why: str) -> None:
        """The recording program ended by itself. Say so (it used to go dead silently),
        and forget it, so VOICE or F9 starts a new one."""
        if self._recorder is not rec:
            return
        self._recorder = None
        self._ptt_frames = None
        was_listening, self.listening = self.listening, False
        journal.add("error", "mic: " + why)
        self.cb.error(why + " Press VOICE or hold F9 to start it again; /bug has the detail.")
        self.cb.mic_stopped()
        if was_listening or self._state in (LISTENING, HEARING):
            self.endpointer.reset()
            self._set_state(IDLE)

    def ptt_press(self) -> None:
        if not self._ensure_mic():
            return
        if self._state in BUSY:
            self.cancel()
        if self.stt is None:
            self.load_models()
        self._ptt_frames = []
        self._set_state(HEARING)

    def ptt_release(self) -> None:
        frames, self._ptt_frames = self._ptt_frames, None
        if frames:
            audio = np.concatenate(frames)
            if audio.size >= 16000 * 0.25:
                self._submit(("audio", audio))
                return
        self._set_state(self._rest_state())

    SILENT_FRAMES = 100  # 3 seconds of nothing but zeros

    def _on_frame(self, frame: np.ndarray) -> None:
        self.cb.frame(frame)
        self.cb.level(frame_rms(frame), self.endpointer.threshold)
        if frame.any():
            self._silent_frames = 0
        elif self._silent_frames >= 0:
            self._silent_frames += 1
            if self._silent_frames >= self.SILENT_FRAMES:
                self._silent_frames = -1  # said once per start of the mic
                msg = ("The microphone is delivering pure silence: it is muted, or the "
                       "system's input device isn't the one you are speaking into "
                       "(Settings > Sound > Input).")
                journal.add("note", "mic: " + msg)
                self.cb.info(msg)
        if self._ptt_frames is not None:
            self._ptt_frames.append(frame)
            return
        state = self._state
        busy = state in BUSY
        if not self.listening or state == LOADING:
            return
        if busy and not self.barge_in:
            return  # half-duplex: ignore the mic while the AI is working or talking
        for event, payload in self.endpointer.feed(frame):
            if event == "start":
                if busy:
                    self.cancel()
                self._set_state(HEARING)
            elif event == "end":
                self._submit(("audio", payload))
            elif event == "discard":
                self._set_state(self._rest_state())

    # ---------------------------------------------------------------- input
    def send_text(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if self._state in BUSY:
            self.cancel()
        self._submit(("text", text))

    def _submit(self, job) -> None:
        with self._lock:
            self._turn += 1
            turn = self._turn
            self._cancel = threading.Event()
        self._jobs.put((turn, job))

    def cancel(self) -> None:
        """Stop the current reply: generation, queued speech and playback."""
        with self._lock:
            self._turn += 1
            self._cancel.set()
        abort = getattr(self.client, "abort", None)
        if abort is not None:
            abort()  # the server stops generating, and the worker is free at once
        self.player.stop()
        for q in (self._speech, self._audio):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        self.endpointer.reset()
        self._set_state(self._rest_state())

    def apply_profile(self, profile, model_id: str | None = None) -> None:
        """Switch to another model: server, personality, sampling and tools.

        The old conversation is dropped so the new model does not inherit another
        model's replies, and any reply in progress is stopped.
        """
        self.cancel()
        base = self.cfg["strata"]
        self.profile = profile
        self.settings = {
            **base,
            "system_prompt": persona_prompt(profile, self.cfg),
            "temperature": profile.temperature,
            "max_tokens": profile.max_tokens,
        }
        self._implicit_think = bool(profile.thinks) and not profile.reasoning
        self._stops_supported = True
        self._guard_noted = False
        self.client = StrataClient(profile.url, model_id if model_id is not None
                                   else profile.model, api_key=profile.api_key)
        self.client.think_switch = profile.think_switch
        self.client.extra = profile.request_extra()
        self.reasoning_effort = (base.get("reasoning_effort") or None) if profile.reasoning \
            else None
        self.tools_enabled = bool(profile.tools)
        self._tools_supported = True
        self.clear_history()

    def clear_history(self) -> None:
        self.history.clear()
        self._last_tools, self._last_tools_answer = [], None

    def update_settings(self, **changes) -> None:
        """Change the personality or sampling without dropping the conversation."""
        self.settings.update(changes)

    def attach_document(self, doc) -> None:
        """A file from /read: it goes to the model together with your next question."""
        self._attachments.append(doc)

    @property
    def attachments(self) -> list:
        return list(self._attachments)

    def system_prompt(self, with_tools: bool | None = None) -> str:
        """Exactly what the model is told before the conversation (see /system).

        Empty for the plain personality: then no system message is sent at all, the
        same as chatting in LM Studio.
        """
        if with_tools is None:
            with_tools = (self.tools_enabled and self._tools_supported
                          and bool(self.toolbox.tools))
        base = (self.settings.get("system_prompt") or "").strip()
        parts = [base] if base else []
        if base or with_tools:
            parts.append(date_prompt())
        if with_tools:
            parts.append(tool_prompt(self.toolbox.tools))
        return " ".join(parts)

    def reload_voice(self) -> None:
        """After /voice: drop the voice and load the one the config now names."""
        self.tts = None
        self.load_models(need_stt=False)

    def test_voice(self, text: str) -> dict:
        """Synthesize `text` with the voice now loaded, time it and speak it (on the
        caller's thread, so call it from a worker). {"seconds", "audio_s", "rtf"}."""
        tts = self.tts
        if tts is None:
            raise RuntimeError("no voice is loaded (SPEAK off, or it is still loading)")
        start = time.perf_counter()
        pcm, rate = tts.synthesize(text)
        took = time.perf_counter() - start
        audio_s = len(pcm) / 2 / rate if rate else 0.0
        with self._lock:
            self._turn += 1
            turn = self._turn
        self._audio.put((turn, pcm, rate))
        self._audio.put((turn, None, 0))
        return {"seconds": took, "audio_s": audio_s,
                "rtf": took / audio_s if audio_s else None, "rate": rate}

    def run_bench(self, mode: str = "quick") -> None:
        """Measure this model's speed (queued like a question, so it never overlaps one).
        mode: quick = one run; full = several runs, a long-prompt run, hardware sampled."""
        if self._state in BUSY:
            self.cancel()
        self._submit(("bench", mode))

    # ---------------------------------------------------------------- worker
    def _current(self, turn: int) -> bool:
        return turn == self._turn

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            turn, (kind, payload) = self._jobs.get()
            if not self._current(turn):
                continue
            try:
                if kind == "bench":
                    self._bench(turn, payload or "quick")
                    continue
                if kind == "audio":
                    self._set_state(TRANSCRIBING)
                    if self.stt is None and not self._wait_for_whisper(turn):
                        self._set_state(self._rest_state())
                        continue
                    on_card = getattr(self.stt, "on_cuda", False)
                    text = self.stt.transcribe(payload)
                    if on_card and not getattr(self.stt, "on_cuda", False):
                        self.cb.info("Whisper couldn't use the graphics card ("
                                     + str(getattr(self.stt, "fallback_reason", ""))[:140]
                                     + "), so it moved to the processor; what you said "
                                     "was still heard. ./install.sh --gpu-whisper adds "
                                     "the card's libraries.")
                    if not text or not self._current(turn):
                        self._set_state(self._rest_state())
                        continue
                    why = self._ignore_heard(text)
                    if why:
                        self.traces.append({"time": _now(), "input": text, "heard": True,
                                            "ignored": True, "notes": [why], "rounds": []})
                        self.cb.info(why)
                        self._set_state(self._rest_state())
                        continue
                else:
                    text = payload
                self.cb.user_text(text)
                self._respond(turn, text, heard=kind == "audio")
            except Exception as exc:
                self.cb.error(f"{type(exc).__name__}: {exc}")
                self._set_state(self._rest_state())

    def _wait_for_whisper(self, turn: int, timeout: float = 180.0) -> bool:
        """Your words are kept while Whisper finishes loading, then transcribed."""
        self._stt_failed = False
        self.load_models()
        self.cb.info("Whisper is still loading; I'll transcribe that as soon as it's ready.")
        end = time.monotonic() + timeout
        while self.stt is None and not self._stt_failed and time.monotonic() < end:
            if not self._current(turn):
                return False
            time.sleep(0.2)
        if self.stt is None:
            self.cb.error(f"Whisper could not load: {self.stt_error or 'timed out'}")
            return False
        return self._current(turn)

    def _messages(self, system: str) -> list[dict]:
        keep = int(self.settings.get("history_turns", 8)) * 2
        hist = self.history[-keep:]
        out = [{"role": "system", "content": system}] if system else []
        for msg in hist:
            if msg is self._last_tools_answer:
                out.extend(self._last_tools)
            out.append(msg)
        return out

    def _respond(self, turn: int, text: str, heard: bool = False) -> None:
        s = self.settings
        prof = self.profile
        tt = {"time": _now(), "input": text, "heard": heard, "rounds": [], "notes": [],
              "model": self.client.model or "", "answer": None, "files": [],
              "profile": prof.name if prof is not None else "Strata",
              "persona": prof.resolved_persona() if prof is not None else "assistant"}
        self.traces.append(tt)
        note = tt["notes"].append
        if self._attachments:
            docs, self._attachments = self._attachments, []
            tt["files"] = [d.name for d in docs]
            files = "\n\n".join(
                f'<file name="{d.name}">\n{d.text}\n</file>'
                + ("\n(The file was longer; this is the beginning.)" if d.truncated else "")
                for d in docs)
            text = f"{files}\n\n{text}"
        self.history.append({"role": "user", "content": text})
        use_tools = self.tools_enabled and self._tools_supported and bool(self.toolbox.tools)
        messages = self._messages(self.system_prompt(with_tools=use_tools))
        tool_msgs: list[dict] = []
        self._set_state(THINKING)
        cancel = self._cancel
        speak = self.speak_replies and self.tts is not None
        thought_chunker, answer_chunker = SentenceChunker(), SentenceChunker()
        thought_chars = 0
        thought_cut = False
        answer_parts: list[str] = []
        round_text: list[str] = []
        stats: dict = {}
        thinks = self.profile is None or self.profile.reasoning
        effort = (self.reasoning_effort or "high") if thinks else "none"
        retried = False
        # anything but Strata gets the turn guard (Strata's own templates are known good)
        guarded = self.profile is not None and self.profile.kind != "strata"

        def say_answer(piece: str) -> None:
            round_text.append(piece)
            answer_parts.append(piece)
            self.cb.answer(piece)
            if speak:
                if self.speak_thoughts and not thought_cut:
                    for sentence in thought_chunker.flush():
                        self._speech.put((turn, sentence, True))
                for sentence in answer_chunker.feed(piece):
                    self._speech.put((turn, sentence, False))

        # Lookups have a budget (max_rounds). A round in which every lookup failed (a
        # site refused, a search was rate-limited) doesn't spend it, up to as many again.
        # When it is spent the model is told so and must answer: a model that is simply
        # no longer offered tools often writes its next tool call out as text instead.
        round_no = spent = 0
        pressed = 0  # times it was told to answer and asked for a lookup anyway
        wanted_more = False
        while True:
            last = (spent >= self.max_tool_rounds
                    or round_no >= 2 * self.max_tool_rounds)
            offer = use_tools and not last
            send = messages
            if last and round_no:
                send = messages + [{"role": "user", "content":
                                    ANSWER_NOW_AGAIN if pressed else ANSWER_NOW}]
            round_text.clear()
            calls: list[dict] = []
            stats = {}
            guard = TurnGuard() if guarded else None
            stream = None
            rt: dict = {}
            tt["rounds"].append(rt)
            try:
                budget = THINK_BUDGET.get(effort, 3000)
                if not thinks and self.profile is not None and self.profile.thinks:
                    budget = THINK_BUDGET["medium"]  # it thinks and can't be told not to
                stream = self.client.stream_chat(
                    send, cancel=cancel,
                    max_tokens=int(s["max_tokens"]) + budget,
                    temperature=float(s["temperature"]),
                    tools=self.toolbox.specs() if offer else None,
                    reasoning_effort=effort,
                    stop=TURN_STOPS if guarded and self._stops_supported else None,
                    implicit_think=self._implicit_think, trace=rt)
                for kind, payload in stream:
                    if not self._current(turn):
                        break
                    if kind == "done":
                        stats = payload
                        break
                    if kind == "tool_call":
                        calls.append(payload)
                        continue
                    if kind == "orphan_close":
                        note("A bare </think> arrived: everything before it was the "
                             "model's thinking. It was taken out of the answer, and thinking "
                             "is expected from the start from now on.")
                        self._thinking_leaked(answer_chunker, round_text, answer_parts)
                        continue
                    if kind == "thought":
                        self.cb.thought(payload)
                        if speak and self.speak_thoughts and not thought_cut:
                            for sentence in thought_chunker.feed(payload):
                                thought_chars += len(sentence)
                                if self.max_thought_chars and thought_chars > self.max_thought_chars:
                                    thought_cut = True
                                    break
                                self._speech.put((turn, sentence, True))
                        continue
                    if guard is not None:
                        payload = guard.feed(payload)
                        if payload:
                            say_answer(payload)
                        if guard.stopped:  # it began writing your next message: stop it
                            stats = {"finish_reason": "turn_guard"}
                            note("Turn guard: the model began writing the user's side of "
                                 "the conversation, so the reply was cut off there.")
                            break
                        continue
                    say_answer(payload)
            except ToolsUnsupported as exc:
                self._tools_supported = False
                use_tools = False
                note(f"The server refused the tools ({exc}); asked again without them.")
                self.cb.info(f"The model server refused the web tools, continuing without them ({exc}).")
                messages = self._messages(self.system_prompt(with_tools=False))
                continue
            except StopUnsupported:
                self._stops_supported = False  # this server wants no `stop` list
                note("The server refused the stop list; asked again without it.")
                continue
            finally:
                if stream is not None:
                    stream.close()  # closes the connection, so the server stops generating
            if guard is not None:
                if guard.stopped:
                    if not self._guard_noted:
                        self._guard_noted = True
                        self.cb.info("The model started writing your side of the "
                                     "conversation, so Phosphor cut its reply off there.")
                else:
                    rest = guard.flush()
                    if rest and self._current(turn):
                        say_answer(rest)
            if not self._current(turn):
                break
            if last and calls:
                # told to answer, it asked for another lookup: that one is not run
                asked = ", ".join(c["name"] for c in calls)
                note(f"The lookup limit was reached and the model asked for another "
                     f"({asked}) instead of answering; it was not run.")
                calls = []
                if not "".join(round_text).strip():
                    wanted_more = True
                    if pressed < 1:
                        pressed += 1
                        self._set_state(THINKING)
                        continue
                    break
            if not calls and not "".join(round_text).strip():
                # the reply ended with no answer: usually the thinking used up every token.
                # Ask once more with thinking switched off so there is always an answer.
                if not retried and effort != "none":
                    retried = True
                    effort = "none"
                    why = ("thinking ran out of room" if stats.get("finish_reason") == "length"
                           else "no answer came back")
                    note(f"The model's {why}; asked again with thinking off.")
                    self.cb.info(f"The model's {why}; answering again without thinking.")
                    self._set_state(THINKING)
                    continue
                break
            if not calls:
                break

            # the model asked for tools: run them, hand back the results, go again
            if speak:
                for sentence in answer_chunker.flush():
                    self._speech.put((turn, sentence, False))
            call_msg = {
                "role": "assistant",
                "content": "".join(round_text) or None,
                "tool_calls": [{"id": c["id"], "type": "function", "function": {
                    "name": c["name"],
                    "arguments": c["arguments"] if isinstance(c["arguments"], str)
                    else json.dumps(c["arguments"])}} for c in calls],
            }
            messages.append(call_msg)
            tool_msgs.append(call_msg)
            results: list[str] = []
            for call in calls:
                if not self._current(turn):
                    break
                args = call["arguments"]
                if isinstance(args, str):
                    try:
                        args = json.loads(args) if args.strip() else {}
                    except ValueError:
                        pass
                self.cb.tool_call(call["name"], args if isinstance(args, dict) else {"raw": args})
                if speak and self.announce_tools and self.toolbox.cue(call["name"]):
                    self._speech.put((turn, self.toolbox.cue(call["name"]), False))
                self._set_state(SEARCHING)
                result = self.toolbox.call(call["name"], args, cancel=cancel)
                results.append(result)
                self.cb.tool_result(call["name"], result)
                tool_msg = {"role": "tool", "tool_call_id": call["id"],
                            "name": call["name"], "content": result}
                messages.append(tool_msg)
                tool_msgs.append(tool_msg)
            self._set_state(THINKING)
            round_no += 1
            if not all(r.startswith("Error:") for r in results):
                spent += 1
            if (spent >= self.max_tool_rounds or round_no >= 2 * self.max_tool_rounds):
                failed = round_no - spent
                note(f"Lookup limit reached ({spent} round(s) that worked"
                     + (f", {failed} that failed" if failed else "")
                     + "); the model was told to answer from what it has.")
                self.cb.info("Lookup limit reached; answering from what it found. "
                             "([tools] max_rounds in the settings file changes the limit.)")
            if answer_parts and not "".join(answer_parts).endswith((" ", "\n")):
                answer_parts.append(" ")

        if not self._current(turn):
            # interrupted: drop the unanswered question so the history stays paired
            if self.history and self.history[-1]["role"] == "user":
                self.history.pop()
            note("Interrupted (HUSH, or a new question) before the reply finished.")
            return
        answer = "".join(answer_parts).strip()
        tt["answer"] = answer
        if answer:
            reply = {"role": "assistant", "content": answer}
            self.history.append(reply)
            self._last_tools, self._last_tools_answer = tool_msgs, reply
            if speak:
                self._last_spoken = answer
        else:
            if wanted_more:
                self.cb.error("The model kept asking for more lookups instead of "
                              "answering, so there is no answer. Ask again, or ask it to "
                              "answer from what it already found.")
            else:
                self.cb.error("No answer came back from the model. Try asking again"
                              + (", or set THINK to NONE." if thinks else "."))
            # no made-up reply in the history: models read it as something they said
            if self.history and self.history[-1]["role"] == "user":
                self.history.pop()
            self._last_tools, self._last_tools_answer = [], None
        if answer and stats.get("finish_reason") == "length":
            note(f"The answer hit max_tokens ({int(s['max_tokens'])}).")
            self.cb.info(f"That answer hit the length limit ({int(s['max_tokens'])} tokens) "
                         "and was cut off.")
        if not answer:
            note("No answer came back; the question was left out of the history.")
        # how full the model's context is: everything sent plus the reply (an estimate)
        stats = dict(stats or {})
        stats["ctx_tokens"] = sum(approx_tokens(m.get("content") or "")
                                  + approx_tokens(json.dumps(m.get("tool_calls") or ""))
                                  for m in messages) + approx_tokens(answer)
        stats["tool_rounds"] = round_no
        self.cb.turn_done(stats)
        if speak:
            for sentence in answer_chunker.flush():
                self._speech.put((turn, sentence, False))
            self._speech.put((turn, None, False))  # end-of-turn marker
        else:
            self._set_state(self._rest_state())

    def _thinking_leaked(self, answer_chunker, round_text: list, answer_parts: list) -> None:
        """A bare </think> arrived: the model's template opened the thinking block for
        it, so what looked like the answer was its thinking. Stop speaking it, keep it
        out of the answer, and expect it on every turn from now on."""
        round_text.clear()
        answer_parts.clear()
        answer_chunker.flush()
        for q in (self._speech, self._audio):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        self.player.stop()
        self._implicit_think = True
        if self.profile is not None:
            self.profile.thinks = True
        self.cb.info("What came before was the model thinking out loud (its template "
                     "starts the thinking without marking it). From now on its thinking "
                     "stays out of the answer.")

    def _ignore_heard(self, text: str) -> str | None:
        """Reasons not to treat a transcript as you speaking: Whisper's well-known
        phantom phrases, or the AI's own voice coming back through the speakers."""
        words = _norm_words(text)
        low = text.lower()
        if not words and not low.strip():
            return "Heard nothing I could make out."
        if any(p in low for p in PHANTOMS_ALWAYS) and len(words) <= 8:
            return f'Ignored "{text.strip()}": Whisper makes that up from background noise.'
        since = time.monotonic() - self._spoke_until
        if since < 3.0 and " ".join(words) in PHANTOMS_AFTER_SPEECH:
            return (f'Ignored "{text.strip()}" right after I spoke: probably noise or the '
                    "end of my own voice.")
        if since < 10.0 and self._last_spoken and len(words) >= 3:
            spoken = _norm_words(self._last_spoken)
            tail = spoken[-(len(words) + 6):]
            ratio = difflib.SequenceMatcher(None, words, tail, autojunk=False).ratio()
            if ratio >= 0.6 or f" {' '.join(words)} " in f" {' '.join(spoken)} ":
                return ("Ignored what sounded like my own voice coming back through the mic. "
                        "Headphones stop this for good.")
        return None

    def _bench(self, turn: int, mode: str = "quick") -> None:
        """Same prompt every time, greedy, thinking off where possible: comparable runs
        (bench.measure, shared with phosphor --bench-all and Phosphor Link)."""
        self._set_state(THINKING)
        result = benchmark.measure(
            self.client, mode=mode, profile=self.profile, cancel=self._cancel,
            current=lambda: self._current(turn), info=self.cb.info,
            monitor_factory=self.monitor_factory, stamp=_now())
        if not self._current(turn):
            return
        self.cb.bench_done(result)
        self._set_state(self._rest_state())

    # ---------------------------------------------------------------- speech
    def _synth_loop(self) -> None:
        while not self._stop.is_set():
            turn, text, thought = self._speech.get()
            if not self._current(turn):
                continue
            if text is None:
                self._audio.put((turn, None, 0))
                continue
            spoken = clean_for_speech(text)
            tts = self.tts  # /voice may swap it while this line is spoken
            if not spoken or tts is None:
                continue
            try:
                pcm, rate = tts.synthesize(spoken, thought=thought)
            except Exception as exc:
                self.cb.error(f"Voice failed: {exc}")
                continue
            self._audio.put((turn, pcm, rate))

    def _play_loop(self) -> None:
        while not self._stop.is_set():
            turn, pcm, rate = self._audio.get()
            if not self._current(turn):
                continue
            if pcm is None:
                # let the speaker tail (and the sound server's buffer) die out before
                # listening again, so the mic doesn't hear the end of the answer
                time.sleep(0.6)
                self._spoke_until = time.monotonic()
                if self._current(turn):
                    self.endpointer.reset()
                    self._set_state(self._rest_state())
                continue
            self.player.reset()
            if not self._current(turn):  # cancelled while we were getting ready
                continue
            if self._state != SPEAKING:
                self._set_state(SPEAKING)
            try:
                self.player.play(pcm, rate)
            except Exception as exc:
                self.cb.error(f"Playback failed: {exc}")

    # ---------------------------------------------------------------- shutdown
    def shutdown(self) -> None:
        self.cancel()
        self._stop.set()
        if self._recorder is not None:
            self._recorder.stop()
            self._recorder = None
